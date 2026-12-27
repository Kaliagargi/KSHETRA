"""Runs queued work one job at a time: python -m app.worker

Each job stands alone. A job that keeps failing is marked failed and the case carries on without it.
"""
import json
import logging
import time
from datetime import timedelta

from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import cases, extract
from .config import settings
from .db import SessionLocal
from .models import Case, FieldBoundary, Job, Media, ModelOutput, Observation, now
from .providers import baseline, gemini, imagecheck, satellite, weather
from .storage import store
from .vocab import DISTRICTS

log = logging.getLogger("worker")
MAX_ATTEMPTS = 4
LEASE = timedelta(minutes=10)


def image_check(db: Session, case: Case, media: Media) -> dict:
    result = imagecheck.check(store.get(media.storage_key))
    media.quality = result
    if media.sharing == "checking":  # a curator may already have decided
        media.sharing = "held" if result["concerns"] else "cleared"
    return result


def image_baseline(db: Session, case: Case, media: Media) -> dict:
    version, output = baseline.predict(store.get(media.storage_key))
    db.add(ModelOutput(case_id=case.id, kind="image_baseline", version=version, output=output,
                       inputs=[{"kind": "media", "id": str(media.id), "view": media.view}]))
    return {"version": version}


def transcribe(db: Session, case: Case, media: Media) -> dict:
    if not cases.permissions(db, case)["external_processing"]:
        return {"skipped": "no_permission"}
    text = gemini.transcribe(store.get(media.storage_key), media.mime, case.language)
    if not text:
        return {"empty": True}
    found = cases.answers(db, case)
    # Typed or corrected words always win over a machine transcript.
    if not found.get("story_text"):
        db.add(Observation(case_id=case.id, field="story_text", value=text, source="transcribed"))
        for field, value in extract.extract(text).items():
            if field not in found:
                db.add(Observation(case_id=case.id, field=field, value=value, source="extracted"))
    return {"model": settings.gemini_model, "characters": len(text)}


def _boundary(db: Session, case: Case):
    row = db.get(FieldBoundary, case.plot_id)
    return to_shape(row.geom) if row else None


def get_weather(db: Session, case: Case, _) -> dict:
    if not cases.permissions(db, case)["field_data"]:
        return {"usable": False, "reason": "no_permission"}
    plot = _boundary(db, case)
    if plot is not None:  # two decimals is about 1 km, enough for weather and vaguer than the field
        lat, lon, precision = round(plot.centroid.y, 2), round(plot.centroid.x, 2), "about_1_km"
    else:
        (lat, lon), precision = DISTRICTS[case.plot.district], "district_centre"
    return weather.fetch(lat, lon, precision, case.visit_date)


def get_satellite(db: Session, case: Case, _) -> dict:
    plot = _boundary(db, case)
    if plot is None or not cases.permissions(db, case)["field_data"]:
        return {"usable": False, "reason": "no_boundary"}
    return satellite.fetch(mapping(plot), case.visit_date, case.plot.planted_on)


RUN = {"image_check": image_check, "image_baseline": image_baseline, "transcribe": transcribe,
       "weather": get_weather, "satellite": get_satellite}


def run_one(db: Session) -> bool:
    """Take one job and run it. Returns False when nothing is waiting."""
    job = db.scalar(select(Job).where(
        or_(Job.status == "queued", Job.status == "running"), Job.run_after <= now())
        .order_by(Job.run_after).limit(1).with_for_update(skip_locked=True))
    if not job:
        db.rollback()
        return False
    # If the worker dies, the job becomes available again once this time has passed.
    job.status, job.attempts, job.run_after = "running", job.attempts + 1, now() + LEASE
    job_id, attempt = job.id, job.attempts
    db.commit()
    try:
        case = db.get(Case, job.case_id)
        target = db.get(Media, job.target_id) if job.target_id != case.id else case
        if case.withdrawn_at or getattr(target, "status", "") == "deleted":
            _finish(db, job_id, attempt, "cancelled")
            return True
        result = RUN[job.kind](db, case, target)
        json.dumps(result)
        # Permission may have been taken back while the job ran. If so, drop everything it made.
        # The case is locked before anything is written, in the same order as the API does it.
        with db.no_autoflush:
            db.refresh(case, with_for_update=True)
            db.refresh(job)
        if case.withdrawn_at or job.status == "cancelled" or job.attempts != attempt:
            db.rollback()
            _finish(db, job_id, attempt, "cancelled")
            return True
        job.status, job.result, job.error, job.finished_at = "done", result, None, now()
        db.flush()
        if case.status != "draft":
            cases.decide_now(db, case, save=True)
        db.commit()
    except Exception as e:
        db.rollback()
        log.warning("job %s failed on attempt %s: %s", job_id, attempt, type(e).__name__)
        _failed(db, job_id, attempt, e)
    return True


def _finish(db: Session, job_id: int, attempt: int, status: str):
    job = db.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job.attempts == attempt:
        job.status, job.result, job.finished_at = status, None, now()
    db.commit()


def _failed(db: Session, job_id: int, attempt: int, error: Exception):
    job = db.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job.attempts != attempt or job.status == "cancelled":
        db.rollback()
        return
    job.error = type(error).__name__
    if attempt < MAX_ATTEMPTS:
        job.status, job.run_after = "queued", now() + timedelta(seconds=30 * 4 ** (attempt - 1))
    else:
        job.status, job.finished_at = "failed", now()
        if job.kind == "image_check":  # nobody has checked it, so a curator has to look first
            media = db.get(Media, job.target_id)
            if media.sharing == "checking":
                media.sharing = "held"
    db.commit()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    log.info("worker started")
    while True:
        try:
            with SessionLocal() as db:
                busy = run_one(db)
        except Exception:
            log.exception("worker problem, trying again")
            busy = False
        if not busy:
            time.sleep(2)


if __name__ == "__main__":
    main()
