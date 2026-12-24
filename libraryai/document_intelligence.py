from __future__ import annotations

from pathlib import Path
import re

import pymupdf as fitz


def analyze_pdf(path: Path, *, max_pages: int = 5, max_chars: int = 12000) -> dict:
    """Read PDF metadata and a bounded text sample; never changes the PDF."""
    with fitz.open(path) as document:
        if document.is_encrypted:
            raise ValueError("PDF is encrypted or password-protected")
        metadata = document.metadata or {}
        chunks = []
        remaining = max_chars
        for page in document[:max_pages]:
            text = page.get_text("text") or ""
            if text and remaining > 0:
                piece = text[:remaining]
                chunks.append(piece)
                remaining -= len(piece)
        extracted = "\n\n".join(chunks)
        normalized = re.sub(r"\s+", " ", extracted).strip()
        if re.search(r"[\u0600-\u06ff]", normalized):
            language = "Arabic-script (Urdu/Arabic; needs language identification)"
        elif re.search(r"[A-Za-z]", normalized):
            language = "English or Latin-script"
        else:
            language = "unknown"
        return {
            "title": (metadata.get("title") or "").strip(),
            "author": (metadata.get("author") or "").strip(),
            "subject": (metadata.get("subject") or "").strip(),
            "keywords": (metadata.get("keywords") or "").strip(),
            "page_count": len(document),
            "language_hint": language,
            "extracted_text": extracted,
        }
