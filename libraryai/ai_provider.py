from __future__ import annotations

import base64
import ctypes
import json
import os
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import data_directory
from .ollama import identify_document as identify_document_local
from .ollama import identify_image as identify_image_local

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


def _settings_path() -> Path:
    return data_directory() / "ai_provider.json"


def _read_settings() -> dict:
    try:
        data = json.loads(_settings_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_settings(data: dict) -> None:
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="ai_provider_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        try:
            os.unlink(temporary)
        except OSError:
            pass


def _protect_secret(secret: str) -> str:
    raw = secret.encode("utf-8")
    if os.name == "nt":
        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]
        source_buffer = ctypes.create_string_buffer(raw)
        source = DATA_BLOB(len(raw), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)))
        protected = DATA_BLOB()
        crypt32 = ctypes.windll.crypt32
        if not crypt32.CryptProtectData(ctypes.byref(source), "LibraryAI Gemini API key",
                                        None, None, None, 0, ctypes.byref(protected)):
            raise OSError("Windows could not protect the Gemini API key with DPAPI.")
        try:
            encrypted = ctypes.string_at(protected.pbData, protected.cbData)
            return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(protected.pbData)
    return "local:" + base64.b64encode(raw).decode("ascii")


def _unprotect_secret(value: str) -> str:
    if value.startswith("dpapi:"):
        if os.name != "nt":
            raise ValueError("This Gemini key was protected on another Windows account or computer.")
        encrypted = base64.b64decode(value[6:], validate=True)
        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", ctypes.c_ulong), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]
        encrypted_buffer = ctypes.create_string_buffer(encrypted)
        source = DATA_BLOB(len(encrypted), ctypes.cast(encrypted_buffer, ctypes.POINTER(ctypes.c_ubyte)))
        plain = DATA_BLOB()
        crypt32 = ctypes.windll.crypt32
        if not crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(plain)):
            raise ValueError("Windows could not decrypt the saved Gemini API key. Please enter it again.")
        try:
            return ctypes.string_at(plain.pbData, plain.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(plain.pbData)
    if value.startswith("local:"):
        return base64.b64decode(value[6:], validate=True).decode("utf-8")
    # Migrate an earlier unencrypted local settings file on next save.
    return value


def provider_settings() -> dict:
    data = _read_settings()
    provider = data.get("provider", "local")
    if provider not in {"local", "gemini", "hybrid"}:
        provider = "local"
    return {
        "provider": provider,
        "model": str(data.get("model") or DEFAULT_GEMINI_MODEL)[:100],
        "has_api_key": bool(str(data.get("api_key") or "").strip()),
        "api_key_hint": "Saved securely on this computer" if data.get("api_key") else "Not configured",
    }


def save_provider_settings(provider: str, model: str = DEFAULT_GEMINI_MODEL,
                           api_key: str | None = None, remove_api_key: bool = False) -> dict:
    if provider not in {"local", "gemini", "hybrid"}:
        raise ValueError("Choose Local AI, Gemini Cloud, or Hybrid.")
    model = (model or DEFAULT_GEMINI_MODEL).strip()
    if not model or len(model) > 100 or any(ch.isspace() for ch in model):
        raise ValueError("Enter a valid Gemini model ID.")
    data = _read_settings()
    data["provider"] = provider
    data["model"] = model
    if api_key is not None:
        key = api_key.strip()
        if key:
            if len(key) > 500:
                raise ValueError("The API key is too long.")
            data["api_key"] = _protect_secret(key)
    if remove_api_key:
        data.pop("api_key", None)
    if provider in {"gemini", "hybrid"} and not str(data.get("api_key") or "").strip():
        raise ValueError("Add your Gemini API key before selecting Gemini or Hybrid.")
    _write_settings(data)
    return provider_settings()


def _api_key() -> str:
    stored = str(_read_settings().get("api_key") or "").strip()
    key = _unprotect_secret(stored) if stored else ""
    if not key:
        raise ValueError("Gemini API key is not configured. Open AI Provider Settings and save your key.")
    return key


def _gemini_generate(prompt: str, image_bytes: bytes | None = None,
                     mime_type: str = "image/jpeg", json_output: bool = True) -> tuple[str, str]:
    settings = provider_settings()
    model = settings["model"] or DEFAULT_GEMINI_MODEL
    parts = [{"text": prompt}]
    if image_bytes is not None:
        parts.append({"inlineData": {"mimeType": mime_type,
                                     "data": base64.b64encode(image_bytes).decode("ascii")}})
    generation_config = {"temperature": 0.1, "maxOutputTokens": 1800}
    if json_output:
        generation_config["responseMimeType"] = "application/json"
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": generation_config,
    }
    request = Request(
        f"{API_BASE}/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "x-goog-api-key": _api_key()},
        method="POST",
    )
    try:
        with urlopen(request, timeout=180) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8", errors="replace"))
            message = detail.get("error", {}).get("message", "Request rejected")
        except (ValueError, AttributeError):
            message = "Request rejected"
        raise RuntimeError(f"Gemini API returned HTTP {exc.code}: {str(message)[:350]}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not reach Gemini API: {str(exc)[:250]}") from exc
    except ValueError as exc:
        raise RuntimeError("Gemini returned an invalid response.") from exc

    candidates = result.get("candidates") or []
    if not candidates:
        feedback = result.get("promptFeedback") or {}
        reason = feedback.get("blockReason") or "No response candidate was returned."
        raise RuntimeError(f"Gemini did not return an answer: {str(reason)[:180]}")
    content = candidates[0].get("content") or {}
    text = "".join(str(part.get("text") or "") for part in content.get("parts", [])
                   if isinstance(part, dict) and not part.get("thought"))
    if not text.strip():
        raise RuntimeError("Gemini returned an empty response.")
    return text.strip(), model


