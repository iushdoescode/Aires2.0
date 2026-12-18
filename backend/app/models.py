import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)  # stored lowercased
    name: Mapped[str] = mapped_column(String(120), default="")
    # None for accounts that only sign in with Google
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuthSession(Base):
    """One signed-in device. The refresh token is stored only as a hash."""

    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # Refresh tokens rotate; all tokens of one login share a family so reuse can revoke them together
    family: Mapped[str] = mapped_column(String(32), index=True)
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when this token was rotated (as opposed to revoked by logout, reset or theft detection)
    replaced_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EmailToken(Base):
    """Single-use link token for email verification or password reset, stored as a hash."""

    __tablename__ = "email_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))  # verify | reset
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Resume(Base):
    __tablename__ = "resumes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    client_id: Mapped[str] = mapped_column(String(64), index=True)
    # Set once the uploader signs in; owned by the account from then on
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True, nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    size: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(512))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    roasts: Mapped[list["Roast"]] = relationship(back_populates="resume", cascade="all, delete-orphan")


class Roast(Base):
    __tablename__ = "roasts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True)
    heat: Mapped[str] = mapped_column(String(16))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    resume: Mapped[Resume] = relationship(back_populates="roasts")


class Improvement(Base):
    __tablename__ = "improvements"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    # {rewrite_id: {"status": "accepted"|"skipped", "text": "..."}}
    decisions: Mapped[dict] = mapped_column(JSON, default=dict)
    final_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ResumeDocument(Base):
    """The resume as structured, editable content, used to build the improved PDF."""

    __tablename__ = "resume_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    improvement_id: Mapped[str] = mapped_column(ForeignKey("improvements.id"), unique=True, index=True)
    # The original resume split into sections, wording untouched
    base: Mapped[dict] = mapped_column(JSON)
    # base + accepted rewrites + the user's edits; None means rebuild from base
    document: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class Interview(Base):
    __tablename__ = "interviews"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True)
    role: Mapped[str] = mapped_column(String(120))
    minutes: Mapped[int] = mapped_column(Integer)
    difficulty: Mapped[str] = mapped_column(String(16))
    questions: Mapped[list] = mapped_column(JSON)
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    current_question: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="created")  # created | live | done
    score: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PrepPlan(Base):
    """Interview prep for one target role: job posts + resume -> skill map, study plan, question bank."""

    __tablename__ = "prep_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    resume_id: Mapped[str] = mapped_column(ForeignKey("resumes.id"), index=True)
    role: Mapped[str] = mapped_column(String(120))
    days: Mapped[int] = mapped_column(Integer)
    hours_per_day: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | review | done | failed
    # Pause after the skill map so the user can remove skills or correct their level
    review_skills: Mapped[bool] = mapped_column(Boolean, default=False)
    step: Mapped[str] = mapped_column(String(160), default="")
    progress: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    error: Mapped[str] = mapped_column(Text, default="")
    # {"skills": [...], "plan": {...}, "questions": [...]} once done
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class PrepSource(Base):
    """One job post (pasted or fetched from a URL) or the resume, as used for retrieval."""

    __tablename__ = "prep_sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    prep_id: Mapped[str] = mapped_column(ForeignKey("prep_plans.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # jd | resume
    position: Mapped[int] = mapped_column(Integer, default=0)
    url: Mapped[str] = mapped_column(String(2048), default="")
    label: Mapped[str] = mapped_column(String(200), default="")  # e.g. "Backend Engineer at Acme"
    text: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(String(300), default="")  # why a URL couldn't be read
    # Requirements the LLM pulled out of this post
    extracted: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PrepChunk(Base):
    """A retrievable passage of a source with its embedding vector."""

    __tablename__ = "prep_chunks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    prep_id: Mapped[str] = mapped_column(ForeignKey("prep_plans.id", ondelete="CASCADE"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("prep_sources.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # jd | resume, copied from the source for quick filtering
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list] = mapped_column(JSON)
