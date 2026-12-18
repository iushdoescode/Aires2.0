"""The interview-prep pipeline as a LangGraph graph.

    START → read_posts → extract → index → skill_map → coverage ─┬─ (review on) → review ─┐
                                                                  └─ (review off) ─────────┤
                                                    END ← finish ← question_bank ← study_plan

- State: small and JSON-friendly (ids, the skill list, the plan, the questions). Passages and their
  vectors live in Postgres; nodes reach them through the run context, which is never saved.
- Checkpointer: the state is saved after every node (see checkpoints.py), so
  * "Try again" after a failure resumes at the node that failed, not from the start;
  * the review node can pause the graph with interrupt() and resume it hours later, even after a
    server restart, when the user submits their edits.
- Vector search: Chroma (see vector_store.py), rebuilt from Postgres when a run starts.
"""
import logging
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .checkpoints import get_checkpointer
from .config import get_settings
from .db import SessionLocal
from .embeddings import EmbeddingError, embed, embeddings_configured
from .jd_fetch import FetchError, fetch_job_post
from .llm import LLMError, llm_configured
from .models import PrepChunk, PrepPlan, PrepSource, Resume
from .prep import (EXTRACT_SYSTEM, JD_CHARS_FOR_LLM, MIN_JD_CHARS, Extracted, PrepFailed, _ask, _label,
                   _mock_extract, _prioritise, _progress, _question_bank, _rate_coverage, _skill_map,
                   _study_plan, chunk_text)
from .prompts import plain_text
from .vector_store import ChromaIndex

log = logging.getLogger("aires.prep")


class PrepState(TypedDict, total=False):
    prep_id: str
    review: bool  # pause for the user's review after the skill map
    usable: list[str]  # ids of the job posts that could be read
    skills: list[dict]
    plan: dict
    questions: list[dict]


@dataclass
class PrepContext:
    """Per-run objects the nodes need. Passed to every node, never checkpointed."""
    db: Session
    prep: PrepPlan
    _index: ChromaIndex | None = field(default=None, repr=False)

    def sources(self, ids: list[str]) -> list[PrepSource]:
        rows = {s.id: s for s in self.db.scalars(select(PrepSource).where(PrepSource.id.in_(ids)))}
        return [rows[i] for i in ids if i in rows]

    def index(self) -> ChromaIndex:
        """Load this prep's passages from Postgres into Chroma once per run."""
        if self._index is None:
            chunks = list(self.db.scalars(select(PrepChunk).where(PrepChunk.prep_id == self.prep.id)))
            sources = self.db.scalars(select(PrepSource).where(PrepSource.prep_id == self.prep.id))
            self._index = ChromaIndex(self.prep.id, chunks, {s.id: s.label for s in sources})
        return self._index

    def close(self) -> None:
        if self._index is not None:
            self._index.close()
            self._index = None


def _with_vectors(skills: list[dict]) -> list[dict]:
    """Copies of the skills with a query vector each. Vectors aren't kept in the saved state:
    they're large, and recomputing them is cheap."""
    out = [dict(s) for s in skills]
    queries = embed([f"Experience with {s['name']}" + (f" ({', '.join(s['aliases'][:4])})" if s["aliases"] else "") for s in out], "query")
    for s, q in zip(out, queries):
        s["_vec"] = q
    return out


def _without_vectors(skills: list[dict]) -> list[dict]:
    return [{k: v for k, v in s.items() if k != "_vec"} for s in skills]


# ---------- nodes ----------

def read_posts(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    db, prep = runtime.context.db, runtime.context.prep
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
    usable = [s.id for s in jobs if len(s.text) >= MIN_JD_CHARS]
    if not usable:
        raise PrepFailed("None of the job posts could be read. Paste the job descriptions as text instead.")
    if not db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "resume")).first():
        resume = db.get(Resume, prep.resume_id)
        db.add(PrepSource(prep_id=prep.id, kind="resume", label="Your resume", text=plain_text(resume.text if resume else "")))
        db.commit()
    return {"usable": usable}