def _parse_suggestion(raw: str, image: bool = False) -> dict:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise RuntimeError("Gemini did not return valid JSON. Try again or use Local AI.") from exc
        try:
            parsed = json.loads(raw[start:end + 1])
        except json.JSONDecodeError as nested:
            raise RuntimeError("Gemini did not return valid JSON. Try again or use Local AI.") from nested
    if not isinstance(parsed, dict):
        raise RuntimeError("Gemini returned an unexpected result format.")
    text_fields = ["title", "author", "publisher", "edition", "language", "category", "reasoning"]
    if image:
        text_fields += ["image_type", "circuit_name", "circuit_type", "circuit_purpose",
                        "input_output", "suggested_filename"]
    cleaned = {key: str(parsed.get(key) or "").strip()[:1500] for key in text_fields}
    if image:
        for key in ("major_components", "visible_labels"):
            value = parsed.get(key, [])
            if not isinstance(value, list):
                value = [value] if value else []
            cleaned[key] = [str(item).strip()[:200] for item in value[:40] if str(item).strip()]
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0.0
    cleaned["confidence"] = max(0.0, min(1.0, confidence))
    return cleaned


def _document_prompt(content: str) -> str:
    return """You are a careful library cataloguing assistant. Identify this document using ONLY evidence in its text.
Do not invent missing details. Use empty strings for unknown title, author, publisher, edition or language.
Return valid JSON with exactly these keys:
title, author, publisher, edition, language, category, confidence, reasoning.
confidence must be a number from 0 to 1. category should be a short descriptive category.
If the document text is too short or ambiguous, lower confidence and explain why.
DOCUMENT TEXT:
""" + content[:18000]


