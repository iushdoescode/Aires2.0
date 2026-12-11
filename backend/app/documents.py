"""Structured resume documents: placing accepted rewrites and rendering the PDF.

Document shape:
{
  "name": str, "headline": str, "contact": str,
  "sections": [
    {"title": str, "kind": "text", "text": str},
    {"title": str, "kind": "entries",
     "entries": [{"title": str, "subtitle": str, "dates": str, "bullets": [str]}]}
  ],
  "rewritten": [str]   # texts that came from accepted rewrites, for highlighting
}
"""
import copy
import io
import re
import unicodedata
from difflib import SequenceMatcher
from html import escape
from pathlib import Path

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, KeepTogether, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)  # "ﬁlters" and "filters" are the same line
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _text_fields(doc: dict):
    """Yield (getter, setter) pairs for every piece of editable text a rewrite could target."""

    def field(obj, key):
        return (lambda: obj.get(key) or "", lambda value: obj.__setitem__(key, value))

    yield field(doc, "headline")
    for section in doc.get("sections", []):
        if section.get("kind") == "text":
            yield field(section, "text")
        for entry in section.get("entries", []) or []:
            yield field(entry, "title")
            yield field(entry, "subtitle")
            bullets = entry.setdefault("bullets", [])
            for i in range(len(bullets)):
                yield (lambda b=bullets, i=i: b[i], lambda value, b=bullets, i=i: b.__setitem__(i, value))


def _place(doc: dict, before: str, after: str) -> bool:
    target = _norm(before)
    if not target:
        return False
    best, best_score = None, 0.0
    for get, set_ in _text_fields(doc):
        current = _norm(get())
        if not current:
            continue
        if current == target:
            score = 1.0
        elif target in current:
            score = 0.6 + 0.4 * len(target) / len(current)  # rewrite covers part of this field
        elif current in target and len(current) >= 0.5 * len(target):
            score = 0.9  # field is the rewrite minus a label like "Skills:"
        else:
            score = SequenceMatcher(None, current, target).ratio()
        if score > best_score:
            best, best_score = (get, set_), score
    if not best or best_score < 0.72:
        return False
    get, set_ = best
    raw = get()
    pos = raw.lower().find(before.strip().lower())
    if pos >= 0 and len(before.strip()) < 0.7 * len(raw):
        set_(raw[:pos] + after + raw[pos + len(before.strip()):])
    else:
        set_(after)
    return True


def accepted_rewrites(items: list[dict], decisions: dict) -> dict[str, tuple[str, str]]:
    """Map rewrite id -> (original line, accepted text) for every accepted rewrite."""
    out = {}
    for item in items:
        d = decisions.get(item["id"]) or {}
        if d.get("status") == "accepted":
            out[item["id"]] = (item["before"], (d.get("text") or item["after"]).strip())
    return out


def sync_rewrites(doc: dict, items: list[dict], decisions: dict) -> dict:
    """Bring a document in line with the accepted rewrites, keeping the user's other edits.

    doc["applied"] maps rewrite id -> {"from": the accepted text it was built from,
    "text": what that line says now, including the user's edits}. Un-accepting a rewrite
    puts the original back; changing its accepted text replaces the line; otherwise the
    user's edits to the line are left alone.
    """
    doc = copy.deepcopy(doc)
    applied: dict = {rid: v if isinstance(v, dict) else {"from": v, "text": v} for rid, v in (doc.get("applied") or {}).items()}
    wanted = accepted_rewrites(items, decisions)
    originals = {i["id"]: i["before"] for i in items}
    for rid, entry in list(applied.items()):
        if rid not in wanted:
            _place(doc, entry["text"], originals.get(rid, entry["text"]))
            del applied[rid]
    unmatched = []
    for rid, (before, after) in wanted.items():
        current = applied.get(rid)
        if current and current["from"] == after:
            continue
        if _place(doc, current["text"] if current else before, after) or (current and _place(doc, before, after)):
            applied[rid] = {"from": after, "text": after}
        else:
            applied.pop(rid, None)
            unmatched.append(rid)
    doc["applied"] = applied
    doc["rewritten"] = [v["text"] for v in applied.values()]
    doc["unmatched"] = unmatched
    return doc


def merge_edited_lines(saved: dict, incoming: dict) -> dict:
    """Keep the server's rewrite bookkeeping, but take the user's edited text for each rewritten line."""
    applied = {rid: dict(v) if isinstance(v, dict) else {"from": v, "text": v} for rid, v in (saved.get("applied") or {}).items()}
    for rid, v in (incoming.get("applied") or {}).items():
        if rid in applied and isinstance(v, dict) and isinstance(v.get("text"), str):
            applied[rid]["text"] = v["text"]
    return {"applied": applied, "rewritten": [v["text"] for v in applied.values()], "unmatched": saved.get("unmatched", [])}


