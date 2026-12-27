import hashlib
import uuid
from datetime import date, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from geoalchemy2.shape import from_shape, to_shape
from pydantic import AwareDatetime, BaseModel, Field
from shapely.geometry import Polygon, mapping
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import cases, decision, extract, files, vocab
from ..config import settings
from ..db import get_db
from ..models import (Assignment, Case, FieldBoundary, FollowUp, Media, MediaChunk, ModelOutput, Observation, Plot,
                      Review, UsageEvent, User, now)
from ..providers import baseline, gemini
from ..security import current_user, fail, need, random_code
from ..storage import store

router = APIRouter()
CHUNK = 256 * 1024
owner_only = need("grower", "curator")


def today() -> date:
    return (now() + timedelta(hours=5, minutes=30)).date()  # India


class PlotIn(BaseModel):
    client_id: uuid.UUID
    nickname: str | None = Field(None, max_length=60)
    district: str
    crop: Literal["chilli"] = "chilli"
    planted_on: date | None = None
    variety: str | None = Field(None, max_length=80)
    irrigation: Literal["drip", "furrow", "flood", "sprinkler", "rainfed"] | None = None


class BoundaryIn(BaseModel):
    permission: Literal[True]
    points: list[tuple[float, float]] = Field(min_length=3, max_length=60)  # lon, lat


class CaseIn(BaseModel):
    client_id: uuid.UUID
    plot_id: uuid.UUID
    kind: Literal["demonstration", "historical", "prospective"] = "prospective"
    visit_date: date | None = None
    language: Literal["gu", "hi", "en"]
    entered_by: Literal["grower", "helper"] = "grower"
    consents: dict[str, bool]


class Answer(BaseModel):
    field: str
    value: Any = None
    source: Literal["selected", "corrected"] = "selected"


class AnswersIn(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=40)


class MediaIn(BaseModel):
    client_id: uuid.UUID
    view: Literal["whole_plant", "leaf_top", "leaf_under", "voice"]
    size: int = Field(gt=0, le=max(files.MAX_BYTES.values()))
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    captured_at: AwareDatetime | None = None
    follow_up_id: uuid.UUID | None = None


class WithdrawIn(BaseModel):
    permissions: list[str] = Field(min_length=1)


class FollowUpIn(BaseModel):
    change: Literal["better", "same", "worse", "unknown"]
    purchased: Literal["yes", "no", "unknown"]
    purchase_item: str | None = Field(None, max_length=120)
    cost_inr: float | None = Field(None, ge=0, le=1_000_000)
    zero_confirmed: bool = False
    cost_evidence: Literal["receipt", "remembered", "none"] = "none"
    other_assessment: Literal["none", "field_inspection", "lab_test", "unknown"] = "unknown"


class EventIn(BaseModel):
    name: Literal["retake", "heard_audio", "resumed_upload"]


# ---- plots ----------------------------------------------------------------------------------

def plot_dict(db: Session, p: Plot) -> dict:
    b = db.get(FieldBoundary, p.id)
    return {"id": str(p.id), "client_id": str(p.client_id), "code": p.code, "nickname": p.nickname,
            "district": p.district, "crop": p.crop, "planted_on": p.planted_on, "variety": p.variety,
            "irrigation": p.irrigation, "boundary": mapping(to_shape(b.geom)) if b else None}


def own_plot(db: Session, user: User, plot_id) -> Plot:
    plot = db.get(Plot, plot_id)
    if not plot or plot.owner_id != user.id:
        fail(404, "plot_not_found")
    return plot


@router.get("/plots")
def list_plots(user: User = Depends(owner_only), db: Session = Depends(get_db)):
    return [plot_dict(db, p) for p in db.scalars(select(Plot).where(Plot.owner_id == user.id)
                                                 .order_by(Plot.created_at))]


