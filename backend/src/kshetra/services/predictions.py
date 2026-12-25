"""Ask for a prediction and read the result. The calculation itself runs in the worker."""

from __future__ import annotations

from uuid import UUID

from kshetra.domain.errors import AlreadyRunning, NotFound
from kshetra.domain.types import Job, JobKind, Prediction, User
from kshetra.ports import Deps
from kshetra.services.common import own_field, record, require, run_once, send, use_quota

OLD_AFTER_DAYS = 2


def request_prediction(deps: Deps, user: User, field_id: UUID, key: str) -> UUID:
    """The job's ID. A refused request does not count against the daily limit."""
    created: list[Job] = []
    with deps.db.begin(user) as work:
        own_field(work, user, "prediction.request", field_id)

        def add() -> dict[str, str]:
            use_quota(deps, work, user, "prediction", deps.max_predictions_per_day)
            job = work.jobs.add(JobKind.PREDICT, user.id, field_id, None)
            if job is None:
                raise AlreadyRunning
            created.append(job)
            record(work, user, "prediction.request", field_id)
            return {"id": str(job.id)}

        answer = run_once(work, user, key, ["predict", str(field_id)], add)
    for job in created:
        send(deps, job)
    return UUID(answer["id"])


def get_job(deps: Deps, user: User, job_id: UUID) -> Job:
    with deps.db.begin(user) as work:
        job = work.jobs.get(job_id)
    if job is None:
        raise NotFound
    return job


def latest_prediction(deps: Deps, user: User, field_id: UUID) -> tuple[Prediction, bool]:
    """The newest result and whether it is too old to act on."""
    with deps.db.begin(user) as work:
        found = work.results.latest(field_id)
    if found is None:
        raise NotFound
    age = (deps.clock.today_india() - found.run_date).days
    return found, age > OLD_AFTER_DAYS


def recent_jobs(deps: Deps, user: User) -> tuple[list[Job], list[dict[str, object]]]:
    """For the admin page: the last jobs and how the outside services are doing."""
    require(user, "system.view")
    with deps.db.begin(user) as work:
        return work.jobs.recent(30), work.records.sources()
