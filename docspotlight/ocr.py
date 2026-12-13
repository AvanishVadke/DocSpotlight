"""Optional OCR for scanned PDFs and pictures, using RapidOCR (pure pip install, no extra programs).

Runs in ONE separate long-lived process so it can be stopped instantly when the app closes.
"""
from __future__ import annotations
import importlib.util
import io
import os

from .extract import chunk

MAX_PAGES = 150
MIN_CONFIDENCE = 0.45
RENDER_DPI = 200


def available() -> bool:
    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


_engine = None


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        try:
            _engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)  # leave CPU for the user
        except TypeError:
            _engine = RapidOCR()
    return _engine


def _read_image_bytes(png_bytes: bytes) -> str:
    result, _ = _get_engine()(png_bytes)
    if not result:
        return ""
    lines = [text for _box, text, conf in result if float(conf) >= MIN_CONFIDENCE and text.strip()]
    return "\n".join(lines)


def ocr_file(path: str):
    """-> (status, [(page, text), ...]) with status "ok" | "empty" | "error"."""
    ext = os.path.splitext(path)[1].lower()
    try:
        pages = []
        if ext == ".pdf":
            import pymupdf
            pymupdf.TOOLS.mupdf_display_errors(False)
            doc = pymupdf.open(path)
            try:
                if doc.needs_pass:
                    return "error", []
                for i in range(min(doc.page_count, MAX_PAGES)):
                    pix = doc[i].get_pixmap(dpi=RENDER_DPI)
                    if max(pix.width, pix.height) > 3500:  # huge page: render smaller
                        pix = doc[i].get_pixmap(dpi=RENDER_DPI * 3500 // max(pix.width, pix.height))
                    pages += chunk(_read_image_bytes(pix.tobytes("png")), i + 1)
            finally:
                doc.close()
        else:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGB")
                if max(im.size) > 3500:
                    im.thumbnail((3500, 3500))
                buf = io.BytesIO()
                im.save(buf, "PNG")
            pages = chunk(_read_image_bytes(buf.getvalue()), None)
        return ("ok" if pages else "empty"), pages
    except Exception:
        return "error", []


def worker_main(conn):
    """Child process loop: receive a path, send back the result. None = quit."""
    try:
        while True:
            path = conn.recv()
            if path is None:
                return
            conn.send(ocr_file(path))
    except (EOFError, OSError, KeyboardInterrupt):
        return
