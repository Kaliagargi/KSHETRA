import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cases, exports, vocab
from ..db import get_db
from ..models import (Assignment, Case, Contact, Curation, DeletionAction, Export, ExportItem, FollowUp, Job, Media,
                      ModelOutput, Observation, Review, SourcePassage, User, now)
from ..security import fail, need
from ..storage import store

router = APIRouter()
curator_only = need("curator")
reviewer_only = need("reviewer")


class ReviewIn(BaseModel):
    findings: list[str] = Field(min_length=1)
    causes: list[str] = Field(min_length=1)
    basis: Literal["photo_review", "field_inspection", "documented_test"]
    certainty: Literal["low", "medium", "high"]
    inspection_needed: bool
    referral_reason: str = Field("", max_length=1000)
    next_step: str = Field(min_length=3, max_length=1000)
    notes: str = Field("", max_length=4000)


class EvidenceIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


class AssignIn(BaseModel):
    reviewer_id: uuid.UUID


class SharingIn(BaseModel):
    decision: Literal["cleared", "rejected"]


class CurationIn(BaseModel):
    no_duplicate: bool
    permissions_checked: bool
    gaps_checked: bool
    evidence_supports_label: bool
    notes: str = Field("", max_length=2000)


class ExportIn(BaseModel):
    purpose: Literal["training", "evaluation", "display"]
    practice: bool = False


# ---- reviewer -------------------------------------------------------------------------------

