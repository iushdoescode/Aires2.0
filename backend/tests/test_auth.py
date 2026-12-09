import io
import uuid
from datetime import timedelta

from docx import Document

from app.db import SessionLocal
from app.models import AuthSession
from app.routers.auth import REFRESH_COOKIE
from conftest import link_token

PASSWORD = "correct-horse-battery"


def unique_email() -> str:
    return f"user-{uuid.uuid4().hex[:8]}@example.com"


def signup(client, email=None, password=PASSWORD, client_id="browser-1"):
    email = email or unique_email()
    r = client.post("/api/auth/signup", json={"email": email, "password": password, "name": "Test"},
                    headers={"X-Client-Id": client_id})
    return email, r


def bearer(token: str, client_id: str = "browser-1") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Client-Id": client_id}


def upload(client, headers) -> str:
    d = Document()
    for line in ["Test Person - Software Engineer", "Experience: Acme Corp, 2022-2025",
                 "Built internal tools in Python.", "Helped with the database migration.", "Skills: Python, SQL"]:
        d.add_paragraph(line)
    b = io.BytesIO()
    d.save(b)
    r = client.post("/api/resume", files={"file": ("cv.docx", b.getvalue())}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- sign-up and sign-in ----------

def test_signup_signs_in_and_sends_verification(client, outbox):
    email, r = signup(client)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == email and body["user"]["emailVerified"] is False
    assert REFRESH_COOKIE in r.cookies
    assert outbox[-1]["to"] == email and "verify-email?token=" in outbox[-1]["text"]
    me = client.get("/api/auth/me", headers=bearer(body["accessToken"]))
    assert me.json()["email"] == email


def test_email_is_case_insensitive_and_unique(client):
    email, _ = signup(client)
    _, again = signup(client, email=email.upper())
    assert again.status_code == 409


def test_weak_password_rejected(client):
    _, r = signup(client, password="short")
    assert r.status_code == 422
    _, r = signup(client, password="aaaaaaaa")
    assert r.status_code == 422


def test_password_is_hashed_not_stored(client):
    email, _ = signup(client)
    from app.models import User
    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).one()
        assert PASSWORD not in user.password_hash and user.password_hash.startswith("$argon2id$")


def test_login_wrong_password_and_rate_limit(client):
    email, _ = signup(client)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": email, "password": "wrong-password"}).status_code == 401
    # Even the right password is refused while the account is cooling down
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_unknown_email_gets_same_error(client):
    r = client.post("/api/auth/login", json={"email": unique_email(), "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password."


# ---------- tokens ----------

def test_invalid_access_token_is_401(client):
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_refresh_rotates_token(client):
    _, r = signup(client)
    old = r.cookies[REFRESH_COOKIE]
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 200 and r2.json()["accessToken"]
    assert r2.cookies[REFRESH_COOKIE] != old


def test_reused_refresh_token_revokes_the_login(client):
    _, r = signup(client)
    stolen = r.cookies[REFRESH_COOKIE]
    assert client.post("/api/auth/refresh").status_code == 200  # legit rotation
    # Pretend the rotation happened a while ago, past the grace window for parallel requests
    with SessionLocal() as db:
        from app.security import now, token_hash
        old = db.query(AuthSession).filter_by(token_hash=token_hash(stolen)).one()
        old.revoked_at = now() - timedelta(minutes=5)
        db.commit()
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE, stolen)
    assert client.post("/api/auth/refresh").status_code == 401
    # The legitimate (newer) token from that login is dead too
    with SessionLocal() as db:
        family = db.query(AuthSession).filter_by(token_hash=token_hash(stolen)).one().family
        assert all(s.revoked_at for s in db.query(AuthSession).filter_by(family=family))


def test_parallel_refresh_inside_grace_is_allowed(client):
    _, r = signup(client)
    token = r.cookies[REFRESH_COOKIE]
    assert client.post("/api/auth/refresh").status_code == 200
    client.cookies.clear()
    client.cookies.set(REFRESH_COOKIE, token)
    assert client.post("/api/auth/refresh").status_code == 200


def test_logout_ends_session(client):
    signup(client)
    assert client.post("/api/auth/logout").status_code == 200
    assert client.post("/api/auth/refresh").status_code == 401


# ---------- email verification and reset ----------

def test_verify_email_link_is_single_use(client, outbox):
    signup(client)
    token = link_token(outbox[-1])
    r = client.post("/api/auth/verify-email", json={"token": token})
    assert r.status_code == 200 and r.json()["user"]["emailVerified"] is True
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 400


def test_forgot_password_does_not_reveal_accounts(client, outbox):
    before = len(outbox)
    assert client.post("/api/auth/forgot-password", json={"email": unique_email()}).json() == {"ok": True}
    assert len(outbox) == before


def test_reset_password_changes_password_and_signs_out_everywhere(client, outbox):
    email, _ = signup(client)
    client.post("/api/auth/forgot-password", json={"email": email})
    token = link_token(outbox[-1])
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "a-brand-new-pass"}).status_code == 200
    old_cookie = client.cookies.get(REFRESH_COOKIE)
    assert client.post("/api/auth/refresh").status_code == 401  # old session revoked, no grace period
    assert old_cookie
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "a-brand-new-pass"}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "another-new-pass"}).status_code == 400


