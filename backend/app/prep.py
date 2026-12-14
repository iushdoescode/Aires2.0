"""Interview prep: job posts + resume -> skill map, study plan and question bank, using RAG.

Pipeline (runs in the background, progress saved on the PrepPlan row):
1. Read job posts (pasted text, or fetched from a URL).
2. Index: split posts and resume into passages, embed them (Voyage), store the vectors.
3. Pull each post's requirements out with the LLM; merge synonyms into one skill list and count
   how many posts ask for each skill.
4. For each skill, retrieve the closest resume passages and have the LLM rate how well the resume
   covers it. Demand x gap = priority.
5. Study plan: hours split by priority across the timeframe; a few days at a time, the LLM writes daily
   tasks grounded in the job-post passages retrieved for those topics.
6. Question bank: per skill, retrieve job-post and resume passages and generate questions that
   cite them; plus a section on the resume itself.
"""
import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .embeddings import EmbeddingError, cosine, embed, embeddings_configured
from .jd_fetch import FetchError, fetch_job_post
from .llm import LLMError, complete_json, llm_configured
from .models import PrepChunk, PrepPlan, PrepSource, Resume
from .prompts import plain_text

log = logging.getLogger("aires.prep")

MAX_JOBS = 12
MIN_JD_CHARS = 200
JD_CHARS_FOR_LLM = 12000
CHUNK_CHARS = 700
MAX_SKILLS = 30
MAX_QUESTION_TOPICS = 10
STALE_AFTER = timedelta(minutes=20)
LLM_BACKOFF = (5, 15, 30, 45)
JSON_RETRIES = 4
# Groq's free tier allows 8,000 tokens per minute and rejects any single request above it (HTTP 413).
# ~4 characters per token: keep each prompt's passages to ~3,500 tokens, leaving room for the reply.
PROMPT_CHAR_BUDGET = 14000
PLAN_BATCH_DAYS = 3  # shorter JSON per call = fewer malformed replies


# ---------- small helpers ----------

class PrepFailed(RuntimeError):
    pass


def _ask(system: str, user: str, temperature: float = 0.3, key: str = "") -> dict:
    """complete_json with patient retries: this runs in the background, so waiting out a rate limit
    beats failing the whole prep. Malformed JSON (gpt-oss occasionally drops a brace in long arrays,
    which Groq rejects as json_validate_failed) is retried at once; it's random, not load-related."""
    bad_json = 0
    waits = iter(LLM_BACKOFF)
    while True:
        try:
            out = complete_json(system, user, temperature=temperature, timeout=90)
            if isinstance(out, dict):
                return out
            if key and isinstance(out, list):  # a bare array instead of {"key": [...]}: same content
                return {key: out}
            raise LLMError("Expected a JSON object.")
        except LLMError as e:
            if ("json_validate_failed" in str(e) or "invalid JSON" in str(e) or "JSON object" in str(e)) and bad_json < JSON_RETRIES:
                bad_json += 1
                continue
            log.warning("LLM call failed: %s", str(e)[:500])
            if " 413" in str(e):  # one request over the per-minute token allowance: retrying can't help
                raise PrepFailed("A request was too large for the AI service's free tier. Try fewer or shorter job posts.") from e
            wait = next(waits, None)
            if wait is None:
                # Raw provider errors can include account details: keep them in the log, not on screen
                raise PrepFailed("The AI service is busy or rate-limited right now. Try again in a few minutes.") from e
            time.sleep(wait)


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Split on lines into passages of about `size` characters, never cutting a line."""
    chunks, current = [], ""
    for line in (l.strip() for l in text.splitlines()):
        if not line:
            continue
        while len(line) > size * 1.5:  # one huge line (text pasted without breaks)
            cut = line.rfind(". ", 0, size)
            cut = cut + 1 if cut > size // 3 else size
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:cut].strip())
            line = line[cut:].strip()
        if current and len(current) + len(line) + 1 > size:
            chunks.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


@dataclass
class Passage:
    label: str  # "J3" or "R2", as shown to the LLM
    source_label: str
    kind: str
    text: str
    score: float


class Index:
    """The prep's passages and vectors, searched in memory (a prep has at most a few hundred)."""

    def __init__(self, chunks: list[PrepChunk], labels: dict[str, str]):
        self.chunks = chunks
        self.labels = labels  # source id -> human label

    def search(self, query_vec: list[float], kind: str, k: int) -> list[tuple[PrepChunk, float]]:
        scored = [(c, cosine(query_vec, c.embedding)) for c in self.chunks if c.kind == kind]
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]

    def passages(self, query_vec: list[float], jd_k: int, resume_k: int) -> list[Passage]:
        out = []
        for kind, k, prefix in (("jd", jd_k, "J"), ("resume", resume_k, "R")):
            for i, (c, score) in enumerate(self.search(query_vec, kind, k), 1):
                out.append(Passage(f"{prefix}{i}", self.labels.get(c.source_id, ""), kind, c.text, score))
        return out


