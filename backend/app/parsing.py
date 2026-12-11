"""Pull plain text out of an uploaded resume."""
import io
import re

from docx import Document
from pypdf import PdfReader


class UnreadableResume(ValueError):
    pass


def extract_text(filename: str, data: bytes) -> str:
    try:
        return _extract_text(filename, data)
    except UnreadableResume:
        raise
    except Exception as exc:  # damaged or mislabeled files: pypdf/python-docx raise many error types
        raise UnreadableResume("That file looks damaged or isn't really a PDF/Word document. Try exporting it again.") from exc


def _extract_text(filename: str, data: bytes) -> str:
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif ext == "docx":
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        text = "\n".join(parts)
    elif ext == "doc":
        # Legacy binary Word: keep runs of readable characters. Rough, but no system deps.
        raw = data.decode("latin-1", errors="ignore")
        text = "\n".join(m.group(0) for m in re.finditer(r"[\x20-\x7E\n\r\t]{4,}", raw))
    else:
        raise UnreadableResume("Only PDF, DOC and DOCX files are supported.")

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 80:
        raise UnreadableResume("Couldn't read any text from that file. If it's a scanned PDF, export it with selectable text.")
    return text
