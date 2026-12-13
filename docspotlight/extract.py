"""Pull plain text out of documents. Runs inside worker processes, so keep it import-light and crash-tolerant.

extract_file(path) -> (status, [(page_or_None, text), ...])
status: "ok" | "scanned" | "empty" | "error"
"""
from __future__ import annotations
import os
import re
import zipfile
import xml.etree.ElementTree as ET

MAX_CHUNK = 3000
MAX_PDF_PAGES = 3000
MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_XLSX_CELLS = 300_000

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def chunk(text: str, page: int | None = None, size: int = MAX_CHUNK) -> list[tuple[int | None, str]]:
    """Split long text into passages (breaking on paragraph/line ends) so snippets and ranking stay precise."""
    text = re.sub(r"[ \t\u00a0]+", " ", text).strip()
    if not text:
        return []
    if len(text) <= size:
        return [(page, text)]
    out, buf = [], ""
    for para in re.split(r"(?<=\n)", text):
        while len(para) > size:  # a single enormous line
            if buf:
                out.append((page, buf.strip())); buf = ""
            out.append((page, para[:size])); para = para[size:]
        if len(buf) + len(para) > size and buf:
            out.append((page, buf.strip())); buf = ""
        buf += para
    if buf.strip():
        out.append((page, buf.strip()))
    return out


# ---------------------------------------------------------------- formats
def _pdf(path):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            return "error", []
        n = min(doc.page_count, MAX_PDF_PAGES)
        out, total = [], 0
        for i in range(n):
            t = doc[i].get_text("text") or ""
            total += len(t.strip())
            out += chunk(t, i + 1)
        if n and total < 30 * n:  # almost no text per page: a scan
            return "scanned", out
        return ("ok" if out else "empty"), out
    finally:
        doc.close()


def _xml_paragraphs(xml_bytes: bytes, para_tag: str, text_tag: str, extra_space=()) -> str:
    root = ET.fromstring(xml_bytes)
    lines = []
    for p in root.iter(para_tag):
        parts = []
        for el in p.iter():
            if el.tag == text_tag and el.text:
                parts.append(el.text)
            elif el.tag in extra_space:
                parts.append(" ")
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _docx(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        parts = ["word/document.xml"] + sorted(
            n for n in names if re.match(r"word/(header|footer|footnotes|endnotes)\d*\.xml$", n))
        texts = []
        for n in parts:
            if n in names:
                texts.append(_xml_paragraphs(z.read(n), _W + "p", _W + "t", (_W + "tab", _W + "br")))
    out = chunk("\n".join(t for t in texts if t))
    return ("ok" if out else "empty"), out


def _pptx(path):
    out = []
    with zipfile.ZipFile(path) as z:
        slides = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                        key=lambda n: int(re.findall(r"\d+", n)[-1]))
        for n in slides:
            num = int(re.findall(r"\d+", n)[-1])
            out += chunk(_xml_paragraphs(z.read(n), _A + "p", _A + "t"), num)
        notes = [n for n in z.namelist() if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)]
        for n in notes:
            num = int(re.findall(r"\d+", n)[-1])
            out += chunk(_xml_paragraphs(z.read(n), _A + "p", _A + "t"), num)
    return ("ok" if out else "empty"), out


def _xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out, cells = [], 0
    try:
        for ws in wb.worksheets:
            lines = [f"[{ws.title}]"]
            for row in ws.iter_rows(values_only=True):
                vals = [str(v) for v in row if v is not None and str(v).strip() != ""]
                if vals:
                    lines.append(" | ".join(vals))
                    cells += len(vals)
                if cells > MAX_XLSX_CELLS:
                    break
            out += chunk("\n".join(lines))
            if cells > MAX_XLSX_CELLS:
                break
    finally:
        wb.close()
    return ("ok" if len(out) else "empty"), out


def _read_text_file(path) -> str:
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_BYTES)
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def _plain(path):
    out = chunk(_read_text_file(path))
    return ("ok" if out else "empty"), out


def _rtf(path):
    t = _read_text_file(path)
    t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", "replace"), t)
    t = re.sub(r"\\par[d]?", "\n", t)
    t = re.sub(r"\{\\\*[^{}]*\}", "", t)
    t = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", t)
    t = re.sub(r"[{}]", "", t)
    out = chunk(t)
    return ("ok" if out else "empty"), out


def _odf(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("content.xml").decode("utf-8", "replace")
    text = re.sub(r"</text:(p|h)>|<text:line-break/>|</table:table-row>", "\n", xml)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&amp;", "&", re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", text)))
    out = chunk(text)
    return ("ok" if out else "empty"), out


HANDLERS = {
    ".pdf": _pdf, ".docx": _docx, ".pptx": _pptx, ".xlsx": _xlsx, ".xlsm": _xlsx,
    ".txt": _plain, ".md": _plain, ".csv": _plain, ".rtf": _rtf,
    ".odt": _odf, ".ods": _odf, ".odp": _odf,
}


def extract_file(path: str):
    ext = os.path.splitext(path)[1].lower()
    handler = HANDLERS.get(ext)
    if handler is None:
        return "empty", []
    try:
        return handler(path)
    except Exception:
        return "error", []
