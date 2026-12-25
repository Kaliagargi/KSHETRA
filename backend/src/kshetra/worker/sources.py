"""Calls to outside services: short waits, a few tries, and a rest after many failures."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable

import httpx

from kshetra.domain.errors import SourceDown
from kshetra.ports import Database

TIMEOUT_S = 20
TRIES = 3
FAILURES_BEFORE_PAUSE = 5
PAUSE_S = 600
log = logging.getLogger(__name__)


def call_source[T](
    db: Database, name: str, action: Callable[[], T], sleep: Callable[[float], None] = time.sleep
) -> T:
    """Runs `action`. A paused or failing service raises SourceDown."""
    with db.begin() as work:
        if work.records.source_paused(name):
            raise SourceDown(name)
    for attempt in range(1, TRIES + 1):
        try:
            result = action()
        except httpx.HTTPError as error:
            # Never log the error itself: its address can hold a field's position.
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else 0
            log.warning("source_failed", extra={"source": name, "http": status, "try": attempt})
            worth_retrying = status == 0 or status == 429 or status >= 500
            if attempt == TRIES or not worth_retrying:
                break
            sleep(2 ** (attempt - 1) + random.random())
        else:
            with db.begin() as work:
                work.records.source_worked(name)
            return result
    with db.begin() as work:
        work.records.source_failed(name, FAILURES_BEFORE_PAUSE, PAUSE_S)
    raise SourceDown(name)
