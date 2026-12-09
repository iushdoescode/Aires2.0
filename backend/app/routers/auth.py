"""Email + password and Google sign-in.

Tokens:
- Access token: JWT, 15 minutes, returned in JSON and kept in browser memory, sent as a Bearer header.
- Refresh token: random string in an httpOnly cookie scoped to /api/auth, stored hashed in auth_sessions.
  It rotates on every refresh; presenting an already-rotated token revokes that whole login (theft signal).
"""
import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..auth import Viewer, claim_anonymous, require_user
from ..config import get_settings
from ..db import get_db
from ..models import AuthSession, EmailToken, User
from ..security import (
    auth_requests, aware, create_access_token, failed_logins, hash_password, needs_rehash, new_token, now,
    send_email, token_hash, verify_password,
)

router = APIRouter(prefix="/api/auth")

REFRESH_COOKIE = "aires_refresh"
OAUTH_COOKIE = "aires_oauth"
# A second refresh with the just-rotated token inside this window is two tabs/requests racing, not theft
ROTATION_GRACE = timedelta(seconds=30)
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
_google_keys = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", cache_keys=True)


# ---------- helpers ----------

def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")


def limit(limiter, key: str) -> None:
    wait = limiter.blocked(key)
    if wait:
        raise HTTPException(429, f"Too many attempts. Try again in {max(1, wait // 60)} minute(s).", headers={"Retry-After": str(wait)})


def user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "emailVerified": user.email_verified,
            "hasPassword": user.password_hash is not None, "google": user.google_sub is not None}


def set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(REFRESH_COOKIE, token, max_age=s.refresh_token_days * 86400, httponly=True,
                        secure=s.cookie_secure, samesite=s.cookie_samesite, path="/api/auth")


def clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth", secure=s.cookie_secure, samesite=s.cookie_samesite, httponly=True)


def start_session(db: Session, user: User, response: Response, user_agent: str, family: str | None = None) -> tuple[str, AuthSession]:
    token = new_token()
    session = AuthSession(user_id=user.id, token_hash=token_hash(token), family=family or secrets.token_hex(16),
                          user_agent=user_agent[:255], expires_at=now() + timedelta(days=get_settings().refresh_token_days))
    db.add(session)
    db.flush()
    set_refresh_cookie(response, token)
    return create_access_token(user.id), session


def signed_in(db: Session, user: User, response: Response, request: Request, client_id: str) -> dict:
    claim_anonymous(db, user.id, client_id)
    access, _ = start_session(db, user, response, request.headers.get("user-agent", ""))
    db.commit()
    return {"accessToken": access, "user": user_out(user)}


def issue_email_token(db: Session, user: User, purpose: str, ttl: timedelta) -> str:
    # Only the newest link of each kind works
    db.execute(update(EmailToken).where(EmailToken.user_id == user.id, EmailToken.purpose == purpose,
                                        EmailToken.used_at.is_(None)).values(used_at=now()))
    token = new_token()
    db.add(EmailToken(user_id=user.id, purpose=purpose, token_hash=token_hash(token), expires_at=now() + ttl))
    return token


def use_email_token(db: Session, token: str, purpose: str) -> User:
    record = db.scalars(select(EmailToken).where(EmailToken.token_hash == token_hash(token), EmailToken.purpose == purpose)).first()
    if not record or record.used_at or aware(record.expires_at) < now():
        raise HTTPException(400, "This link is invalid or has expired. Request a new one.")
    record.used_at = now()
    return db.get(User, record.user_id)


def send_verification(db: Session, user: User) -> None:
    token = issue_email_token(db, user, "verify", timedelta(hours=24))
    link = f"{get_settings().frontend_url}/verify-email?token={token}"
    send_email(user.email, "Confirm your email",
               f"Hi{' ' + user.name if user.name else ''},\n\nConfirm your email address by opening this link:\n{link}\n\n"
               "It expires in 24 hours. If you didn't create an account, ignore this email.")


def revoke_all(db: Session, user_id: str) -> None:
    db.execute(update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).values(revoked_at=now()))


# ---------- email + password ----------

class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=120)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


@router.get("/config")
def auth_config():
    return {"google": get_settings().google_enabled}


