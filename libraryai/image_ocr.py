from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
import pytesseract

from .ocr import ALLOWED_LANGUAGES, _configure_tesseract, ocr_status


def ocr_image(path: Path, languages: str = "eng+urd+ara") -> dict:
    """Extract visible image labels and word boxes without changing the source image."""
    if not path.is_file():
        raise ValueError("A readable image file is required")
    requested = [part.strip() for part in languages.split("+") if part.strip()]
    if not requested or any(part not in ALLOWED_LANGUAGES for part in requested):
        raise ValueError("Languages must be selected from eng, urd and ara")
    _configure_tesseract()
    status = ocr_status()
    if not status["available"]:
        raise RuntimeError("Tesseract OCR is not installed or is not on PATH.")
    missing = [lang for lang in requested if lang not in status["installed_languages"]]
    if missing:
        raise RuntimeError("Missing Tesseract language data: " + ", ".join(missing))
    try:
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            data = pytesseract.image_to_data(
                image, lang="+".join(requested),
                config="--psm 11", output_type=pytesseract.Output.DICT,
            )
    except Exception as exc:
        raise ValueError(f"Could not OCR this image: {exc}") from exc

    words = []
    lines: dict[tuple[int, int, int, int], list[str]] = {}
    for index, raw in enumerate(data.get("text", [])):
        text = str(raw).strip()
        if not text:
            continue
        try:
            confidence = float(data.get("conf", ["-1"])[index])
        except (ValueError, TypeError, IndexError):
            confidence = -1.0
        word = {
            "text": text,
            "confidence": round(confidence, 1),
            "left": int(data.get("left", [0])[index]),
            "top": int(data.get("top", [0])[index]),
            "width": int(data.get("width", [0])[index]),
            "height": int(data.get("height", [0])[index]),
            "block": int(data.get("block_num", [0])[index]),
            "paragraph": int(data.get("par_num", [0])[index]),
            "line": int(data.get("line_num", [0])[index]),
        }
        words.append(word)
        key = (word["block"], word["paragraph"], word["line"], word["top"])
        lines.setdefault(key, []).append(text)
    layout = [
        {"text": " ".join(parts), "top": key[3], "block": key[0],
         "paragraph": key[1], "line": key[2]}
        for key, parts in sorted(lines.items(), key=lambda item: (item[0][3], item[0][0], item[0][1], item[0][2]))
    ]
    extracted = "\n".join(item["text"] for item in layout)
    return {
        "text": extracted,
        "words": words,
        "layout": layout,
        "word_count": len(words),
        "languages": "+".join(requested),
        "width": image.width,
        "height": image.height,
    }
