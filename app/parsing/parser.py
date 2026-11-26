"""Layout-aware resume parser with OCR fallback and provenance.

Every extracted field carries: value, span [start, end) into the canonical text, page, bbox (when known),
the extraction method and a confidence in [0, 1]. A claim can therefore always be traced back to the page.

Pipeline per file:
  PDF  -> PyMuPDF text blocks (with bbox, font size, colour) -> column-aware reading order
          -> if a page has (almost) no text layer -> OCR fallback (RapidOCR, ONNX, offline)
  DOCX -> python-docx paragraphs + tables in body order
Hidden text (white or < 3pt) is kept out of the canonical text and reported separately, because it is the
classic carrier for prompt-injection.
"""
import re
import time
from datetime import date
from pathlib import Path

from . import skills as sk

PARSER_ID = "layout-parser-pymupdf"
OCR_ID = "rapidocr-onnx-ppocrv4"

SECTION_ALIASES = {
    "summary": ["summary", "profile", "about me", "objective", "professional summary"],
    "experience": ["experience", "work experience", "employment history", "professional experience", "work history"],
    "skills": ["skills", "technical skills", "core skills", "skills & tools", "technologies"],
    "education": ["education", "academic background", "qualifications"],
    "projects": ["projects", "selected projects"],
    "certifications": ["certifications", "certificates", "licenses"],
    "contact": ["contact", "contact details"],
    "personal": ["personal", "personal details", "personal information"],
}
_SEC_LOOKUP = {a: k for k, v in SECTION_ALIASES.items() for a in v}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{8,}\d")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
DATE_RANGE_RE = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})\s*[-\u2013\u2014to]+\s*"
    r"(Present|Current|Now|(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4}))",
    re.IGNORECASE)
DEGREE_RE = re.compile(r"\b(PhD|Ph\.D\.|MS|M\.S\.|MSc|BS|B\.S\.|BSc|BE|BBA|MBA|BFA|MA|BA)\b[^,\n]{0,60}")
YEAR_RE = re.compile(r"\((\d{4})\)|\b(19[6-9]\d|20[0-3]\d)\b")
TODAY = date(2026, 11, 1)

_ocr_engine = None


def _get_ocr():
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr_engine = RapidOCR()
    return _ocr_engine


class Doc:
    """Accumulates canonical text and block provenance."""

    def __init__(self):
        self.parts, self.blocks, self.hidden, self.pos = [], [], [], 0

    def add(self, text, page, bbox=None, method="text", conf=1.0):
        text = re.sub(r"[ \t]+", " ", text).strip()
        if not text:
            return
        start = self.pos
        self.parts.append(text + "\n")
        self.pos += len(text) + 1
        self.blocks.append({"start": start, "end": start + len(text), "page": page,
                            "bbox": [round(v, 1) for v in bbox] if bbox else None, "method": method, "conf": round(conf, 3)})

    @property
    def text(self):
        return "".join(self.parts)


def _order_blocks(blocks, page_width):
    """Column-aware reading order: detect a narrow left sidebar and read the main column first."""
    left = [b for b in blocks if b["x1"] < page_width * 0.36]
    right = [b for b in blocks if b["x0"] > page_width * 0.30]
    if len(left) >= 3 and len(right) >= 3 and len(left) + len(right) >= len(blocks) * 0.9:
        main = sorted([b for b in blocks if b not in left], key=lambda b: (round(b["y0"]), b["x0"]))
        side = sorted(left, key=lambda b: (round(b["y0"]), b["x0"]))
        return main + side, True
    return sorted(blocks, key=lambda b: (round(b["y0"]), b["x0"])), False


def _parse_pdf(path, doc: Doc, meta):
    import pymupdf as fitz
    pdf = fitz.open(str(path))
    meta["pages"] = len(pdf)
    for pno, page in enumerate(pdf, start=1):
        d = page.get_text("dict")
        blocks = []
        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            vis_lines, hid_lines = [], []
            for ln in b["lines"]:
                vis, hid = [], []
                for s in ln["spans"]:
                    white = s.get("color", 0) == 0xFFFFFF
                    tiny = s.get("size", 10) < 3
                    (hid if (white or tiny) else vis).append(s["text"])
                if "".join(vis).strip():
                    vis_lines.append("".join(vis))
                if "".join(hid).strip():
                    hid_lines.append("".join(hid))
            if hid_lines:
                doc.hidden.append({"page": pno, "text": " ".join(hid_lines), "reason": "white or <3pt text"})
            if vis_lines:
                x0, y0, x1, y1 = b["bbox"]
                for ln_text in vis_lines:
                    blocks.append({"text": ln_text, "x0": x0, "y0": y0, "x1": x1, "y1": y1})
        if sum(len(b["text"]) for b in blocks) < 40:
            _ocr_page(page, pno, doc, meta)
            continue
        ordered, two_col = _order_blocks(blocks, page.rect.width)
        meta["layout"] = "two_column" if two_col else meta.get("layout", "single_column")
        for b in ordered:
            doc.add(b["text"], pno, (b["x0"], b["y0"], b["x1"], b["y1"]), "pdf_text", 0.99)
    pdf.close()


