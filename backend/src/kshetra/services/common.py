"""Steps shared by several services."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from kshetra.domain.errors import KeyReused, NotFound, StartingUp, TooManyRequests
from kshetra.domain.permissions import can
from kshetra.domain.types import Entry, Field, Job, User
from kshetra.logs import request_id
from kshetra.ports import Deps, Work

log = logging.getLogger(__name__)


def record(
    work: Work, user: User | None, action: str, object_id: object = None, **detail: Any
) -> None:
    """One audit line, in the same transaction as the change it describes."""
    entry = Entry(action, str(object_id) if object_id is not None else None, detail)
    work.records.audit(user.id if user else None, entry, request_id.get())


def require(user: User, action: str, owner: object = None) -> None:
    """No permission looks the same as 'does not exist'."""
    if not can(user, action, owner):
        raise NotFound


def own_field(work: Work, user: User, action: str, field_id: UUID) -> Field:
    field = work.fields.get(field_id)
    if field is None:
        raise NotFound
    require(user, action, field.owner_id)
    return field


def use_quota(deps: Deps, work: Work, user: User, name: str, limit: int) -> None:
    if not work.records.use_quota(user.id, name, deps.clock.today_india(), limit):
        raise TooManyRequests


def run_once(
    work: Work, user: User, key: str, payload: Any, action: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    """Runs `action` once per key for 24 hours; a repeat gets the first answer again."""
    text = json.dumps(payload, sort_keys=True, default=str)
    input_hash = hashlib.sha256(text.encode()).hexdigest()
    is_new, old_hash, answer = work.records.claim_key(user.id, key, input_hash)
    if not is_new:
        if old_hash != input_hash:
            raise KeyReused
        if answer is None:  # cannot happen while action and answer share a transaction
            raise StartingUp
        saved: dict[str, Any] = answer
        return saved
    answer = action()
    work.records.answer_key(user.id, key, answer)
    return answer


def send(deps: Deps, job: Job | None) -> None:
    """Call after the transaction is saved. A lost message is found by the daily plan."""
    if job is None:
        return
    try:
        deps.queue.send(job.id)
    except Exception:
        log.exception("queue_send_failed", extra={"job_id": str(job.id)})
