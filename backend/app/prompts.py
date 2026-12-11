"""Prompts and output checks for each feature. Falls back to mock data when no LLM key is set."""
import re
import unicodedata
import uuid
from collections import Counter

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
        "to fill in, like [X]%, [N], [PLATFORMS], [TOOLS] or [DEGREE]. "
        "Keep each rewrite about as long as the line it replaces (at most about 15% longer, shorter is "
        "fine), so it fits the same space in the user's own layout; make it stronger, not longer."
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


_BULLET_MARKERS = "•·∗*▪●○■◦‣⁃-–"
_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_RANGE = re.compile(
    rf"((?:{_MONTHS}\s*)?(?:19|20)\d{{2}}\s*(?:[-–—]|to)\s*(?:(?:{_MONTHS}\s*)?(?:19|20)\d{{2}}|present|current|now)"
    rf"|(?:{_MONTHS}\s*)?(?:19|20)\d{{2}})\s*$",
    re.I,
)
_HEADING_WORDS = {
    "summary", "profile", "objective", "about", "experience", "work experience", "professional experience",
    "employment", "education", "skills", "technical skills", "projects", "personal projects", "certifications",
    "achievements", "awards", "publications", "languages", "interests", "volunteering", "leadership", "activities",
}
# Characters models often garble inside JSON; the structure only needs plain equivalents
_PLAIN_TEXT = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2192": "->", "\u2022": "-", "\u00b7": "-",
                             "\u2217": "*", "\u2011": "-", "\u2010": "-", "\u00a0": " "})


def plain_text(text: str) -> str:
    """Ligatures (ﬁ) split and odd punctuation made plain, so text matches and models copy it cleanly."""
    return unicodedata.normalize("NFKC", text).translate(_PLAIN_TEXT)


def _is_heading(line: str) -> bool:
    words = line.rstrip(":").strip()
    if not words or len(words) > 40 or any(ch.isdigit() for ch in words):
        return False
    letters = [c for c in words if c.isalpha()]
    return words.lower() in _HEADING_WORDS or (len(letters) >= 4 and all(c.isupper() for c in letters) and len(words.split()) <= 4)


def _marker(line: str) -> bool:
    return line[:1] in _BULLET_MARKERS and (len(line) == 1 or line[1:2] == " " or line[:1] in "•·∗▪●○■◦‣⁃")


def _continues(prev: str, line: str) -> bool:
    """A wrapped line: starts lowercase, or the previous line clearly didn't end."""
    return line[:1].islower() or prev.rstrip().endswith((",", "(", "/", "&", "+", "->", "→", " and", " or", " of", " to", " the", " with", " for"))


def _plain_document(text: str) -> dict:
    """Without the AI: headings in capitals, a date at the end of a line starts an entry, bullet
    markers start bullets and wrapped lines are joined back up."""
    raw = [l.strip() for l in text.splitlines() if l.strip()]
    if not raw:
        return {"name": "", "headline": "", "contact": "", "sections": []}
    name, rest = raw[0], raw[1:]
    contact = ""
    if rest and ("@" in rest[0] or "|" in rest[0] or re.search(r"\+?\d[\d\s-]{7,}", rest[0])):
        contact, rest = rest[0], rest[1:]
    headline = ""
    if rest and not _is_heading(rest[0]) and not _marker(rest[0]) and len(rest[0]) < 80 and rest[1:2] and _is_heading(rest[1]):
        headline, rest = rest[0], rest[1:]

    sections: list[dict] = []
    section = entry = None
    last_kind = None  # what the previous line was: "header", "subtitle", "bullet"

    def new_entry(title="", subtitle="", dates=""):
        nonlocal entry
        entry = {"title": title, "subtitle": subtitle, "dates": dates, "bullets": []}
        section["entries"].append(entry)

    for i, line in enumerate(rest):
        nxt = rest[i + 1] if i + 1 < len(rest) else ""
        if _is_heading(line):
            section = {"title": line.rstrip(":").strip().title() if line.isupper() else line.rstrip(":"), "kind": "entries", "text": "", "entries": []}
            sections.append(section)
            entry, last_kind = None, None
            continue
        if section is None:
            section = {"title": "Summary", "kind": "entries", "text": "", "entries": []}
            sections.append(section)
        if _marker(line):
            if entry is None:
                new_entry()
            entry["bullets"].append(line.lstrip(_BULLET_MARKERS).strip())
            last_kind = "bullet"
            continue
        if last_kind == "bullet" and entry["bullets"] and _continues(entry["bullets"][-1], line):
            entry["bullets"][-1] += " " + line
            continue
        date = _DATE_RANGE.search(line)
        if date and len(line) - len(date.group(1)) > 2:
            new_entry(title=line[: date.start()].strip(" ,|-"), dates=date.group(1).strip())
            last_kind = "header"
            continue
        if last_kind == "header" and entry is not None and not entry["subtitle"]:
            entry["subtitle"] = line
            last_kind = "subtitle"
            continue
        # Plain line: a skills-style line, unless the previous one wrapped into it
        if entry is not None and entry["bullets"] and last_kind == "line" and _continues(entry["bullets"][-1], line):
            entry["bullets"][-1] += " " + line
            continue
        if _marker(nxt) and (entry is None or entry["bullets"]):
            # A plain line followed by bullets is the title of the next item, e.g. "AIRES | React, FastAPI"
            new_entry(title=line)
            last_kind = "header"
            continue
        if entry is None:
            new_entry()
        entry["bullets"].append(line)
        last_kind = "line"

    for sec in sections:
        for e in sec["entries"]:
            e["bullets"] = [b for b in e["bullets"] if b]
    return {"name": name, "headline": headline, "contact": contact, "sections": sections}