@router.post("/signup")
def signup(body: SignupIn, request: Request, response: Response, db: Session = Depends(get_db),
           x_client_id: str = Header(default="anonymous", max_length=64)):
    limit(auth_requests, f"ip:{client_ip(request)}")
    auth_requests.hit(f"ip:{client_ip(request)}")
    email = body.email.lower()
    if body.password.lower() in email or len(set(body.password)) < 4:
        raise HTTPException(422, "Pick a stronger password: at least 8 characters and not based on your email.")
    if db.scalars(select(User).where(User.email == email)).first():
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    send_verification(db, user)
    return signed_in(db, user, response, request, x_client_id)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db),
          x_client_id: str = Header(default="anonymous", max_length=64)):
    email = body.email.lower()
    ip_key, email_key = f"ip:{client_ip(request)}", f"email:{email}"
    limit(failed_logins, email_key)
    limit(failed_logins, ip_key)
    user = db.scalars(select(User).where(User.email == email)).first()
    if not verify_password(body.password, user.password_hash if user else None):
        failed_logins.hit(email_key)
        failed_logins.hit(ip_key)
        if user and not user.password_hash:
            raise HTTPException(401, "This account uses Google sign-in. Continue with Google, or reset your password to add one.")
        raise HTTPException(401, "Incorrect email or password.")
    failed_logins.reset(email_key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    return signed_in(db, user, response, request, x_client_id)


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db),
            aires_refresh: str | None = Cookie(default=None)):
    if not aires_refresh:
        raise HTTPException(401, "Not signed in.")
    session = db.scalars(select(AuthSession).where(AuthSession.token_hash == token_hash(aires_refresh))).first()
    if not session or aware(session.expires_at) < now():
        clear_refresh_cookie(response)
        raise HTTPException(401, "Your session expired. Please sign in again.")
    if session.revoked_at:
        replacement = db.get(AuthSession, session.replaced_by) if session.replaced_by else None
        if replacement and not replacement.revoked_at and now() - aware(session.revoked_at) <= ROTATION_GRACE:
            # A parallel request already rotated this token; its response carries the new cookie
            return {"accessToken": create_access_token(session.user_id), "user": user_out(db.get(User, session.user_id))}
        # An old token came back: someone may have copied it. End every session from that login.
        db.execute(update(AuthSession).where(AuthSession.family == session.family, AuthSession.revoked_at.is_(None))
                   .values(revoked_at=now()))
        db.commit()
        clear_refresh_cookie(response)
        raise HTTPException(401, "Please sign in again.")
    user = db.get(User, session.user_id)
    access, replacement = start_session(db, user, response, request.headers.get("user-agent", ""), family=session.family)
    session.revoked_at = now()
    session.replaced_by = replacement.id
    db.commit()
    return {"accessToken": access, "user": user_out(user)}


@router.post("/logout")
def logout(response: Response, db: Session = Depends(get_db), aires_refresh: str | None = Cookie(default=None)):
    if aires_refresh:
        session = db.scalars(select(AuthSession).where(AuthSession.token_hash == token_hash(aires_refresh))).first()
        if session:
            db.execute(update(AuthSession).where(AuthSession.family == session.family, AuthSession.revoked_at.is_(None))
                       .values(revoked_at=now()))
            db.commit()
    clear_refresh_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(viewer: Viewer = Depends(require_user)):
    return user_out(viewer.user)


# ---------- email verification ----------

class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


@router.post("/verify-email")
def verify_email(body: TokenIn, db: Session = Depends(get_db)):
    user = use_email_token(db, body.token, "verify")
    user.email_verified = True
    db.commit()
    return {"ok": True, "user": user_out(user)}


@router.post("/resend-verification")
def resend_verification(request: Request, viewer: Viewer = Depends(require_user), db: Session = Depends(get_db)):
    if viewer.user.email_verified:
        return {"ok": True}
    key = f"resend:{viewer.user.id}"
    limit(auth_requests, key)
    auth_requests.hit(key)
    send_verification(db, viewer.user)
    db.commit()
    return {"ok": True}


# ---------- password reset ----------

class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=128)


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    limit(auth_requests, f"ip:{client_ip(request)}")
    auth_requests.hit(f"ip:{client_ip(request)}")
    user = db.scalars(select(User).where(User.email == body.email.lower())).first()
    if user:
        token = issue_email_token(db, user, "reset", timedelta(hours=1))
        db.commit()
        link = f"{get_settings().frontend_url}/reset-password?token={token}"
        send_email(user.email, "Reset your password",
                   f"Someone asked to reset the password for this account.\n\nSet a new one here:\n{link}\n\n"
                   "The link expires in 1 hour. If this wasn't you, ignore this email; your password hasn't changed.")
    # Same answer either way, so this can't be used to find out who has an account
    return {"ok": True}


