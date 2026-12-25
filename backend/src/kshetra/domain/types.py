"""What the application talks about. No database rows and no web objects."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from shapely.geometry import Polygon
from soil_model.types import Advice, DepthEstimate, Patch


class Role(StrEnum):
    FARMER = "farmer"
    CENTRE = "centre"
    ADMIN = "admin"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class JobKind(StrEnum):
    PREDICT = "predict"
    CROP_LOOKUP = "crop_lookup"


class SowingSource(StrEnum):
    FARMER = "farmer"
    ESTIMATE = "estimate"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    username: str
    display_name: str
    role: Role
    language: str
    confirm_estimates: bool
    disabled: bool = False


@dataclass(frozen=True, slots=True)
class Season:
    id: UUID
    crop_id: UUID
    crop_name: str
    sowing_earliest: date | None
    sowing_latest: date | None
    sowing_source: SowingSource
    crop_ready: bool = False


@dataclass(frozen=True, slots=True)
class Field:
    id: UUID
    owner_id: UUID
    name: str
    boundary: Polygon
    area_ha: float
    state: str | None
    version: int
    season: Season | None
    shared: bool = False


@dataclass(frozen=True, slots=True)
class FieldSummary:
    id: UUID
    name: str
    area_ha: float
    crop_name: str | None
    label: str | None
    run_date: date | None


@dataclass(frozen=True, slots=True)
class NewField:
    name: str
    boundary: dict[str, Any]
    state: str | None
    crop: str
    sowing_earliest: date | None
    sowing_latest: date | None
    last_irrigation: tuple[date, float | None] | None


@dataclass(frozen=True, slots=True)
class IrrigationRecord:
    id: UUID
    day: date
    amount_mm: float | None
    method: str | None


@dataclass(frozen=True, slots=True)
class Job:
    id: UUID
    kind: JobKind
    field_id: UUID | None
    crop_id: UUID | None
    status: JobStatus
    step: str | None
    error_code: str | None


@dataclass(frozen=True, slots=True)
class Prediction:
    """A saved result. It is never edited after it is saved."""

    field_id: UUID
    boundary_version: int
    run_date: date
    model_version: str
    model_status: str
    input_hash: str
    weather_day: date
    weather_source: str
    image_day: date | None
    test_data: bool
    advice: Advice
    depths: tuple[DepthEstimate, ...]
    patches: tuple[Patch, ...]
    id: UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CropMatch:
    """Exactly one of the three is filled: a sure match, a question, or nothing."""

    sure: UUID | None = None
    name: str | None = None
    did_you_mean: tuple[tuple[UUID, str], ...] = ()


@dataclass(frozen=True, slots=True)
class CropValue:
    key: str
    number: float
    source_url: str


@dataclass(frozen=True, slots=True)
class Crop:
    id: UUID
    name: str
    approved_version: int | None
    latest_version: int | None
    values: tuple[CropValue, ...] = ()


@dataclass(frozen=True, slots=True)
class SourcePage:
    title: str
    url: str
    text: str
    searched_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SowingPeriod:
    """The usual period as (month, day) pairs; it may run past the new year."""

    crop_id: UUID
    state: str
    first: tuple[int, int]
    last: tuple[int, int]
    source_url: str
    approved: bool


@dataclass(frozen=True, slots=True)
class NewSample:
    field_id: UUID
    lon: float
    lat: float
    top_cm: float
    bottom_cm: float
    taken_at: datetime
    moisture_pct: float
    by_weight: bool
    bulk_density: float | None
    method: str


@dataclass(frozen=True, slots=True)
class Comparison:
    field_name: str
    taken_at: datetime
    depth_cm: int
    predicted: float
    low: float
    high: float
    moisture_pct: float
    by_weight: bool
    bulk_density: float | None


@dataclass(frozen=True, slots=True)
class LoginResult:
    """Who logged in, according to the login service."""

    login_id: str
    username: str


@dataclass(frozen=True, slots=True)
class LoginStart:
    url: str
    state: str


@dataclass(frozen=True, slots=True)
class LoginState:
    nonce: str
    verifier: str
    return_path: str


@dataclass(frozen=True, slots=True)
class Entry:
    """One line for the audit log."""

    action: str
    object_id: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
