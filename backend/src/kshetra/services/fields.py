"""Fields: draw, change, share and delete."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Any
from uuid import UUID

from kshetra.domain.errors import BoundaryInvalid, NotFound, OutOfDate
from kshetra.domain.geometry import check_boundary
from kshetra.domain.seasons import check_irrigation, check_sowing, needs_confirmation
from kshetra.domain.states import STATES
from kshetra.domain.types import Field, FieldSummary, Job, NewField, Role, SowingSource, User
from kshetra.ports import Deps
from kshetra.services.common import own_field, record, require, run_once, send, use_quota
from kshetra.services.crops import find_or_add, usual_sowing_period

PAGE = 50
NEW_FIELDS_PER_DAY = 20


@dataclass(frozen=True, slots=True)
class FieldView:
    """A field with what the page needs to know about it."""

    field: Field
    ask_sowing: bool
    active_job: Job | None
    usual_period: tuple[date, date] | None


def create_field(deps: Deps, user: User, new: NewField, key: str) -> UUID:
    require(user, "field.create")
    today = deps.clock.today_india()
    boundary, area_ha = check_boundary(new.boundary)
    if new.state is not None and new.state not in STATES:
        raise BoundaryInvalid("state")
    check_sowing(new.sowing_earliest, new.sowing_latest, today)
    if new.last_irrigation:
        check_irrigation(new.last_irrigation[0], today)
    jobs: list[Job | None] = []
    with deps.db.begin(user) as work:

        def create() -> dict[str, Any]:
            use_quota(deps, work, user, "new_field", NEW_FIELDS_PER_DAY)
            crop_id, job = find_or_add(deps, work, user, new.crop)
            jobs.append(job)
            field_id = work.fields.add(user.id, new.name, boundary, area_ha, new.state)
            work.fields.start_season(field_id, crop_id, new.sowing_earliest, new.sowing_latest)
            if new.last_irrigation:
                day, amount_mm = new.last_irrigation
                work.fields.add_irrigation(field_id, day, amount_mm, None)
            record(work, user, "field.create", field_id)
            return {"id": str(field_id)}

        answer = run_once(work, user, key, asdict(new), create)
    for job in jobs:
        send(deps, job)
    return UUID(answer["id"])


def list_fields(deps: Deps, user: User, page: int) -> list[FieldSummary]:
    """A farmer's own fields; for the centre, the fields farmers share with it."""
    with deps.db.begin(user) as work:
        if user.role is Role.CENTRE:
            return work.fields.list_shared(PAGE, page * PAGE)
        return work.fields.list_all(user.id, PAGE, page * PAGE)


def get_field(deps: Deps, user: User, field_id: UUID) -> FieldView:
    with deps.db.begin(user) as work:
        field = work.fields.get(field_id)  # row-level security hides fields of others
        if field is None:
            raise NotFound
        mine = field.owner_id == user.id
        season = field.season
        period = None
        if season and season.sowing_source is SowingSource.UNKNOWN:
            today = deps.clock.today_india()
            period = usual_sowing_period(work, season.crop_id, field.state, today)
        return FieldView(
            field=field,
            ask_sowing=mine and needs_confirmation(user, season),
            active_job=work.jobs.active(field_id),
            usual_period=period,
        )


def update_field(
    deps: Deps,
    user: User,
    field_id: UUID,
    version: int,
    name: str | None,
    boundary: dict[str, Any] | None,
    crop: str | None,
) -> None:
    """A changed crop starts a new season. A changed shape makes old results stop showing."""
    shape, area_ha = check_boundary(boundary) if boundary is not None else (None, None)
    job = None
    with deps.db.begin(user) as work:
        own_field(work, user, "field.change", field_id)
        if not work.fields.change(field_id, version, name, shape, area_ha):
            raise OutOfDate
        if crop is not None:
            crop_id, job = find_or_add(deps, work, user, crop)
            work.fields.start_season(field_id, crop_id, None, None)
        record(work, user, "field.change", field_id, shape=shape is not None, crop=crop is not None)
    send(deps, job)


def delete_field(deps: Deps, user: User, field_id: UUID) -> None:
    with deps.db.begin(user) as work:
        own_field(work, user, "field.change", field_id)
        work.fields.remove(field_id)
        record(work, user, "field.delete", field_id)
    deps.files.delete(f"fields/{field_id}/")


def share_field(deps: Deps, user: User, field_id: UUID, wording: str) -> None:
    """`wording` is the version of the consent text the farmer saw."""
    with deps.db.begin(user) as work:
        own_field(work, user, "field.share", field_id)
        work.fields.share(field_id, work.users.centre_id(), user.id, wording)
        record(work, user, "field.share", field_id, wording=wording)


def stop_sharing(deps: Deps, user: User, field_id: UUID) -> None:
    with deps.db.begin(user) as work:
        own_field(work, user, "field.share", field_id)
        work.fields.stop_sharing(field_id, work.users.centre_id(), user.id)
        record(work, user, "field.stop_sharing", field_id)


def confirm_sowing(deps: Deps, user: User, field_id: UUID, earliest: date, latest: date) -> None:
    """The farmer's own date. From now on no estimate may replace it."""
    check_sowing(earliest, latest, deps.clock.today_india())
    with deps.db.begin(user) as work:
        own_field(work, user, "field.change", field_id)
        work.fields.set_sowing(field_id, earliest, latest, SowingSource.FARMER)
        record(work, user, "field.sowing", field_id)