def _image_prompt(visible_text: str = "") -> str:
    prompt = """You are an expert electronics technician and careful digital archivist. Analyse this image using only visible evidence.
It may be a book cover, electronics project photograph, PCB layout, electronic schematic/circuit diagram, component, document scan or other image.

If it contains a circuit or schematic, identify its likely purpose, circuit type, visible labels, major components, and apparent input/output. Suggest a concise safe filename. Distinguish observed components from inferred purpose; do not invent values or claim certainty if blurry or incomplete. If it is not a circuit, leave circuit-specific fields empty.
Return valid JSON with exactly these keys:
title, author, publisher, edition, language, category, confidence, reasoning,
image_type, circuit_name, circuit_type, circuit_purpose, major_components,
input_output, suggested_filename, visible_labels.
Use strings for text fields and arrays of strings for major_components and visible_labels.
For circuit diagrams, category should be "Electronics/Circuit Diagrams". Use empty strings or arrays for unknown information. confidence must be between 0 and 1.
"""
    if visible_text.strip():
        prompt += "\nOCR text detected in the image (may contain recognition errors):\n" + visible_text[:12000]
    return prompt


def _local_result(result: dict, fallback: str | None = None) -> dict:
    if fallback:
        result["provider"] = "local_fallback"
        result["fallback_reason"] = fallback[:250]
    else:
        result["provider"] = "local"
    return result


def identify_document(text: str, model: str | None = None) -> dict:
    content = (text or "").strip()
    if not content:
        raise ValueError("No document text is available. Extract PDF text or run OCR first.")
    settings = provider_settings()
    mode = settings["provider"]
    if mode == "local":
        return _local_result(identify_document_local(content, model=model))
    try:
        raw, used_model = _gemini_generate(_document_prompt(content))
        return {"model": used_model, "provider": "gemini",
                "suggestion": _parse_suggestion(raw)}
    except (RuntimeError, ValueError) as exc:
        if mode == "gemini":
            raise
        result = identify_document_local(content, model=model)
        return _local_result(result, str(exc))


def identify_image(path: Path, model: str | None = None, visible_text: str = "") -> dict:
    settings = provider_settings()
    mode = settings["provider"]
    if mode == "local":
        return _local_result(identify_image_local(path, model=model, visible_text=visible_text))
    try:
        from PIL import Image
        import io
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((1600, 1600))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85, optimize=True)
            image_bytes = buffer.getvalue()
        raw, used_model = _gemini_generate(_image_prompt(visible_text), image_bytes=image_bytes)
        return {"model": used_model, "provider": "gemini",
                "suggestion": _parse_suggestion(raw, image=True)}
    except (RuntimeError, ValueError) as exc:
        if mode == "gemini":
            raise
        result = identify_image_local(path, model=model, visible_text=visible_text)
        return _local_result(result, str(exc))


def test_gemini_connection() -> dict:
    raw, model = _gemini_generate("Reply with exactly: OK", json_output=False)
    if "OK" not in raw.upper():
        raise RuntimeError("Gemini responded, but the connection test did not return the expected confirmation.")
    return {"ok": True, "model": model, "message": "Gemini API connection successful."}

def generate_text(prompt: str) -> tuple[str, str, str]:
    """Generate a plain-text response using the configured Local/Gemini/Hybrid provider."""
    from .ollama import default_model, ollama_url
    from urllib.request import Request, urlopen

    settings = provider_settings()
    mode = settings["provider"]

    def local() -> tuple[str, str, str]:
        model = default_model()
        payload = {"model": model, "prompt": prompt, "stream": False,
                   "options": {"temperature": 0.1, "num_ctx": 8192}}
        request = Request(ollama_url() + "/api/generate", data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=300) as response:
                result = json.loads(response.read().decode("utf-8"))
            answer = str(result.get("response") or "").strip()
            if not answer:
                raise RuntimeError("Local AI returned an empty response.")
            return answer, "local", model
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            raise RuntimeError(f"Local AI request failed: {str(exc)[:220]}") from exc

    try:
        if mode == "local":
            return local()
        raw, model = _gemini_generate(prompt, json_output=False)
        return raw, "gemini", model
    except (RuntimeError, ValueError) as exc:
        if mode == "gemini":
            raise
        raw, provider, model = local()
        return raw, "local_fallback", model
