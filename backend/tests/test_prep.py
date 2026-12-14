"""Interview prep: chunking, scheduling, the URL guard, the Voyage client and the endpoints end to end
(mock LLM and the local embedding stand-in, so no keys are needed)."""
import pymupdf
import pytest

from app import embeddings, jd_fetch
from app.config import get_settings
from app.embeddings import cosine, embed
from app.prep import _schedule, chunk_text
from test_auth import bearer, signup, upload

JD_BACKEND = """Backend Engineer, Payments
About the role: you will build and run the services that move money for millions of users.
Requirements:
- 3+ years of experience with Python and FastAPI
- Strong SQL and PostgreSQL skills, including query tuning
- Experience with Docker and Kubernetes in production
- Familiarity with Kafka or another message queue
Nice to have: AWS, Terraform, Redis."""

JD_PLATFORM = """Platform Engineer
We need someone who must be strong in Kubernetes and Docker, and has experience with AWS.
Requirements: Python scripting, Terraform, CI/CD pipelines, Linux.
You will design reliable systems and mentor others. Bonus: Go, Kafka."""


# ---------- pieces ----------

def test_chunk_text_keeps_lines_and_size():
    text = "\n".join(f"Line {i} " + "word " * 20 for i in range(30))
    chunks = chunk_text(text, size=300)
    assert len(chunks) > 3
    assert all(len(c) <= 450 for c in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == text.replace("\n", "").replace(" ", "")


def test_chunk_text_splits_one_huge_line():
    chunks = chunk_text("This is a sentence. " * 200, size=300)
    assert len(chunks) > 5 and all(len(c) <= 450 for c in chunks)


def test_local_embeddings_rank_related_text_higher():
    q, near, far = embed(["Kubernetes deployments"], "query")[0], *embed(["Ran Kubernetes deployments for 40 services", "Wrote the quarterly marketing newsletter"], "document")
    assert cosine(q, near) > cosine(q, far)
    assert abs(cosine(near, near) - 1) < 1e-6


def test_schedule_fits_the_time_budget():
    skills = [{"name": f"S{i}", "priority": 1 / (i + 1), "level": 0} for i in range(20)]
    topics, schedule = _schedule(skills, days=10, hours_per_day=2)
    assert len(schedule) == 10 and schedule[-1].get("review")
    for d in schedule:
        assert sum(h for _, h in d["topics"]) <= 2 + 1e-6
    assert abs(sum(t["hours"] for t in topics) - 18) <= 1.5  # 9 study days x 2 h, give or take rounding
    assert topics[0]["hours"] >= topics[-1]["hours"]  # higher priority gets more time

    topics, schedule = _schedule(skills, days=1, hours_per_day=1)
    assert len(schedule) == 1 and sum(h for _, h in schedule[0]["topics"]) <= 1 + 1e-6


@pytest.mark.parametrize("url", ["http://127.0.0.1/job", "http://localhost:8000/x", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data",
                                 "file:///etc/passwd", "ftp://example.com/x"])
def test_url_guard_blocks_private_and_non_http(url):
    with pytest.raises(jd_fetch.FetchError):
        jd_fetch._check_public(url)


def test_job_post_from_json_ld():
    page = """<html><head><title>Jobs</title><script type="application/ld+json">
    {"@context": "https://schema.org", "@type": "JobPosting", "title": "ML Engineer",
     "hiringOrganization": {"@type": "Organization", "name": "Acme"},
     "description": "&lt;p&gt;Build RAG systems with Python.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Embeddings and vector search&lt;/li&gt;&lt;/ul&gt;"}
    </script></head><body><div id="root"></div></body></html>"""
    title, text = jd_fetch._from_json_ld(page)
    assert title == "ML Engineer at Acme"
    assert "Build RAG systems with Python." in text and "- Embeddings and vector search" in text


def test_voyage_client_batches_retries_and_orders(monkeypatch):
    monkeypatch.setattr(get_settings(), "voyage_api_key", "test-key")
    monkeypatch.setattr(embeddings.time, "sleep", lambda s: None)
    calls = []

    class Res:
        def __init__(self, status, data=None):
            self.status_code, self._data, self.text = status, data, ""

        def json(self):
            return self._data

    def fake_post(url, headers, json, timeout):
        calls.append(json)
        if len(calls) == 1:
            return Res(429)
        n = len(json["input"])
        # Returned out of order on purpose: the client must sort by index
        return Res(200, {"data": [{"index": i, "embedding": [float(i + 1), 0.0]} for i in reversed(range(n))]})

    monkeypatch.setattr(embeddings.httpx, "post", fake_post)
    vecs = embed(["a", "b", "c"], "document")
    assert len(calls) == 2 and calls[1]["input_type"] == "document" and calls[1]["model"] == "voyage-4-lite"
    assert calls[1]["output_dimension"] == 512
    assert [v[0] for v in vecs] == [1.0, 1.0, 1.0]  # unit length, in input order


# ---------- endpoints ----------

def _user(client, cid="prep-browser"):
    _, r = signup(client, client_id=cid)
    h = bearer(r.json()["accessToken"], cid)
    return h, upload(client, h)


def test_prep_end_to_end(client):
    h, resume_id = _user(client)
    r = client.post("/api/prep", headers=h, json={"resumeId": resume_id, "role": "Backend Engineer",
                                                    "jobTexts": [JD_BACKEND, JD_PLATFORM], "days": 7, "hoursPerDay": 2})
    assert r.status_code == 200, r.text
    prep_id = r.json()["id"]

    # TestClient runs background tasks before returning, so the prep is already built
    r = client.get(f"/api/prep/{prep_id}", headers=h)
    body = r.json()
    assert body["status"] == "done", body
    res = body["result"]
    names = {s["name"] for s in res["skills"]}
    assert {"Python", "Kubernetes", "Docker"} <= names
    k8s = next(s for s in res["skills"] if s["name"] == "Kubernetes")
    assert k8s["jobs"] == 2 and k8s["level"] == 0  # not on the resume
    assert next(s for s in res["skills"] if s["name"] == "Python")["level"] > 0  # on the resume
    assert len(res["plan"]["days"]) == 7
    assert res["questions"] and all(sec["items"] for sec in res["questions"])
    cited = [src for sec in res["questions"] for q in sec["items"] for src in q["sources"]]
    assert any(c["kind"] == "jd" for c in cited) and any(c["kind"] == "resume" for c in cited)
    assert res["engine"] == {"llm": "mock", "embeddings": "local"}

    plan = client.get(f"/api/prep/{prep_id}/study-plan.pdf", headers=h)
    assert plan.status_code == 200 and plan.content.startswith(b"%PDF")
    assert "study plan.pdf" in plan.headers["content-disposition"]
    text = " ".join(p.get_text() for p in pymupdf.open(stream=plan.content, filetype="pdf"))
    assert "Day 1" in text and "Kubernetes" in text

    qs = client.get(f"/api/prep/{prep_id}/questions.pdf", headers=h)
    text = " ".join(p.get_text() for p in pymupdf.open(stream=qs.content, filetype="pdf"))
    assert "Question bank" in text and "Why they ask" in text

    assert any(p["id"] == prep_id for p in client.get("/api/prep", headers=h).json())

    # Someone else can't see it
    other, _ = _user(client, "other-browser")
    assert client.get(f"/api/prep/{prep_id}", headers=other).status_code == 404
    assert client.get(f"/api/prep/{prep_id}/questions.pdf", headers=other).status_code == 404

    assert client.delete(f"/api/prep/{prep_id}", headers=h).json() == {"ok": True}
    assert client.get(f"/api/prep/{prep_id}", headers=h).status_code == 404


def test_prep_validation(client):
    h, resume_id = _user(client)
    base = {"resumeId": resume_id, "role": "Backend Engineer", "days": 7, "hoursPerDay": 2}
    assert client.post("/api/prep", headers=h, json=base).status_code == 400  # no job posts
    assert client.post("/api/prep", headers=h, json={**base, "jobTexts": ["too short"]}).status_code == 422
    assert client.post("/api/prep", headers=h, json={**base, "jobUrls": ["not a link"]}).status_code == 422
    assert client.post("/api/prep", headers=h, json={**base, "jobTexts": [JD_BACKEND], "days": 0}).status_code == 422
    assert client.post("/api/prep", json={**base, "jobTexts": [JD_BACKEND]}).status_code == 401


def test_unreadable_links_fail_with_a_clear_message(client):
    h, resume_id = _user(client)
    r = client.post("/api/prep", headers=h, json={"resumeId": resume_id, "role": "Backend Engineer",
                                                    "jobUrls": ["http://127.0.0.1:9/job"], "days": 3, "hoursPerDay": 1})
    body = client.get(f"/api/prep/{r.json()['id']}", headers=h).json()
    assert body["status"] == "failed" and "Paste the job descriptions" in body["error"]


def test_malformed_json_is_retried_at_once(monkeypatch):
    from app import prep
    from app.llm import LLMError

    calls, slept = [], []
    def fake(system, user, temperature, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise LLMError('Groq error 400: {"code":"json_validate_failed"}')
        return {"ok": True}

    monkeypatch.setattr(prep, "complete_json", fake)
    monkeypatch.setattr(prep.time, "sleep", slept.append)
    assert prep._ask("s", "u") == {"ok": True}
    assert len(calls) == 3 and slept == []  # no waiting for a random bad reply

    monkeypatch.setattr(prep, "complete_json", lambda *a, **k: (_ for _ in ()).throw(LLMError("Groq error 429: slow down", retryable=False)))
    with pytest.raises(prep.PrepFailed):
        prep._ask("s", "u")
    assert slept == list(prep.LLM_BACKOFF)  # rate limits back off


def test_quote_is_the_relevant_line():
    from app.prep import best_lines
    passage = "Backend Developer at Shipwise\nWhat you'll do: build APIs\n- PostgreSQL data modelling and migrations\n- Docker and CI/CD pipelines"
    assert best_lines(passage, "How do you plan PostgreSQL migrations without downtime?") == "PostgreSQL data modelling and migrations"


def test_bare_array_reply_is_accepted(monkeypatch):
    from app import prep
    monkeypatch.setattr(prep, "complete_json", lambda *a, **k: [{"day": 1}])
    assert prep._ask("s", "u", key="days") == {"days": [{"day": 1}]}


def test_unrelated_passage_is_not_quoted():
    from app.prep import best_lines
    assert best_lines("sam@example.com | Springfield", "Explain Kafka consumer groups") == ""


@pytest.mark.parametrize("url,site", [("https://www.linkedin.com/jobs/view/4479117360/", "LinkedIn"),
                                       ("https://in.indeed.com/viewjob?jk=abc", "Indeed"),
                                       ("https://www.naukri.com/job-listings-ai-engineer", "Naukri"),
                                       ("https://boards.greenhouse.io/acme/jobs/123", None)])
def test_blocked_job_boards_are_recognised(url, site):
    assert jd_fetch.blocked_site(url) == site


def test_linkedin_link_is_refused_up_front(client):
    h, resume_id = _user(client)
    r = client.post("/api/prep", headers=h, json={"resumeId": resume_id, "role": "AI Engineer", "days": 7, "hoursPerDay": 2,
                                                    "jobUrls": ["https://www.linkedin.com/jobs/view/4479117360/"]})
    assert r.status_code == 422 and "LinkedIn blocks automatic reading" in r.text


def test_coverage_requests_stay_under_the_token_budget():
    from types import SimpleNamespace
    from app import prep
    chunks = [SimpleNamespace(id=f"c{i}", text="x" * 650) for i in range(7)]  # a 7-passage resume
    skills = [{"name": f"S{i}"} for i in range(30)]
    per_skill = {s["name"]: [(chunks[(i + k) % 7], 0.5) for k in range(3)] for i, s in enumerate(skills)}
    batches = prep._coverage_batches(skills, per_skill)
    assert sum(len(b) for b in batches) == 30
    for b in batches:
        distinct = {c.id: c for s in b for c, _ in per_skill[s["name"]]}
        assert sum(len(c.text) for c in distinct.values()) <= prep.PROMPT_CHAR_BUDGET


def test_too_large_fails_fast_without_leaking_details(monkeypatch):
    from app import prep
    from app.llm import LLMError
    slept = []
    monkeypatch.setattr(prep.time, "sleep", slept.append)
    monkeypatch.setattr(prep, "complete_json", lambda *a, **k: (_ for _ in ()).throw(
        LLMError("Groq error 413: Request too large in organization `org_secret`", retryable=True)))
    with pytest.raises(prep.PrepFailed) as e:
        prep._ask("s", "u")
    assert slept == [] and "org_secret" not in str(e.value)