# ---------- PDF ----------

_FONT_DIR = Path(reportlab.__file__).parent / "fonts"
_fonts_ready = False


def _register_fonts() -> None:
    global _fonts_ready
    if _fonts_ready:
        return
    for name, file in [("Vera", "Vera.ttf"), ("Vera-Bold", "VeraBd.ttf"), ("Vera-Italic", "VeraIt.ttf"), ("Vera-BoldItalic", "VeraBI.ttf")]:
        pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / file)))
    pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="Vera-Bold", italic="Vera-Italic", boldItalic="Vera-BoldItalic")
    _fonts_ready = True


# Characters the bundled font lacks, swapped for plain ones
_PLAIN = str.maketrans({"‐": "-", "‑": "-", "‒": "-", " ": " ", " ": " ", " ": " ", "​": ""})


def _p(text: str) -> str:
    return escape((text or "").translate(_PLAIN)).replace("\n", "<br/>")


def render_pdf(doc: dict) -> bytes:
    _register_fonts()
    ink, muted = colors.HexColor("#141418"), colors.HexColor("#55555c")
    styles = {
        "name": ParagraphStyle("name", fontName="Vera-Bold", fontSize=20, leading=24, textColor=ink),
        "headline": ParagraphStyle("headline", fontName="Vera", fontSize=10.5, leading=14, textColor=muted),
        "contact": ParagraphStyle("contact", fontName="Vera", fontSize=9, leading=12, textColor=muted),
        "section": ParagraphStyle("section", fontName="Vera-Bold", fontSize=10.5, leading=13, textColor=ink, spaceBefore=10),
        "body": ParagraphStyle("body", fontName="Vera", fontSize=9.5, leading=13, textColor=ink),
        "entry": ParagraphStyle("entry", fontName="Vera-Bold", fontSize=10, leading=13, textColor=ink),
        "sub": ParagraphStyle("sub", fontName="Vera-Italic", fontSize=9.5, leading=12, textColor=muted),
        "dates": ParagraphStyle("dates", fontName="Vera", fontSize=9, leading=13, textColor=muted, alignment=TA_RIGHT),
    }

    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"{doc.get('name') or 'Resume'}", author=doc.get("name") or "")
    width = pdf.width - 12  # the frame keeps 6pt padding on each side
    story = [Paragraph(_p(doc.get("name") or "Your Name"), styles["name"])]
    if doc.get("headline"):
        story.append(Paragraph(_p(doc["headline"]), styles["headline"]))
    if doc.get("contact"):
        story.append(Paragraph(_p(doc["contact"]), styles["contact"]))

    for section in doc.get("sections", []):
        title = (section.get("title") or "").upper()
        block = [Paragraph(_p(title), styles["section"]),
                 HRFlowable(width="100%", thickness=0.8, color=ink, spaceBefore=2, spaceAfter=5)]
        if section.get("kind") == "text":
            if not (section.get("text") or "").strip():
                continue
            block.append(Paragraph(_p(section["text"]), styles["body"]))
            story.append(KeepTogether(block))
            continue

        first = True
        for entry in section.get("entries", []) or []:
            parts = []
            if _norm(entry.get("title", "")) == _norm(section.get("title", "")):
                entry = {**entry, "title": ""}  # e.g. a "Skills" entry inside the Skills section
            if entry.get("title") or entry.get("dates"):
                row = Table([[Paragraph(_p(entry.get("title", "")), styles["entry"]), Paragraph(_p(entry.get("dates", "")), styles["dates"])]],
                            colWidths=[width * 0.72, width * 0.28])
                row.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                         ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                                         ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                parts.append(row)
            if entry.get("subtitle"):
                parts.append(Paragraph(_p(entry["subtitle"]), styles["sub"]))
            bullets = [b for b in entry.get("bullets", []) if b and b.strip()]
            if bullets:
                parts.append(ListFlowable([ListItem(Paragraph(_p(b), styles["body"]), leftIndent=10) for b in bullets],
                                          bulletType="bullet", start="•", bulletFontName="Vera", bulletFontSize=8,
                                          leftIndent=10, spaceBefore=2))
            parts.append(Spacer(1, 6))
            # Keep the section heading with its first entry so it never sits alone at a page bottom
            story.append(KeepTogether((block if first else []) + parts))
            first = False
        if first:
            story.append(KeepTogether(block))

    pdf.build(story)
    return buf.getvalue()
