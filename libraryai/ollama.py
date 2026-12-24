from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from PIL import Image
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_URL = "http://127.0.0.1:11434"


def ollama_url() -> str:
    return os.environ.get("LIBRARYAI_OLLAMA_URL", DEFAULT_URL).rstrip("/")


def default_model() -> str:
    return os.environ.get("LIBRARYAI_OLLAMA_MODEL", "qwen2.5vl:3b").strip()


def ollama_status() -> dict:
    url = ollama_url()
    try:
        request = Request(url + "/api/tags", headers={"Accept": "application/json"})
        with urlopen(request, timeout=4) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = [item.get("name", "") for item in payload.get("models", []) if item.get("name")]
        return {"available": True, "url": url, "models": models, "default_model": default_model()}
    except (URLError, TimeoutError, ValueError, OSError) as exc:
        return {"available": False, "url": url, "models": [], "default_model": default_model(),
                "error": str(exc)[:300]}


def identify_document(text: str, model: str | None = None) -> dict:
    selected = (model or default_model()).strip()
    if not selected:
        raise ValueError("No Ollama model selected. Set LIBRARYAI_OLLAMA_MODEL or provide a model name.")
    content = text.strip()
    if not content:
        raise ValueError("No document text is available. Extract PDF text or run OCR first.")
    content = content[:18000]
    prompt = """You are a careful library cataloguing assistant. Identify this document using ONLY evidence in its text.
Do not invent missing details. Use empty strings for unknown title, author, publisher, edition or language.
Return JSON with exactly these keys:
title, author, publisher, edition, language, category, confidence, reasoning.
confidence must be a number from 0 to 1. category should be a short descriptive category.
If the document text is too short or ambiguous, lower confidence and explain why.
DOCUMENT TEXT:
""" + content
    payload = {"model": selected, "prompt": prompt, "stream": False, "format": "json",
               "options": {"temperature": 0.1}}
    request = Request(ollama_url() + "/api/generate",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json", "Accept": "application/json"},
                      method="POST")
    try:
        with urlopen(request, timeout=300) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach Ollama: {exc}") from exc
    try:
        parsed = json.loads(result.get("response", ""))
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The selected model did not return valid JSON.") from exc
    fields = ("title", "author", "publisher", "edition", "language", "category", "reasoning")
    cleaned = {key: str(parsed.get(key, "") or "").strip()[:1000] for key in fields}
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0
    cleaned["confidence"] = max(0.0, min(1.0, confidence))
    return {"model": selected, "suggestion": cleaned}


def identify_image(path: Path, model: str | None = None, visible_text: str = "") -> dict:
    """Ask a local Ollama vision model to describe an image for cataloguing."""
    selected = (model or default_model()).strip()
    if not selected:
        raise ValueError("No Ollama model selected. Set LIBRARYAI_OLLAMA_MODEL or provide a model name.")
    try:
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((1600, 1600))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85, optimize=True)
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception as exc:
        raise ValueError(f"Could not read this image: {exc}") from exc
    prompt = """You are an expert electronics technician and careful digital archivist. Analyse this image using only visible evidence.
It may be a book cover, electronics project photograph, PCB layout, electronic schematic/circuit diagram, component, document scan or other image.

IMPORTANT CIRCUIT-DIAGRAM TASK:
If the image contains a circuit or schematic, identify what the circuit is designed to do. Read visible labels, component designators and values where possible. Trace the apparent signal/power flow at a high level. Identify likely circuit type and purpose, for example regulated power supply, battery charger, amplifier, oscillator, inverter, motor driver/controller, relay control, sensor interface, Arduino/ESP32 project, solar tracker, temperature controller, LED driver, communication circuit or another accurately supported description.
Give it a short, descriptive circuit_name suitable for a filename. Explain the function and identify visible major components. Do not claim exact operation if the diagram is incomplete, blurry or ambiguous. Distinguish observed components from inferred purpose. If it is not a circuit, leave circuit-specific fields empty.

If OCR text is supplied, use it as an additional clue for labels and component designators, but treat OCR mistakes as possible. OCR text is not proof of a component value or circuit function.

Return valid JSON with exactly these keys:
title, author, publisher, edition, language, category, confidence, reasoning,
image_type, circuit_name, circuit_type, circuit_purpose, major_components,
input_output, suggested_filename, visible_labels.
Use strings for text fields and arrays of strings for major_components and visible_labels.
Use empty strings or empty arrays for unknown information. confidence must be a number from 0 to 1.
For circuit diagrams, category should be "Electronics/Circuit Diagrams" and suggested_filename should be a concise safe filename without an extension. Never invent labels, values or components.
"""
    if visible_text.strip():
        prompt += "\n\nOCR text detected in the image (may contain recognition errors):\n" + visible_text[:12000]
    payload = {"model": selected, "prompt": prompt, "images": [encoded], "stream": False,
               "format": "json", "options": {"temperature": 0.1}}
    request = Request(ollama_url() + "/api/generate",
                      data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json", "Accept": "application/json"},
                      method="POST")
    try:
        with urlopen(request, timeout=300) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach Ollama: {exc}") from exc
    try:
        parsed = json.loads(result.get("response", ""))
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The selected model did not return valid JSON.") from exc
    keys = ("title", "author", "publisher", "edition", "language", "category", "reasoning",
            "image_type", "circuit_name", "circuit_type", "circuit_purpose",
            "input_output", "suggested_filename")
    suggestion = {key: str(parsed.get(key, "") or "").strip()[:1500] for key in keys}
    for key in ("major_components", "visible_labels"):
        value = parsed.get(key, [])
        if not isinstance(value, list):
            value = [str(value)] if value else []
        suggestion[key] = [str(item).strip()[:200] for item in value[:40] if str(item).strip()]
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0
    suggestion["confidence"] = max(0.0, min(1.0, confidence))
    return {"model": selected, "suggestion": suggestion}
