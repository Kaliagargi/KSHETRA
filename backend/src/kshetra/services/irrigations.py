"""What the farmer says about irrigation. An unknown amount stays unknown."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from kshetra.domain.errors import NotFound
from kshetra.domain.seasons import check_irrigation
from kshetra.domain.types import IrrigationRecord, User
from kshetra.ports import Deps
from kshetra.services.common import own_field, record, run_once


def add_irrigation(
    deps: Deps,
    user: User,
    field_id: UUID,
    day: date,
    amount_mm: float | None,
    method: str | None,
    key: str,
) -> UUID:
    check_irrigation(day, deps.clock.today_india())
    with deps.db.begin(user) as work:
        own_field(work, user, "field.change", field_id)

        def add() -> dict[str, str]:
            saved = work.fields.add_irrigation(field_id, day, amount_mm, method)
            record(work, user, "irrigation.add", field_id)
            return {"id": str(saved.id)}

        payload = [str(field_id), day, amount_mm, method]
        return UUID(run_once(work, user, key, payload, add)["id"])


def list_irrigations(deps: Deps, user: User, field_id: UUID) -> Sequence[IrrigationRecord]:
    with deps.db.begin(user) as work:
        if work.fields.get(field_id) is None:
            raise NotFound
        return work.fields.irrigations(field_id)