@router.post("/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    user = use_email_token(db, body.token, "reset")
    if body.password.lower() in user.email or len(set(body.password)) < 4:
        raise HTTPException(422, "Pick a stronger password: at least 8 characters and not based on your email.")
    user.password_hash = hash_password(body.password)
    user.email_verified = True  # they proved they can read this inbox
    revoke_all(db, user.id)  # sign out every device
    db.commit()
    failed_logins.reset(f"email:{user.email}")
    return {"ok": True}


# ---------- Google ----------

def _callback_url() -> str:
    return f"{get_settings().api_url}/api/auth/google/callback"


def _safe_next(path: str) -> str:
    # Only same-app paths, never another site
    return path if path.startswith("/") and not path.startswith("//") else "/"


@router.get("/google/start")
def google_start(next: str = "/", client_id: str = ""):
    s = get_settings()
    if not s.google_enabled:
        raise HTTPException(404, "Google sign-in isn't configured.")
    state, verifier = new_token(), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {"client_id": s.google_client_id, "redirect_uri": _callback_url(), "response_type": "code",
              "scope": "openid email profile", "state": state, "code_challenge": challenge,
              "code_challenge_method": "S256", "prompt": "select_account"}
    response = RedirectResponse(f"{GOOGLE_AUTH}?{urlencode(params)}")
    # Remember state, PKCE verifier and where to go after, in a short-lived signed cookie
    flow = jwt.encode({"state": state, "verifier": verifier, "next": _safe_next(next), "cid": client_id[:64],
                       "exp": now() + timedelta(minutes=10)}, s.signing_secret, algorithm="HS256")
    response.set_cookie(OAUTH_COOKIE, flow, max_age=600, httponly=True, secure=s.cookie_secure, samesite="lax",
                        path="/api/auth/google")
    return response


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = "",
                    db: Session = Depends(get_db), aires_oauth: str | None = Cookie(default=None)):
    s = get_settings()

    def fail(message: str) -> RedirectResponse:
        r = RedirectResponse(f"{s.frontend_url}/login?{urlencode({'error': message})}")
        r.delete_cookie(OAUTH_COOKIE, path="/api/auth/google")
        return r

    if error:
        return fail("Google sign-in was cancelled.")
    try:
        flow = jwt.decode(aires_oauth or "", s.signing_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return fail("Sign-in took too long. Please try again.")
    if not code or not secrets.compare_digest(state, flow["state"]):
        return fail("Sign-in couldn't be verified. Please try again.")

    try:
        token_res = httpx.post(GOOGLE_TOKEN, timeout=15, data={
            "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "redirect_uri": _callback_url(), "grant_type": "authorization_code", "code_verifier": flow["verifier"]})
        token_res.raise_for_status()
        id_token = token_res.json()["id_token"]
        key = _google_keys.get_signing_key_from_jwt(id_token)
        claims = jwt.decode(id_token, key.key, algorithms=["RS256"], audience=s.google_client_id,
                            issuer=["https://accounts.google.com", "accounts.google.com"])
    except (httpx.HTTPError, KeyError, jwt.PyJWTError):
        return fail("Google sign-in failed. Please try again.")
    if not claims.get("email_verified"):
        return fail("Your Google email isn't verified.")

    email, sub = claims["email"].lower(), claims["sub"]
    user = db.scalars(select(User).where(User.google_sub == sub)).first()
    if not user:
        user = db.scalars(select(User).where(User.email == email)).first()
        if user:
            # Same verified email: link Google to the existing account
            user.google_sub = sub
            user.email_verified = True
        else:
            user = User(email=email, name=claims.get("name", "")[:120], google_sub=sub, email_verified=True)
            db.add(user)
            db.flush()

    response = RedirectResponse(f"{s.frontend_url}/auth/callback?{urlencode({'next': flow['next']})}")
    response.delete_cookie(OAUTH_COOKIE, path="/api/auth/google")
    claim_anonymous(db, user.id, flow.get("cid", ""))
    start_session(db, user, response, request.headers.get("user-agent", ""))
    db.commit()
    return response
