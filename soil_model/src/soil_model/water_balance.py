"""Soil as stores of water: rain and irrigation go in, plants and drainage take out."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
from numpy.typing import NDArray

from soil_model.crops import crop_factor
from soil_model.types import BadInput, CropValues

START_FILL = 0.5


def run_stores(
    water_mm: NDArray[np.float64], et0_mm: NDArray[np.float64], capacities_mm: Sequence[float]
) -> NDArray[np.float64]:
    """Fill level, 0 to 1, of each store at the end of each day. Shape: days by stores.

    A full store spills. Plants take water freely until half is gone, then more slowly.
    The stores start half full, so the first year of results is warm-up and should not be used.
    """
    if len(water_mm) != len(et0_mm):
        raise BadInput("rain and water demand must cover the same days")
    if np.isnan(water_mm).any() or np.isnan(et0_mm).any():
        raise BadInput("a day is missing; gaps must be dealt with before the balance runs")
    caps = np.asarray(capacities_mm, dtype=np.float64)
    level = caps * START_FILL
    out = np.empty((len(water_mm), len(caps)))
    for i, (gain, demand) in enumerate(zip(water_mm, et0_mm, strict=True)):
        level = np.minimum(caps, level + gain)
        level = np.maximum(0.0, level - demand * np.minimum(1.0, level / (0.5 * caps)))
        out[i] = level / caps
    return out


@dataclass(frozen=True, slots=True)
class BalanceDay:
    day: date
    depletion_mm: float
    crop_use_mm: float
    water_in_mm: float
    drainage_mm: float


def crop_balance(
    days: Sequence[tuple[date, float, float]],
    crop: CropValues,
    sowing_date: date,
    available_mm: float,
    start_depletion_mm: float,
) -> list[BalanceDay]:
    """Daily depletion of the root zone. `days` holds (date, rain plus irrigation, ET0) in mm.

    The starting depletion is always given by the caller, never assumed. Crop use slows down
    once the crop is short of water (FAO-56 equation 84).
    """
    if available_mm <= 0 or not 0 <= start_depletion_mm <= available_mm:
        raise BadInput("start_depletion_mm must be between 0 and available_mm")
    easy_mm = crop.dryness_fraction * available_mm
    depletion = start_depletion_mm
    out: list[BalanceDay] = []
    for day, water, demand in days:
        if water < 0 or demand < 0 or water != water or demand != demand:
            raise BadInput("rain and water demand must be known and not negative")
        after_rain = depletion - water
        drainage = max(0.0, -after_rain)
        depletion = max(0.0, after_rain)
        stress = min(1.0, max(0.0, (available_mm - depletion) / (available_mm - easy_mm)))
        use = min(stress * crop_factor(crop, sowing_date, day) * demand, available_mm - depletion)
        depletion += use
        out.append(BalanceDay(day, depletion, use, water, drainage))
    return out
