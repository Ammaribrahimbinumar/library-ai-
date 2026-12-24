from __future__ import annotations
import os
from pathlib import Path
import pymupdf as fitz
import pytesseract
from PIL import Image

ALLOWED_LANGUAGES = {"eng", "urd", "ara"}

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

def ocr_pdf(path: Path, languages: str = "eng+urd+ara") -> dict:
    """OCR every PDF page, one page at a time, without changing the source file."""
    _configure_tesseract()
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ValueError("A readable PDF file is required")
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
        count = page_total
        for index in range(page_total):
            pix = document.load_page(index).get_pixmap(dpi=180, alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            text = pytesseract.image_to_string(image, lang="+".join(requested), config="--psm 3")
            recognised.append(f"--- Page {index + 1} ---\n{text.strip()}")
    return {"ocr_text": "\n\n".join(recognised).strip(), "pages_processed": count,
            "total_pages": page_total, "languages": "+".join(requested), "truncated": False}
