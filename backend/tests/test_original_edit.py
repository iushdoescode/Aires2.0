"""Writing accepted rewrites into the user's own PDF/DOCX, and the rule-based layout split."""
import io
import json
from urllib.parse import unquote

import pymupdf
from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.original_edit import apply_to_original
from app.prompts import _coverage, _plain_document, plain_text
from test_auth import bearer, link_token, signup

LINES = [
    ("Helvetica-Bold", 16, "Test Person"),
    ("Helvetica", 10, "EXPERIENCE"),
    ("Helvetica", 10, "• Responsible for managing social accounts."),
    ("Helvetica", 10, "• Helped with email campaigns."),
    ("Helvetica", 10, "• Worked on various projects with the team and coordinated launches across"),
    ("Helvetica", 10, "  three regions for the spring season."),
    ("Helvetica", 10, "SKILLS"),
    ("Helvetica", 10, "Word, Email, Internet"),
]


def make_pdf(lines=LINES) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for font, size, text in lines:
        c.setFont(font, size)
        c.drawString(60, y, text)
        y -= 18
    c.save()
    return buf.getvalue()


def page_text(data: bytes) -> str:
    return " ".join(pymupdf.open(stream=data, filetype="pdf")[0].get_text().split())


def test_pdf_rewrite_replaces_the_line_in_place():
    res = apply_to_original("cv.pdf", make_pdf(), [("Helped with email campaigns.", "Wrote weekly newsletters for 5k readers.")])
    assert res.applied and not res.skipped
    text = page_text(res.data)
    assert "Wrote weekly newsletters for 5k readers." in text and "Helped with email" not in text
    assert "Responsible for managing social accounts." in text  # neighbours untouched
    # Same place: the new line starts where the old one did
    page = pymupdf.open(stream=res.data, filetype="pdf")[0]
    old = pymupdf.open(stream=make_pdf(), filetype="pdf")[0].search_for("Helped")[0]
    new = page.search_for("Wrote")[0]
    assert abs(new.x0 - old.x0) < 1 and abs(new.y0 - old.y0) < 2


def test_pdf_wrapped_bullet_and_symbols_are_handled():
    before = "Worked on various projects with the team and coordinated launches across three regions for the spring season."
    res = apply_to_original("cv.pdf", make_pdf(), [(before, "Planned 6 launches → 3 regions with design and sales teams.")])
    text = page_text(res.data)
    assert res.applied and "various projects" not in text and "spring season" not in text
    assert "Planned 6 launches -> 3 regions" in text  # arrow swapped for a character the font has


def test_pdf_rewrite_too_long_to_fit_is_skipped_not_overlapped():
    long = "Ran 4 brand accounts " * 12
    res = apply_to_original("cv.pdf", make_pdf(), [("Responsible for managing social accounts.", long)])
    assert res.skipped == ["Responsible for managing social accounts."]
    assert "Responsible for managing social accounts." in page_text(res.data)


def test_pdf_line_not_in_file_is_skipped():
    res = apply_to_original("cv.pdf", make_pdf(), [("Led a team of forty engineers at Globex.", "Something")])
    assert res.skipped and not res.applied


def test_docx_keeps_paragraph_formatting():
    d = Document()
    p = d.add_paragraph()
    run = p.add_run("Helped with email ")
    run.bold = True
    p.add_run("campaigns.")
    buf = io.BytesIO()
    d.save(buf)
    res = apply_to_original("cv.docx", buf.getvalue(), [("Helped with email campaigns.", "Wrote weekly newsletters.")])
    out = Document(io.BytesIO(res.data)).paragraphs[0]
    assert out.text == "Wrote weekly newsletters." and out.runs[0].bold


def test_rule_based_split_finds_sections_entries_and_joins_wrapped_lines():
    text = plain_text(
        "Test Person\ntest@example.com | +91 98765 43210\nTECHNICAL SKILLS\nLanguages: Python, SQL,\nGo, Rust\n"
        "EXPERIENCE\nAcme Corp Mar. 2024 – Present\nSoftware Developer Pune, India\n"
        "· Built an LLM system that converts questions into SQL, supporting joins,\nfilters and nested queries\n"
        "· Cut latency by 40%\nPROJECTS\nAIRES | React, FastAPI\n• Built a resume coach\nEDUCATION\n"
        "Some College Mar. 2021 – May 2025\nB.Tech CGPA:8.2"
    )
    doc = _plain_document(text)
    assert doc["name"] == "Test Person" and "test@example.com" in doc["contact"]
    assert [s["title"] for s in doc["sections"]] == ["Technical Skills", "Experience", "Projects", "Education"]
    skills, exp, projects, edu = doc["sections"]
    assert skills["entries"][0]["bullets"] == ["Languages: Python, SQL, Go, Rust"]
    job = exp["entries"][0]
    assert (job["title"], job["subtitle"], job["dates"]) == ("Acme Corp", "Software Developer Pune, India", "Mar. 2024 - Present")
    assert job["bullets"] == ["Built an LLM system that converts questions into SQL, supporting joins, filters and nested queries",
                              "Cut latency by 40%"]
    assert projects["entries"][0]["title"] == "AIRES | React, FastAPI"
    assert edu["entries"][0]["dates"] == "Mar. 2021 - May 2025"
    assert _coverage(text, doc) == 1.0


def test_download_original_endpoint(client, outbox):
    _, a = signup(client, client_id="orig-a")
    ha = bearer(a.json()["accessToken"], "orig-a")
    client.post("/api/auth/verify-email", json={"token": link_token(outbox[-1])})
    r = client.post("/api/resume", files={"file": ("my cv.pdf", make_pdf(), "application/pdf")}, headers=ha)
    rid = r.json()["id"]
    imp = client.get(f"/api/resume/{rid}/improve", headers=ha).json()
    iid = imp["improvementId"]

    # Nothing accepted yet
    assert client.get(f"/api/improvements/{iid}/original", headers=ha).status_code == 400

    # Mock rewrites r2 and r3 target lines in this PDF; r5 is too long to fit on its line
    client.put(f"/api/improvements/{iid}/decisions", json={"decisions": {
        "r2": {"status": "accepted", "text": "Ran 4 brand accounts for consumer clients."},
        "r3": {"status": "accepted"},
        "r5": {"status": "accepted", "text": "Meta Ads, Mailchimp, Canva, Google Analytics, Notion, " * 6},
    }}, headers=ha)
    res = client.get(f"/api/improvements/{iid}/original", headers=ha)
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/pdf"
    assert 'filename="my cv (improved).pdf"' in res.headers["content-disposition"]
    assert res.headers["x-applied-count"] == "2"
    assert json.loads(unquote(res.headers["x-skipped-lines"])) == ["Word, Email, Internet"]
    text = page_text(res.content)
    assert "Ran 4 brand accounts for consumer clients." in text and "Responsible for managing" not in text
    assert "Wrote and A/B tested weekly newsletters" in text

    # Another account can't download it
    _, b = signup(client, client_id="orig-b")
    hb = bearer(b.json()["accessToken"], "orig-b")
    assert client.get(f"/api/improvements/{iid}/original", headers=hb).status_code == 404
