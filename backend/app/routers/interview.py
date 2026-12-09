import json
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from livekit import api as lk
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import prompts
from ..config import get_settings
from ..db import get_db
from ..models import Interview
from ..auth import Viewer, require_user, require_verified
from .resume import owned_resume, run_llm

router = APIRouter(prefix="/api")

AGENT_NAME = "interviewer"


def question_count(minutes: int) -> int:
    return 5 if minutes <= 15 else 8 if minutes <= 30 else 12


def room_name(interview_id: str) -> str:
    return f"interview-{interview_id}"


class InterviewIn(BaseModel):
    role: str = Field(min_length=1, max_length=120)
    minutes: Literal[15, 30, 45] = 30
    difficulty: Literal["friendly", "realistic", "tough"] = "realistic"


@router.post("/resume/{resume_id}/interview")
def create_interview(resume_id: str, body: InterviewIn, db: Session = Depends(get_db), viewer: Viewer = Depends(require_verified)):
    resume = owned_resume(resume_id, db, viewer)
    questions = run_llm(prompts.interview_questions, resume.text, body.role, body.difficulty, question_count(body.minutes))
    interview = Interview(
        resume_id=resume.id, role=body.role, minutes=body.minutes, difficulty=body.difficulty, questions=questions
    )
    db.add(interview)
    db.commit()
    return {"interviewId": interview.id, "questions": questions, "livekit": get_settings().livekit_enabled}


def owned_interview(interview_id: str, db: Session, viewer: Viewer) -> Interview:
    interview = db.get(Interview, interview_id)
    if not interview:
        raise HTTPException(404, "Interview not found")
    owned_resume(interview.resume_id, db, viewer)
    return interview


@router.post("/interviews/{interview_id}/token")
def livekit_token(interview_id: str, db: Session = Depends(get_db), viewer: Viewer = Depends(require_verified)):
    s = get_settings()
    if not s.livekit_enabled:
        raise HTTPException(503, "LiveKit isn't configured on the server.")
    interview = owned_interview(interview_id, db, viewer)
    room = room_name(interview.id)
    token = (
        lk.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity(f"candidate-{viewer.user_id}")
        .with_name(viewer.user.name or "You")
        .with_ttl(timedelta(hours=2))
        .with_grants(lk.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True, can_publish_data=True))
        # Ask LiveKit to send our interviewer agent into the room as soon as the candidate joins
        .with_room_config(
            lk.RoomConfiguration(
                agents=[lk.RoomAgentDispatch(agent_name=AGENT_NAME, metadata=json.dumps({"interview_id": interview.id}))]
            )
        )
        .to_jwt()
    )
    return {"url": s.livekit_url, "token": token, "room": room}


class TranscriptLine(BaseModel):
    who: str
    text: str


class ScoreIn(BaseModel):
    transcript: list[TranscriptLine] = []
    elapsed: int = 0


@router.post("/interviews/{interview_id}/score")
def score(interview_id: str, body: ScoreIn, db: Session = Depends(get_db), viewer: Viewer = Depends(require_user)):
    interview = owned_interview(interview_id, db, viewer)
    # Prefer the transcript the LiveKit agent saved; fall back to what the browser captured
    sent = [line.model_dump() for line in body.transcript]
    transcript = interview.transcript if len(interview.transcript or []) >= len(sent) else sent
    result = run_llm(prompts.score_interview, owned_resume(interview.resume_id, db, viewer).text, interview.role, interview.difficulty, transcript)
    interview.transcript = transcript
    interview.score = result
    interview.status = "done"
    interview.elapsed_seconds = body.elapsed
    db.commit()
    return {**result, "total": len(interview.questions)}
