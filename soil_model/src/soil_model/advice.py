"""Fixed rules that turn wetness into irrigation advice, so every message can be explained."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from soil_model.types import (
    Advice,
    BadInput,
    CropValues,
    DepthEstimate,
    Label,
    Method,
    Reason,
    SoilLayer,
)
from soil_model.water_balance import crop_balance

HORIZON_DAYS = 7
SOON_DAYS = 5
SURE = 0.7
UNLIKELY = 0.3
MAX_RANGE = 75.0  # a wider range than this says too little to act on
MAX_WEATHER_AGE_DAYS = 3
MAX_OUTSIDE = 3
SHALLOW_ROOT_M = 0.3
# Water a metre of soil can give plants when the soil is unknown: a light, a middle and a
# heavy soil. FAO-56 table 19 lists these kinds of soil at roughly this span.
UNKNOWN_SOIL_MM_PER_M = (100.0, 140.0, 180.0)
LAYERS_CM = {5: (0.0, 7.5), 10: (7.5, 15.0), 20: (15.0, 35.0), 50: (35.0, 75.0)}


@dataclass(frozen=True, slots=True)
class ForecastDay:
    day: date
    rain_mm: float
    et0_mm: float


@dataclass(frozen=True, slots=True)
class Quality:
    """Facts about the inputs that decide whether advice may be given at all."""

    weather_age_days: int
    outside_training: int = 0
    unknown_irrigation: bool = False
    days_since_rain: int | None = None


def root_zone(
    estimates: Sequence[DepthEstimate], root_depth_cm: float
) -> tuple[float, float, float]:
    """Low, middle and high wetness over the roots. The 100 cm estimate is never used."""
    total, weight = np.zeros(3), 0.0
    for e in estimates:
        if e.depth_cm not in LAYERS_CM:
            continue
        top, bottom = LAYERS_CM[e.depth_cm]
        share = max(0.0, min(bottom, root_depth_cm) - top)
        total += share * np.array([e.low, e.estimate, e.high])
        weight += share
    if weight == 0:
        raise BadInput("no estimate covers the roots")
    low, middle, high = total / weight
    return float(low), float(middle), float(high)


def root_depth_m(crop: CropValues, sowing_date: date, today: date) -> float:
    """Roots grow evenly from 0.3 m until the end of the development stage."""
    grown = crop.stage_days[0] + crop.stage_days[1]
    share = min(1.0, max(0.0, (today - sowing_date).days / grown))
    start = min(SHALLOW_ROOT_M, crop.root_depth_m)
    return start + share * (crop.root_depth_m - start)


def available_per_metre(soil: Sequence[SoilLayer]) -> tuple[float, ...]:
    """Millimetres per metre of soil: one value from known layers, else the three guesses."""
    if not soil:
        return UNKNOWN_SOIL_MM_PER_M
    thick = [s.bottom_cm - s.top_cm for s in soil]
    held = [1000 * (s.field_capacity - s.wilting_point) for s in soil]
    return (float(np.average(held, weights=thick)),)


def chance_dry_by_day(
    zone: tuple[float, float, float],
    forecast: Sequence[ForecastDay],
    crop: CropValues,
    sowing: tuple[date, date],
    soil: Sequence[SoilLayer],
    today: date,
) -> tuple[float, ...]:
    """Chance that the crop is past its dry limit today and after each forecast day.

    Runs the crop balance for a spread of starting points, soils and sowing dates and counts
    how many are past the limit. Relative wetness is read as the share of available water
    left. That is an approximation until lab values exist for the field.
    """
    low, middle, high = zone
    edge_low = max(0.0, low - (middle - low) / 2)
    edge_high = min(100.0, high + (high - middle) / 2)
    known_at = [0, 0.1, 0.5, 0.9, 1]
    known = [edge_low, low, middle, high, edge_high]
    levels = np.interp(np.linspace(0.025, 0.975, 20), known_at, known)
    days = [(f.day, f.rain_mm, f.et0_mm) for f in forecast]
    hits = np.zeros(len(days) + 1)
    runs = 0
    for sown in sorted(set(sowing)):
        depth = root_depth_m(crop, sown, today)
        for per_metre in available_per_metre(soil):
            available = per_metre * depth
            limit = crop.dryness_fraction * available
            for level in levels:
                start = (1 - level / 100) * available
                path = crop_balance(days, crop, sown, available, start)
                hits += np.array([start, *(p.depletion_mm for p in path)]) >= limit - 1e-9
                runs += 1
    return tuple(round(float(h) / runs, 3) for h in hits)


def choose_label(chances: Sequence[float], quality: Quality, range_width: float) -> Label:
    """The label table in the design. 'Not sure' wins over everything else."""
    if blocking_reasons(quality, range_width):
        return Label.NOT_SURE
    if chances[0] >= SURE:
        return Label.URGENT
    soon = max(chances[: SOON_DAYS + 1])
    if soon >= SURE:
        return Label.SOON
    return Label.WATCH if soon >= UNLIKELY else Label.FINE


def blocking_reasons(quality: Quality, range_width: float) -> list[Reason]:
    """Why no advice can be given. Empty when advice is allowed."""
    out = []
    if quality.weather_age_days > MAX_WEATHER_AGE_DAYS:
        out.append(Reason("old_weather", {"days": quality.weather_age_days}))
    if range_width > MAX_RANGE:
        out.append(Reason("range_too_wide", {"points": round(range_width)}))
    if quality.outside_training > MAX_OUTSIDE:
        out.append(Reason("outside_training", {"count": quality.outside_training}))
    return out


def irrigation_window(chances: Sequence[float], today: date) -> tuple[date, date] | None:
    """Days, never an hour: from an even chance of being too dry until it is almost certain."""
    first = next((i for i, c in enumerate(chances) if c >= 0.5), None)
    if first is None:
        return None
    certain = next((i for i, c in enumerate(chances) if c >= 0.9), len(chances) - 1)
    return today + timedelta(days=first), today + timedelta(days=max(first, certain))


def explain(
    zone: tuple[float, float, float],
    estimates: Sequence[DepthEstimate],
    forecast: Sequence[ForecastDay],
    quality: Quality,
    soil: Sequence[SoilLayer],
    sowing: tuple[date, date],
) -> list[Reason]:
    """Only facts that were used in the calculation."""
    out = [Reason("root_zone", {"wetness": round(zone[1])})]
    if quality.days_since_rain is not None and quality.days_since_rain >= 7:
        out.append(Reason("no_rain", {"days": quality.days_since_rain}))
    rain = sum(f.rain_mm for f in forecast)
    out.append(
        Reason("rain_expected", {"mm": round(rain)}) if rain >= 5 else Reason("dry_week_ahead")
    )
    if quality.unknown_irrigation:
        out.append(Reason("irrigation_amount_unknown"))
    if sowing[0] != sowing[1]:
        out.append(Reason("sowing_estimated"))
    if not soil:
        out.append(Reason("soil_unknown"))
    if any(e.method is Method.WATER_BALANCE for e in estimates):
        out.append(Reason("balance_used"))
    return out


def widen(estimates: Sequence[DepthEstimate], points: float) -> list[DepthEstimate]:
    """A wider range, used when an irrigation amount is unknown: soil may be wetter."""
    return [
        DepthEstimate(
            e.depth_cm,
            e.estimate,
            e.low,
            min(100.0, e.high + points),
            e.dry_chance,
            e.method,
        )
        for e in estimates
    ]


def advise(
    estimates: Sequence[DepthEstimate],
    forecast: Sequence[ForecastDay],
    crop: CropValues,
    sowing: tuple[date, date],
    soil: Sequence[SoilLayer],
    quality: Quality,
    today: date,
) -> Advice:
    """Label, window and reasons for one field."""
    if len(forecast) != HORIZON_DAYS or forecast[0].day != today + timedelta(days=1):
        raise BadInput(f"expected {HORIZON_DAYS} forecast days starting tomorrow")
    depth = root_depth_m(crop, sowing[0], today)
    zone = root_zone(estimates, depth * 100)
    chances = chance_dry_by_day(zone, forecast, crop, sowing, soil, today)
    label = choose_label(chances, quality, zone[2] - zone[0])
    if label is Label.NOT_SURE:
        reasons = blocking_reasons(quality, zone[2] - zone[0])
        return Advice(label, None, None, (), tuple(reasons))
    window = None if label is Label.FINE else irrigation_window(chances, today)
    return Advice(
        label=label,
        first_day=window[0] if window else None,
        last_day=window[1] if window else None,
        chances=chances,
        reasons=tuple(explain(zone, estimates, forecast, quality, soil, sowing)),
    )


def not_sure(*reasons: Reason) -> Advice:
    """Advice when a needed input, such as approved crop values, does not exist yet."""
    return Advice(Label.NOT_SURE, None, None, (), reasons)
