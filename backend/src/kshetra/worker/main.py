"""Entry points: AWS Lambda functions, and a loop for a developer's machine."""

from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any
from uuid import UUID

from kshetra.bootstrap import make_worker
from kshetra.config import get_settings
from kshetra.logs import request_id, set_up_logs
from kshetra.worker.jobs import RetryLater, Worker

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _worker() -> Worker:
    set_up_logs()
    return make_worker(get_settings())


def handle(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """Messages from the queue. Only the ones listed in the answer are delivered again."""
    worker = _worker()  # also with no messages, so a release can check that it starts
    failed = []
    for record in event["Records"]:
        request_id.set(record["messageId"])
        try:
            worker.run_job(UUID(json.loads(record["body"])["job_id"]))
        except RetryLater:
            failed.append({"itemIdentifier": record["messageId"]})
        except Exception:
            log.exception("message_failed")
            failed.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failed}


def plan(_event: dict[str, Any] | None = None, _context: Any = None) -> dict[str, int]:
    """Started once a day by the schedule."""
    return {"jobs": _worker().plan_daily()}


def run_locally(pause_s: float = 1.0) -> None:
    settings = get_settings()
    if not settings.is_local:
        raise SystemExit("this loop is for APP_ENV=local only")
    worker = _worker()
    log.info("local_worker_started")
    while True:
        job_id = worker.next_waiting()
        if job_id is None:
            time.sleep(pause_s)
            continue
        try:
            worker.run_job(job_id)
        except RetryLater:
            time.sleep(pause_s)


if __name__ == "__main__":
    run_locally()
