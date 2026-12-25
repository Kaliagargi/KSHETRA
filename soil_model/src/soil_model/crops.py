"""Crop values: checked before use, and how water use changes as the crop grows."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date

from soil_model.types import CropValues, UnsupportedCrop

# Physically possible ranges. They catch typing mistakes; they do not say a value is right.
POSSIBLE: dict[str, tuple[float, float]] = {
    "kc_start": (0.1, 1.3),
    "kc_middle": (0.5, 1.4),
    "kc_end": (0.1, 1.3),
    "stage_start_days": (5, 90),
    "stage_development_days": (5, 120),
    "stage_middle_days": (5, 180),
    "stage_late_days": (5, 90),
    "root_depth_m": (0.1, 3.0),
    "dryness_fraction": (0.1, 0.8),
}


def check_crop_values(name: str, values: Mapping[str, float]) -> CropValues:
    """Turn approved numbers into CropValues, or raise UnsupportedCrop naming what is wrong."""
    missing = sorted(POSSIBLE.keys() - values.keys())
    if missing:
        raise UnsupportedCrop(f"{name}: missing {', '.join(missing)}")
    for key, (low, high) in POSSIBLE.items():
        if not low <= values[key] <= high:
            raise UnsupportedCrop(f"{name}: {key} is outside {low} to {high}")
    return CropValues(
        name=name,
        kc_start=values["kc_start"],
        kc_middle=values["kc_middle"],
        kc_end=values["kc_end"],
        stage_days=(
            int(values["stage_start_days"]),
            int(values["stage_development_days"]),
            int(values["stage_middle_days"]),
            int(values["stage_late_days"]),
        ),
        root_depth_m=values["root_depth_m"],
        dryness_fraction=values["dryness_fraction"],
    )


def crop_factor(
    crop: CropValues, sowing_date: date, today: date, ndvi: float | None = None
) -> float:
    """Crop water use as a share of reference demand.

    With a recent NDVI the greenness decides, between the start and middle values. NDVI of 0.15
    is treated as bare soil and 0.80 as full cover, which is a common rule of thumb.
    Otherwise the crop calendar decides (FAO-56 figure 34).
    """
    if ndvi is not None:
        cover = min(1.0, max(0.0, (ndvi - 0.15) / (0.80 - 0.15)))
        return crop.kc_start + cover * (crop.kc_middle - crop.kc_start)
    age = (today - sowing_date).days
    start, development, middle, late = crop.stage_days
    if age <= start:
        return crop.kc_start
    if age <= start + development:
        return crop.kc_start + (age - start) / development * (crop.kc_middle - crop.kc_start)
    if age <= start + development + middle:
        return crop.kc_middle
    share = min(1.0, (age - start - development - middle) / late)
    return crop.kc_middle + share * (crop.kc_end - crop.kc_middle)
