"""Database tables. One case is one visit to one plot; everything else hangs off the case."""
import uuid
from datetime import date, datetime, timezone

from geoalchemy2 import Geometry
from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text,
                        UniqueConstraint)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def pk():
    return mapped_column(primary_key=True, default=uuid.uuid4)


def stamp():
    return mapped_column(DateTime(timezone=True), default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    role: Mapped[str] = mapped_column(String(16))  # grower | reviewer | curator
    code: Mapped[str] = mapped_column(String(24), unique=True)  # shown in place of a name
    language: Mapped[str] = mapped_column(String(2), default="gu")
    login: Mapped[str | None] = mapped_column(String(64), unique=True)  # staff only
    password_hash: Mapped[str | None] = mapped_column(String(256))
    recovery_hash: Mapped[str | None] = mapped_column(String(64), unique=True)  # growers only
    speciality: Mapped[str | None] = mapped_column(String(64))
    is_practice: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = stamp()


class SessionToken(Base):
    __tablename__ = "session_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Attempt(Base):
    """Counts sign-in and sign-up attempts, to slow down guessing."""
    __tablename__ = "attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(128), index=True)
    at: Mapped[datetime] = stamp()


class Contact(Base):
    """Kept apart from cases. Never sent to reviewers and never exported."""
    __tablename__ = "contacts"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    phone: Mapped[str] = mapped_column(String(20))
    updated_at: Mapped[datetime] = stamp()


class Plot(Base):
    __tablename__ = "plots"
    __table_args__ = (UniqueConstraint("owner_id", "client_id"),)
    id: Mapped[uuid.UUID] = pk()
    client_id: Mapped[uuid.UUID]
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    code: Mapped[str] = mapped_column(String(24), unique=True)
    nickname: Mapped[str | None] = mapped_column(String(60))  # seen by the grower only
    district: Mapped[str] = mapped_column(String(40))
    crop: Mapped[str] = mapped_column(String(40), default="chilli")
    planted_on: Mapped[date | None] = mapped_column(Date)
    variety: Mapped[str | None] = mapped_column(String(80))
    irrigation: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = stamp()


class FieldBoundary(Base):
    """Separate table because it needs its own permission."""
    __tablename__ = "field_boundaries"
    plot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plots.id", ondelete="CASCADE"), primary_key=True)
    geom = mapped_column(Geometry("POLYGON", srid=4326), nullable=False)
    permitted_at: Mapped[datetime] = stamp()


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("owner_id", "client_id"),)
    id: Mapped[uuid.UUID] = pk()
    client_id: Mapped[uuid.UUID]  # made on the phone, so a repeated request finds the same case
    code: Mapped[str] = mapped_column(String(16), unique=True)
    kind: Mapped[str] = mapped_column(String(16))  # demonstration | historical | prospective
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    round: Mapped[int] = mapped_column(Integer, default=1)  # goes up when asked-for evidence arrives
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    plot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plots.id"))
    visit_date: Mapped[date] = mapped_column(Date)
    language: Mapped[str] = mapped_column(String(2))
    entered_by: Mapped[str] = mapped_column(String(16), default="grower")  # grower | helper
    questions_asked: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = stamp()
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User] = relationship()
    plot: Mapped[Plot] = relationship()


class Consent(Base):
    """Add-only. The newest row for a permission is the one in force."""
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    granted: Mapped[bool]
    version: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = stamp()


class Observation(Base):
    """Add-only answers. A correction is a new row, so the first answer is never lost."""
    __tablename__ = "observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    field: Mapped[str] = mapped_column(String(40))
    value: Mapped[dict | list | str | None] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(16))  # selected | extracted | transcribed | corrected
    at: Mapped[datetime] = stamp()