@router.post("/plots", status_code=201)
def new_plot(body: PlotIn, response: Response, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    if body.district not in vocab.DISTRICTS:
        fail(422, "district_not_known")
    if body.planted_on and not today() - timedelta(days=500) <= body.planted_on <= today():
        fail(422, "planting_date_not_possible")
    same = select(Plot).where(Plot.owner_id == user.id, Plot.client_id == body.client_id)
    plot = db.scalar(same)
    if plot is None:
        plot = Plot(owner_id=user.id, code="P-" + random_code(7), **body.model_dump())
        db.add(plot)
        try:
            db.commit()
            return plot_dict(db, plot)
        except IntegrityError:
            db.rollback()
            plot = db.scalar(same)
    response.status_code = 200
    return plot_dict(db, plot)


@router.put("/plots/{plot_id}/boundary")
def set_boundary(plot_id: uuid.UUID, body: BoundaryIn, user: User = Depends(owner_only),
                 db: Session = Depends(get_db)):
    plot = own_plot(db, user, plot_id)
    if not all(68 <= x <= 75 and 20 <= y <= 25 for x, y in body.points):
        fail(422, "boundary_outside_gujarat")
    poly = Polygon(body.points)
    # At this latitude one degree is roughly 111 km north-south and 103 km east-west.
    hectares = poly.area * 111_000 * 103_000 / 10_000
    if not poly.is_valid or not 0.01 <= hectares <= 50:
        fail(422, "boundary_not_possible")
    db.merge(FieldBoundary(plot_id=plot.id, geom=from_shape(poly, 4326), permitted_at=now()))
    db.commit()
    return plot_dict(db, plot)


@router.delete("/plots/{plot_id}/boundary", status_code=204)
def remove_boundary(plot_id: uuid.UUID, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    plot = own_plot(db, user, plot_id)
    db.execute(delete(FieldBoundary).where(FieldBoundary.plot_id == plot.id))
    db.commit()


# ---- cases ----------------------------------------------------------------------------------

@router.post("/cases", status_code=201)
def new_case(body: CaseIn, response: Response, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    if unknown := set(body.consents) - vocab.CONSENTS:
        fail(422, "permission_not_known", permissions=sorted(unknown))
    if body.kind != "demonstration" and not body.consents.get("case_handling"):
        fail(409, "permission_needed")
    if (body.kind == "historical") and user.role != "curator" or body.kind == "prospective" and user.role != "grower":
        fail(403, "not_allowed")
    same = select(Case).where(Case.owner_id == user.id, Case.client_id == body.client_id)
    case = db.scalar(same)
    if case is None:
        plot = own_plot(db, user, body.plot_id)
        visit = body.visit_date or today()
        if visit > today() or body.kind != "historical" and visit < today() - timedelta(days=30):
            fail(422, "visit_date_not_possible")
        case = Case(client_id=body.client_id, kind=body.kind, owner_id=user.id, plot_id=plot.id, visit_date=visit,
                    code=("DEMO-" if body.kind == "demonstration" else "KS-") + random_code(6), questions_asked=[],
                    language=body.language, entered_by=body.entered_by, status="draft", round=1)
        db.add(case)
        try:
            db.flush()
            cases.note(db, case, "created", user)
            for kind in sorted(vocab.CONSENTS):
                cases.set_consent(db, case, kind, body.consents.get(kind, False), user)
            db.commit()
            return cases.view(db, case, user)
        except IntegrityError:
            db.rollback()
            case = db.scalar(same)
    response.status_code = 200
    return cases.view(db, case, user)


@router.get("/cases")
def list_cases(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Case).order_by(Case.created_at.desc())
    if user.role == "grower":
        q = q.where(Case.owner_id == user.id)
    elif user.role == "reviewer":
        q = (q.join(Assignment, Assignment.case_id == Case.id)
             .where(Assignment.reviewer_id == user.id, Case.withdrawn_at.is_(None), Case.status != "draft"))
    else:
        q = q.where((Case.status != "draft") | (Case.owner_id == user.id))
    out = []
    for c in db.scalars(q.limit(500)):
        row = cases.summary(c)
        reviews = list(db.scalars(select(Review).where(Review.case_id == c.id)))
        if user.role == "reviewer":
            row["my_review_saved"] = any(r.reviewer_id == user.id and r.round == c.round for r in reviews)
        else:
            row["reviews"] = len(reviews)
            row["reviews_differ"] = cases.disagree(reviews)
        if user.role == "curator":
            row["assigned"] = db.scalar(select(func.count()).select_from(Assignment).where(Assignment.case_id == c.id))
            row["photos_held"] = db.scalar(select(func.count()).select_from(Media).where(
                Media.case_id == c.id, Media.sharing == "held", Media.status == "stored"))
        if user.role == "grower":
            f = db.scalar(select(FollowUp).where(FollowUp.case_id == c.id, FollowUp.status == "due").limit(1))
            row["follow_up_from"] = f and f.due_from
        out.append(row)
    return out


@router.get("/cases/{case_id}")
def get_case(case_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cases.view(db, cases.load(db, user, case_id), user)


def editable(db: Session, user: User, case_id) -> Case:
    """The grower's own case, while answers and photos can still be added or corrected."""
    case = cases.load(db, user, case_id, lock=True)
    if case.owner_id != user.id:
        fail(403, "not_allowed")
    if case.withdrawn_at:
        fail(409, "case_withdrawn")
    reviewed = db.scalar(select(Review.id).where(Review.case_id == case.id, Review.round == case.round).limit(1))
    if case.status not in ("draft", "submitted", "needs_evidence") or case.status == "submitted" and reviewed:
        fail(409, "case_closed", status=case.status)
    return case


@router.post("/cases/{case_id}/observations")
def add_answers(case_id: uuid.UUID, body: AnswersIn, user: User = Depends(owner_only),
                db: Session = Depends(get_db)):
    case = editable(db, user, case_id)
    have = cases.answers(db, case)
    cleaned = {}
    for a in body.answers:
        try:
            cleaned[a.field] = (vocab.clean(a.field, a.value), a.source)
        except ValueError as e:
            fail(422, "answer_not_allowed", message=str(e))
    for field, (value, source) in cleaned.items():
        if field not in have or have[field] != value:  # a repeated request adds nothing
            db.add(Observation(case_id=case.id, field=field, value=value, source=source))
    story = cleaned.get("story_text")
    if story and story[0] and story[0] != have.get("story_text"):
        for field, value in extract.extract(story[0]).items():
            if field not in have and field not in cleaned:
                db.add(Observation(case_id=case.id, field=field, value=value, source="extracted"))
    db.flush()
    if case.status != "draft":
        cases.decide_now(db, case, save=True)
    db.commit()
    return cases.view(db, case, user)


def _intent_first(found: dict):
    """What the grower planned to buy has to be on record before the app says anything."""
    if "purchase_intent" not in found or "plan_next" not in found:
        fail(409, "plan_needed_first")


@router.post("/cases/{case_id}/clarify")
def clarify(case_id: uuid.UUID, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    """The next follow-up question, or none. Gemini may choose which one; otherwise the rules do."""
    case = editable(db, user, case_id)
    found = cases.answers(db, case)
    _intent_first(found)
    asked = list(case.questions_asked)
    waiting = [q for q in asked if q not in found]
    if waiting:  # asked before, not answered yet
        return {"question": waiting[0], "chosen_by": "earlier"}
    options = decision.questions(found, asked)
    if not options:
        return {"question": None}
    held, shots = cases.permissions(db, case), cases.photos(db, case)
    db.commit()  # let go of the case while an outside service is thinking
    choice, by = options[0], "rules"
    if held["external_processing"] and gemini.ready():
        fixed = {k: v for k, v in found.items() if k in vocab.ONE_OF or k in vocab.MANY_OF}
        pics = [(m.view, store.get(m.storage_key)) for m in shots
                if m.view != "voice" and m.status == "stored" and m.sharing == "cleared"][:3]
        used = [{"kind": "answers", "fields": sorted(fixed)}, {"kind": "photos", "count": len(pics)}]
        try:
            reply = gemini.clarify(fixed, pics, options)
            if reply["question"] in options:
                choice, by = reply["question"], "gemini"
        except gemini.GeminiError as e:
            reply = {"failed": str(e)}
        case = editable(db, user, case_id)
        if cases.permissions(db, case)["external_processing"]:
            db.add(ModelOutput(case_id=case.id, kind="gemini", version=settings.gemini_model, inputs=used,
                               output=reply))
    else:
        case = editable(db, user, case_id)
    if choice not in case.questions_asked:
        if len(case.questions_asked) >= vocab.MAX_QUESTIONS:
            return {"question": None}
        case.questions_asked = [*case.questions_asked, choice]
    db.commit()
    return {"question": choice, "chosen_by": by}


@router.get("/cases/{case_id}/summary")
def summary(case_id: uuid.UUID, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id)
    _intent_first(cases.answers(db, case))
    return cases.decide_now(db, case, save=False) | {"version": decision.VERSION}


@router.post("/cases/{case_id}/submit")
def submit(case_id: uuid.UUID, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    if case.owner_id != user.id:
        fail(403, "not_allowed")
    cases.submit(db, case, user)
    db.commit()
    return cases.view(db, case, user)


@router.post("/cases/{case_id}/withdraw")
def withdraw(case_id: uuid.UUID, body: WithdrawIn, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    """The grower, or a curator acting on the grower's request."""
    case = cases.load(db, user, case_id, lock=True)
    if user.role == "reviewer":
        fail(403, "not_allowed")
    if set(body.permissions) - vocab.CONSENTS:
        fail(422, "permission_not_known")
    cases.withdraw(db, case, set(body.permissions), user)
    db.commit()
    return cases.view(db, case, user)


@router.post("/cases/{case_id}/events", status_code=204)
def event(case_id: uuid.UUID, body: EventIn, user: User = Depends(owner_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id)
    db.add(UsageEvent(case_id=case.id, name=body.name))
    db.commit()


@router.post("/cases/{case_id}/follow-ups/{follow_up_id}")
def answer_follow_up(case_id: uuid.UUID, follow_up_id: uuid.UUID, body: FollowUpIn,
                     user: User = Depends(owner_only), db: Session = Depends(get_db)):
    case = cases.load(db, user, case_id, lock=True)
    f = db.get(FollowUp, follow_up_id)
    if case.owner_id != user.id or not f or f.case_id != case.id:
        fail(404, "follow_up_not_found")
    if case.withdrawn_at or f.status == "cancelled":
        fail(409, "case_withdrawn")
    if f.status == "done":
        return cases.view(db, case, user)
    if today() < f.due_from and case.kind != "demonstration":
        fail(409, "follow_up_too_early", due_from=f.due_from.isoformat())
    if body.cost_inr == 0 and not body.zero_confirmed:
        fail(422, "zero_cost_needs_confirming")
    f.answers, f.status, f.done_at = body.model_dump(), "done", now()
    cases.note(db, case, "follow_up_done", user)
    db.commit()
    return cases.view(db, case, user)


# ---- photos and voice notes -----------------------------------------------------------------

def progress(db: Session, m: Media) -> dict:
    got = db.scalar(select(func.coalesce(func.sum(func.length(MediaChunk.data)), 0))
                    .where(MediaChunk.media_id == m.id))
    return cases.media_dict(m) | {"received": m.size if m.status != "uploading" else got, "size": m.size,
                                  "chunk_size": CHUNK}


@router.post("/cases/{case_id}/media", status_code=201)
def new_media(case_id: uuid.UUID, body: MediaIn, response: Response, user: User = Depends(owner_only),
              db: Session = Depends(get_db)):
    """Announce a file. Sending the same announcement again says how much has already arrived."""
    case = cases.load(db, user, case_id, lock=True)
    if case.owner_id != user.id:
        fail(403, "not_allowed")
    found = db.scalar(select(Media).where(Media.case_id == case.id, Media.client_id == body.client_id))
    if found:
        if found.upload_sha256 != body.sha256 or found.view != body.view:
            fail(409, "different_file_with_same_id")
        response.status_code = 200
        return progress(db, found)
    if body.follow_up_id:
        f = db.get(FollowUp, body.follow_up_id)
        if not f or f.case_id != case.id or f.status == "cancelled" or case.withdrawn_at:
            fail(404, "follow_up_not_found")
    else:
        editable(db, user, case_id)
    if body.size > files.MAX_BYTES["voice" if body.view == "voice" else "photo"]:
        fail(413, "file_too_large")
    if db.scalar(select(func.count()).select_from(Media).where(Media.case_id == case.id)) >= 20:
        fail(409, "too_many_files")
    m = Media(client_id=body.client_id, case_id=case.id, view=body.view, size=body.size, upload_sha256=body.sha256,
              captured_at=body.captured_at, follow_up_id=body.follow_up_id)
    db.add(m)
    db.commit()
    return progress(db, m)


def own_media(db: Session, user: User, media_id, lock: bool = False) -> tuple[Media, Case]:
    m = db.get(Media, media_id)
    if not m:
        fail(404, "file_not_found")
    case = cases.load(db, user, m.case_id, lock=lock)
    if lock:
        db.refresh(m)
    return m, case


@router.put("/media/{media_id}/chunks/{offset}")
async def add_chunk(media_id: uuid.UUID, offset: int, request: Request, user: User = Depends(owner_only),
                    db: Session = Depends(get_db)):
    data = b""
    async for part in request.stream():
        data += part
        if len(data) > CHUNK:
            fail(413, "chunk_too_large")
    return await run_in_threadpool(_store_chunk, media_id, offset, data, user, db)


def _store_chunk(media_id, offset: int, data: bytes, user: User, db: Session):
    m, case = own_media(db, user, media_id, lock=True)
    if case.owner_id != user.id:
        fail(404, "file_not_found")
    if case.withdrawn_at:
        fail(409, "case_withdrawn")
    if m.status != "uploading":
        return progress(db, m)
    if offset % CHUNK or offset < 0 or offset >= m.size or len(data) != min(CHUNK, m.size - offset):
        fail(422, "chunk_does_not_fit")
    db.merge(MediaChunk(media_id=m.id, offset=offset, data=data))
    db.flush()
    state = progress(db, m)
    if state["received"] < m.size:
        db.commit()
        return state
    whole = b"".join(db.scalars(select(MediaChunk.data).where(MediaChunk.media_id == m.id)
                                .order_by(MediaChunk.offset)))
    db.execute(delete(MediaChunk).where(MediaChunk.media_id == m.id))
    if hashlib.sha256(whole).hexdigest() != m.upload_sha256:
        db.commit()  # start this file again from the beginning
        fail(422, "file_damaged_on_the_way")
    try:
        got = files.check_voice(whole) if m.view == "voice" else files.clean_photo(whole)
    except files.BadFile as e:
        db.delete(m)
        db.commit()
        fail(422, str(e))
    m.storage_key = f"cases/{case.id}/{m.id}.{got['ext']}"
    store.put(m.storage_key, got["data"])
    m.mime, m.width, m.height = got["mime"], got["width"], got["height"]
    m.captured_at = got["taken"] if got["taken"] and got["taken"] <= now() else m.captured_at
    m.status, m.stored_at = "stored", now()
    if m.view == "voice":
        m.sharing = "cleared"
        if gemini.ready() and cases.permissions(db, case)["external_processing"]:
            cases.enqueue(db, case, "transcribe", m.id)
    else:
        cases.enqueue(db, case, "image_check", m.id)
        if baseline.available() and not m.follow_up_id:
            cases.enqueue(db, case, "image_baseline", m.id)
    db.commit()
    return progress(db, m)


@router.get("/media/{media_id}/content")
def media_content(media_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m, case = own_media(db, user, media_id)
    if m.status != "stored":
        fail(404, "file_not_found")
    if user.role == "reviewer":
        reviewed = db.scalar(select(Review.id).where(Review.case_id == case.id, Review.reviewer_id == user.id).limit(1))
        if m.sharing != "cleared" or m.follow_up_id and not reviewed:
            fail(404, "file_not_found")
    return Response(store.get(m.storage_key), media_type=m.mime,
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