def extract(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    """Pull each post's requirements out with the LLM (also gives each post a readable label)."""
    db, prep = runtime.context.db, runtime.context.prep
    usable = runtime.context.sources(state["usable"])
    for i, src in enumerate(usable):
        _progress(db, prep, f"Reading requirements in post {i + 1} of {len(usable)}", 5 + int(25 * i / len(usable)))
        if src.extracted is None:  # kept from an earlier attempt
            raw = _ask(EXTRACT_SYSTEM, f"Target role: {prep.role}\n\nJob posting:\n{src.text[:JD_CHARS_FOR_LLM]}") if llm_configured() else _mock_extract(src.text)
            try:
                src.extracted = Extracted.model_validate(raw).model_dump()
            except ValidationError:
                src.extracted = Extracted().model_dump()
        ex = src.extracted
        if not src.label or src.label.lower().startswith("job post"):
            src.label = " at ".join(p for p in (ex.get("title", ""), ex.get("company", "")) if p)[:200] or f"Job post {src.position + 1}"
        db.commit()
    return {}


def index(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    """Split posts and resume into passages, embed them and store the vectors in Postgres."""
    db, prep = runtime.context.db, runtime.context.prep
    _progress(db, prep, "Indexing job posts and your resume", 32)
    db.execute(delete(PrepChunk).where(PrepChunk.prep_id == prep.id))
    resume_src = db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "resume")).first()
    sources = [*runtime.context.sources(state["usable"]), resume_src]
    by_id = {s.id: s for s in sources}
    rows = [PrepChunk(prep_id=prep.id, source_id=src.id, kind=src.kind, position=pos, text=text, embedding=[])
            for src in sources for pos, text in enumerate(chunk_text(src.text))]
    # The source name goes into each passage's vector, so "Acme backend post" context isn't lost when split
    vectors = embed([f"{_label(by_id, r.source_id)}\n{r.text}" for r in rows], "document")
    for r, v in zip(rows, vectors):
        r.embedding = v
    db.add_all(rows)
    db.commit()
    return {}


