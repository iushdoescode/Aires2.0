"""Interview prep endpoints. Building a prep takes many AI calls (minutes on free tiers), so it
runs in the background and the page polls GET /api/prep/{id} for progress."""
import re
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..auth import Viewer, require_user
from ..db import get_db
from ..models import PrepChunk, PrepPlan, PrepSource
from ..jd_fetch import blocked_site
from ..prep import MAX_JOBS, MIN_JD_CHARS, estimate_minutes, mark_if_stale
from ..prep_graph import forget, run_prep
from ..prep_pdf import render_question_bank, render_study_plan
from ..prompts import plain_text
from .resume import owned_resume

router = APIRouter(prefix="/api/prep")


class PrepIn(BaseModel):
    resumeId: str
    role: str = Field(min_length=2, max_length=120)
    jobTexts: list[str] = Field(default_factory=list, max_length=MAX_JOBS)
    jobUrls: list[str] = Field(default_factory=list, max_length=MAX_JOBS)
    days: int = Field(ge=1, le=60)
    hoursPerDay: float = Field(ge=0.5, le=12)
    reviewSkills: bool = False  # pause after the skill map so the user can edit it

    @field_validator("jobTexts")
    @classmethod
    def _texts(cls, v: list[str]) -> list[str]:
        v = [t.strip()[:20000] for t in v if t.strip()]
        for t in v:
            if len(t) < MIN_JD_CHARS:
                raise ValueError("Each pasted job description needs at least a paragraph of text.")
        return v

    @field_validator("jobUrls")
    @classmethod
    def _urls(cls, v: list[str]) -> list[str]:
        v = [u.strip() for u in v if u.strip()]
        for u in v:
            if not re.match(r"^https?://\S+$", u) or len(u) > 2000:
                raise ValueError(f"That isn't a valid link: {u[:80]}")
            if site := blocked_site(u):
                raise ValueError(f"{site} blocks automatic reading. Open the job, copy its description and paste the text instead.")
        return list(dict.fromkeys(v))


def _summary(p: PrepPlan) -> dict:
    return {"id": p.id, "role": p.role, "days": p.days, "hoursPerDay": p.hours_per_day, "status": p.status,
            "reviewSkills": p.review_skills,
            "step": p.step, "progress": p.progress, "error": p.error, "createdAt": p.created_at}


def owned_prep(prep_id: str, db: Session, viewer: Viewer) -> PrepPlan:
    prep = db.get(PrepPlan, prep_id)
    if not prep or prep.user_id != viewer.user_id:
        raise HTTPException(404, "Prep not found.")
    return prep


def _busy(db: Session, viewer: Viewer) -> bool:
    for p in db.scalars(select(PrepPlan).where(PrepPlan.user_id == viewer.user_id, PrepPlan.status.in_(("queued", "running")))):
        mark_if_stale(db, p)
        if p.status in ("queued", "running"):
            return True
    return False


