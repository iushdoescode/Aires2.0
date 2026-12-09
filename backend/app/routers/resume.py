from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import prompts
from ..auth import Viewer, can_access, get_viewer, require_user
from ..config import get_settings
from ..db import get_db
from ..documents import merge_edited_lines, render_pdf, sync_rewrites
from ..llm import LLMError
from ..models import Improvement, Resume, ResumeDocument, Roast
from ..parsing import UnreadableResume, extract_text
from ..storage import save_file

router = APIRouter(prefix="/api")

ALLOWED_EXT = {"pdf", "doc", "docx"}


def owned_resume(resume_id: str, db: Session, viewer: Viewer) -> Resume:
    resume = db.get(Resume, resume_id)
    if not resume or not can_access(resume, viewer):
        raise HTTPException(404, "Resume not found. Upload it again.")
    return resume


def run_llm(fn, *args):
    try:
        return fn(*args)
    except LLMError as e:
        raise HTTPException(502, str(e)) from e


@router.post("/resume")
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db), viewer: Viewer = Depends(get_viewer)):
    name = file.filename or "resume"
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, "Only PDF, DOC and DOCX files are supported.")
    data = await file.read()
    if len(data) > get_settings().max_upload_bytes:
        raise HTTPException(400, "That file is over 5 MB.")
    try:
        text = extract_text(name, data)
    except UnreadableResume as e:
        raise HTTPException(422, str(e)) from e

    resume = Resume(client_id=viewer.client_id, user_id=viewer.user_id, filename=name, size=len(data), storage_key="", text=text)
    db.add(resume)
    db.flush()
    resume.storage_key = save_file(f"{viewer.user_id or viewer.client_id}/{resume.id}.{ext}", data, file.content_type or "")
    db.commit()
    return {"id": resume.id, "name": resume.filename, "size": resume.size}


@router.get("/resumes")
def list_resumes(db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    """The signed-in user's recent uploads, newest first."""
    rows = db.scalars(select(Resume).where(Resume.user_id == viewer.user_id).order_by(Resume.created_at.desc()).limit(10))
    return [{"id": r.id, "name": r.filename, "size": r.size, "createdAt": r.created_at} for r in rows]


@router.get("/resume/{resume_id}/roast")
def roast_resume(
    resume_id: str,
    heat: Literal["mild", "spicy", "scorched"] = "spicy",
    fresh: bool = False,
    db: Session = Depends(get_db),
    viewer: Viewer = Depends(get_viewer),
):
    resume = owned_resume(resume_id, db, viewer)
    if not fresh:
        cached = db.scalars(
            select(Roast).where(Roast.resume_id == resume.id, Roast.heat == heat).order_by(Roast.created_at.desc())
        ).first()
        if cached:
            return cached.result
    result = run_llm(prompts.roast, resume.text, heat)
    db.add(Roast(resume_id=resume.id, heat=heat, result=result))
    db.commit()
    return result


@router.get("/resume/{resume_id}/improve")
def improve_resume(resume_id: str, fresh: bool = False, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    resume = owned_resume(resume_id, db, viewer)
    improvement = None
    if not fresh:
        improvement = db.scalars(
            select(Improvement).where(Improvement.resume_id == resume.id).order_by(Improvement.created_at.desc())
        ).first()
    if not improvement:
        improvement = Improvement(resume_id=resume.id, result=run_llm(prompts.improve, resume.text), decisions={})
        db.add(improvement)
        db.commit()
    return {"improvementId": improvement.id, **improvement.result, "decisions": improvement.decisions}


class Decisions(BaseModel):
    decisions: dict[str, dict]
    finalScore: int | None = None


@router.put("/improvements/{improvement_id}/decisions")
def save_decisions(improvement_id: str, body: Decisions, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    improvement = db.get(Improvement, improvement_id)
    if not improvement:
        raise HTTPException(404, "Not found")
    owned_resume(improvement.resume_id, db, viewer)
    improvement.decisions = body.decisions
    improvement.final_score = body.finalScore
    db.commit()
    return {"ok": True}


# ---------- Editable improved resume + PDF ----------


def owned_improvement(improvement_id: str, db: Session, viewer: Viewer) -> tuple[Improvement, Resume]:
    improvement = db.get(Improvement, improvement_id)
    if not improvement:
        raise HTTPException(404, "Not found")
    return improvement, owned_resume(improvement.resume_id, db, viewer)


def current_document(improvement: Improvement, resume: Resume, db: Session) -> ResumeDocument:
    """The user's document with the latest accepted rewrites applied, built on first use."""
    record = db.scalars(select(ResumeDocument).where(ResumeDocument.improvement_id == improvement.id)).first()
    if not record:
        record = ResumeDocument(improvement_id=improvement.id, base=prompts.structure(resume.text))
        db.add(record)
    doc = record.document or record.base
    synced = sync_rewrites(doc, improvement.result.get("items", []), improvement.decisions or {})
    if synced != doc:
        record.document = synced
    db.commit()
    return record


def document_response(record: ResumeDocument, improvement: Improvement) -> dict:
    doc = record.document or record.base
    befores = {i["id"]: i["before"] for i in improvement.result.get("items", [])}
    return {"document": doc, "unmatched": [befores[r] for r in doc.get("unmatched", []) if r in befores]}


@router.get("/improvements/{improvement_id}/document")
def get_document(improvement_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    improvement, resume = owned_improvement(improvement_id, db, viewer)
    return document_response(current_document(improvement, resume, db), improvement)


class DocumentBody(BaseModel):
    document: dict


@router.put("/improvements/{improvement_id}/document")
def save_document(improvement_id: str, body: DocumentBody, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    improvement, resume = owned_improvement(improvement_id, db, viewer)
    record = current_document(improvement, resume, db)
    try:
        clean = prompts.DocumentOut.model_validate(body.document).model_dump()
    except ValueError as e:
        raise HTTPException(422, "That document isn't in the expected shape.") from e
    # Keep the bookkeeping that tracks which text came from which rewrite
    clean.update(merge_edited_lines(record.document or record.base, body.document))
    record.document = clean
    db.commit()
    return {"ok": True}


@router.post("/improvements/{improvement_id}/document/reset")
def reset_document(improvement_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    """Throw away manual edits: start again from the original resume plus accepted rewrites."""
    improvement, resume = owned_improvement(improvement_id, db, viewer)
    record = current_document(improvement, resume, db)
    record.document = None
    db.commit()
    return document_response(current_document(improvement, resume, db), improvement)


@router.get("/improvements/{improvement_id}/pdf")
def download_pdf(improvement_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    improvement, resume = owned_improvement(improvement_id, db, viewer)
    doc = current_document(improvement, resume, db)
    pdf = render_pdf(doc.document or doc.base)
    stem = resume.filename.rsplit(".", 1)[0]
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in stem).strip() or "resume"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe} (improved).pdf"'})