def _ocr_page(page, pno, doc: Doc, meta):
    meta["ocr_pages"] = meta.get("ocr_pages", 0) + 1
    meta["models"].add(OCR_ID)
    import numpy as np
    pix = page.get_pixmap(dpi=200)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 4:
        img = img[:, :, :3]
    t0 = time.perf_counter()
    result, _ = _get_ocr()(img)
    meta.setdefault("ocr_ms", []).append(round((time.perf_counter() - t0) * 1000, 1))
    scale = 72 / 200
    lines = []
    for box, text, score in (result or []):
        xs = [p[0] for p in box]; ys = [p[1] for p in box]
        lines.append({"text": text, "x0": min(xs) * scale, "y0": min(ys) * scale, "x1": max(xs) * scale,
                      "y1": max(ys) * scale, "conf": float(score)})
    # merge OCR fragments that sit on the same visual line
    lines.sort(key=lambda b: (round(b["y0"] / 4), b["x0"]))
    merged = []
    for ln in lines:
        if merged and abs(merged[-1]["y0"] - ln["y0"]) < 4 and ln["x0"] - merged[-1]["x1"] < 40:
            m = merged[-1]
            m["text"] += " " + ln["text"]; m["x1"] = ln["x1"]; m["conf"] = min(m["conf"], ln["conf"])
        else:
            merged.append(dict(ln))
    from .ocr_fix import fix_spacing
    for m in merged:
        m["text"] = fix_spacing(m["text"])
    ordered, _ = _order_blocks(merged, page.rect.width)
    for b in ordered:
        doc.add(b["text"], pno, (b["x0"], b["y0"], b["x1"], b["y1"]), "ocr", b["conf"])


def _parse_docx(path, doc: Doc, meta):
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(str(path))
    meta["pages"] = 1
    idx = 0

    def handle_par(p):
        nonlocal idx
        vis, hid = [], []
        for r in p.runs:
            col = r.font.color.rgb if r.font.color is not None and r.font.color.type is not None else None
            tiny = r.font.size is not None and r.font.size.pt < 3
            white = str(col) == "FFFFFF"
            (hid if (tiny or white) else vis).append(r.text)
        if not p.runs:
            vis.append(p.text)
        if "".join(hid).strip():
            doc.hidden.append({"page": 1, "text": "".join(hid), "reason": "white or <3pt run"})
        style = (p.style.name or "").lower() if p.style is not None else ""
        txt = "".join(vis)
        if style.startswith("list") and txt.strip():
            txt = "- " + txt
        doc.add(txt, 1, None, "docx", 0.99)
        idx += 1

    for child in d.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            handle_par(Paragraph(child, d))
        elif tag == "tbl":
            for row in Table(child, d).rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    doc.add(", ".join(cells), 1, None, "docx_table", 0.98)


def _sections(doc: Doc):
    """Detect section headings and return list of {name, start, end}."""
    heads = []
    for b in doc.blocks:
        t = doc.text[b["start"]:b["end"]].strip().lower().rstrip(":")
        if t in _SEC_LOOKUP and len(t) < 40:
            heads.append((_SEC_LOOKUP[t], b["start"], b["end"]))
    out = []
    for i, (name, s, e) in enumerate(heads):
        end = heads[i + 1][1] if i + 1 < len(heads) else len(doc.text)
        out.append({"name": name, "start": s, "end": end, "heading_end": e})
    return out


def _section_at(sections, pos):
    for s in sections:
        if s["start"] <= pos < s["end"]:
            return s["name"]
    return "header"


def _block_at(doc: Doc, pos):
    for b in doc.blocks:
        if b["start"] <= pos <= b["end"]:
            return b
    return doc.blocks[-1] if doc.blocks else {"page": 1, "bbox": None, "method": "?", "conf": 0.5}


def _field(doc, value, start, end, conf_scale=1.0):
    b = _block_at(doc, start)
    return {"value": value, "span": [start, end], "page": b["page"], "bbox": b["bbox"], "method": b["method"],
            "confidence": round(b["conf"] * conf_scale, 3)}


def _months(m1, y1, m2, y2):
    return (y2 * 12 + m2) - (y1 * 12 + m1) + 1