# ---------- access rules ----------

def test_visitors_can_roast_but_not_improve_or_interview(client):
    anon = {"X-Client-Id": "visitor-browser"}
    rid = upload(client, anon)
    assert client.get(f"/api/resume/{rid}/roast?heat=mild", headers=anon).status_code == 200
    assert client.get(f"/api/resume/{rid}/improve", headers=anon).status_code == 401
    assert client.post(f"/api/resume/{rid}/interview", json={"role": "Engineer"}, headers=anon).status_code == 401
    assert client.get("/api/history", headers=anon).status_code == 401


def test_signing_up_claims_anonymous_uploads(client):
    rid = upload(client, {"X-Client-Id": "claim-browser"})
    _, r = signup(client, client_id="claim-browser")
    headers = bearer(r.json()["accessToken"], "some-other-browser")
    # Now owned by the account, so it works from any browser once signed in
    assert client.get(f"/api/resume/{rid}/improve", headers=headers).status_code == 200


def test_users_cannot_see_each_others_resumes(client):
    _, a = signup(client, client_id="browser-a")
    rid = upload(client, bearer(a.json()["accessToken"], "browser-a"))
    _, b = signup(client, client_id="browser-b")
    assert client.get(f"/api/resume/{rid}/improve", headers=bearer(b.json()["accessToken"], "browser-b")).status_code == 404
    # Nor can an anonymous visitor reusing the same browser id
    assert client.get(f"/api/resume/{rid}/roast", headers={"X-Client-Id": "browser-a"}).status_code == 404


def test_interview_needs_verified_email(client, outbox):
    _, r = signup(client)
    headers = bearer(r.json()["accessToken"])
    rid = upload(client, headers)
    body = {"role": "Engineer", "minutes": 15, "difficulty": "realistic"}
    assert client.post(f"/api/resume/{rid}/interview", json=body, headers=headers).status_code == 403
    client.post("/api/auth/verify-email", json={"token": link_token(outbox[-1])})
    assert client.post(f"/api/resume/{rid}/interview", json=body, headers=headers).status_code == 200


# ---------- separation between accounts ----------

def test_history_and_resume_lists_are_per_account(client, outbox):
    _, a = signup(client, client_id="sep-a")
    ha = bearer(a.json()["accessToken"], "sep-a")
    rid = upload(client, ha)
    client.get(f"/api/resume/{rid}/roast?heat=mild", headers=ha)
    _, b = signup(client, client_id="sep-b")
    hb = bearer(b.json()["accessToken"], "sep-b")

    assert [r["id"] for r in client.get("/api/resumes", headers=ha).json()] == [rid]
    assert client.get("/api/resumes", headers=hb).json() == []
    assert len(client.get("/api/history", headers=ha).json()) == 1
    assert client.get("/api/history", headers=hb).json() == []
    # B clearing their history leaves A's alone
    client.delete("/api/history", headers=hb)
    assert len(client.get("/api/history", headers=ha).json()) == 1


def test_other_accounts_cannot_touch_documents_pdfs_or_interviews(client, outbox):
    _, a = signup(client, client_id="own-a")
    ha = bearer(a.json()["accessToken"], "own-a")
    client.post("/api/auth/verify-email", json={"token": link_token(outbox[-1])})
    rid = upload(client, ha)
    iid = client.get(f"/api/resume/{rid}/improve", headers=ha).json()["improvementId"]
    interview = client.post(f"/api/resume/{rid}/interview", json={"role": "Engineer", "minutes": 15}, headers=ha).json()["interviewId"]

    _, b = signup(client, client_id="own-b")
    hb = bearer(b.json()["accessToken"], "own-b")
    client.post("/api/auth/verify-email", json={"token": link_token(outbox[-1])})
    assert client.get(f"/api/improvements/{iid}/document", headers=hb).status_code == 404
    assert client.put(f"/api/improvements/{iid}/document", json={"document": {"sections": []}}, headers=hb).status_code == 404
    assert client.put(f"/api/improvements/{iid}/decisions", json={"decisions": {}}, headers=hb).status_code == 404
    assert client.get(f"/api/improvements/{iid}/pdf", headers=hb).status_code == 404
    assert client.post(f"/api/interviews/{interview}/score", json={"transcript": []}, headers=hb).status_code == 404
