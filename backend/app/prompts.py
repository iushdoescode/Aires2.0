"""Prompts and output checks for each feature. Falls back to mock data when no LLM key is set."""
import uuid

from pydantic import BaseModel, Field, ValidationError

from . import mock
from .llm import LLMError, complete_json, llm_configured

MAX_RESUME_CHARS = 20000

HEAT_STYLE = {
    "mild": "Gentle and encouraging, light teasing only. Burn meter 2-4.",
    "spicy": "Witty and blunt, like a sharp friend. Burn meter 6-8.",
    "scorched": "Savage, punchy one-liners, still never cruel about the person. Burn meter 9-10.",
}


class RoastItem(BaseModel):
    section: str
    quote: str
    burn: str
    fix: str


class RoastOut(BaseModel):
    meter: int = Field(ge=0, le=10)
    headline: str
    items: list[RoastItem]


class RewriteItem(BaseModel):
    id: str = ""
    section: str
    before: str
    after: str
    points: int = Field(ge=1, le=10)


class ImproveOut(BaseModel):
    baseScore: int = Field(ge=0, le=100)
    items: list[RewriteItem]


class Question(BaseModel):
    model_config = {"populate_by_name": True}

    q: str
    from_: str = Field(alias="from")


class Metric(BaseModel):
    name: str
    score: int = Field(ge=0, le=100)


class ScoreOut(BaseModel):
    overall: int = Field(ge=0, le=100)
    metrics: list[Metric]
    strengths: list[str]
    improvements: list[str]


def _resume_block(text: str) -> str:
    return f"<resume>\n{text[:MAX_RESUME_CHARS]}\n</resume>"


def _validated(model, data):
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise LLMError(f"Model output didn't match the expected shape: {e.errors()[:2]}") from e


def roast(text: str, heat: str) -> dict:
    if not llm_configured():
        return mock.roasts[heat]
    system = (
        "You roast resumes for a career app. The roast is about the page, never about the person: "
        "no jokes about age, gender, race, school prestige, gaps or anything personal. "
        f"Tone: {HEAT_STYLE[heat]} Every burn comes with a concrete, actionable fix."
    )
    user = (
        f"{_resume_block(text)}\n\n"
        'Return JSON: {"meter": int 0-10, "headline": one-sentence overall roast, '
        '"items": [3 to 5 objects {"section": resume section name, "quote": a short phrase copied '
        'verbatim from the resume, "burn": one punchy line under 15 words, "fix": one sentence starting with a verb}]}'
    )
    return _validated(RoastOut, complete_json(system, user)).model_dump()


def improve(text: str) -> dict:
    if not llm_configured():
        return mock.rewrites
    system = (
        "You are an expert resume editor. Rewrite weak lines to be specific and results-focused, "
        "and drop buzzwords like 'results-driven' or 'synergy'. Use only facts stated in the resume: "
        "never add platforms, tools, employers, degrees, subjects or numbers that it doesn't mention. "
        "Where a detail is needed but unknown, use an uppercase placeholder in brackets for the user "
        "to fill in, like [X]%, [N], [PLATFORMS], [TOOLS] or [DEGREE]."
    )
    user = (
        f"{_resume_block(text)}\n\n"
        'Return JSON: {"baseScore": int 0-100 rating the resume as it is now, '
        '"items": [5 to 8 objects {"section": section name, "before": the original line copied verbatim, '
        '"after": the rewritten line, "points": int 1-10 score gain if accepted}]}. '
        "Pick the lines with the biggest payoff first. Points should differ by how much each rewrite "
        "helps a recruiter, and baseScore plus all points must not exceed 97."
    )
    out = _validated(ImproveOut, complete_json(system, user))
    for item in out.items:
        item.id = uuid.uuid4().hex[:8]
    return out.model_dump()