class FollowUp(Base):
    __tablename__ = "follow_ups"
    id: Mapped[uuid.UUID] = pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    due_from: Mapped[date] = mapped_column(Date)
    due_to: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="due")  # due | done | cancelled
    answers: Mapped[dict | None] = mapped_column(JSONB)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Media(Base):
    __tablename__ = "media"
    __table_args__ = (UniqueConstraint("case_id", "client_id"),)
    id: Mapped[uuid.UUID] = pk()
    client_id: Mapped[uuid.UUID]
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    follow_up_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("follow_ups.id"))
    view: Mapped[str] = mapped_column(String(16))  # whole_plant | leaf_top | leaf_under | voice
    status: Mapped[str] = mapped_column(String(12), default="uploading")  # uploading | stored | deleted
    size: Mapped[int]
    upload_sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime: Mapped[str | None] = mapped_column(String(40))
    storage_key: Mapped[str | None] = mapped_column(String(160))
    width: Mapped[int | None]
    height: Mapped[int | None]
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quality: Mapped[dict | None] = mapped_column(JSONB)
    # Reviewers see a photo only once it is "cleared".
    sharing: Mapped[str] = mapped_column(String(12), default="checking")  # checking | cleared | held | rejected
    created_at: Mapped[datetime] = stamp()


class MediaChunk(Base):
    """Pieces of an upload, kept only until the whole file has arrived."""
    __tablename__ = "media_chunks"
    media_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("media.id", ondelete="CASCADE"), primary_key=True)
    offset: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Transition(Base):
    __tablename__ = "transitions"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    event: Mapped[str] = mapped_column(String(32))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = stamp()


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("kind", "target_id"), Index("ix_jobs_ready", "status", "run_after"))
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    target_id: Mapped[uuid.UUID]  # a photo or voice note, or the case itself
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | running | done | failed | cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = stamp()
    result: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelOutput(Base):
    """Suggestions made by software. Always kept apart from answers and from reviews."""
    __tablename__ = "model_outputs"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # rules | image_baseline | gemini
    version: Mapped[str] = mapped_column(String(64))
    inputs: Mapped[list] = mapped_column(JSONB)
    output: Mapped[dict] = mapped_column(JSONB)
    at: Mapped[datetime] = stamp()


class Assignment(Base):
    __tablename__ = "assignments"
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    at: Mapped[datetime] = stamp()


class Review(Base):
    """Saved once and never edited."""
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("case_id", "reviewer_id", "round"),)
    id: Mapped[uuid.UUID] = pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    round: Mapped[int]
    findings: Mapped[list] = mapped_column(JSONB)
    causes: Mapped[list] = mapped_column(JSONB)
    basis: Mapped[str] = mapped_column(String(20))  # photo_review | field_inspection | documented_test
    certainty: Mapped[str] = mapped_column(String(8))  # low | medium | high
    inspection_needed: Mapped[bool]
    referral_reason: Mapped[str] = mapped_column(Text, default="")
    next_step: Mapped[str] = mapped_column(Text)
    notes: Mapped[str] = mapped_column(Text, default="")
    provisional: Mapped[bool]
    is_practice: Mapped[bool]
    saw_suggestions_before: Mapped[bool]
    at: Mapped[datetime] = stamp()

    reviewer: Mapped[User] = relationship()


class Curation(Base):
    __tablename__ = "curations"
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    curator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    checks: Mapped[dict] = mapped_column(JSONB)
    eligible: Mapped[bool]
    notes: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = stamp()


class Export(Base):
    __tablename__ = "exports"
    id: Mapped[uuid.UUID] = pk()
    number: Mapped[int] = mapped_column(unique=True)
    curator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(16))  # training | evaluation | display
    practice: Mapped[bool] = mapped_column(Boolean, default=False)
    storage_key: Mapped[str] = mapped_column(String(160))
    at: Mapped[datetime] = stamp()


class ExportItem(Base):
    __tablename__ = "export_items"
    export_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exports.id"), primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeletionAction(Base):
    """What has to be deleted after a withdrawal, and when it was done."""
    __tablename__ = "deletion_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    requested_at: Mapped[datetime] = stamp()
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class UsageEvent(Base):
    __tablename__ = "usage_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    name: Mapped[str] = mapped_column(String(24))
    at: Mapped[datetime] = stamp()


class SourcePassage(Base):
    __tablename__ = "source_passages"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    publisher: Mapped[str] = mapped_column(String(160))
    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(400))
    published: Mapped[str | None] = mapped_column(String(40))  # as shown by the source; often missing
    checked_on: Mapped[date] = mapped_column(Date)
    crop: Mapped[str] = mapped_column(String(40))
    region: Mapped[str] = mapped_column(String(80))
    topic: Mapped[str] = mapped_column(String(40))
    passage: Mapped[str] = mapped_column(Text)
    flag: Mapped[str | None] = mapped_column(Text)  # why a person should double-check it
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
