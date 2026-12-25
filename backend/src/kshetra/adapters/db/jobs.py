"""The state of background work. The queue only carries job IDs; the truth is here."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, text

from kshetra.domain.types import Job, JobKind, JobStatus

COLUMNS = "id, kind, field_id, crop_id, status, step, error_code"


def _job(row: Any) -> Job:
    return Job(
        id=row.id,
        kind=JobKind(row.kind),
        field_id=row.field_id,
        crop_id=row.crop_id,
        status=JobStatus(row.status),
        step=row.step,
        error_code=row.error_code,
    )


class SqlJobs:
    def __init__(self, connection: Connection) -> None:
        self._db = connection

    def add(
        self, kind: JobKind, user_id: UUID | None, field_id: UUID | None, crop_id: UUID | None
    ) -> Job | None:
        """None when this field or crop already has an unfinished job."""
        sql = f"""INSERT INTO jobs (kind, user_id, field_id, crop_id)
                  VALUES (:k, :u, :f, :c) ON CONFLICT DO NOTHING RETURNING {COLUMNS}"""
        values = {"k": kind.value, "u": user_id, "f": field_id, "c": crop_id}
        row = self._db.execute(text(sql), values).one_or_none()
        return _job(row) if row else None

    def active(self, field_id: UUID) -> Job | None:
        sql = f"""SELECT {COLUMNS} FROM jobs
                  WHERE field_id = :f AND status IN ('queued', 'running')"""
        row = self._db.execute(text(sql), {"f": field_id}).one_or_none()
        return _job(row) if row else None

    def get(self, job_id: UUID) -> Job | None:
        sql = f"SELECT {COLUMNS} FROM jobs WHERE id = :id"
        row = self._db.execute(text(sql), {"id": job_id}).one_or_none()
        return _job(row) if row else None

    def claim(self, job_id: UUID, stale_s: int) -> Job | None:
        """Take the job, or None when it is finished or another worker has it.

        One statement, so two workers can never both win.
        """
        sql = f"""UPDATE jobs SET status = 'running', claimed_at = now(), error_code = NULL,
                      attempts = attempts + 1
                  WHERE id = :id AND (status = 'queued' OR (status = 'running'
                      AND claimed_at < now() - make_interval(secs => :stale)))
                  RETURNING {COLUMNS}"""
        row = self._db.execute(text(sql), {"id": job_id, "stale": stale_s}).one_or_none()
        return _job(row) if row else None

    def next_waiting(self) -> UUID | None:
        """The oldest waiting job. Only the local worker uses this; online there is a queue."""
        sql = "SELECT id FROM jobs WHERE status = 'queued' ORDER BY created_at LIMIT 1"
        return self._db.execute(text(sql)).scalar()

    def step(self, job_id: UUID, step: str) -> None:
        self._db.execute(
            text("UPDATE jobs SET step = :s WHERE id = :id"), {"id": job_id, "s": step}
        )

    def finish(self, job_id: UUID) -> None:
        sql = "UPDATE jobs SET status = 'done', step = NULL, finished_at = now() WHERE id = :id"
        self._db.execute(text(sql), {"id": job_id})

    def give_back(self, job_id: UUID, error_code: str, max_attempts: int) -> bool:
        """After an error: wait for another try, or end as failed. True when it will retry."""
        sql = """UPDATE jobs SET error_code = :e, step = NULL,
                     status = CASE WHEN attempts < :m THEN 'queued' ELSE 'failed' END,
                     finished_at = CASE WHEN attempts < :m THEN NULL ELSE now() END
                 WHERE id = :id RETURNING status"""
        values = {"id": job_id, "e": error_code, "m": max_attempts}
        return self._db.execute(text(sql), values).scalar() == "queued"

    def waiting_since(self, seconds: int) -> Sequence[UUID]:
        """Unfinished jobs nobody has touched for this long, put back to waiting."""
        sql = """UPDATE jobs SET status = 'queued'
                 WHERE status IN ('queued', 'running')
                   AND coalesce(claimed_at, created_at) < now() - make_interval(secs => :s)
                 RETURNING id"""
        return list(self._db.execute(text(sql), {"s": seconds}).scalars())

    def recent(self, limit: int) -> list[Job]:
        sql = f"SELECT {COLUMNS} FROM jobs ORDER BY created_at DESC LIMIT :n"
        return [_job(r) for r in self._db.execute(text(sql), {"n": limit})]
