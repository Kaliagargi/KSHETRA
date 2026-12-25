"""Which crop a farmer means, and how its numbers get checked before use."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

from soil_model.crops import POSSIBLE, check_crop_values
from soil_model.types import UnsupportedCrop

from kshetra.domain.crop_lookup import clean_crop_name
from kshetra.domain.errors import CropValuesInvalid, DateInvalid, NotFound
from kshetra.domain.seasons import latest_period
from kshetra.domain.states import STATES
from kshetra.domain.types import (
    Crop,
    CropMatch,
    CropValue,
    Job,
    JobKind,
    SourcePage,
    SowingPeriod,
    User,
)
from kshetra.ports import Deps, Work
from kshetra.services.common import record, require, send, use_quota

NEW_CROPS_PER_DAY = 5


def match_crop(deps: Deps, user: User, text: str) -> CropMatch:
    name = clean_crop_name(text)
    with deps.db.begin(user) as work:
        return work.crops.match(name)


def find_or_add(deps: Deps, work: Work, user: User, text: str) -> tuple[UUID, Job | None]:
    """The crop's ID, and a search job to send when the crop is new."""
    name = clean_crop_name(text)
    if (known := work.crops.match(name)).sure:
        return known.sure, None
    use_quota(deps, work, user, "new_crop", NEW_CROPS_PER_DAY)
    crop_id = work.crops.add(name)
    record(work, user, "crop.add", crop_id)
    return crop_id, work.jobs.add(JobKind.CROP_LOOKUP, user.id, None, crop_id)


def request_lookup(deps: Deps, user: User, crop_id: UUID) -> None:
    """Search again. Nothing happens when a search for this crop is already waiting."""
    require(user, "crop.sources")
    with deps.db.begin(user) as work:
        if work.crops.get(crop_id) is None:
            raise NotFound
        use_quota(deps, work, user, "crop_lookup", 20)
        job = work.jobs.add(JobKind.CROP_LOOKUP, user.id, None, crop_id)
    send(deps, job)


def list_crops(deps: Deps, user: User) -> list[Crop]:
    require(user, "crop.sources")
    with deps.db.begin(user) as work:
        return work.crops.list_all()


def crop_detail(
    deps: Deps, user: User, crop_id: UUID
) -> tuple[Crop, list[SourcePage], list[SowingPeriod]]:
    require(user, "crop.sources")
    with deps.db.begin(user) as work:
        crop = work.crops.get(crop_id)
        if crop is None:
            raise NotFound
        return crop, work.crops.sources(crop_id), work.crops.periods(crop_id)


def _check_source(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 500:
        raise CropValuesInvalid("source")


def propose_values(deps: Deps, user: User, crop_id: UUID, values: Sequence[CropValue]) -> int:
    """Saves a new version typed by a person. Every number needs a page it came from."""
    require(user, "crop.propose")
    if not values or len({v.key for v in values}) != len(values):
        raise CropValuesInvalid("values")
    for v in values:
        low, high = POSSIBLE.get(v.key, (1.0, 0.0))
        if not low <= v.number <= high:
            raise CropValuesInvalid(v.key)
        _check_source(v.source_url)
    with deps.db.begin(user) as work:
        if work.crops.get(crop_id) is None:
            raise NotFound
        version = work.crops.propose(crop_id, values, user.id)
        record(work, user, "crop.propose", crop_id, version=version)
    return version


def propose_period(deps: Deps, user: User, period: SowingPeriod) -> None:
    require(user, "crop.propose")
    _check_source(period.source_url)
    if period.state not in STATES:
        raise DateInvalid("state")
    for month, day in (period.first, period.last):
        if not (1 <= month <= 12 and 1 <= day <= 28):
            raise DateInvalid("period")
    with deps.db.begin(user) as work:
        if work.crops.get(period.crop_id) is None:
            raise NotFound
        work.crops.propose_period(period, user.id)
        record(work, user, "crop.period", period.crop_id, state=period.state)


def approve_values(deps: Deps, admin: User, crop_id: UUID, version: int) -> None:
    """The admin approves the exact version they looked at, and only if it is complete."""
    require(admin, "crop.approve")
    with deps.db.begin(admin) as work:
        crop = work.crops.get(crop_id)
        if crop is None or crop.latest_version != version:
            raise NotFound
        try:
            check_crop_values(crop.name, {v.key: v.number for v in crop.values})
        except UnsupportedCrop as error:
            raise CropValuesInvalid(str(error)) from error
        if not work.crops.approve(crop_id, version, admin.id):
            raise NotFound
        record(work, admin, "crop.approve", crop_id, version=version)


def approve_period(deps: Deps, admin: User, crop_id: UUID, state: str) -> None:
    require(admin, "crop.approve")
    with deps.db.begin(admin) as work:
        if not work.crops.approve_period(crop_id, state, admin.id):
            raise NotFound
        record(work, admin, "crop.approve_period", crop_id, state=state)


def usual_sowing_period(
    work: Work, crop_id: UUID, state: str | None, today: date
) -> tuple[date, date] | None:
    """The approved period for this crop and state, as real dates; None when nobody knows."""
    period = work.crops.period(crop_id, state) if state else None
    return latest_period(period, today) if period else None
