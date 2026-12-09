from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Improvement, Interview, Resume, ResumeDocument, Roast
from ..auth import Viewer, require_user

router = APIRouter(prefix="/api")


@router.get("/history")
def history(db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    resumes = {r.id: r for r in db.scalars(select(Resume).where(Resume.user_id == viewer.user_id))}
    ids = list(resumes)
    if not ids:
        return []
    items = []
    for r in db.scalars(select(Roast).where(Roast.resume_id.in_(ids))):
        items.append({"id": r.id, "type": "Roast", "at": r.created_at, "resume": resumes[r.resume_id].filename,
                      "summary": f"{r.heat} roast, burn meter {r.result.get('meter')}/10"})
    for i in db.scalars(select(Improvement).where(Improvement.resume_id.in_(ids))):
        accepted = sum(1 for d in (i.decisions or {}).values() if d.get("status") == "accepted")
        score = i.final_score or i.result.get("baseScore")
        items.append({"id": i.id, "type": "Improve", "at": i.created_at, "resume": resumes[i.resume_id].filename,
                      "summary": f"{accepted} of {len(i.result.get('items', []))} rewrites accepted, score {score}"})
    for v in db.scalars(select(Interview).where(Interview.resume_id.in_(ids))):
        summary = f"{v.role}, {v.difficulty}"
        summary += f", score {v.score['overall']}" if v.score else ", not finished"
        items.append({"id": v.id, "type": "Interview", "at": v.created_at, "resume": resumes[v.resume_id].filename, "summary": summary})
    for item in items:
        # SQLite drops the timezone; timestamps are stored in UTC
        if item["at"].tzinfo is None:
            item["at"] = item["at"].replace(tzinfo=timezone.utc)
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:100]


@router.delete("/history")
def clear_history(db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    ids = list(db.scalars(select(Resume.id).where(Resume.user_id == viewer.user_id)))
    improvement_ids = select(Improvement.id).where(Improvement.resume_id.in_(ids))
    db.query(ResumeDocument).filter(ResumeDocument.improvement_id.in_(improvement_ids)).delete(synchronize_session=False)
    for model in (Roast, Improvement, Interview):
        db.query(model).filter(model.resume_id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return {"ok": True}