def interview_questions(text: str, role: str, difficulty: str, count: int) -> list[dict]:
    if not llm_configured():
        return mock.question_bank[:count]
    system = (
        f"You are a {difficulty} hiring manager interviewing a candidate for {role}. "
        "Write interview questions grounded in their resume: probe specific claims, results and "
        "decisions, plus a few behavioral questions about skills the role needs. Never build a question "
        "around buzzwords or filler phrases from the resume (like 'synergy' or 'team player'); ask about the "
        "real work behind them instead. Friendly means warm and open; realistic means a typical interview; "
        "tough means pointed questions on vague claims."
    )
    user = (
        f"{_resume_block(text)}\n\n"
        f'Return JSON: {{"questions": [exactly {count} objects {{"q": the question, spoken naturally, '
        'under 25 words, "from": the short resume phrase it is based on}]}. Start with a warm-up and end '
        'with "What questions do you have for me?".'
    )
    data = complete_json(system, user)
    items = data.get("questions", []) if isinstance(data, dict) else data
    return [_validated(Question, q).model_dump(by_alias=True) for q in items][:count]


def score_interview(text: str, role: str, difficulty: str, transcript: list[dict]) -> dict:
    answered = sum(1 for line in transcript if line.get("who") == "You" and line.get("text", "").strip())
    if not llm_configured():
        return {**mock.score(transcript), "answered": answered}
    convo = "\n".join(f"{line['who']}: {line['text']}" for line in transcript)
    system = (
        f"You grade mock interviews for the role of {role} at {difficulty} difficulty. Be honest and "
        "specific: reward concrete numbers, clear structure (situation, task, action, result) and "
        "answers tied to real experience. Unanswered questions lower the score."
    )
    user = (
        f"{_resume_block(text)}\n\n<transcript>\n{convo}\n</transcript>\n\n"
        'Return JSON: {"overall": int 0-100, "metrics": [{"name": "Clarity", "score": int}, '
        '{"name": "Specific results", "score": int}, {"name": "Structure (STAR)", "score": int}, '
        '{"name": "Confidence", "score": int}], "strengths": [2-3 short sentences on what they did well], '
        '"improvements": [2-3 short, actionable sentences]}'
    )
    out = _validated(ScoreOut, complete_json(system, user)).model_dump()
    return {**out, "answered": answered}


class DocEntry(BaseModel):
    title: str = ""
    subtitle: str = ""
    dates: str = ""
    bullets: list[str] = []


class DocSection(BaseModel):
    title: str
    kind: str = "entries"
    text: str = ""
    entries: list[DocEntry] = []


class DocumentOut(BaseModel):
    name: str = ""
    headline: str = ""
    contact: str = ""
    sections: list[DocSection]


def _plain_document(text: str) -> dict:
    """Fallback without an LLM: first line is the name, every other line is a bullet."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    name = lines[0] if lines else ""
    return {"name": name, "headline": "", "contact": "",
            "sections": [{"title": "Resume", "kind": "entries", "text": "",
                          "entries": [{"title": "", "subtitle": "", "dates": "", "bullets": lines[1:]}]}]}


def structure(text: str) -> dict:
    """Split the resume into editable sections, keeping its wording exactly."""
    if not llm_configured():
        return _plain_document(text)
    system = (
        "You convert resume text into structured JSON for a resume editor. Copy the wording exactly: "
        "do not rewrite, fix, shorten, merge or drop anything. Keep the original section order."
    )
    user = (
        f"{_resume_block(text)}\n\n"
        'Return JSON: {"name": the person\'s name, "headline": their title or tagline line if any else "", '
        '"contact": email, phone, location and links joined with " | " or "", '
        '"sections": [{"title": section heading, "kind": "text" for a paragraph section like a summary, '
        'otherwise "entries", "text": the paragraph for kind text else "", '
        '"entries": [{"title": job title, degree or project name, "subtitle": company, school or place, '
        '"dates": date range or "", "bullets": [each bullet or line, verbatim]}]}]}. '
        'A skills section is kind "entries" with one entry whose bullets are its lines, '
        'keeping a label like "Skills:" off the bullet text.'
    )
    try:
        out = _validated(DocumentOut, complete_json(system, user)).model_dump()
    except LLMError:
        return _plain_document(text)
    if not out["sections"]:
        return _plain_document(text)
    for section in out["sections"]:
        for entry in section["entries"]:
            if entry["title"].strip().lower().rstrip(":") == section["title"].strip().lower().rstrip(":"):
                entry["title"] = ""  # e.g. a "Skills" entry inside the Skills section
    return out