@router.post("")
def create_prep(body: PrepIn, background: BackgroundTasks, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    resume = owned_resume(body.resumeId, db, viewer)
    if not body.jobTexts and not body.jobUrls:
        raise HTTPException(400, "Add at least one job description or job link.")
    if len(body.jobTexts) + len(body.jobUrls) > MAX_JOBS:
        raise HTTPException(400, f"Use at most {MAX_JOBS} job posts.")
    if _busy(db, viewer):
        raise HTTPException(409, "Another prep is still being built. Wait for it to finish.")

    prep = PrepPlan(user_id=viewer.user_id, resume_id=resume.id, role=body.role.strip(), days=body.days,
                    hours_per_day=body.hoursPerDay, review_skills=body.reviewSkills,
                    status="queued", step="Waiting to start")
    db.add(prep)
    db.flush()
    pos = 0
    for text in body.jobTexts:
        db.add(PrepSource(prep_id=prep.id, kind="jd", position=pos, label=f"Job post {pos + 1}", text=plain_text(text)))
        pos += 1
    for url in body.jobUrls:
        db.add(PrepSource(prep_id=prep.id, kind="jd", position=pos, url=url))
        pos += 1
    db.commit()
    background.add_task(run_prep, prep.id)
    return {**_summary(prep), "estimateMinutes": estimate_minutes(pos, body.days)}


@router.get("")
def list_preps(db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    rows = db.scalars(select(PrepPlan).where(PrepPlan.user_id == viewer.user_id).order_by(PrepPlan.created_at.desc()).limit(20))
    out = []
    for p in rows:
        mark_if_stale(db, p)
        out.append(_summary(p))
    return out


@router.get("/{prep_id}")
def get_prep(prep_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    prep = owned_prep(prep_id, db, viewer)
    mark_if_stale(db, prep)
    # While waiting for review, result holds the draft skill map
    return {**_summary(prep), "result": prep.result if prep.status in ("done", "review") else None}


@router.post("/{prep_id}/retry")
def retry_prep(prep_id: str, background: BackgroundTasks, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    prep = owned_prep(prep_id, db, viewer)
    mark_if_stale(db, prep)
    if prep.status in ("queued", "running"):
        raise HTTPException(409, "This prep is still being built.")
    if _busy(db, viewer):
        raise HTTPException(409, "Another prep is still being built. Wait for it to finish.")
    # Links that failed get another try; requirements already read are kept
    for src in db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "jd")):
        if src.url and src.error:
            src.error, src.text = "", ""
    prep.status, prep.step, prep.progress, prep.error = "queued", "Waiting to start", 0, ""
    db.commit()
    background.add_task(run_prep, prep.id)
    return _summary(prep)


class ReviewIn(BaseModel):
    remove: list[str] = Field(default_factory=list, max_length=60)
    levels: dict[str, int] = Field(default_factory=dict)

    @field_validator("levels")
    @classmethod
    def _levels(cls, v: dict[str, int]) -> dict[str, int]:
        if any(not 0 <= lvl <= 3 for lvl in v.values()):
            raise ValueError("Levels go from 0 to 3.")
        return v


@router.post("/{prep_id}/review")
def submit_review(prep_id: str, body: ReviewIn, background: BackgroundTasks, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    """Resume a prep paused at the skill-map review, with the user's edits."""
    prep = owned_prep(prep_id, db, viewer)
    if prep.status != "review":
        raise HTTPException(409, "This prep isn't waiting for a review.")
    names = {s["name"].lower() for s in (prep.result or {}).get("skills", [])}
    if names and names <= {n.lower() for n in body.remove}:
        raise HTTPException(400, "Keep at least one skill to build a plan.")
    if _busy(db, viewer):
        raise HTTPException(409, "Another prep is still being built. Wait for it to finish.")
    prep.status, prep.step = "queued", "Building your plan"
    db.commit()
    background.add_task(run_prep, prep.id, body.model_dump())
    return _summary(prep)


@router.delete("/{prep_id}")
def delete_prep(prep_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    prep = owned_prep(prep_id, db, viewer)
    if prep.status in ("queued", "running"):
        raise HTTPException(409, "Wait for this prep to finish before deleting it.")
    db.execute(delete(PrepChunk).where(PrepChunk.prep_id == prep.id))
    db.execute(delete(PrepSource).where(PrepSource.prep_id == prep.id))
    db.delete(prep)
    db.commit()
    forget(prep_id)
    return {"ok": True}


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}"})


def _done(prep: PrepPlan) -> dict:
    if prep.status != "done" or not prep.result:
        raise HTTPException(409, "This prep isn't ready yet.")
    return prep.result


def _slug(role: str) -> str:
    return re.sub(r"[^A-Za-z0-9 ._-]+", "", role).strip()[:60] or "Interview"


@router.get("/{prep_id}/study-plan.pdf")
def study_plan_pdf(prep_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    prep = owned_prep(prep_id, db, viewer)
    return _pdf(render_study_plan(_done(prep), prep.days, prep.hours_per_day), f"{_slug(prep.role)} - study plan.pdf")


@router.get("/{prep_id}/questions.pdf")
def questions_pdf(prep_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    prep = owned_prep(prep_id, db, viewer)
    return _pdf(render_question_bank(_done(prep)), f"{_slug(prep.role)} - question bank.pdf")
