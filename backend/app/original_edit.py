"""Apply accepted rewrites inside the user's original file, keeping its design.

PDF: find each original line's words on the page, remove just that text, and write the new
text in the same place, size and colour (PyMuPDF). The rewrite has to fit in the lines the
original used; if it doesn't, the original is left as it was and reported back.

DOCX: replace the paragraph's text and keep its first run's formatting (python-docx).
"""
import io
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import pymupdf
from docx import Document

# Bullet characters LaTeX and Word put in front of lines; they're layout, not wording
_MARKERS = "•·∗*▪●○■◦–-‣⁃"
_MIN_SCALE = 0.88  # how far the font may shrink to make a longer rewrite fit


@dataclass
class Result:
    data: bytes
    applied: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # original lines that couldn't be replaced


# Characters the AI likes that many fonts (and the standard PDF fonts) don't have
_ASCII = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u00a0": " ", "\u202f": " ", "\u2009": " "})


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_ASCII)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _plain(text).lower())


def _strip_marker(text: str) -> str:
    return text.strip().lstrip(_MARKERS).strip()


def apply_to_original(filename: str, data: bytes, rewrites: list[tuple[str, str]]) -> Result:
    """rewrites: (original line, new text) pairs."""
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        return _apply_pdf(data, rewrites)
    if ext == "docx":
        return _apply_docx(data, rewrites)
    raise ValueError("Only PDF and DOCX files can be edited in their original layout.")


# ---------- PDF ----------

@dataclass
class _Word:
    page: int
    rect: pymupdf.Rect
    text: str
    line_key: tuple
    token_index: int  # position of this word's first token in the page token list


def _page_words(page, page_no: int):
    """Words with letters or digits (for matching), plus every word per visual line (for removal)."""
    words, tokens, owners, raw_lines = [], [], [], {}
    for x0, y0, x1, y1, text, block, line, _ in page.get_text("words", sort=True):
        toks = _tokens(text)
        raw_lines.setdefault((block, line), []).append((pymupdf.Rect(x0, y0, x1, y1), bool(toks)))
        if not toks:
            continue  # bullet markers, symbols like + and arrows, icons
        w = _Word(page_no, pymupdf.Rect(x0, y0, x1, y1), text, (block, line), len(tokens))
        words.append(w)
        tokens.extend(toks)
        owners.extend([w] * len(toks))
    return words, tokens, owners, raw_lines


