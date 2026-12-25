from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request

from kshetra.api.schemas import (
    FieldChange,
    FieldIn,
    FieldOut,
    FieldRow,
    Id,
    IrrigationIn,
    IrrigationOut,
    JobOut,
    PredictionOut,
    ShareIn,
    SowingIn,
)
from kshetra.api.security import allow, deps
from kshetra.domain.types import NewField, Role, User
from kshetra.services import fields, irrigations, predictions

router = APIRouter(tags=["fields"])
ANYONE = allow(Role.FARMER, Role.CENTRE, Role.ADMIN)
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=80)]
Page = Annotated[int, Query(ge=0, le=1000)]


@router.get("/fields")
def list_fields(request: Request, page: Page = 0, user: User = ANYONE) -> list[FieldRow]:
    return [FieldRow.of(f) for f in fields.list_fields(deps(request), user, page)]


@router.post("/fields", status_code=201)
def create_field(request: Request, body: FieldIn, key: Key, user: User = ANYONE) -> Id:
    last = body.last_irrigation
    new = NewField(
        name=body.name,
        boundary=body.boundary.model_dump(mode="json"),
        state=body.state,
        crop=body.crop,
        sowing_earliest=body.sowing_earliest,
        sowing_latest=body.sowing_latest,
        last_irrigation=(last.day, last.amount_mm) if last else None,
    )
    return Id(id=fields.create_field(deps(request), user, new, key))


@router.get("/fields/{field_id}")
def get_field(request: Request, field_id: UUID, user: User = ANYONE) -> FieldOut:
    return FieldOut.of(fields.get_field(deps(request), user, field_id))


@router.patch("/fields/{field_id}", status_code=204)
def change_field(request: Request, field_id: UUID, body: FieldChange, user: User = ANYONE) -> None:
    boundary = body.boundary.model_dump(mode="json") if body.boundary else None
    fields.update_field(deps(request), user, field_id, body.version, body.name, boundary, body.crop)


@router.delete("/fields/{field_id}", status_code=204)
def delete_field(request: Request, field_id: UUID, user: User = ANYONE) -> None:
    fields.delete_field(deps(request), user, field_id)


@router.put("/fields/{field_id}/share", status_code=204)
def share_field(request: Request, field_id: UUID, body: ShareIn, user: User = ANYONE) -> None:
    fields.share_field(deps(request), user, field_id, body.wording)


@router.delete("/fields/{field_id}/share", status_code=204)
def stop_sharing(request: Request, field_id: UUID, user: User = ANYONE) -> None:
    fields.stop_sharing(deps(request), user, field_id)


@router.post("/fields/{field_id}/sowing-date", status_code=204)
def confirm_sowing(request: Request, field_id: UUID, body: SowingIn, user: User = ANYONE) -> None:
    fields.confirm_sowing(deps(request), user, field_id, body.earliest, body.latest)


@router.get("/fields/{field_id}/irrigations")
def list_irrigations(request: Request, field_id: UUID, user: User = ANYONE) -> list[IrrigationOut]:
    found = irrigations.list_irrigations(deps(request), user, field_id)
    return [IrrigationOut.of(i) for i in found]


@router.post("/fields/{field_id}/irrigations", status_code=201)
def add_irrigation(
    request: Request, field_id: UUID, body: IrrigationIn, key: Key, user: User = ANYONE
) -> Id:
    new_id = irrigations.add_irrigation(
        deps(request), user, field_id, body.day, body.amount_mm, body.method, key
    )
    return Id(id=new_id)


@router.post("/fields/{field_id}/predictions", status_code=202)
def request_prediction(request: Request, field_id: UUID, key: Key, user: User = ANYONE) -> Id:
    return Id(id=predictions.request_prediction(deps(request), user, field_id, key))


@router.get("/fields/{field_id}/predictions/latest")
def latest_prediction(request: Request, field_id: UUID, user: User = ANYONE) -> PredictionOut:
    found, old = predictions.latest_prediction(deps(request), user, field_id)
    return PredictionOut.of(found, old)


@router.get("/jobs/{job_id}")
def get_job(request: Request, job_id: UUID, user: User = ANYONE) -> JobOut:
    return JobOut.of(predictions.get_job(deps(request), user, job_id))
