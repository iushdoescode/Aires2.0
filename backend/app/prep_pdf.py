"""The interview-prep PDFs: a study plan and a question bank."""
import io
from datetime import date, timedelta

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Flowable, HRFlowable, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from .documents import _p, _register_fonts

INK, MUTED, LINE = colors.HexColor("#141418"), colors.HexColor("#55555c"), colors.HexColor("#d9d9de")
TINT = colors.HexColor("#f4f1ea")
LEVELS = ["None yet", "Mentioned", "Used", "Strong"]


class _Box(Flowable):
    """An empty tick box for each task."""

    def wrap(self, *_):
        return 8, 10

    def draw(self):
        self.canv.setStrokeColor(INK)
        self.canv.setLineWidth(0.7)
        self.canv.rect(0, 1.5, 7, 7)


def _styles() -> dict:
    _register_fonts()
    return {
        "title": ParagraphStyle("title", fontName="Vera-Bold", fontSize=20, leading=24, textColor=INK),
        "subtitle": ParagraphStyle("subtitle", fontName="Vera", fontSize=10, leading=14, textColor=MUTED, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName="Vera-Bold", fontSize=13, leading=16, textColor=INK, spaceBefore=12, spaceAfter=2),
        "h3": ParagraphStyle("h3", fontName="Vera-Bold", fontSize=10.5, leading=14, textColor=INK, spaceBefore=4),
        "body": ParagraphStyle("body", fontName="Vera", fontSize=9.5, leading=13, textColor=INK),
        "small": ParagraphStyle("small", fontName="Vera", fontSize=8, leading=10.5, textColor=MUTED),
        "cell": ParagraphStyle("cell", fontName="Vera", fontSize=8.5, leading=11, textColor=INK),
        "cellb": ParagraphStyle("cellb", fontName="Vera-Bold", fontSize=8.5, leading=11, textColor=INK),
        "right": ParagraphStyle("right", fontName="Vera", fontSize=9, leading=13, textColor=MUTED, alignment=TA_RIGHT),
        "quote": ParagraphStyle("quote", fontName="Vera-Italic", fontSize=8, leading=10.5, textColor=MUTED, leftIndent=8),
    }


def _doc(buf, title: str) -> SimpleDocTemplate:
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                             bottomMargin=16 * mm, title=title, author="AIRES")


def _footer(text: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Vera", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 9 * mm, text)
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def _bullets(items: list[str], style) -> ListFlowable:
    return ListFlowable([ListItem(Paragraph(_p(t), style), leftIndent=10) for t in items if t],
                        bulletType="bullet", start="•", bulletFontName="Vera", bulletFontSize=7, leftIndent=10, spaceBefore=1)


def _grid(rows: list[list], widths: list[float], header: bool = True) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), TINT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK)]
    t.setStyle(TableStyle(style))
    return t


def _skill_table(result: dict, st: dict, width: float) -> Table:
    n = result.get("jobCount", 0)
    rows = [[Paragraph(h, st["cellb"]) for h in ("Skill", "Asked for in", "Your resume", "Study time")]]
    hours = {t["name"]: t["hours"] for t in result.get("plan", {}).get("topics", [])}
    for s in result.get("skills", [])[:20]:
        demand = f"{s['jobs']} of {n} posts" + (f" ({s['must']} required)" if s.get("must") else "")
        rows.append([Paragraph(_p(s["name"]), st["cellb"]), Paragraph(_p(demand), st["cell"]),
                     Paragraph(_p(f"{LEVELS[s.get('level', 0)]}. {s.get('note', '')}"), st["cell"]),
                     Paragraph(_p(f"{hours[s['name']]:g} h" if s["name"] in hours else "-"), st["cell"])])
    return _grid(rows, [width * 0.22, width * 0.2, width * 0.46, width * 0.12])


