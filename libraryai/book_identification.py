from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import pytesseract
from PIL import Image

from .ocr import _configure_tesseract, ocr_status
from .ai_provider import identify_document, provider_settings


def identify_book_pdf(path: Path, model: str | None = None, max_pages: int = 12) -> dict:
    """Identify a book from metadata and the earliest useful pages; never OCR the whole book."""
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ValueError("A readable PDF file is required")

    with fitz.open(path) as document:
        if document.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        if not len(document):
            raise ValueError("PDF contains no pages")

        metadata = document.metadata or {}
        embedded_title = (metadata.get("title") or "").strip()
        embedded_author = (metadata.get("author") or "").strip()
        if embedded_title and embedded_author:
            return {
                "suggestion": {
                    "title": embedded_title, "author": embedded_author,
                    "publisher": "",
                    "edition": "", "language": "", "category": "Book",
                    "confidence": 0.98,
                    "reasoning": "Title and author were both present in the PDF metadata; no page OCR was needed."
                },
                "pages_examined": 0, "method": "pdf_metadata", "stopped_early": True
            }

        _configure_tesseract()
        status = ocr_status()
        available_langs = status.get("installed_languages", [])
        ocr_lang = "+".join(lang for lang in ("eng", "urd", "ara") if lang in available_langs)
        collected: list[str] = []
        last_result = None
        cloud_mode = provider_settings()["provider"] in {"gemini", "hybrid"}
        pages_examined = 0
        page_limit = min(len(document), max(1, max_pages))

        for start in range(0, page_limit, 2):
            batch_text = []
            for index in range(start, min(start + 2, page_limit)):
                page = document.load_page(index)
                page_text = (page.get_text("text") or "").strip()
                if len(page_text) < 40 and ocr_lang:
                    pix = page.get_pixmap(dpi=160, alpha=False)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                    page_text = pytesseract.image_to_string(
                        image, lang=ocr_lang, config="--psm 3"
                    ).strip()
                if page_text:
                    batch_text.append(f"[Page {index + 1}]\n{page_text}")
                pages_examined += 1

            if batch_text:
                collected.extend(batch_text)
                if cloud_mode:
                    continue
                last_result = identify_document("\n\n".join(collected), model=model)
                suggestion = last_result["suggestion"]
                title = bool(suggestion.get("title", "").strip())
                author = bool(suggestion.get("author", "").strip())
                if title and author and suggestion.get("confidence", 0) >= 0.82:
                    return {
                        **last_result, "pages_examined": pages_examined,
                        "method": "embedded_text_or_ocr", "stopped_early": pages_examined < len(document)
                    }

        if cloud_mode and collected:
            last_result = identify_document("\n\n".join(collected), model=model)
            return {
                **last_result, "pages_examined": pages_examined,
                "method": "embedded_text_or_ocr", "stopped_early": pages_examined < len(document),
                "needs_review": not (
                    bool(last_result["suggestion"].get("title", "").strip())
                    and bool(last_result["suggestion"].get("author", "").strip())
                    and last_result["suggestion"].get("confidence", 0) >= 0.82
                )
            }

        if last_result:
            return {
                **last_result, "pages_examined": pages_examined,
                "method": "embedded_text_or_ocr", "stopped_early": pages_examined < len(document),
                "needs_review": True
            }

        if not ocr_lang:
            raise RuntimeError(
                "This PDF appears to be scanned and contains no selectable text. "
                "Install Tesseract with at least one of eng, urd or ara to identify it."
            )
        raise ValueError("No readable title or author text was found in the first pages.")
