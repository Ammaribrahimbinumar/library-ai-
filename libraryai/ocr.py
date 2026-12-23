from __future__ import annotations
import os
from pathlib import Path
import fitz
import pytesseract
from PIL import Image

ALLOWED_LANGUAGES = {"eng", "urd", "ara"}
MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PAGES = 25

def _configure_tesseract() -> None:
    configured = os.environ.get("LIBRARYAI_TESSERACT_CMD", "").strip()
    if configured:
        pytesseract.pytesseract.tesseract_cmd = configured

def ocr_status() -> dict:
    _configure_tesseract()
    try:
        installed = sorted(pytesseract.get_languages(config=""))
        return {"available": True, "engine": "Tesseract", "installed_languages": installed,
                "supported_languages": sorted(ALLOWED_LANGUAGES)}
    except Exception as exc:
        return {"available": False, "engine": "Tesseract", "installed_languages": [],
                "supported_languages": sorted(ALLOWED_LANGUAGES), "error": str(exc)[:300]}

def ocr_pdf(path: Path, languages: str = "eng+urd+ara", max_pages: int = 10) -> dict:
    """OCR a bounded number of PDF pages without changing the source file."""
    _configure_tesseract()
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ValueError("A readable PDF file is required")
    if path.stat().st_size > MAX_PDF_BYTES:
        raise ValueError("PDF exceeds the 100 MB OCR safety limit")
    if not 1 <= max_pages <= MAX_PAGES:
        raise ValueError(f"max_pages must be between 1 and {MAX_PAGES}")
    requested = [part.strip() for part in languages.split("+") if part.strip()]
    if not requested or any(part not in ALLOWED_LANGUAGES for part in requested):
        raise ValueError("Languages must be selected from eng, urd and ara")
    status = ocr_status()
    if not status["available"]:
        raise RuntimeError("Tesseract OCR is not installed or is not on PATH. Install Tesseract and its language data.")
    missing = [lang for lang in requested if lang not in status["installed_languages"]]
    if missing:
        raise RuntimeError("Missing Tesseract language data: " + ", ".join(missing) +
                           ". Install the corresponding language packs, then restart LibraryAI.")
    recognised = []
    with fitz.open(path) as document:
        if document.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        page_total = len(document)
        if page_total == 0:
            raise ValueError("PDF contains no pages")
        count = min(page_total, max_pages)
        for index in range(count):
            pix = document.load_page(index).get_pixmap(dpi=180, alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            text = pytesseract.image_to_string(image, lang="+".join(requested), config="--psm 3")
            recognised.append(f"--- Page {index + 1} ---\\n{text.strip()}")
    return {"ocr_text": "\\n\\n".join(recognised).strip(), "pages_processed": count,
            "total_pages": page_total, "languages": "+".join(requested), "truncated": count < page_total}
