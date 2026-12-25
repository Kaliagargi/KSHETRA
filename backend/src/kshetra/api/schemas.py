"""The shapes of requests and answers. The website's types are made from these."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from kshetra.domain.types import (
    Crop,
    FieldSummary,
    IrrigationRecord,
    Job,
    Prediction,
    SourcePage,
    SowingPeriod,
    User,
)
from kshetra.services.fields import FieldView

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
CropName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
Username = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{2,30}$")]
Phone = Annotated[str, StringConstraints(pattern=r"^\+?[0-9]{10,13}$")]
Amount = Annotated[float, Field(ge=1, le=300)]
Method = Literal["flood", "furrow", "sprinkler", "drip", "other"]
Language = Literal["en", "hi"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Id(BaseModel):
    id: UUID


class Me(BaseModel):
    username: str
    display_name: str
    role: Literal["farmer", "centre", "admin"]
    language: Language
    confirm_estimates: bool
    csrf_token: str


class SettingsIn(Input):
    language: Language | None = None
    confirm_estimates: bool | None = None


class DeleteMe(Input):
    username: str


class LogoutOut(BaseModel):
    url: str


class PolygonIn(Input):
    type: Literal["Polygon"]
    coordinates: Annotated[
        list[Annotated[list[tuple[float, float]], Field(max_length=501)]], Field(max_length=1)
    ]


class LastIrrigation(Input):
    day: date
    amount_mm: Amount | None = None


class FieldIn(Input):
    name: Name
    boundary: PolygonIn
    state: str | None = None
    crop: CropName
    sowing_earliest: date | None = None
    sowing_latest: date | None = None
    last_irrigation: LastIrrigation | None = None


class FieldChange(Input):
    version: int
    name: Name | None = None
    boundary: PolygonIn | None = None
    crop: CropName | None = None


class FieldRow(BaseModel):
    id: UUID
    name: str
    area_ha: float
    crop_name: str | None
    label: str | None
    run_date: date | None

    @classmethod
    def of(cls, f: FieldSummary) -> Self:
        return cls.model_validate(f, from_attributes=True)


class SeasonOut(BaseModel):
    crop_name: str
    crop_ready: bool
    sowing_earliest: date | None
    sowing_latest: date | None
    sowing_source: Literal["farmer", "estimate", "unknown"]


class JobOut(BaseModel):
    id: UUID
    status: Literal["queued", "running", "done", "failed"]
    step: str | None
    error_code: str | None

    @classmethod
    def of(cls, j: Job) -> Self:
        return cls(id=j.id, status=j.status.value, step=j.step, error_code=j.error_code)


class DateSpan(BaseModel):
    earliest: date
    latest: date


class FieldOut(BaseModel):
    id: UUID
    name: str
    area_ha: float
    state: str | None
    version: int
    boundary: dict[str, Any]
    shared: bool
    season: SeasonOut | None
    ask_sowing: bool
    usual_period: DateSpan | None
    active_job: JobOut | None

    @classmethod
    def of(cls, v: FieldView) -> Self:
        f, s = v.field, v.field.season
        return cls(
            id=f.id,
            name=f.name,
            area_ha=f.area_ha,
            state=f.state,
            version=f.version,
            boundary=f.boundary.__geo_interface__,
            shared=f.shared,
            season=SeasonOut.model_validate(s, from_attributes=True) if s else None,
            ask_sowing=v.ask_sowing,
            usual_period=DateSpan(earliest=v.usual_period[0], latest=v.usual_period[1])
            if v.usual_period
            else None,
            active_job=JobOut.of(v.active_job) if v.active_job else None,
        )


class ShareIn(Input):
    wording: Annotated[str, StringConstraints(pattern=r"^share-v[0-9]+-(en|hi)$")]


class SowingIn(Input):
    earliest: date
    latest: date


class IrrigationIn(Input):
    day: date
    amount_mm: Amount | None = None
    method: Method | None = None


class IrrigationOut(BaseModel):
    id: UUID
    day: date
    amount_mm: float | None
    method: str | None

    @classmethod
    def of(cls, i: IrrigationRecord) -> Self:
        return cls.model_validate(i, from_attributes=True)


class ReasonOut(BaseModel):
    code: str
    values: dict[str, float | int | str]


class DepthOut(BaseModel):
    depth_cm: int
    estimate: float
    low: float
    high: float
    dry_chance: float
    method: Literal["model", "water_balance"]


class PatchOut(BaseModel):
    shape: dict[str, Any]
    area_ha: float
    difference: float
    label: Literal["drier", "similar", "wetter"]


class PredictionOut(BaseModel):
    id: UUID
    run_date: date
    created_at: datetime
    model_version: str
    experimental: bool
    test_data: bool
    old: bool
    weather_day: date
    image_day: date | None
    label: Literal["urgent", "soon", "watch", "fine", "not_sure"]
    first_day: date | None
    last_day: date | None
    chances: list[float]
    reasons: list[ReasonOut]
    depths: list[DepthOut]
    patches: list[PatchOut]

    @classmethod
    def of(cls, p: Prediction, old: bool) -> Self:
        assert p.id is not None and p.created_at is not None
        a = p.advice
        return cls(
            id=p.id,
            run_date=p.run_date,
            created_at=p.created_at,
            model_version=p.model_version,
            experimental=p.model_status != "released",
            test_data=p.test_data,
            old=old,
            weather_day=p.weather_day,
            image_day=p.image_day,
            label=a.label.value,
            first_day=a.first_day,
            last_day=a.last_day,
            chances=list(a.chances),
            reasons=[ReasonOut(code=r.code, values=r.values) for r in a.reasons],
            depths=[DepthOut.model_validate(d, from_attributes=True) for d in p.depths],
            patches=[
                PatchOut(
                    shape=x.shape.__geo_interface__,
                    area_ha=x.area_ha,
                    difference=x.difference,
                    label=x.label.value,
                )
                for x in p.patches
            ],
        )


class SampleIn(Input):
    field_id: UUID
    lon: float
    lat: float
    top_cm: Annotated[float, Field(ge=0, le=200)]
    bottom_cm: Annotated[float, Field(gt=0, le=200)]
    taken_at: AwareDatetime
    moisture_pct: Annotated[float, Field(ge=0, le=100)]
    by_weight: bool
    bulk_density: Annotated[float, Field(ge=0.5, le=2.2)] | None = None
    method: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class PairOut(BaseModel):
    field_name: str
    taken_at: datetime
    depth_cm: int
    predicted: float
    low: float
    high: float
    moisture_pct: float
    by_weight: bool


class DepthResultOut(BaseModel):
    depth_cm: int
    pairs: int
    agreement: float | None


class EvaluationOut(BaseModel):
    min_pairs: int
    pairs: list[PairOut]
    depths: list[DepthResultOut]


class CropChoice(BaseModel):
    id: UUID
    name: str


class CropMatchOut(BaseModel):
    sure: CropChoice | None
    did_you_mean: list[CropChoice]


class CropRow(BaseModel):
    id: UUID
    name: str
    approved_version: int | None
    latest_version: int | None

    @classmethod
    def of(cls, c: Crop) -> Self:
        return cls.model_validate(c, from_attributes=True)


class CropValueIO(Input):
    key: str
    number: float
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class SourceOut(BaseModel):
    title: str
    url: str
    text: str
    searched_at: datetime | None

    @classmethod
    def of(cls, s: SourcePage) -> Self:
        return cls.model_validate(s, from_attributes=True)


MonthDay = tuple[Annotated[int, Field(ge=1, le=12)], Annotated[int, Field(ge=1, le=28)]]


class PeriodIn(Input):
    state: str
    first: MonthDay
    last: MonthDay
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class PeriodOut(BaseModel):
    state: str
    first: tuple[int, int]
    last: tuple[int, int]
    source_url: str
    approved: bool

    @classmethod
    def of(cls, p: SowingPeriod) -> Self:
        return cls.model_validate(p, from_attributes=True)


class CropDetail(CropRow):
    needed: list[str]  # every key a crop must have before it can be approved
    values: list[CropValueIO]
    sources: list[SourceOut]
    periods: list[PeriodOut]


class ValuesIn(Input):
    values: Annotated[list[CropValueIO], Field(min_length=1, max_length=20)]


class VersionOut(BaseModel):
    version: int


class ApproveIn(Input):
    version: int


class ApprovePeriodIn(Input):
    state: str


class UserIn(Input):
    username: Username
    display_name: Name
    role: Literal["farmer", "centre", "admin"]
    language: Language = "en"
    phone: Phone | None = None


class UserOut(BaseModel):
    id: UUID
    username: str
    display_name: str
    role: str
    disabled: bool

    @classmethod
    def of(cls, u: User) -> Self:
        return cls.model_validate(u, from_attributes=True)


class PasswordOut(BaseModel):
    username: str | None = None
    first_password: str


class SourceStatus(BaseModel):
    name: str
    failures: int
    paused_until: datetime | None
    last_success_at: datetime | None


class SystemOut(BaseModel):
    jobs: list[JobOut]
    sources: list[SourceStatus]
