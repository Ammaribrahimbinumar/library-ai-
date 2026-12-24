from __future__ import annotations

import io
from pathlib import Path
from PIL import Image, ImageOps


SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def _difference_hash(image: Image.Image) -> str:
    image = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(image.get_flattened_data())
    value = 0
    for y in range(8):
        for x in range(8):
            value = (value << 1) | (1 if pixels[y * 9 + x] > pixels[y * 9 + x + 1] else 0)
    return f"{value:016x}"


def inspect_image(path: Path) -> dict:
    """Read image metadata and rotation/crop-tolerant perceptual variants without modifying the source."""
    try:
        with Image.open(path) as source:
            image_format = str(source.format or path.suffix.lstrip(".")).upper()
            image = ImageOps.exif_transpose(source).convert("RGB")
            width, height = image.size
            variants = {
                "original": _difference_hash(image),
                "rotate90": _difference_hash(image.rotate(90, expand=True)),
                "rotate180": _difference_hash(image.rotate(180, expand=True)),
                "rotate270": _difference_hash(image.rotate(270, expand=True)),
            }
            crop = image.crop((int(width * 0.05), int(height * 0.05),
                               max(int(width * 0.95), 1), max(int(height * 0.95), 1)))
            variants["center_crop"] = _difference_hash(crop)
            return {"width": width, "height": height, "format": image_format,
                    "perceptual_hash": variants["original"], "variant_hashes": variants,
                    "aspect_ratio": round(width / height, 4) if height else 0}
    except Exception as exc:
        raise ValueError(f"Could not inspect image: {exc}") from exc


def hash_distance(first: str, second: str) -> int:
    """Return Hamming distance for two 64-bit hexadecimal hashes."""
    try:
        if not isinstance(first, str) or not isinstance(second, str):
            return 64
        if len(first) != 16 or len(second) != 16:
            return 64
        if any(ch not in "0123456789abcdefABCDEF" for ch in first + second):
            return 64
        return (int(first, 16) ^ int(second, 16)).bit_count()
    except (TypeError, ValueError):
        return 64


def thumbnail_bytes(path: Path, max_size: int = 480) -> bytes:
    """Create an in-memory JPEG thumbnail; never writes to the source folder."""
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=78, optimize=True)
        return output.getvalue()