def skill_map(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    """Merge synonyms across posts into one skill list and count how many posts ask for each."""
    _progress(runtime.context.db, runtime.context.prep, "Building the skill map", 40)
    skills = _skill_map(runtime.context.sources(state["usable"]))
    if not skills:
        raise PrepFailed("Couldn't find any skills in those job posts. Check that they are full job descriptions.")
    return {"skills": skills}


def coverage(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    """Retrieve the resume passages closest to each skill and rate the evidence (RAG)."""
    _progress(runtime.context.db, runtime.context.prep, "Matching the skills to your resume", 48)
    skills = _with_vectors(state["skills"])
    _rate_coverage(skills, runtime.context.index())
    _prioritise(skills)
    return {"skills": _without_vectors(skills)}


def route_after_coverage(state: PrepState) -> str:
    return "review" if state.get("review") else "study_plan"


def review(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    """Human in the loop: pause until the user has checked the skill map.

    interrupt() saves the state and stops the run. When the user submits, the graph is resumed with
    Command(resume=edits) and this node runs again from the top, with interrupt() returning the edits."""
    edits = interrupt({"skills": [s["name"] for s in state["skills"]]})
    removed = {n.lower() for n in edits.get("remove", [])}
    levels = {k.lower(): v for k, v in edits.get("levels", {}).items()}
    skills = []
    for s in state["skills"]:
        if s["name"].lower() in removed:
            continue
        s = dict(s)
        level = levels.get(s["name"].lower())
        if level is not None and level != s["level"]:
            s["level"], s["note"] = level, "Level set by you."
        skills.append(s)
    if not skills:
        raise PrepFailed("Keep at least one skill to build a plan.")
    _prioritise(skills)
    return {"skills": skills}


def study_plan(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    skills = _with_vectors(state["skills"])
    return {"plan": _study_plan(runtime.context.db, runtime.context.prep, skills, runtime.context.index())}


def question_bank(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    skills = _with_vectors(state["skills"])
    return {"questions": _question_bank(runtime.context.db, runtime.context.prep, skills, runtime.context.index())}


def finish(state: PrepState, runtime: Runtime[PrepContext]) -> dict:
    db, prep = runtime.context.db, runtime.context.prep
    usable = set(state["usable"])
    jobs = db.scalars(select(PrepSource).where(PrepSource.prep_id == prep.id, PrepSource.kind == "jd").order_by(PrepSource.position))
    prep.result = {
        "role": prep.role,
        "jobCount": len(usable),
        "skills": state["skills"],
        "plan": state["plan"],
        "questions": state["questions"],
        "sources": [{"label": s.label or f"Job post {s.position + 1}", "url": s.url, "error": s.error, "used": s.id in usable} for s in jobs],
        "engine": {"llm": get_settings().llm_provider if llm_configured() else "mock",
                   "embeddings": get_settings().voyage_model if embeddings_configured() else "local",
                   "orchestration": "langgraph", "vectorStore": "chroma"},
    }
    prep.status, prep.step, prep.progress, prep.error = "done", "Ready", 100, ""
    db.commit()
    return {}


def build_graph():
    g = StateGraph(PrepState, context_schema=PrepContext)
    for name, fn in [("read_posts", read_posts), ("extract", extract), ("index", index), ("skill_map", skill_map),
                     ("coverage", coverage), ("review", review), ("study_plan", study_plan),
                     ("question_bank", question_bank), ("finish", finish)]:
        g.add_node(name, fn)
    g.add_edge(START, "read_posts")
    g.add_edge("read_posts", "extract")
    g.add_edge("extract", "index")
    g.add_edge("index", "skill_map")
    g.add_edge("skill_map", "coverage")
    g.add_conditional_edges("coverage", route_after_coverage, ["review", "study_plan"])
    g.add_edge("review", "study_plan")
    g.add_edge("study_plan", "question_bank")
    g.add_edge("question_bank", "finish")
    g.add_edge("finish", END)
    return g.compile(checkpointer=get_checkpointer())


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def forget(prep_id: str) -> None:
    """Delete a prep's saved graph state."""
    try:
        get_checkpointer().delete_thread(prep_id)
    except Exception:  # noqa: BLE001 - nothing saved, or already gone
        log.debug("no graph state to delete for %s", prep_id)


# ---------- running it ----------

def run_prep(prep_id: str, review_edits: dict | None = None) -> None:
    """Background entry point: start, resume after a failure, or resume after the user's review.
    Any failure is saved on the row; the graph's saved state is kept so "Try again" continues."""
    db = SessionLocal()
    prep = db.get(PrepPlan, prep_id)
    if not prep:
        db.close()
        return
    ctx = PrepContext(db=db, prep=prep)
    graph = get_graph()
    config = {"configurable": {"thread_id": prep_id}}
    try:
        prep.status, prep.error = "running", ""
        db.commit()
        saved = graph.get_state(config)
        if review_edits is not None:
            payload = Command(resume=review_edits)
        elif saved.next:  # stopped part-way (failed or interrupted): continue from there
            payload = None
        else:
            payload = {"prep_id": prep_id, "review": prep.review_skills}
        graph.invoke(payload, config, context=ctx, durability="sync")

        saved = graph.get_state(config)
        if saved.interrupts:  # paused at the review node
            prep.status, prep.step, prep.progress = "review", "Waiting for you to review the skill map", 52
            prep.result = {"role": prep.role, "jobCount": len(saved.values.get("usable", [])), "skills": saved.values["skills"]}
            db.commit()
        elif prep.status == "done":
            forget(prep_id)  # finished: the saved state is no longer needed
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
        ctx.close()
        db.close()
