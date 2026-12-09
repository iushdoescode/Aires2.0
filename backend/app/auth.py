"""Who is calling: the signed-in user (from the Bearer access token) and the browser's anonymous id."""
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from .db import get_db
from .models import Resume, User
from .security import decode_access_token


@dataclass
class Viewer:
    client_id: str
    user: User | None

    @property
    def user_id(self) -> str | None:
        return self.user.id if self.user else None


def get_viewer(
    authorization: str = Header(default=""),
    x_client_id: str = Header(default="anonymous", max_length=64),
    db: Session = Depends(get_db),
) -> Viewer:
    user = None
    if authorization.lower().startswith("bearer "):
        user_id = decode_access_token(authorization[7:].strip())
        if not user_id:
            # Expired or tampered: the browser should refresh and retry
            raise HTTPException(401, "Your session expired. Please sign in again.", headers={"WWW-Authenticate": "Bearer"})
        user = db.get(User, user_id)
        if not user:
            raise HTTPException(401, "Account not found.", headers={"WWW-Authenticate": "Bearer"})
    return Viewer(client_id=x_client_id, user=user)


def require_user(viewer: Viewer = Depends(get_viewer)) -> Viewer:
    if not viewer.user:
        raise HTTPException(401, "Sign in to use this.", headers={"WWW-Authenticate": "Bearer"})
    return viewer


def require_verified(viewer: Viewer = Depends(require_user)) -> Viewer:
    if not viewer.user.email_verified:
        raise HTTPException(403, "Verify your email address to start an interview.")
    return viewer


def can_access(resume: Resume, viewer: Viewer) -> bool:
    if resume.user_id:
        return resume.user_id == viewer.user_id
    # Uploaded before signing in: whoever has the same browser id
    return resume.client_id == viewer.client_id


def claim_anonymous(db: Session, user_id: str, client_id: str) -> int:
    """Give a user everything this browser uploaded before they signed in."""
    if not client_id or client_id == "anonymous":
        return 0
    result = db.execute(
        update(Resume).where(Resume.client_id == client_id, Resume.user_id.is_(None)).values(user_id=user_id)
    )
    return result.rowcount or 0