@router.post("/cases/{case_id}/reviews", status_code=201)
def save_review(case_id: uuid.UUID, body: ReviewIn, response: Response, user: User = Depends(reviewer_only),
                db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    before = list(db.scalars(select(Review).where(Review.case_id == case.id, Review.reviewer_id == user.id)))
    if any(r.round == case.round for r in before):
        response.status_code = 200  # sent twice: the first one stands
        return cases.view(db, case, user)
    if case.status != "submitted":
        fail(409, "not_possible_now", status=case.status)
    if set(body.findings) - vocab.FINDINGS or set(body.causes) - vocab.CAUSES:
        fail(422, "answer_not_allowed")
    if "unresolved" in body.causes and len(set(body.causes)) > 1:
        fail(422, "unresolved_stands_alone")
    if body.inspection_needed and not body.referral_reason.strip():
        fail(422, "referral_reason_needed")
    data = body.model_dump() | {"findings": sorted(set(body.findings)), "causes": sorted(set(body.causes))}
    db.add(Review(case_id=case.id, reviewer_id=user.id, round=case.round, **data,
                  provisional=body.basis == "photo_review", saw_suggestions_before=bool(before),
                  is_practice=user.is_practice or case.kind == "demonstration"))
    db.flush()
    cases.note(db, case, "review_saved", user)
    _close_if_ready(db, case, user)
    db.commit()
    return cases.view(db, case, user)


def _close_if_ready(db: Session, case: Case, actor: User):
    """Close once every assigned specialist has answered. A disagreement stays open for the curator."""
    assigned = set(db.scalars(select(Assignment.reviewer_id).where(Assignment.case_id == case.id)))
    reviews = list(db.scalars(select(Review).where(Review.case_id == case.id)))
    this_round = [r for r in reviews if r.round == case.round]
    if assigned - {r.reviewer_id for r in this_round} or cases.disagree(this_round):
        return
    unresolved = all(r.causes == ["unresolved"] for r in this_round)
    cases.move(db, case, "unresolved" if unresolved else "assessed", "closed", actor)


@router.post("/cases/{case_id}/request-evidence")
def request_evidence(case_id: uuid.UUID, body: EvidenceIn, user: User = Depends(reviewer_only),
                     db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    cases.move(db, case, "needs_evidence", "evidence_requested", user, body.note)
    db.commit()
    return cases.view(db, case, user)


@router.get("/sources")
def sources(q: str = "", topic: str = "", user: User = Depends(need("reviewer", "curator")),
            db: Session = Depends(get_db)):
    """Saved passages from official pages, for specialists. Growers are not shown these."""
    query = select(SourcePassage).where(SourcePassage.approved | (user.role == "curator"))
    if topic:
        query = query.where(SourcePassage.topic == topic)
    if q.strip():
        words = func.websearch_to_tsquery("english", q)
        body = func.to_tsvector("english", SourcePassage.title + " " + SourcePassage.topic + " "
                                + SourcePassage.passage)
        query = query.where(body.op("@@")(words)).order_by(func.ts_rank(body, words).desc())
    return [{"id": s.id, "publisher": s.publisher, "title": s.title, "url": s.url, "published": s.published,
             "checked_on": s.checked_on, "crop": s.crop, "region": s.region, "topic": s.topic, "passage": s.passage,
             "flag": s.flag, "approved": s.approved} for s in db.scalars(query.order_by(SourcePassage.id).limit(50))]


# ---- curator --------------------------------------------------------------------------------

@router.post("/sources/{source_id}/approve")
def approve_source(source_id: int, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    s = db.get(SourcePassage, source_id)
    if not s:
        fail(404, "source_not_found")
    s.approved = not s.approved
    db.commit()
    return {"approved": s.approved}


@router.get("/reviewers")
def reviewers(user: User = Depends(curator_only), db: Session = Depends(get_db)):
    return [{"id": str(u.id), "code": u.code, "speciality": u.speciality, "is_practice": u.is_practice}
            for u in db.scalars(select(User).where(User.role == "reviewer", User.is_active).order_by(User.code))]


@router.post("/cases/{case_id}/assign")
def assign(case_id: uuid.UUID, body: AssignIn, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    reviewer = db.get(User, body.reviewer_id)
    if not reviewer or reviewer.role != "reviewer" or not reviewer.is_active:
        fail(404, "reviewer_not_found")
    if reviewer.is_practice != (case.kind == "demonstration"):
        fail(409, "practice_and_real_do_not_mix")
    if case.withdrawn_at or case.status not in ("submitted", "needs_evidence"):
        fail(409, "not_possible_now", status=case.status)
    db.merge(Assignment(case_id=case.id, reviewer_id=reviewer.id))
    cases.note(db, case, "assigned", user, reviewer.code)
    db.commit()
    return cases.view(db, case, user)


@router.post("/cases/{case_id}/close-unresolved")
def close_unresolved(case_id: uuid.UUID, body: EvidenceIn, user: User = Depends(curator_only),
                     db: Session = Depends(get_db)):
    """For a lasting disagreement. Both opinions stay on the case."""
    case = cases.load(db, user, case_id, lock=True)
    if not db.scalar(select(Review.id).where(Review.case_id == case.id).limit(1)):
        fail(409, "no_review")
    cases.move(db, case, "unresolved", "closed", user, body.note)
    db.commit()
    return cases.view(db, case, user)


@router.post("/media/{media_id}/sharing")
def decide_sharing(media_id: uuid.UUID, body: SharingIn, user: User = Depends(curator_only),
                   db: Session = Depends(get_db)):
    m = db.get(Media, media_id)
    if not m:
        fail(404, "file_not_found")
    case = cases.load(db, user, m.case_id, lock=True)
    db.refresh(m)
    if m.status != "stored" or case.withdrawn_at:
        fail(409, "not_possible_now")
    m.sharing = body.decision
    cases.note(db, case, "photo_" + body.decision, user, m.view)
    db.commit()
    return cases.view(db, case, user)


@router.get("/cases/{case_id}/duplicates")
def duplicates(case_id: uuid.UUID, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    """Other cases holding exactly the same photo file, or from the same plot within three days."""
    case = cases.load(db, user, case_id)
    hashes = select(Media.upload_sha256).where(Media.case_id == case.id, Media.view != "voice")
    same_photo = db.scalars(select(Case.code).join(Media, Media.case_id == Case.id)
                            .where(Media.upload_sha256.in_(hashes), Case.id != case.id).distinct())
    same_plot = db.scalars(select(Case.code).where(Case.plot_id == case.plot_id, Case.id != case.id,
                                                   Case.status != "draft",
                                                   func.abs(Case.visit_date - case.visit_date) <= 3))
    return {"same_photo": list(same_photo), "same_plot_and_time": list(same_plot)}


@router.put("/cases/{case_id}/curation")
def curate(case_id: uuid.UUID, body: CurationIn, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    if case.withdrawn_at or case.status not in ("assessed", "unresolved"):
        fail(409, "not_possible_now", status=case.status)
    checks = body.model_dump(exclude={"notes"})
    db.merge(Curation(case_id=case.id, curator_id=user.id, checks=checks, eligible=all(checks.values()),
                      notes=body.notes, at=now()))
    cases.note(db, case, "curated", user)
    db.commit()
    return cases.view(db, case, user)


def export_dict(db: Session, e: Export) -> dict:
    items = db.execute(select(Case.code, ExportItem.withdrawn_at).join(Case, Case.id == ExportItem.case_id)
                       .where(ExportItem.export_id == e.id).order_by(Case.code)).all()
    return {"id": str(e.id), "number": e.number, "purpose": e.purpose, "practice": e.practice, "at": e.at,
            "cases": [c for c, _ in items], "withdrawn_since": [c for c, w in items if w]}


@router.post("/exports", status_code=201)
def new_export(body: ExportIn, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    export, manifest = exports.create(db, user, body.purpose, body.practice)
    db.commit()
    return export_dict(db, export) | {"left_out": manifest["left_out"]}


@router.get("/exports")
def list_exports(user: User = Depends(curator_only), db: Session = Depends(get_db)):
    return [export_dict(db, e) for e in db.scalars(select(Export).order_by(Export.number.desc()))]


@router.get("/exports/{export_id}/file")
def export_file(export_id: uuid.UUID, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    e = db.get(Export, export_id)
    if not e:
        fail(404, "export_not_found")
    if gone := export_dict(db, e)["withdrawn_since"]:
        fail(409, "export_has_withdrawn_cases", cases=gone)
    return Response(store.get(e.storage_key), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{e.storage_key.rsplit("/", 1)[1]}"',
        "Cache-Control": "private, no-store"})


@router.get("/metrics")
def metrics(user: User = Depends(curator_only), db: Session = Depends(get_db)):
    return exports.numbers(db)


@router.get("/follow-ups")
def follow_ups(user: User = Depends(curator_only), db: Session = Depends(get_db)):
    """Follow-ups to chase. The phone number appears here and nowhere else."""
    rows = db.execute(select(FollowUp, Case, Contact.phone).join(Case, Case.id == FollowUp.case_id)
                      .outerjoin(Contact, Contact.user_id == Case.owner_id)
                      .where(FollowUp.status == "due", Case.withdrawn_at.is_(None)).order_by(FollowUp.due_from))
    return [{"case_id": str(c.id), "code": c.code, "kind": c.kind, "language": c.language, "due_from": f.due_from,
             "due_to": f.due_to, "phone": phone} for f, c, phone in rows]


@router.get("/deletions")
def deletions(user: User = Depends(curator_only), db: Session = Depends(get_db)):
    rows = db.execute(select(DeletionAction, Case.code).join(Case, Case.id == DeletionAction.case_id)
                      .order_by(DeletionAction.id.desc()))
    return [{"id": d.id, "code": code, "action": d.action, "requested_at": d.requested_at, "done_at": d.done_at}
            for d, code in rows]


@router.post("/deletions/{deletion_id}/carry-out")
def carry_out(deletion_id: int, user: User = Depends(curator_only), db: Session = Depends(get_db)):
    """Permanently delete the photos, voice notes, answers and suggestions of a withdrawn case.

    What stays: the case ID, its dates and states, the permission record and any specialist opinion.
    """
    d = db.get(DeletionAction, deletion_id, with_for_update=True)
    if not d:
        fail(404, "deletion_not_found")
    if d.done_at is None:
        for m in db.scalars(select(Media).where(Media.case_id == d.case_id)):
            if m.storage_key:
                store.delete(m.storage_key)
            m.status, m.storage_key, m.quality, m.captured_at = "deleted", None, None, None
        for table in (Observation, ModelOutput):
            for row in db.scalars(select(table).where(table.case_id == d.case_id)):
                db.delete(row)
        for f in db.scalars(select(FollowUp).where(FollowUp.case_id == d.case_id)):
            f.answers = None
        for job in db.scalars(select(Job).where(Job.case_id == d.case_id)):
            job.result = None
        d.done_at, d.done_by = now(), user.id
        db.commit()
    return {"done_at": d.done_at}
