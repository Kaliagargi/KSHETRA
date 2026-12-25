"""Runs one job from start to end, and plans the daily ones."""

from __future__ import annotations

import logging
from functools import partial
from uuid import UUID

from soil_model.artifact import ModelBundle
from soil_model.types import BadInput

from kshetra.domain.crop_lookup import build_queries
from kshetra.domain.errors import KshetraError, NotFound
from kshetra.domain.types import Job, JobKind
from kshetra.ports import CropSearch, Database, JobQueue
from kshetra.worker.estimate import estimate
from kshetra.worker.inputs import InputLoader
from kshetra.worker.sources import call_source

STALE_S = 360  # a worker may run 5 minutes, so after 6 it must have stopped
STUCK_S = 1800
MAX_ATTEMPTS = 3
log = logging.getLogger(__name__)


class RetryLater(Exception):
    """Tells the queue to deliver the message again."""


class Worker:
    def __init__(
        self,
        db: Database,
        queue: JobQueue,
        loader: InputLoader,
        search: CropSearch,
        bundle: ModelBundle,
    ) -> None:
        self._db = db
        self._queue = queue
        self._loader = loader
        self._search = search
        self._bundle = bundle

    def run_job(self, job_id: UUID) -> None:
        """Safe to call twice with the same ID: the second call finds nothing to claim."""
        with self._db.begin() as work:
            job = work.jobs.claim(job_id, STALE_S)
        if job is None:
            log.info("job_skipped", extra={"job_id": str(job_id)})
            return
        try:
            if job.kind is JobKind.PREDICT:
                self._predict(job)
            else:
                self._look_up_crop(job)
        except NotFound:
            return  # the field was deleted, and its job with it
        except (KshetraError, BadInput) as error:
            self._failed(job_id, error.code if isinstance(error, KshetraError) else "bad_input")
        except Exception:
            log.exception("job_crashed", extra={"job_id": str(job_id)})
            self._failed(job_id, "error")
        else:
            with self._db.begin() as work:
                work.jobs.finish(job_id)
            log.info("job_done", extra={"job_id": str(job_id)})

    def next_waiting(self) -> UUID | None:
        """For the local loop, which has no queue."""
        with self._db.begin() as work:
            return work.jobs.next_waiting()

    def _failed(self, job_id: UUID, code: str) -> None:
        with self._db.begin() as work:
            again = work.jobs.give_back(job_id, code, MAX_ATTEMPTS)
        log.warning("job_failed", extra={"job_id": str(job_id), "code": code, "again": again})
        if again:
            raise RetryLater

    def _step(self, job: Job, step: str) -> None:
        with self._db.begin() as work:
            work.jobs.step(job.id, step)

    def _predict(self, job: Job) -> None:
        assert job.field_id is not None
        field = self._loader.load_field(job.field_id)
        self._step(job, "weather")
        weather = self._loader.get_weather(field)
        self._step(job, "images")
        inputs = self._loader.collect(field, weather)
        self._step(job, "estimate")
        prediction = estimate(inputs, self._bundle)
        with self._db.begin() as work:
            work.results.save(prediction)

    def _look_up_crop(self, job: Job) -> None:
        """Saves pages for the research centre to read. It never fills in a number."""
        assert job.crop_id is not None
        with self._db.begin() as work:
            crop = work.crops.get(job.crop_id)
        if crop is None:
            raise NotFound
        pages = {}
        for query in build_queries(crop.name):
            for page in call_source(self._db, "langsearch", partial(self._search.search, query)):
                pages[page.url] = page
        with self._db.begin() as work:
            work.crops.save_sources(crop.id, list(pages.values()))

    def plan_daily(self) -> int:
        """One job per field, plus stuck jobs again. Running it twice adds nothing."""
        with self._db.begin() as work:
            work.records.clean_up()
            waiting = list(work.jobs.waiting_since(STUCK_S))
            for field_id in work.fields.active_ids():
                if job := work.jobs.add(JobKind.PREDICT, None, field_id, None):
                    waiting.append(job.id)
        for job_id in waiting:
            self._queue.send(job_id)
        log.info("daily_plan", extra={"jobs": len(waiting)})
        return len(waiting)
