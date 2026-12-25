"""From inputs to a result, without any network or database, so it is easy to test."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta

import numpy as np
from soil_model.advice import ForecastDay, Quality, advise, not_sure, widen
from soil_model.artifact import ModelBundle
from soil_model.crops import check_crop_values
from soil_model.dryness import balance_only, outside_training, predict_depths
from soil_model.et0 import daily_et0
from soil_model.features import build_features, weather_frame
from soil_model.patches import adjust_cells, cell_difference, join_patches, make_cells
from soil_model.types import (
    Advice,
    DepthEstimate,
    Irrigation,
    Patch,
    Reason,
    SceneValues,
    SoilLayer,
    UnsupportedCrop,
    WeatherDay,
)

from kshetra.domain.types import Field, Prediction

MAX_OUTSIDE = 3  # more unusual inputs than this and the machine learning is not used
RECENT_IRRIGATION_DAYS = 30
UNKNOWN_AMOUNT_POINTS = 25.0  # how much wetter the soil may be; a cautious guess
AFTER_HARVEST_DAYS = 15


@dataclass(frozen=True, slots=True)
class Inputs:
    """Everything one prediction depends on."""

    field: Field
    today: date
    weather: tuple[WeatherDay, ...]  # through seven days after today
    observed_until: date
    irrigations: tuple[Irrigation, ...]
    soil: tuple[SoilLayer, ...]
    crop_values: dict[str, float] | None  # approved values only
    sowing: tuple[date, date] | None
    scenes: tuple[SceneValues, ...]
    test_data: bool


def estimate(inputs: Inputs, bundle: ModelBundle) -> Prediction:
    lat = inputs.field.boundary.centroid.y
    past = weather_frame([w for w in inputs.weather if w.day <= inputs.today])
    features = build_features(past, lat, bundle.elevation_m, inputs.irrigations)
    unusual = len(outside_training(features.iloc[-1], bundle))
    if unusual > MAX_OUTSIDE:
        depths = balance_only(bundle, features)
    else:
        depths = predict_depths(bundle, features)
    since = inputs.today - timedelta(days=RECENT_IRRIGATION_DAYS)
    unknown = any(i.amount_mm is None and i.day >= since for i in inputs.irrigations)
    if unknown:
        depths = widen(depths, UNKNOWN_AMOUNT_POINTS)
    quality = Quality(
        weather_age_days=(inputs.today - inputs.observed_until).days,
        outside_training=unusual,
        unknown_irrigation=unknown,
        days_since_rain=int(features["days_since_5mm"].iloc[-1]),
    )
    used = [s for s in inputs.scenes if s.day <= inputs.today]
    return Prediction(
        field_id=inputs.field.id,
        boundary_version=inputs.field.version,
        run_date=inputs.today,
        model_version=bundle.version,
        model_status=bundle.status,
        input_hash=input_hash(inputs, bundle.version),
        weather_day=inputs.observed_until,
        weather_source=inputs.weather[-1].source,
        image_day=max((s.day for s in used), default=None),
        test_data=inputs.test_data,
        advice=give_advice(inputs, depths, quality, bundle.elevation_m),
        depths=tuple(depths),
        patches=find_patches(inputs.field, used),
    )


def give_advice(
    inputs: Inputs, depths: Sequence[DepthEstimate], quality: Quality, elevation_m: float
) -> Advice:
    """'Not sure' with the reason when something needed is missing."""
    season = inputs.field.season
    if season is None or inputs.crop_values is None:
        return not_sure(Reason("crop_not_checked"))
    try:
        crop = check_crop_values(season.crop_name, inputs.crop_values)
    except UnsupportedCrop:
        return not_sure(Reason("crop_not_checked"))
    if inputs.sowing is None:
        return not_sure(Reason("sowing_unknown"))
    if (inputs.today - inputs.sowing[1]).days > sum(crop.stage_days) + AFTER_HARVEST_DAYS:
        return not_sure(Reason("season_over"))
    return advise(
        depths,
        forecast_days(inputs, elevation_m),
        crop,
        inputs.sowing,
        inputs.soil,
        quality,
        inputs.today,
    )


def forecast_days(inputs: Inputs, elevation_m: float) -> list[ForecastDay]:
    lat = inputs.field.boundary.centroid.y
    coming = [w for w in inputs.weather if w.day > inputs.today]
    demand = daily_et0(weather_frame(coming), lat, elevation_m)
    return [
        ForecastDay(w.day, w.rain_mm or 0.0, float(e)) for w, e in zip(coming, demand, strict=True)
    ]


def find_patches(field: Field, scenes: Sequence[SceneValues]) -> tuple[Patch, ...]:
    """Empty when there is no clear image, or when the field has no clear differences."""
    if not scenes:
        return ()
    grid = make_cells(field.boundary)
    differences = cell_difference(grid, scenes)
    if differences is None:
        return ()
    return tuple(join_patches(grid, adjust_cells(grid, differences)))


def input_hash(inputs: Inputs, model_version: str) -> str:
    """The same inputs always give the same hash, so a repeated job saves nothing new."""
    digest = hashlib.sha256()
    season = inputs.field.season
    facts = {
        "model": model_version,
        "field": inputs.field.id,
        "boundary": inputs.field.version,
        "today": inputs.today,
        "crop": [season.crop_id if season else None, inputs.crop_values],
        "sowing": inputs.sowing,
        "weather": [asdict(w) for w in inputs.weather],
        "irrigations": [asdict(i) for i in inputs.irrigations],
        "soil": [asdict(s) for s in inputs.soil],
    }
    digest.update(json.dumps(facts, sort_keys=True, default=str).encode())
    for scene in sorted(inputs.scenes, key=lambda s: (s.satellite, s.day)):
        digest.update(f"{scene.satellite}{scene.day}".encode())
        for name in sorted(scene.bands):
            digest.update(np.ascontiguousarray(scene.bands[name]).tobytes())
    return digest.hexdigest()
