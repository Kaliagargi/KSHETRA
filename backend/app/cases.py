"""Rules about cases: who may see one, what may change it, and what each role is shown."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import decision
from .config import settings
from .models import (Assignment, Case, Consent, Curation, DeletionAction, Export, ExportItem, FieldBoundary, FollowUp,
                     Job, Media, ModelOutput, Observation, Review, Transition, User, now)
from .security import fail
from .vocab import CONSENTS

NEXT = {
    "draft": {"submitted"},
    "submitted": {"needs_evidence", "assessed", "unresolved"},
    "needs_evidence": {"submitted"},
    "assessed": set(),
    "unresolved": set(),
}


# ---- finding a case -------------------------------------------------------------------------

def load(db: Session, user: User, case_id, lock: bool = False) -> Case:
    """The case, if this person may open it. Others get "not found", so they cannot learn it exists."""
    q = select(Case).where(Case.id == case_id)
    case = db.scalar(q.with_for_update(of=Case) if lock else q)
    if not case:
        fail(404, "case_not_found")
    if user.id == case.owner_id or user.role == "curator":
        return case
    if user.role == "reviewer" and case.status != "draft" and not case.withdrawn_at \
            and db.get(Assignment, (case.id, user.id)):
        return case
    fail(404, "case_not_found")


def answers(db: Session, case: Case, before=None) -> dict:
    """The newest answer for each field."""
    return {o.field: o.value for o in history(db, case) if before is None or o.at < before}


def history(db: Session, case: Case) -> list[Observation]:
    return list(db.scalars(select(Observation).where(Observation.case_id == case.id).order_by(Observation.id)))


def permissions(db: Session, case: Case) -> dict[str, bool]:
    held = dict.fromkeys(sorted(CONSENTS), False)
    for c in db.scalars(select(Consent).where(Consent.case_id == case.id).order_by(Consent.id)):
        held[c.kind] = c.granted
    if case.withdrawn_at:
        held = dict.fromkeys(held, False)
    return held


def photos(db: Session, case: Case) -> list[Media]:
    return list(db.scalars(select(Media).where(Media.case_id == case.id).order_by(Media.created_at)))


def media_dict(m: Media) -> dict:
    return {"id": str(m.id), "client_id": str(m.client_id), "view": m.view, "status": m.status, "sharing": m.sharing,
            "quality": m.quality, "captured_at": m.captured_at, "stored_at": m.stored_at,
            "follow_up_id": str(m.follow_up_id) if m.follow_up_id else None, "mime": m.mime}


# ---- background work ------------------------------------------------------------------------

def enqueue(db: Session, case: Case, kind: str, target_id):
    db.execute(insert(Job).values(case_id=case.id, kind=kind, target_id=target_id, status="queued", attempts=0,
                                  run_after=now()).on_conflict_do_nothing())


def context(db: Session, case: Case, held: dict) -> dict:
    """Weather and satellite results, or the reason there are none."""
    jobs = {j.kind: j for j in db.scalars(select(Job).where(Job.case_id == case.id, Job.target_id == case.id))}
    has_boundary = db.get(FieldBoundary, case.plot_id) is not None
    out = {"field_boundary": {"status": "done"} if has_boundary and held["field_data"]
           else {"status": "missing", "reason": "not_given" if held["field_data"] else "no_permission"}}
    for kind, on in (("weather", settings.weather_enabled), ("satellite", settings.satellite_enabled)):
        job = jobs.get(kind)
        if not held["field_data"]:
            out[kind] = {"status": "missing", "reason": "no_permission"}
        elif job and job.status == "done":
            usable = job.result.get("usable", True)
            out[kind] = {"status": "done" if usable else "missing", "result": job.result,
                         **({} if usable else {"reason": job.result["reason"]})}
        elif not on:
            out[kind] = {"status": "missing", "reason": "switched_off"}
        elif kind == "satellite" and not has_boundary:
            out[kind] = {"status": "missing", "reason": "no_boundary"}
        elif job and job.status == "failed":
            out[kind] = {"status": "missing", "reason": "service_failed"}
        else:
            out[kind] = {"status": "missing", "reason": "not_ready"}
    return out


def decide_now(db: Session, case: Case, save: bool) -> dict:
    held, now_answers, shots = permissions(db, case), answers(db, case), photos(db, case)
    ctx = context(db, case, held)
    result = decision.decide(now_answers, [media_dict(m) for m in shots if not m.follow_up_id], ctx)
    if save:
        used = [{"kind": "answer", "field": o.field, "row": o.id, "source": o.source, "at": o.at.isoformat()}
                for o in {o.field: o for o in history(db, case)}.values()]
        used += [{"kind": "media", "id": str(m.id), "view": m.view, "at": m.stored_at.isoformat(),
                  "checker": (m.quality or {}).get("version")} for m in shots if m.stored_at]
        used += [{"kind": k, "retrieved_at": v["result"].get("retrieved_at")} for k, v in ctx.items() if "result" in v]
        db.add(ModelOutput(case_id=case.id, kind="rules", version=decision.VERSION, inputs=used, output=result))
    return result


# ---- changes --------------------------------------------------------------------------------

def move(db: Session, case: Case, to: str, event: str, actor: User, reason: str = ""):
    if to not in NEXT[case.status]:
        fail(409, "not_possible_now", status=case.status)
    db.add(Transition(case_id=case.id, event=event, from_status=case.status, to_status=to, actor_id=actor.id,
                      reason=reason))
    case.status = to


def note(db: Session, case: Case, event: str, actor: User, reason: str = ""):
    db.add(Transition(case_id=case.id, event=event, from_status=case.status, to_status=case.status,
                      actor_id=actor.id, reason=reason))


def assign_automatically(db: Session, case: Case):
    """Practice cases go to practice accounts only, and real cases never do."""
    if not settings.auto_assign or db.scalar(select(Assignment).where(Assignment.case_id == case.id).limit(1)):
        return
    open_cases = (select(func.count()).select_from(Assignment).join(Case, Case.id == Assignment.case_id)
                  .where(Assignment.reviewer_id == User.id, Case.status == "submitted", Case.withdrawn_at.is_(None))
                  .scalar_subquery())
    reviewer = db.scalar(select(User).where(User.role == "reviewer", User.is_active,
                                            User.is_practice == (case.kind == "demonstration"))
                         .order_by(open_cases, User.created_at).limit(1))
    if reviewer:
        db.add(Assignment(case_id=case.id, reviewer_id=reviewer.id))


def submit(db: Session, case: Case, actor: User):
    if case.withdrawn_at:
        fail(409, "case_withdrawn")
    if case.status in ("submitted", "assessed", "unresolved"):
        return  # sent twice over a bad connection: the case is already there
    held = permissions(db, case)
    if case.kind != "demonstration" and not held["case_handling"]:
        fail(409, "permission_needed")
    again = case.status == "needs_evidence"
    move(db, case, "submitted", "evidence_added" if again else "submitted", actor)
    if again:
        case.round += 1
    else:
        case.submitted_at = now()
        if held["follow_up"]:
            today = now().date()
            db.add(FollowUp(case_id=case.id, due_from=today + timedelta(days=7), due_to=today + timedelta(days=14)))
    start_field_data(db, case, held)
    db.flush()
    assign_automatically(db, case)
    decide_now(db, case, save=True)


def start_field_data(db: Session, case: Case, held: dict):
    if held["field_data"]:
        if settings.weather_enabled:
            enqueue(db, case, "weather", case.id)
        if settings.satellite_enabled and db.get(FieldBoundary, case.plot_id):
            enqueue(db, case, "satellite", case.id)


def set_consent(db: Session, case: Case, kind: str, granted: bool, actor: User):
    db.add(Consent(case_id=case.id, kind=kind, granted=granted, version=settings.consent_version, actor_id=actor.id))


def _flag_exports(db: Session, case: Case, purposes: tuple[str, ...]):
    for item, export in db.execute(select(ExportItem, Export).join(Export, Export.id == ExportItem.export_id)
                                   .where(ExportItem.case_id == case.id, ExportItem.withdrawn_at.is_(None))):
        if export.purpose in purposes:
            item.withdrawn_at = now()


def withdraw(db: Session, case: Case, kinds: set[str], actor: User):
    """Take back some permissions, or all of them. Safe to repeat."""
    if case.withdrawn_at:
        return
    held = permissions(db, case)
    everything = "case_handling" in kinds
    if everything:
        kinds = set(CONSENTS)
    for kind in sorted(kinds):
        if held[kind]:
            set_consent(db, case, kind, False, actor)
    if "training" in kinds:
        _flag_exports(db, case, ("training", "evaluation"))
    if "display" in kinds:
        _flag_exports(db, case, ("display",))
    stop = {"field_data": ("weather", "satellite"), "external_processing": ("transcribe",)}
    for kind, jobs in stop.items():
        if kind in kinds:
            for job in db.scalars(select(Job).where(Job.case_id == case.id, Job.kind.in_(jobs))):
                job.result = None
                job.status = "cancelled"
    if "field_data" in kinds and held["field_data"]:
        boundary = db.get(FieldBoundary, case.plot_id)
        if boundary:
            db.delete(boundary)
            db.add(DeletionAction(case_id=case.id, action="delete_field_boundary", done_at=now(), done_by=actor.id))
    if "follow_up" in kinds:
        for f in db.scalars(select(FollowUp).where(FollowUp.case_id == case.id, FollowUp.status == "due")):
            f.status = "cancelled"
    note(db, case, "withdrawn" if everything else "permission_withdrawn", actor, ", ".join(sorted(kinds)))
    if everything:
        case.withdrawn_at = now()
        for job in db.scalars(select(Job).where(Job.case_id == case.id, Job.status == "queued")):
            job.status = "cancelled"
        db.add(DeletionAction(case_id=case.id, action="delete_files_and_answers"))


# ---- what each role sees --------------------------------------------------------------------

def review_dict(r: Review, full: bool) -> dict:
    d = {"at": r.at, "round": r.round, "findings": r.findings, "causes": r.causes, "basis": r.basis,
         "certainty": r.certainty, "inspection_needed": r.inspection_needed, "referral_reason": r.referral_reason,
         "next_step": r.next_step, "provisional": r.provisional, "is_practice": r.is_practice}
    if full:
        d |= {"reviewer": r.reviewer.code, "speciality": r.reviewer.speciality, "notes": r.notes,
              "saw_suggestions_before": r.saw_suggestions_before}
    return d


def disagree(reviews: list[Review]) -> bool:
    """True when two reviewers of the same round name no cause in common, or differ on an inspection."""
    latest = {r.reviewer_id: r for r in sorted(reviews, key=lambda r: r.round)}
    rows = list(latest.values())
    return any(not set(a.causes) & set(b.causes) or a.inspection_needed != b.inspection_needed
               for i, a in enumerate(rows) for b in rows[i + 1:])


def summary(case: Case) -> dict:
    return {"id": str(case.id), "client_id": str(case.client_id), "code": case.code, "kind": case.kind,
            "status": case.status, "round": case.round, "visit_date": case.visit_date, "created_at": case.created_at,
            "submitted_at": case.submitted_at, "withdrawn_at": case.withdrawn_at, "language": case.language,
            "entered_by": case.entered_by, "plot_id": str(case.plot_id), "plot_code": case.plot.code,
            "district": case.plot.district, "crop": case.plot.crop}


def view(db: Session, case: Case, user: User) -> dict:
    held, shots, found = permissions(db, case), photos(db, case), answers(db, case)
    ctx = context(db, case, held)
    reviews = list(db.scalars(select(Review).where(Review.case_id == case.id).order_by(Review.at)))
    owner = user.id == case.owner_id
    out = summary(case) | {
        "answers": found, "media": [media_dict(m) for m in shots if m.status != "deleted"],
        "missing": decision.missing(found, [media_dict(m) for m in shots if not m.follow_up_id], ctx),
        "context": ctx,
        "transitions": [{"event": t.event, "from": t.from_status, "to": t.to_status, "at": t.at, "reason": t.reason}
                        for t in db.scalars(select(Transition).where(Transition.case_id == case.id)
                                            .order_by(Transition.id))],
        "follow_ups": [{"id": str(f.id), "due_from": f.due_from, "due_to": f.due_to, "status": f.status,
                        "answers": f.answers, "done_at": f.done_at}
                       for f in db.scalars(select(FollowUp).where(FollowUp.case_id == case.id)
                                           .order_by(FollowUp.due_from))],
        "plot": {"code": case.plot.code, "planted_on": case.plot.planted_on, "variety": case.plot.variety,
                 "irrigation": case.plot.irrigation,
                 "crop_age_days": (case.visit_date - case.plot.planted_on).days if case.plot.planted_on else None},
    }
    if owner:
        out["plot"]["nickname"] = case.plot.nickname
        out["permissions"] = held
        out["questions_asked"] = case.questions_asked
        out["reviews"] = [review_dict(r, full=False) for r in reviews]
        out["reviews_differ"] = disagree(reviews)
        return out

    suggestions = [{"kind": o.kind, "version": o.version, "output": o.output, "at": o.at}
                   for o in db.scalars(select(ModelOutput).where(ModelOutput.case_id == case.id)
                                       .order_by(ModelOutput.id))]
    if user.role == "reviewer":
        out["media"] = [m for m in out["media"] if m["sharing"] == "cleared"]
        out["photos_waiting"] = sum(m.sharing in ("checking", "held") and m.status == "stored" for m in shots)
        mine = [r for r in reviews if r.reviewer_id == user.id]
        done = any(r.round == case.round for r in mine)
        # Until the first opinion is saved, the reviewer is told only that something is hidden.
        out["suggestions_hidden"] = not mine
        out["suggestions"] = suggestions if mine else None
        out["reviews"] = [review_dict(r, full=True) for r in (reviews if mine else [])]
        out["reviews_differ"] = disagree(reviews) if mine else None
        out["my_review_saved"] = done
        # Follow-ups come after the event being judged, so they stay out of a first review as well.
        if not mine:
            out["follow_ups"] = []
            out["media"] = [m for m in out["media"] if not m["follow_up_id"]]
        return out

    curation = db.get(Curation, case.id)
    out |= {"permissions": held, "suggestions": suggestions, "suggestions_hidden": False,
            "reviews": [review_dict(r, full=True) for r in reviews], "reviews_differ": disagree(reviews),
            "assigned": [{"id": str(u.id), "code": u.code, "speciality": u.speciality} for u in db.scalars(
                select(User).join(Assignment, Assignment.reviewer_id == User.id)
                .where(Assignment.case_id == case.id))],
            "history": [{"field": o.field, "value": o.value, "source": o.source, "at": o.at}
                        for o in history(db, case)],
            "curation": curation and {"checks": curation.checks, "eligible": curation.eligible,
                                      "notes": curation.notes, "at": curation.at},
            "deletions": [{"id": d.id, "action": d.action, "requested_at": d.requested_at, "done_at": d.done_at}
                          for d in db.scalars(select(DeletionAction).where(DeletionAction.case_id == case.id))]}
    return out