def _find(tokens: list[str], owners: list[_Word], target: list[str]):
    """Best window of page tokens matching the target tokens; returns the matched words."""
    n = len(target)
    if not n or len(tokens) < max(1, n // 2):
        return None, 0.0
    first, last = target[0], target[-1]
    best, best_score = None, 0.0
    starts = [i for i, t in enumerate(tokens) if t == first] or range(len(tokens))
    for i in starts:
        for size in {n - 1, n, n + 1}:
            if size <= 0 or i + size > len(tokens):
                continue
            window = tokens[i:i + size]
            score = SequenceMatcher(None, window, target, autojunk=False).ratio()
            if window[-1] != last:
                score -= 0.05
            if score > best_score:
                best, best_score = (i, i + size), score
    if not best:
        return None, 0.0
    seen, words = set(), []
    for w in owners[best[0]:best[1]]:
        if id(w) not in seen:
            seen.add(id(w))
            words.append(w)
    return words, best_score


def _span_style(page, rect: pymupdf.Rect):
    """Font, size, colour and baseline of the text at rect."""
    best = None
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                r = pymupdf.Rect(span["bbox"])
                if r.intersects(rect) and span["text"].strip() and _tokens(span["text"]):
                    area = abs(r & rect)
                    if not best or area > best[0]:
                        best = (area, span)
    return best[1] if best else None


# Plain stand-ins for characters the standard PDF fonts don't have
_SUBSTITUTES = {"\u2192": "->", "\u2190": "<-", "\u2194": "<->", "\u2265": ">=", "\u2264": "<=", "\u00d7": "x",
                "\u2248": "~", "\u2713": "", "\u2605": "*", "\u2217": "*"}


def _in_standard_font(c: str) -> bool:
    # The standard 14 PDF fonts are written with Western (cp1252) encoding
    try:
        c.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _drawable(kind: str, font, text: str) -> str:
    ok = _in_standard_font if kind == "base14" else (lambda c: font.has_glyph(ord(c)))
    return "".join(c if c.isspace() or ok(c) else _SUBSTITUTES.get(c, "") for c in text)


_SANS = ("heros", "helvet", "arial", "sans", "inter", "roboto", "calibri", "lato", "open", "source", "segoe", "verdana", "nunito", "montserrat", "poppins")
_SERIF = ("times", "termes", "cmr", "lmroman", "serif", "georgia", "garamond", "cambria", "palatino", "pagella", "book")


def _chars_in_font(page, fontname: str) -> set[str]:
    chars = set()
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for sp in line["spans"]:
                if sp["font"] == fontname:
                    chars.update(sp["text"])
    return chars


def _pick_font(doc, page, span, text: str):
    """Use the embedded font if it has every character we need, else the closest standard font."""
    name = span["font"].split("+")[-1]
    for xref, _, _, basefont, refname, _ in page.get_fonts():
        if basefont.split("+")[-1] != name:
            continue
        try:
            buf = doc.extract_font(xref)[3]
            # Embedded fonts are usually subsets holding only the characters the file already uses
            # (and may claim glyphs they don't really have), so trust only characters seen in this font
            used = _chars_in_font(page, span["font"])
            # It also needs a real space glyph, or text extraction (and ATS parsers) read the line as one word
            if buf and all(c in used for c in text if not c.isspace()):
                font = pymupdf.Font(fontbuffer=buf)
                if font.has_glyph(32) and all(font.has_glyph(ord(c)) for c in text if not c.isspace()):
                    return font, ("embedded", f"Air{xref}", buf)
        except Exception:
            pass
        break
    lower = name.lower()
    bold = span["flags"] & 16 or "bold" in lower
    italic = span["flags"] & 2 or "italic" in lower or "oblique" in lower
    # Go by the font's name first: TeX fonts often set the serif flag wrongly
    if "mono" in lower or "courier" in lower or "consol" in lower:
        code = "cour"
    elif any(k in lower for k in _SANS):
        code = "helv"
    elif any(k in lower for k in _SERIF) or span["flags"] & 4:
        code = "tiro"
    elif span["flags"] & 8:
        code = "cour"
    else:
        code = "helv"
    base = {"helv": ("helv", "hebo", "heit", "hebi"), "tiro": ("tiro", "tibo", "tiit", "tibi"), "cour": ("cour", "cobo", "coit", "cobi")}[code]
    fontname = base[(1 if bold else 0) + (2 if italic else 0)]
    return pymupdf.Font(fontname), ("base14", fontname, None)


def _rule_right(page, x0: float, y: float) -> float | None:
    """Right end of the nearest horizontal rule (like a section underline) above y that spans x0:
    resumes draw these across the full column width."""
    best = None
    for drawing in page.get_drawings():
        r = drawing["rect"]
        if r.height <= 2.5 and r.width > 150 and r.x0 <= x0 + 1 and r.x1 > x0 and r.y1 <= y:
            if best is None or r.y1 > best.y1:
                best = r
    return best.x1 if best else None


def _column_right(page, raw_lines: dict, rows) -> float:
    """Right edge of the column these lines sit in: the section rule's end when there is one,
    else the furthest any line at the same indent (sibling bullets) reaches. Never wider, so
    text can't spill into a neighbouring column."""
    right = max(w.rect.x1 for ws in rows for w in ws)
    rule = _rule_right(page, rows[0][0].rect.x0, rows[0][0].rect.y0)
    if rule:
        return max(right, rule)
    for ws in rows:
        start = ws[0].rect.x0
        for key, words in raw_lines.items():
            line_start = min(r.x0 for r, has in words if has) if any(has for _, has in words) else None
            if line_start is not None and abs(line_start - start) < 3:
                right = max(right, max(r.x1 for r, _ in words))
    return right


def _wrap(font, size: float, text: str, widths: list[float]):
    """Greedy word wrap into the given line widths; None if it doesn't fit."""
    words, lines, i = text.split(), [], 0
    for width in widths:
        line = ""
        while i < len(words):
            trial = f"{line} {words[i]}".strip()
            if font.text_length(trial, fontsize=size) <= width or not line and font.text_length(trial, fontsize=size) <= width:
                line = trial
                i += 1
            else:
                break
        lines.append(line)
    return lines if i == len(words) else None


def _apply_pdf(data: bytes, rewrites: list[tuple[str, str]]) -> Result:
    doc = pymupdf.open(stream=data, filetype="pdf")
    pages = [_page_words(page, n) for n, page in enumerate(doc)]
    result = Result(b"")
    plans = []
    for before, after in rewrites:
        target = _tokens(_strip_marker(before))
        found = None
        for words, tokens, owners, _ in pages:
            match, score = _find(tokens, owners, target)
            if match and score >= 0.85 and (not found or score > found[1]):
                found = (match, score)
        if not found:
            result.skipped.append(before)
            continue
        plans.append((before, _plain(_strip_marker(after)), found[0]))

    for before, after, words in plans:
        page = doc[words[0].page]
        # Group the matched words into the visual lines they sit on
        lines: dict[tuple, list[_Word]] = {}
        for w in words:
            lines.setdefault(w.line_key, []).append(w)
        rows = sorted(lines.values(), key=lambda ws: (ws[0].rect.y0, ws[0].rect.x0))
        span = _span_style(page, rows[0][0].rect)
        if not span:
            result.skipped.append(before)
            continue
        font, (kind, fontname, buf) = _pick_font(doc, page, span, after)
        after = _drawable(kind, font, after)
        # Each line keeps its own start; it may run to the right edge of the text block it's in
        block_right = _column_right(page, pages[words[0].page][3], rows)
        starts = [ws[0].rect.x0 for ws in rows]
        widths = [block_right - x + 0.5 for x in starts]
        size, wrapped = span["size"], None
        while size >= span["size"] * _MIN_SCALE and wrapped is None:
            wrapped = _wrap(font, size, after, widths)
            if wrapped is None:
                size -= 0.25
        if wrapped is None:
            result.skipped.append(before)
            continue
        baselines = []
        for ws in rows:
            st = _span_style(page, ws[0].rect)
            baselines.append(st["origin"][1] if st else ws[0].rect.y1 - ws[0].rect.height * 0.22)
        # Remove only the old line's text (symbols like + and arrows included): no white boxes,
        # so backgrounds, rules and the bullet marker stay
        raw_lines = pages[words[0].page][3]
        for ws in rows:
            raw = raw_lines[ws[0].line_key]
            x_min, x_max = min(w.rect.x0 for w in ws), max(w.rect.x1 for w in ws)
            last_word = max((r for r, has in raw if has), key=lambda r: r.x1)
            if abs(last_word.x1 - x_max) < 0.5:  # the rewrite runs to the end of this line
                x_max = max(r.x1 for r, _ in raw)
            for r, _ in raw:
                if r.x0 >= x_min - 0.5 and r.x1 <= x_max + 0.5:
                    page.add_redact_annot(r + (0, 0.6, 0, -0.6), fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        if kind == "embedded":
            page.insert_font(fontname=fontname, fontbuffer=buf)
        color = pymupdf.sRGB_to_pdf(span["color"])
        for x, y, line in zip(starts, baselines, wrapped):
            if line:
                page.insert_text((x, y), line, fontsize=size, color=color, fontname=fontname)
        result.applied.append(before)

    out = io.BytesIO()
    doc.save(out, garbage=3, deflate=True)
    result.data = out.getvalue()
    return result


# ---------- DOCX ----------

def _apply_docx(data: bytes, rewrites: list[tuple[str, str]]) -> Result:
    document = Document(io.BytesIO(data))
    paragraphs = list(document.paragraphs)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(cell.paragraphs)
    result = Result(b"")
    for before, after in rewrites:
        target = _tokens(_strip_marker(before))
        best, best_score = None, 0.0
        for p in paragraphs:
            toks = _tokens(p.text)
            if not toks:
                continue
            score = SequenceMatcher(None, toks, target, autojunk=False).ratio()
            if score > best_score:
                best, best_score = p, score
        if not best or best_score < 0.85 or not best.runs:
            result.skipped.append(before)
            continue
        runs = [r for r in best.runs if r.text]
        lead = re.match(rf"^\s*[{re.escape(_MARKERS)}]?\s*", best.text).group(0)  # keep a typed bullet
        runs[0].text = lead + _strip_marker(after)
        for r in runs[1:]:
            r.text = ""
        result.applied.append(before)
    out = io.BytesIO()
    document.save(out)
    result.data = out.getvalue()
    return result