def render_study_plan(result: dict, days: int, hours_per_day: float, start: date | None = None) -> bytes:
    st, buf = _styles(), io.BytesIO()
    pdf = _doc(buf, f"Study plan: {result['role']}")
    width = pdf.width - 12
    plan = result.get("plan", {})
    start = start or date.today()

    story = [Paragraph(_p(f"Study plan: {result['role']}"), st["title"]),
             Paragraph(_p(f"{days} days × {hours_per_day:g} h/day = {plan.get('totalHours', days * hours_per_day):g} hours · "
                          f"built from {result.get('jobCount', 0)} job posts and your resume"), st["subtitle"]),
             Paragraph("Where to focus", st["h2"]),
             Paragraph("Ranked by how often the job posts ask for a skill and how much evidence of it your resume shows. "
                       "Skills you already show strongly still get some revision time.", st["small"]),
             Spacer(1, 4), _skill_table(result, st, width)]

    for d in plan.get("days", []):
        when = (start + timedelta(days=d["day"] - 1)).strftime("%a %d %b")
        head = Table([[Paragraph(_p(f"Day {d['day']}: {d.get('focus', '')}"), st["h3"]), Paragraph(_p(when), st["right"])]],
                     colWidths=[width * 0.75, width * 0.25])
        head.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                  ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        block = [Spacer(1, 6), head, HRFlowable(width="100%", thickness=0.6, color=INK, spaceBefore=2, spaceAfter=4)]
        if d.get("goals"):
            block += [Paragraph("<b>Goals</b>", st["body"]), _bullets(d["goals"], st["body"])]
        tasks = d.get("tasks") or []
        if tasks:
            rows = [[_Box(), Paragraph(_p(t["task"]), st["cell"]),
                     Paragraph(_p(t.get("topic", "")), st["small"]), Paragraph(f"{t.get('minutes', 0)} min", st["small"])] for t in tasks]
            block += [Spacer(1, 3), _grid(rows, [12, width * 0.62 - 12, width * 0.25, width * 0.13], header=False)]
        if d.get("resources"):
            block += [Spacer(1, 3), Paragraph("<b>Resources</b>", st["body"]), _bullets(d["resources"], st["small"])]
        if d.get("checkpoint"):
            block += [Spacer(1, 3), Paragraph(f"<b>Checkpoint:</b> {_p(d['checkpoint'])}", st["body"])]
        story.append(KeepTogether(block))

    pdf.build(story, onFirstPage=_footer("AIRES interview prep · study plan"), onLaterPages=_footer("AIRES interview prep · study plan"))
    return buf.getvalue()


def render_question_bank(result: dict) -> bytes:
    st, buf = _styles(), io.BytesIO()
    pdf = _doc(buf, f"Question bank: {result['role']}")
    total = sum(len(s["items"]) for s in result.get("questions", []))
    story = [Paragraph(_p(f"Question bank: {result['role']}"), st["title"]),
             Paragraph(_p(f"{total} questions from {result.get('jobCount', 0)} job posts and your resume. "
                          "Each question cites the job-post or resume passage it is based on."), st["subtitle"])]
    contents = [[Paragraph(_p(s["topic"]), st["cell"]), Paragraph(f"{len(s['items'])} questions", st["small"])] for s in result.get("questions", [])]
    story += [Paragraph("Topics", st["h2"]), _grid(contents, [pdf.width * 0.75, pdf.width * 0.2], header=False), PageBreak()]

    n = 0
    for section in result.get("questions", []):
        story += [Paragraph(_p(section["topic"]), st["h2"]), HRFlowable(width="100%", thickness=0.8, color=INK, spaceAfter=4)]
        for q in section["items"]:
            n += 1
            tag = f"{q.get('type', '').capitalize()} · {q.get('difficulty', '').capitalize()}"
            block = [Paragraph(f"<b>{n}. {_p(q['question'])}</b>", st["body"]), Paragraph(_p(tag), st["small"])]
            if q.get("why"):
                block.append(Paragraph(f"<b>Why they ask:</b> {_p(q['why'])}", st["small"]))
            if q.get("answer"):
                block += [Paragraph("<b>A strong answer covers</b>", st["small"]), _bullets(q["answer"], st["cell"])]
            for src in q.get("sources", [])[:2]:
                block.append(Paragraph(f"{_p(src['source'])}: “{_p(src['quote'][:200])}”", st["quote"]))
            block.append(Spacer(1, 8))
            story.append(KeepTogether(block))

    pdf.build(story, onFirstPage=_footer("AIRES interview prep · question bank"), onLaterPages=_footer("AIRES interview prep · question bank"))
    return buf.getvalue()