def _format_passages(passages: list[Passage]) -> str:
    return "\n\n".join(f"[{p.label}] ({p.source_label})\n{p.text}" for p in passages) or "(none)"


_STOP = set("a an and are as at be by for from has have in is it of on or that the this to with you your we our will can how what why when which would".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9+#]+", text.lower()) if w not in _STOP and len(w) > 1}


def best_lines(passage: str, about: str, limit: int = 2) -> str:
    """The line(s) of a passage that share the most words with the question: what to quote."""
    lines = [l.strip(" -•\t") for l in passage.splitlines() if l.strip(" -•\t")]
    want = _words(about)
    ranked = sorted(range(len(lines)), key=lambda i: len(_words(lines[i]) & want), reverse=True)
    top = len(_words(lines[ranked[0]]) & want) if ranked else 0
    if not top:
        return ""  # nothing in this passage relates to the question: not worth quoting
    # A second line only when it's nearly as relevant as the best one
    keep = sorted(i for i in ranked[:limit] if len(_words(lines[i]) & want) >= top * 0.6)
    return " … ".join(lines[i] for i in keep)[:260]


def _cite(labels: list, passages: list[Passage], about: str) -> list[dict]:
    by_label = {p.label: p for p in passages}
    out = []
    for label in labels or []:
        p = by_label.get(str(label).strip("[] "))
        if not p:
            continue
        quote = best_lines(p.text, about)
        if quote and not any(o["quote"] == quote for o in out):
            out.append({"source": p.source_label, "kind": p.kind, "quote": quote})
    return out


# ---------- LLM output shapes ----------

class Skill(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    category: str = "concept"
    importance: str = "must"
    evidence: str = ""


class Extracted(BaseModel):
    title: str = ""
    company: str = ""
    seniority: str = "unknown"
    skills: list[Skill] = []
    responsibilities: list[str] = []


class Group(BaseModel):
    name: str
    category: str = "concept"
    members: list[str] = []


class Coverage(BaseModel):
    name: str
    level: int = Field(ge=0, le=3)
    note: str = ""


class Task(BaseModel):
    topic: str = ""
    task: str
    minutes: int = Field(default=60, ge=5, le=720)


class Day(BaseModel):
    day: int
    focus: str = ""
    goals: list[str] = []
    tasks: list[Task] = []
    resources: list[str] = []
    checkpoint: str = ""


class QuestionItem(BaseModel):
    question: str
    type: str = "concept"
    difficulty: str = "medium"
    why: str = ""
    answer: list[str] = []
    sources: list[str] = []


# ---------- prompts ----------

EXTRACT_SYSTEM = """You read one job posting and list what a candidate must know to pass its interviews.
Return JSON: {"title": "job title", "company": "company or empty", "seniority": "intern|junior|mid|senior|lead|unknown",
"skills": [{"name": "...", "category": "language|framework|tool|cloud|data|ai|practice|concept|soft",
"importance": "must|nice", "evidence": "short quote from the posting, max 15 words"}],
"responsibilities": ["up to 6 short phrases"]}
Rules: 5 to 20 skills. Use short standard names ("Kubernetes", not "k8s experience"; "System design", "REST APIs").
"must" = listed as required or central to the role; "nice" = preferred, bonus or mentioned once. Only skills the posting asks for."""

GROUP_SYSTEM = """You merge a list of skill names gathered from several job postings.
Return JSON: {"groups": [{"name": "canonical name", "category": "language|framework|tool|cloud|data|ai|practice|concept|soft", "members": ["exact input names"]}]}
Merge only true synonyms or spelling variants (k8s = Kubernetes, JS = JavaScript, Postgres = PostgreSQL,
"REST" = "REST APIs"). Never merge different technologies (React and Vue stay separate). Every input name appears in exactly one group."""

COVERAGE_SYSTEM = """You compare a candidate's resume with skills a target role needs.
You get the resume passages ([R1]...) once, then each skill with the labels of the passages that matched it best
(they may be unrelated).
Return JSON: {"skills": [{"name": "skill exactly as given", "level": 0-3, "note": "one short sentence"}]}
Levels: 0 = no evidence, 1 = only listed or mentioned, 2 = used in a job or project, 3 = strong evidence with depth or measurable results.
Judge only from the passages. The note names the evidence (e.g. "Built a RAG pipeline at X") or says what's missing."""

PLAN_SYSTEM = """You write part of a day-by-day interview study plan for a candidate targeting a specific role.
You get the days to write, the topics and hours already scheduled for each day, the candidate's current level per topic,
and passages from the real job postings ([J1]...) showing what employers expect.
Return JSON: {"days": [{"day": n, "focus": "short title", "goals": ["2-3 concrete outcomes"],
"tasks": [{"topic": "...", "task": "specific action, e.g. 'Build a FastAPI endpoint with JWT auth and write 3 tests'", "minutes": n}],
"resources": ["named resource, e.g. 'Official Kubernetes docs: Concepts > Workloads'"], "checkpoint": "one self-test question or mini deliverable"}]}
Rules: write exactly the days given, with the scheduled topics. Task minutes add up to the day's scheduled hours x 60.
Level 0-1 topics start from fundamentals; level 2-3 topics go straight to depth, trade-offs and interview-style practice.
Tie tasks to what the postings ask for. Name real, well-known resources; never invent URLs."""

QUESTIONS_SYSTEM = """You write interview questions a candidate is likely to face for a role, for one topic.
You get passages from the job postings ([J1]...) and from the candidate's resume ([R1]...).
Return JSON: {"questions": [{"question": "...", "type": "concept|practical|scenario|resume", "difficulty": "easy|medium|hard",
"why": "one sentence: why an interviewer for this role would ask it", "answer": ["3-5 short bullets a strong answer covers"],
"sources": ["labels of the passages this question is based on, e.g. J1, R2"]}]}
Rules: 6 questions. Mix types and difficulties. Ground each question in the passages and cite them. If the resume shows
experience with the topic, include at least one "resume" question that probes that specific work (numbers, decisions, trade-offs)."""

RESUME_QUESTIONS_SYSTEM = """You write the questions an interviewer for this role would ask about the candidate's own resume,
plus behavioural and system-design questions at the role's level.
You get resume passages ([R1]...) and job-posting passages ([J1]...).
Return JSON: {"questions": [{"question": "...", "type": "resume|behavioral|design", "difficulty": "easy|medium|hard",
"why": "one sentence", "answer": ["3-5 short bullets a strong answer covers"], "sources": ["R1", "J2"]}]}
Rules: 10 questions: about 5 resume deep-dives on specific projects or claims (numbers, decisions, failures, trade-offs),
3 behavioural tied to the postings' responsibilities, 2 system design relevant to the role. Cite the passages used."""


# ---------- mock stand-ins (no LLM key) ----------

_KNOWN = ["Python", "Java", "JavaScript", "TypeScript", "Go", "Rust", "C++", "SQL", "React", "Node.js", "FastAPI", "Django",
          "Flask", "Spring", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Kafka", "Docker", "Kubernetes", "AWS", "GCP", "Azure",
          "Terraform", "Linux", "Git", "CI/CD", "REST APIs", "GraphQL", "Microservices", "System design", "Machine learning",
          "PyTorch", "TensorFlow", "LLMs", "RAG", "LangChain", "NLP", "Spark", "Airflow", "Testing", "Data structures",
          "Algorithms", "Communication"]


def _mock_extract(text: str) -> dict:
    low = text.lower()
    skills = []
    for name in _KNOWN:
        m = re.search(rf"(?<![a-z0-9]){re.escape(name.lower())}(?![a-z0-9])", low)
        if m:
            line = low[low.rfind("\n", 0, m.start()) + 1: low.find("\n", m.end()) if "\n" in low[m.end():] else len(low)]
            must = any(w in line for w in ("require", "must", "strong", "proficien", "experience with", "years"))
            skills.append({"name": name, "category": "tool", "importance": "must" if must else "nice", "evidence": line.strip()[:90]})
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return {"title": first[:80], "company": "", "seniority": "unknown", "skills": skills or [{"name": "Communication"}], "responsibilities": []}


def _mock_plan_days(days: list[dict]) -> list[dict]:
    out = []
    for d in days:
        tasks = []
        for topic, hours in d["topics"]:
            mins = int(hours * 60)
            tasks += [{"topic": topic, "task": f"Study the core concepts of {topic} from the official docs and take notes", "minutes": mins // 2},
                      {"topic": topic, "task": f"Build a small exercise using {topic} and explain it out loud", "minutes": mins - mins // 2}]
        names = ", ".join(t for t, _ in d["topics"])
        out.append({"day": d["day"], "focus": names, "goals": [f"Explain {t} clearly in an interview" for t, _ in d["topics"]],
                    "tasks": tasks, "resources": [f"Official {t} documentation" for t, _ in d["topics"]],
                    "checkpoint": f"Without notes, explain when you would and wouldn't use {d['topics'][0][0]}."})
    return out


def _mock_questions(topic: str, passages: list[Passage]) -> list[dict]:
    j = [p.label for p in passages if p.kind == "jd"][:1]
    r = [p.label for p in passages if p.kind == "resume"][:1]
    return [
        {"question": f"What problems does {topic} solve, and when would you not use it?", "type": "concept", "difficulty": "easy",
         "why": f"The postings list {topic} as a requirement.", "answer": ["Core purpose", "Key trade-offs", "An alternative and when to pick it"], "sources": j},
        {"question": f"Walk me through how you have used {topic} in your own work.", "type": "resume", "difficulty": "medium",
         "why": "Interviewers check that listed skills are real.", "answer": ["Context and goal", "Your specific decisions", "Measured result"], "sources": r + j},
        {"question": f"Design a small production feature that relies on {topic}. What could go wrong?", "type": "scenario", "difficulty": "hard",
         "why": "Tests depth beyond definitions.", "answer": ["Requirements", "Design", "Failure modes", "Monitoring"], "sources": j},
    ]


# ---------- pipeline ----------

def _progress(db: Session, prep: PrepPlan, step: str, progress: int) -> None:
    prep.status, prep.step, prep.progress = "running", step, progress
    db.commit()


def run_prep(prep_id: str) -> None:
    """Background entry point: own database session; any failure is saved on the row."""
    db = SessionLocal()
    try:
        prep = db.get(PrepPlan, prep_id)
        if not prep:
            return
        try:
            _run(db, prep)
        except (PrepFailed, LLMError, EmbeddingError) as e:
            db.rollback()
            prep.status, prep.error = "failed", str(e)
            db.commit()
        except Exception:  # noqa: BLE001 - never leave a prep stuck as "running"
            log.exception("prep %s failed", prep_id)
            db.rollback()
            prep.status, prep.error = "failed", "Something went wrong while building your prep. Try again."
            db.commit()
    finally:
        db.close()


def _run(db: Session, prep: PrepPlan) -> None:
    prep.error, prep.result = "", None
    db.execute(delete(PrepChunk).where(PrepChunk.prep_id == prep.id))

    # 1. Read job posts
    _progress(db, prep, "Reading the job posts", 3)
    jobs = list(db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "jd").order_by(PrepSource.position)))
    for src in jobs:
        if src.url and not src.text:
            try:
                title, text = fetch_job_post(src.url)
                src.text, src.label, src.error = plain_text(text)[:20000], title[:200], ""
            except FetchError as e:
                src.error = str(e)
            db.commit()
    usable = [s for s in jobs if len(s.text) >= MIN_JD_CHARS]
    if not usable:
        raise PrepFailed("None of the job posts could be read. Paste the job descriptions as text instead.")

    resume_src = db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "resume")).first()
    if not resume_src:
        resume = db.get(Resume, prep.resume_id)
        resume_src = PrepSource(prep_id=prep.id, kind="resume", label="Your resume", text=plain_text(resume.text if resume else ""))
        db.add(resume_src)
        db.commit()

    # 2. Extract requirements (also gives each post a readable label)
    for i, src in enumerate(usable):
        _progress(db, prep, f"Reading requirements in post {i + 1} of {len(usable)}", 5 + int(25 * i / len(usable)))
        if src.extracted is None:
            raw = _ask(EXTRACT_SYSTEM, f"Target role: {prep.role}\n\nJob posting:\n{src.text[:JD_CHARS_FOR_LLM]}") if llm_configured() else _mock_extract(src.text)
            try:
                src.extracted = Extracted.model_validate(raw).model_dump()
            except ValidationError:
                src.extracted = Extracted().model_dump()
        ex = src.extracted
        if not src.label or src.label.lower().startswith("job post"):
            src.label = " at ".join(p for p in (ex.get("title", ""), ex.get("company", "")) if p)[:200] or f"Job post {src.position + 1}"
        db.commit()

    # 3. Index passages
    _progress(db, prep, "Indexing job posts and your resume", 32)
    rows = []
    for src in [*usable, resume_src]:
        for pos, text in enumerate(chunk_text(src.text)):
            rows.append(PrepChunk(prep_id=prep.id, source_id=src.id, kind=src.kind, position=pos, text=text, embedding=[]))
    sources = {s.id: s for s in [*usable, resume_src]}
    # The source name goes into each passage's vector, so "Acme backend post" context isn't lost when split
    vectors = embed([f"{_label(sources, r.source_id)}\n{r.text}" for r in rows], "document")
    for r, v in zip(rows, vectors):
        r.embedding = v
    db.add_all(rows)
    db.commit()
    labels = {s.id: s.label for s in [*usable, resume_src]}
    index = Index(rows, labels)

    # 4. Skill map: merge synonyms, count demand
    _progress(db, prep, "Building the skill map", 40)
    skills = _skill_map(usable)
    if not skills:
        raise PrepFailed("Couldn't find any skills in those job posts. Check that they are full job descriptions.")
    queries = embed([f"Experience with {s['name']}" + (f" ({', '.join(s['aliases'][:4])})" if s["aliases"] else "") for s in skills], "query")
    for s, q in zip(skills, queries):
        s["_vec"] = q

    _progress(db, prep, "Matching the skills to your resume", 48)
    _rate_coverage(skills, index)
    _prioritise(skills)

    # 5. Study plan
    plan = _study_plan(db, prep, skills, index)

    # 6. Question bank
    questions = _question_bank(db, prep, skills, index)

    for s in skills:
        s.pop("_vec", None)
    prep.result = {
        "role": prep.role,
        "jobCount": len(usable),
        "skills": skills,
        "plan": plan,
        "questions": questions,
        "sources": [{"label": s.label or f"Job post {s.position + 1}", "url": s.url, "error": s.error, "used": s in usable} for s in jobs],
        "engine": {"llm": get_settings().llm_provider if llm_configured() else "mock",
                   "embeddings": get_settings().voyage_model if embeddings_configured() else "local"},
    }
    prep.status, prep.step, prep.progress = "done", "Ready", 100
    db.commit()


def _label(sources: dict[str, PrepSource], source_id: str) -> str:
    src = sources.get(source_id)
    return f"{'Job post' if src and src.kind == 'jd' else 'Resume'}: {src.label if src else ''}"


def _skill_map(usable: list[PrepSource]) -> list[dict]:
    mentions: dict[str, dict] = {}  # lowercased raw name -> info
    for src in usable:
        for sk in (src.extracted or {}).get("skills", []):
            key = sk["name"].strip().lower()
            m = mentions.setdefault(key, {"name": sk["name"].strip(), "category": sk.get("category", "concept"), "jobs": {}, "evidence": []})
            must = sk.get("importance") == "must"
            m["jobs"][src.id] = m["jobs"].get(src.id, False) or must
            if sk.get("evidence") and len(m["evidence"]) < 3:
                m["evidence"].append({"source": src.label, "quote": sk["evidence"][:160]})

    names = [m["name"] for m in mentions.values()]
    groups: list[dict] = []
    if llm_configured() and len(names) > 1:
        raw = _ask(GROUP_SYSTEM, "Skill names:\n" + "\n".join(f"- {n}" for n in names), key="groups")
        for g in raw.get("groups", []):
            try:
                groups.append(Group.model_validate(g).model_dump())
            except ValidationError:
                continue
    grouped: dict[str, dict] = {}
    assigned = set()
    for g in groups:
        members = [m.strip().lower() for m in g["members"] if m.strip().lower() in mentions and m.strip().lower() not in assigned]
        if members:
            assigned.update(members)
            grouped[g["name"]] = {"category": g["category"], "members": members}
    for key, m in mentions.items():
        if key not in assigned:
            grouped[m["name"]] = {"category": m["category"], "members": [key]}

    total = len(usable)
    skills = []
    for name, g in grouped.items():
        jobs: dict[str, bool] = {}
        evidence = []
        for key in g["members"]:
            for job, must in mentions[key]["jobs"].items():
                jobs[job] = jobs.get(job, False) or must
            evidence += mentions[key]["evidence"]
        aliases = sorted({mentions[k]["name"] for k in g["members"]} - {name})
        skills.append({"name": name, "category": g["category"], "aliases": aliases, "jobs": len(jobs),
                       "must": sum(jobs.values()), "demand": round(len(jobs) / total, 3), "evidence": evidence[:3]})
    skills.sort(key=lambda s: (s["jobs"], s["must"]), reverse=True)
    return skills[:MAX_SKILLS]


def _rate_coverage(skills: list[dict], index: Index) -> None:
    per_skill = {}
    for s in skills:
        hits = index.search(s["_vec"], "resume", 3)
        per_skill[s["name"]] = hits
        s["resumeEvidence"] = [c.text[:200] for c, score in hits[:2]]
    if llm_configured():
        rated = {}
        # Each resume passage is sent once and skills point to it by label, in batches small enough
        # for Groq's free tier (8,000 tokens per minute, and one request can't exceed that)
        for batch in _coverage_batches(skills, per_skill):
            labels, passages = {}, []
            for s in batch:
                for c, _ in per_skill[s["name"]]:
                    if c.id not in labels:
                        labels[c.id] = f"R{len(labels) + 1}"
                        passages.append(f"[{labels[c.id]}] {c.text}")
            lines = [f"- {s['name']}: " + (", ".join(labels[c.id] for c, _ in per_skill[s["name"]]) or "(no passages)") for s in batch]
            user = "Resume passages:\n" + "\n\n".join(passages) + "\n\nSkills and their best-matching passages:\n" + "\n".join(lines)
            raw = _ask(COVERAGE_SYSTEM, user, key="skills")
            for item in raw.get("skills", []):
                try:
                    c = Coverage.model_validate(item)
                    rated[c.name.strip().lower()] = c
                except ValidationError:
                    continue
        for s in skills:
            c = rated.get(s["name"].lower())
            s["level"], s["note"] = (c.level, c.note) if c else (0, "")
    else:
        for s in skills:
            names = [s["name"], *s["aliases"]]
            found = any(re.search(rf"(?<![a-z0-9]){re.escape(n.lower())}(?![a-z0-9])", c.text.lower()) for c, _ in per_skill[s["name"]] for n in names)
            s["level"], s["note"] = (2, "Mentioned in your resume.") if found else (0, "Not found in your resume.")


def _coverage_batches(skills: list[dict], per_skill: dict) -> list[list[dict]]:
    """Group skills so the distinct resume passages in each request stay under PROMPT_CHAR_BUDGET."""
    batches, current, chunks = [], [], {}
    for s in skills:
        mine = {c.id: c for c, _ in per_skill[s["name"]]}
        added = sum(len(c.text) for cid, c in mine.items() if cid not in chunks)
        used = sum(len(c.text) for c in chunks.values())
        if current and (used + added > PROMPT_CHAR_BUDGET or len(current) >= 15):
            batches.append(current)
            current, chunks = [], {}
        current.append(s)
        chunks.update(mine)
    if current:
        batches.append(current)
    return batches


def _prioritise(skills: list[dict]) -> None:
    for s in skills:
        must_share = s["must"] / s["jobs"] if s["jobs"] else 0
        weight = s["demand"] * (0.6 + 0.4 * must_share)
        gap = (3 - s["level"]) / 3
        s["priority"] = round(weight * (0.35 + 0.65 * gap), 4)


def _schedule(skills: list[dict], days: int, hours_per_day: float) -> tuple[list[dict], list[dict]]:
    """Split the available hours over the top skills and lay them out day by day."""
    review_days = 1 if days >= 4 else 0
    study_hours = (days - review_days) * hours_per_day
    # About one topic per 2.5 hours, at least 3 (when there's time for them), at most 14
    k = max(1, min(14, len(skills), max(3, round(study_hours / 2.5)), int(study_hours * 2)))
    topics = sorted([s for s in skills if s["priority"] > 0], key=lambda s: s["priority"], reverse=True)[:k] or skills[:k]
    total_p = sum(s["priority"] for s in topics) or 1
    for s in topics:
        s["hours"] = max(1.0, round(study_hours * s["priority"] / total_p * 2) / 2)
    scale = study_hours / sum(s["hours"] for s in topics)
    for s in topics:  # rounding and the 1-hour minimum can overshoot: scale back to the budget
        s["hours"] = max(0.5, round(s["hours"] * scale * 2) / 2)

    schedule, queue = [], [[s["name"], s["hours"]] for s in topics]
    for d in range(1, days - review_days + 1):
        left, today = hours_per_day, []
        while left > 0.01 and queue:
            take = min(left, queue[0][1])
            today.append((queue[0][0], round(take, 2)))
            queue[0][1] -= take
            left -= take
            if queue[0][1] <= 0.01:
                queue.pop(0)
        if not today and topics:  # spare time at the end goes to the top topic
            today.append((topics[0]["name"], hours_per_day))
        schedule.append({"day": d, "topics": today})
    if review_days:
        schedule.append({"day": days, "topics": [("Review and mock interview practice", hours_per_day)], "review": True})
    return topics, schedule


def _study_plan(db: Session, prep: PrepPlan, skills: list[dict], index: Index) -> dict:
    topics, schedule = _schedule(skills, prep.days, prep.hours_per_day)
    by_name = {s["name"]: s for s in skills}
    days_out: list[dict] = []
    weeks = [schedule[i:i + PLAN_BATCH_DAYS] for i in range(0, len(schedule), PLAN_BATCH_DAYS)]
    for w, week in enumerate(weeks):
        _progress(db, prep, f"Writing the study plan (days {week[0]['day']}-{week[-1]['day']} of {prep.days})", 55 + int(20 * w / len(weeks)))
        if not llm_configured():
            days_out += _mock_plan_days(week)
            continue
        names = list(dict.fromkeys(t for d in week for t, _ in d["topics"] if t in by_name))
        passages: list[Passage] = []
        for name in names:
            for c, score in index.search(by_name[name]["_vec"], "jd", 2):
                if not any(p.text == c.text for p in passages):
                    passages.append(Passage(f"J{len(passages) + 1}", index.labels.get(c.source_id, ""), "jd", c.text, score))
        lines = [f"Role: {prep.role}. {prep.hours_per_day:g} hours per day. Days to write: {week[0]['day']}-{week[-1]['day']} of {prep.days}."]
        lines.append("Schedule:")
        for d in week:
            lines.append(f"- Day {d['day']}: " + "; ".join(f"{t} ({h:g} h)" for t, h in d["topics"]))
        lines.append("\nCandidate level per topic (0 = none, 3 = strong):")
        for name in names:
            s = by_name[name]
            lines.append(f"- {name}: level {s['level']}. {s.get('note', '')} (asked for in {s['jobs']} of the postings)")
        if any(d.get("review") for d in week):
            lines.append("\nThe review day revisits the weakest topics and practises interview answers out loud.")
        lines.append("\nJob-posting passages:\n" + _format_passages(passages))
        raw = _ask(PLAN_SYSTEM, "\n".join(lines), key="days")
        written = {}
        for item in raw.get("days", []):
            try:
                day = Day.model_validate(item)
                written[day.day] = day.model_dump()
            except ValidationError:
                continue
        for d in week:
            days_out.append(written.get(d["day"]) or _mock_plan_days([d])[0])
    for d, sched in zip(days_out, schedule):
        d["day"] = sched["day"]
        d["scheduled"] = [{"topic": t, "hours": h} for t, h in sched["topics"]]
    return {"days": days_out, "totalHours": round(prep.days * prep.hours_per_day, 1),
            "topics": [{"name": s["name"], "hours": s["hours"], "level": s["level"]} for s in topics]}


def _question_bank(db: Session, prep: PrepPlan, skills: list[dict], index: Index) -> list[dict]:
    # Topics by demand (what interviewers will ask), not by gap
    chosen = [s for s in skills if s["category"] != "soft"][:MAX_QUESTION_TOPICS]
    sections = []
    for i, s in enumerate(chosen):
        _progress(db, prep, f"Writing questions: {s['name']} ({i + 1} of {len(chosen)})", 76 + int(20 * i / (len(chosen) + 1)))
        passages = index.passages(s["_vec"], jd_k=4, resume_k=3)
        if llm_configured():
            user = (f"Role: {prep.role}\nTopic: {s['name']}\nCandidate's level: {s['level']} of 3. {s.get('note', '')}\n\n"
                    f"Passages:\n{_format_passages(passages)}")
            items = _ask(QUESTIONS_SYSTEM, user, temperature=0.5, key="questions").get("questions", [])
        else:
            items = _mock_questions(s["name"], passages)
        sections.append({"topic": s["name"], "items": _clean_questions(items, passages)})

    _progress(db, prep, "Writing questions about your resume", 96)
    query = embed([f"{prep.role}: " + ", ".join(s["name"] for s in skills[:8])], "query")[0]
    passages = index.passages(query, jd_k=4, resume_k=6)
    if llm_configured():
        items = _ask(RESUME_QUESTIONS_SYSTEM, f"Role: {prep.role}\n\nPassages:\n{_format_passages(passages)}", temperature=0.5, key="questions").get("questions", [])
    else:
        items = _mock_questions("your main project", passages)
    sections.append({"topic": "Your resume, behavioural and system design", "items": _clean_questions(items, passages)})
    return sections


def _clean_questions(items: list, passages: list[Passage]) -> list[dict]:
    out = []
    for item in items:
        try:
            q = QuestionItem.model_validate(item)
        except ValidationError:
            continue
        d = q.model_dump()
        d["sources"] = _cite(q.sources, passages, " ".join([q.question, *q.answer]))
        out.append(d)
    return out


def mark_if_stale(db: Session, prep: PrepPlan) -> None:
    """A server restart kills background work: don't leave the prep 'running' forever."""
    if prep.status in ("queued", "running"):
        updated = prep.updated_at if prep.updated_at.tzinfo else prep.updated_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - updated > STALE_AFTER:
            prep.status, prep.error = "failed", "This prep was interrupted. Try again."
            db.commit()


def estimate_minutes(jobs: int, days: int) -> int:
    calls = jobs + 2 + math.ceil(days / PLAN_BATCH_DAYS) + MAX_QUESTION_TOPICS + 1
    return max(1, round(calls * 8 / 60))