def extract_fields(doc: Doc):
    text = doc.text
    sections = _sections(doc)
    fields = {}
    # name: first block that looks like 2-4 capitalised words
    for b in doc.blocks[:4]:
        t = text[b["start"]:b["end"]].strip()
        if 2 <= len(t.split()) <= 4 and all(w[:1].isupper() for w in t.split()) and not EMAIL_RE.search(t):
            fields["name"] = _field(doc, t, b["start"], b["end"], 0.9)
            break
    m = EMAIL_RE.search(text)
    if m:
        fields["email"] = _field(doc, m.group(0), m.start(), m.end())
    m = PHONE_RE.search(text)
    if m:
        fields["phone"] = _field(doc, re.sub(r"\s+", " ", m.group(0)).strip(), m.start(), m.end(), 0.95)
    # experience entries
    exp_entries, intervals = [], []
    for m in DATE_RANGE_RE.finditer(text):
        m1, y1 = MONTHS[m.group(1)[:3].lower()], int(m.group(2))
        if m.group(3).lower() in ("present", "current", "now"):
            m2, y2 = TODAY.month - 1, TODAY.year
        else:
            m2, y2 = MONTHS[m.group(4)[:3].lower()], int(m.group(5))
        if y2 * 12 + m2 < y1 * 12 + m1 or y1 < 1960:
            continue
        # title/company = the line just before the date line
        line_start = text.rfind("\n", 0, m.start()) + 1
        prev_start = text.rfind("\n", 0, max(0, line_start - 1)) + 1
        title_line = text[prev_start:line_start].strip()
        exp_entries.append({**_field(doc, m.group(0), m.start(), m.end()), "title_company": title_line,
                            "months": _months(m1, y1, m2, y2)})
        intervals.append((y1 * 12 + m1, y2 * 12 + m2))
    # merge overlapping intervals so concurrent jobs are not double counted
    total = 0
    for s, e in sorted(_merge(intervals)):
        total += e - s + 1
    fields["experience"] = exp_entries
    fields["years_experience"] = {"value": round(total / 12, 1), "derived_from": [e["span"] for e in exp_entries],
                                  "confidence": round(min([e["confidence"] for e in exp_entries] or [0.3]), 3)}
    # education
    edu_sec = next((s for s in sections if s["name"] == "education"), None)
    scope = (edu_sec["start"], edu_sec["end"]) if edu_sec else (0, len(text))
    m = DEGREE_RE.search(text, scope[0], scope[1])
    if m:
        deg = m.group(0).strip().rstrip(",")
        fields["degree"] = _field(doc, deg, m.start(), m.start() + len(deg), 0.9 if edu_sec else 0.6)
        ym = YEAR_RE.search(text, m.end(), min(len(text), m.end() + 80))
        if ym:
            fields["grad_year"] = _field(doc, int(ym.group(1) or ym.group(2)), ym.start(), ym.end(), 0.9)
    # skills with evidence spans and the section they occur in
    mentions = []
    for s in sk.find_skills(text):
        sec = _section_at(sections, s["start"])
        b = _block_at(doc, s["start"])
        mentions.append({**s, "section": sec, "page": b["page"], "bbox": b["bbox"], "confidence": b["conf"]})
    skills = {}
    for mm in mentions:
        e = skills.setdefault(mm["skill"], {"skill": mm["skill"], "name": sk.display(mm["skill"]), "mentions": [],
                                            "in_experience": False, "in_skills_list": False})
        e["mentions"].append({k: mm[k] for k in ("surface", "start", "end", "section", "page", "kind", "confidence")})
        e["in_experience"] |= mm["section"] in ("experience", "projects", "summary")
        e["in_skills_list"] |= mm["section"] in ("skills", "header", "contact") or mm["section"] not in ("experience", "projects", "summary", "education")
    fields["skills"] = sorted(skills.values(), key=lambda x: x["skill"])
    return fields, sections


def _merge(iv):
    out = []
    for s, e in sorted(iv):
        if out and s <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def parse_file(path):
    path = Path(path)
    t0 = time.perf_counter()
    doc = Doc()
    meta = {"file": path.name, "format": path.suffix.lower().lstrip("."), "models": {PARSER_ID}, "layout": "single_column"}
    if path.suffix.lower() == ".pdf":
        _parse_pdf(path, doc, meta)
        if meta.get("ocr_pages"):
            meta["format"] = "scan" if meta["ocr_pages"] == meta["pages"] else "pdf_mixed"
    elif path.suffix.lower() == ".docx":
        _parse_docx(path, doc, meta)
    elif path.suffix.lower() in (".txt", ".md"):
        meta["pages"] = 1
        for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            doc.add(ln, 1, None, "text", 0.99)
    else:
        raise ValueError(f"unsupported file type: {path.suffix}")
    fields, sections = extract_fields(doc)
    confs = [b["conf"] for b in doc.blocks] or [0]
    return {
        "text": doc.text,
        "blocks": doc.blocks,
        "sections": sections,
        "fields": fields,
        "hidden_text": doc.hidden,
        "meta": {**meta, "models": sorted(meta["models"]), "n_chars": len(doc.text),
                 "mean_confidence": round(sum(confs) / len(confs), 3),
                 "parse_ms": round((time.perf_counter() - t0) * 1000, 1)},
    }
