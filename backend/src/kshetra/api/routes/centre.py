"""Crops, soil samples and comparisons: mostly for the research centre."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from soil_model.crops import POSSIBLE

from kshetra.api.schemas import (
    ApproveIn,
    ApprovePeriodIn,
    CropChoice,
    CropDetail,
    CropMatchOut,
    CropRow,
    CropValueIO,
    DepthResultOut,
    EvaluationOut,
    Id,
    PairOut,
    PeriodIn,
    PeriodOut,
    SampleIn,
    SourceOut,
    ValuesIn,
    VersionOut,
)
from kshetra.api.security import allow, deps
from kshetra.domain.types import CropValue, NewSample, Role, SowingPeriod, User
from kshetra.services import crops, samples

router = APIRouter(tags=["centre"])
ANYONE = allow(Role.FARMER, Role.CENTRE, Role.ADMIN)
STAFF = allow(Role.CENTRE, Role.ADMIN)
CENTRE = allow(Role.CENTRE)
ADMIN = allow(Role.ADMIN)


@router.get("/crops")
def match_crop(
    request: Request,
    name: Annotated[str, Query(min_length=2, max_length=60)],
    user: User = ANYONE,
) -> CropMatchOut:
    found = crops.match_crop(deps(request), user, name)
    sure = CropChoice(id=found.sure, name=found.name) if found.sure and found.name else None
    choices = [CropChoice(id=i, name=n) for i, n in found.did_you_mean]
    return CropMatchOut(sure=sure, did_you_mean=choices)


@router.get("/crops/all")
def list_crops(request: Request, user: User = STAFF) -> list[CropRow]:
    return [CropRow.of(c) for c in crops.list_crops(deps(request), user)]


@router.get("/crops/{crop_id}/sources")
def crop_detail(request: Request, crop_id: UUID, user: User = STAFF) -> CropDetail:
    crop, sources, periods = crops.crop_detail(deps(request), user, crop_id)
    return CropDetail(
        id=crop.id,
        name=crop.name,
        approved_version=crop.approved_version,
        latest_version=crop.latest_version,
        needed=list(POSSIBLE),
        values=[CropValueIO.model_validate(v, from_attributes=True) for v in crop.values],
        sources=[SourceOut.of(s) for s in sources],
        periods=[PeriodOut.of(p) for p in periods],
    )


@router.post("/crops/{crop_id}/lookup", status_code=202)
def look_up_crop(request: Request, crop_id: UUID, user: User = STAFF) -> None:
    crops.request_lookup(deps(request), user, crop_id)


@router.put("/crops/{crop_id}/values")
def propose_values(
    request: Request, crop_id: UUID, body: ValuesIn, user: User = STAFF
) -> VersionOut:
    values = [CropValue(v.key, v.number, v.source_url) for v in body.values]
    return VersionOut(version=crops.propose_values(deps(request), user, crop_id, values))


@router.put("/crops/{crop_id}/sowing-period", status_code=204)
def propose_period(request: Request, crop_id: UUID, body: PeriodIn, user: User = STAFF) -> None:
    period = SowingPeriod(crop_id, body.state, body.first, body.last, body.source_url, False)
    crops.propose_period(deps(request), user, period)


@router.post("/admin/crops/{crop_id}/approve", status_code=204)
def approve_values(request: Request, crop_id: UUID, body: ApproveIn, user: User = ADMIN) -> None:
    crops.approve_values(deps(request), user, crop_id, body.version)


@router.post("/admin/crops/{crop_id}/approve-period", status_code=204)
def approve_period(
    request: Request, crop_id: UUID, body: ApprovePeriodIn, user: User = ADMIN
) -> None:
    crops.approve_period(deps(request), user, crop_id, body.state)


@router.post("/samples", status_code=201)
def add_sample(request: Request, body: SampleIn, user: User = CENTRE) -> Id:
    sample = NewSample(**body.model_dump())
    return Id(id=samples.add_sample(deps(request), user, sample))


@router.get("/evaluations")
def compare_samples(request: Request, user: User = CENTRE) -> EvaluationOut:
    pairs, depths = samples.compare_samples(deps(request), user)
    return EvaluationOut(
        min_pairs=samples.MIN_PAIRS,
        pairs=[PairOut.model_validate(p, from_attributes=True) for p in pairs],
        depths=[DepthResultOut.model_validate(d, from_attributes=True) for d in depths],
    )
