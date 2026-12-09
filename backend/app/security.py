"""Password hashing, access tokens, opaque refresh/email tokens, login rate limiting and email."""
import hashlib
import logging
import secrets
import smtplib
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .config import get_settings

log = logging.getLogger("aires.auth")
_hasher = PasswordHasher()  # Argon2id with the library's recommended parameters

# A real hash to check against when the email doesn't exist, so the response time
# doesn't reveal which emails have accounts
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def now() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; everything is stored in UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------- Passwords ----------

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


# ---------- Access tokens (short-lived JWT, kept in browser memory) ----------

ALGORITHM = "HS256"


def create_access_token(user_id: str) -> str:
    s = get_settings()
    issued = now()
    payload = {"sub": user_id, "iat": issued, "exp": issued + timedelta(minutes=s.access_token_minutes), "typ": "access"}
    return jwt.encode(payload, s.signing_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> str | None:
    """Return the user id, or None if the token is invalid or expired."""
    try:
        payload = jwt.decode(token, get_settings().signing_secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
    return payload["sub"] if payload.get("typ") == "access" else None


# ---------- Opaque tokens (refresh cookie, email links) ----------

def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    # The tokens are long and random, so a fast hash is enough; it stops a database leak from exposing live tokens
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- Rate limiting (per process; use Redis when running several servers) ----------

class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def _trim(self, key: str) -> deque:
        q = self.hits[key]
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> int:
        """Seconds until the key may try again, or 0."""
        with self.lock:
            q = self._trim(key)
            return int(q[0] + self.window - time.monotonic()) + 1 if len(q) >= self.limit else 0

    def hit(self, key: str) -> None:
        with self.lock:
            self._trim(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        with self.lock:
            self.hits.pop(key, None)


failed_logins = RateLimiter(limit=5, window_seconds=15 * 60)  # per email and per IP
auth_requests = RateLimiter(limit=20, window_seconds=15 * 60)  # signups, resets, resends per IP


# ---------- Email ----------

def send_email(to: str, subject: str, text: str) -> None:
    s = get_settings()
    if not s.smtp_host:
        # Development: no mail server, so print the message (it holds the link to click)
        log.warning("Email to %s (SMTP not configured)\nSubject: %s\n%s", to, subject, text)
        print(f"\n=== EMAIL to {to} ===\n{subject}\n\n{text}\n=====================\n", flush=True)
        return
    msg = EmailMessage()
    msg["From"] = s.mail_from or s.smtp_user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)

    def deliver():
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
        except Exception:  # noqa: BLE001  (never fail a request because email is down)
            log.exception("Couldn't send email to %s", to)

    threading.Thread(target=deliver, daemon=True).start()
