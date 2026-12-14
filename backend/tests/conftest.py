"""Run the API against a throwaway SQLite database with mock AI, local storage and captured emails."""
import os
import re
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="aires-test-")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{Path(_tmp, 'test.db').as_posix()}",
    "STORAGE_BACKEND": "local",
    "LOCAL_UPLOAD_DIR": str(Path(_tmp, "uploads")),
    "GROQ_API_KEY": "", "ANTHROPIC_API_KEY": "", "VOYAGE_API_KEY": "",  # mock AI, local embeddings
    "LIVEKIT_URL": "", "SMTP_HOST": "", "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "",
    "JWT_SECRET": "test-secret-0123456789-0123456789-0123456789",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import security  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import auth as auth_router  # noqa: E402


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    def capture(to, subject, text):
        sent.append({"to": to, "subject": subject, "text": text})

    monkeypatch.setattr(auth_router, "send_email", capture)
    return sent


@pytest.fixture
def client(outbox):
    for limiter in (security.failed_logins, security.auth_requests):
        limiter.hits.clear()
    with TestClient(app) as c:
        yield c


def link_token(email: dict) -> str:
    return re.search(r"token=([\w-]+)", email["text"]).group(1)