def _coverage(source: str, doc: dict) -> float:
    """Share of the resume's words that made it into the structured document."""
    def words(t):
        return re.findall(r"[a-z0-9]+", t.lower())
    parts = [doc.get("name", ""), doc.get("headline", ""), doc.get("contact", "")]
    for sec in doc.get("sections", []):
        parts += [sec.get("title", ""), sec.get("text", "")]
        for e in sec.get("entries", []):
            parts += [e.get("title", ""), e.get("subtitle", ""), e.get("dates", "")] + list(e.get("bullets", []))
    have = Counter(words(" ".join(parts)))
    need = Counter(words(source))
    total = sum(need.values())
    return sum(min(n, have[w]) for w, n in need.items()) / total if total else 1.0


def structure(text: str) -> dict:
    """Split the resume into editable sections, keeping its wording exactly.

    The AI does it best; its answer is only used if it kept (nearly) every word, otherwise the
    rule-based split is used. Result has "fallback": True when the AI wasn't used, so it can be
    retried later."""
    text = plain_text(text)
    fallback = {**_plain_document(text), "fallback": True}
    if not llm_configured():
        return fallback
    system = (
        "You convert resume text into structured JSON for a resume editor. Copy the wording exactly: "
        "do not rewrite, fix, shorten, merge or drop anything. Include every section through to the end "
        "of the resume, in the original order."
    )
    user = (
        f"{_resume_block(text)}\n\n"
        'Return JSON: {"name": the person\'s name, "headline": their title or tagline line if any else "", '
        '"contact": email, phone, location and links joined with " | " or "", '
        '"sections": [{"title": section heading, "kind": "text" for a paragraph section like a summary, '
        'otherwise "entries", "text": the paragraph for kind text else "", '
        '"entries": [{"title": job title, degree or project name, "subtitle": company, school or place, '
        '"dates": date range or "", "bullets": [each bullet, verbatim; join a bullet that wraps onto '
        'several lines back into one]}]}]}. '
        'A skills section is kind "entries" with one entry whose bullets are its lines, '
        'keeping a label like "Skills:" off the bullet text.'
    )
    # Time budget: the editor waits on this, and Vercel drops proxied requests after 120 s.
    # One retry, and only for a bad answer, never after a timeout or rate limit.
    for _ in range(2):
        try:
            out = _validated(DocumentOut, complete_json(system, user, temperature=0.1, timeout=30)).model_dump()
        except LLMError as e:
            if not e.retryable:
                return fallback
            continue
        if out["sections"] and _coverage(text, out) >= 0.9:
            break
    else:
        return fallback
    for section in out["sections"]:
        for entry in section["entries"]:
            if entry["title"].strip().lower().rstrip(":") == section["title"].strip().lower().rstrip(":"):
                entry["title"] = ""  # e.g. a "Skills" entry inside the Skills section
    return out
