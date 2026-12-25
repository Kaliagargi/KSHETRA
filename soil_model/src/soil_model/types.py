"""Named inputs and outputs. Every type refuses impossible values and cannot change once made."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray
    from shapely.geometry.base import BaseGeometry


class UnsupportedCrop(ValueError):
    """The crop has no complete, approved values. It must never borrow another crop's."""


class BadInput(ValueError):
    """An input is outside what is physically possible."""


def _between(name: str, value: float | None, low: float, high: float) -> None:
    if value is not None and not low <= value <= high:
        raise BadInput(f"{name} must be between {low} and {high}, got {value}")


@dataclass(frozen=True, slots=True)
class WeatherDay:
    """One day of weather. A missing reading is None; it is never filled in here."""

    day: date
    rain_mm: float | None
    tmin_c: float | None
    tmax_c: float | None
    humidity_pct: float | None
    wind_ms: float | None  # at 2 m above ground
    solar_mj: float | None  # MJ per square metre per day
    source: str

    def __post_init__(self) -> None:
        _between("rain_mm", self.rain_mm, 0, 2000)
        _between("tmin_c", self.tmin_c, -70, 60)
        _between("tmax_c", self.tmax_c, -70, 65)
        _between("humidity_pct", self.humidity_pct, 0, 101)
        _between("wind_ms", self.wind_ms, 0, 100)
        _between("solar_mj", self.solar_mj, 0, 60)
        if self.tmin_c is not None and self.tmax_c is not None and self.tmin_c > self.tmax_c:
            raise BadInput("tmin_c is above tmax_c")


@dataclass(frozen=True, slots=True)
class Irrigation:
    """Water given to the field. The amount is None when the farmer does not know it."""

    day: date
    amount_mm: float | None

    def __post_init__(self) -> None:
        _between("amount_mm", self.amount_mm, 1, 300)


@dataclass(frozen=True, slots=True)
class SoilLayer:
    """Water-holding values of one layer, as volume fractions."""

    top_cm: float
    bottom_cm: float
    field_capacity: float
    wilting_point: float
    source: str

    def __post_init__(self) -> None:
        _between("field_capacity", self.field_capacity, 0.02, 0.7)
        _between("wilting_point", self.wilting_point, 0.0, 0.6)
        if self.wilting_point >= self.field_capacity:
            raise BadInput("wilting_point must be below field_capacity")
        if self.bottom_cm <= self.top_cm:
            raise BadInput("bottom_cm must be below top_cm")


@dataclass(frozen=True, slots=True)
class CropValues:
    """FAO-56 style crop values. All are required: a crop with a gap is not supported."""

    name: str
    kc_start: float
    kc_middle: float
    kc_end: float
    stage_days: tuple[int, int, int, int]  # start, development, middle, late
    root_depth_m: float
    dryness_fraction: float  # share of available water used before the crop suffers


@dataclass(frozen=True, slots=True)
class SceneValues:
    """One satellite image cut to the field's cells. NaN marks cloud or no data."""

    day: date
    satellite: str
    direction: str | None
    bands: dict[str, NDArray[np.float64]]


class Method(StrEnum):
    MODEL = "model"
    WATER_BALANCE = "water_balance"


@dataclass(frozen=True, slots=True)
class DepthEstimate:
    """Relative wetness: 0 is as dry as this soil normally gets, 100 as wet."""

    depth_cm: int
    estimate: float
    low: float
    high: float
    dry_chance: float
    method: Method

    def __post_init__(self) -> None:
        if not 0 <= self.low <= self.estimate <= self.high <= 100:
            raise BadInput("expected 0 <= low <= estimate <= high <= 100")
        _between("dry_chance", self.dry_chance, 0, 1)


class PatchLabel(StrEnum):
    DRIER = "drier"
    SIMILAR = "similar"
    WETTER = "wetter"


@dataclass(frozen=True, slots=True)
class Patch:
    shape: BaseGeometry  # longitude, latitude
    area_ha: float
    difference: float  # points on the 0-100 scale, against the whole field
    label: PatchLabel


class Label(StrEnum):
    URGENT = "urgent"
    SOON = "soon"
    WATCH = "watch"
    FINE = "fine"
    NOT_SURE = "not_sure"


@dataclass(frozen=True, slots=True)
class Reason:
    code: str
    values: dict[str, float | int | str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Advice:
    label: Label
    first_day: date | None
    last_day: date | None
    chances: tuple[float, ...]
    reasons: tuple[Reason, ...]
