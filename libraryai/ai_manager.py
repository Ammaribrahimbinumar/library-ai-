from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import zipfile
from pathlib import Path, PurePosixPath

from .config import data_directory

MODEL = "qwen2.5vl:3b"
MIN_OLLAMA_VERSION = (0, 7, 0)
_lock = threading.Lock()
_state = {
    "status": "not_started", "stage": "Not started", "message": "",
    "downloaded": 0, "total": 0, "percent": 0, "model": MODEL,
    "runtime_source": "", "error": None, "started_at": None, "finished_at": None,
}
_worker: threading.Thread | None = None
_managed_process: subprocess.Popen | None = None


def _urlopen(url: str, data: bytes | None = None, timeout: int = 30, headers: dict | None = None):
    request = urllib.request.Request(url, data=data, headers=headers or {})
    return urllib.request.urlopen(request, timeout=timeout)


def _set(**values) -> None:
    with _lock:
        _state.update(values)
        snapshot = dict(_state)
    try:
        target = data_directory() / "ai_setup_status.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        temp.replace(target)
    except OSError:
        pass


def setup_status() -> dict:
    with _lock:
        result = dict(_state)
    from .ollama import ollama_status
    status = ollama_status()
    compatible = bool(status.get("available") and _api_version(status.get("url", "")) >= MIN_OLLAMA_VERSION)
    result["ollama"] = status
    result["runtime_compatible"] = compatible
    result["model_ready"] = bool(compatible and MODEL in status.get("models", []))
    result["recommended_model"] = MODEL
    result["runtime_managed"] = bool(result.get("runtime_source") == "managed")
    return result


def _version_tuple(value: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in value.lstrip("v").split(".")[:3])
    except (TypeError, ValueError):
        return (0,)


def _api_version(url: str) -> tuple[int, ...]:
    try:
        with _urlopen(url.rstrip("/") + "/api/version", timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return _version_tuple(payload.get("version", "0"))
    except Exception:
        return (0,)


def _api_models(url: str) -> list[str]:
    try:
        with _urlopen(url.rstrip("/") + "/api/tags", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return [item.get("name", "") for item in payload.get("models", []) if item.get("name")]
    except Exception:
        return []


def _platform_asset() -> tuple[str, str]:
    system = sys.platform
    machine = platform.machine().lower()
    if system == "win32":
        if machine in {"arm64", "aarch64"}:
            return "ollama-windows-arm64.zip", "zip"
        return "ollama-windows-amd64.zip", "zip"
    if system == "darwin":
        return "ollama-darwin.tgz", "tgz"
    if system.startswith("linux"):
        if machine in {"arm64", "aarch64"}:
            return "ollama-linux-arm64.tar.zst", "zst"
        return "ollama-linux-amd64.tar.zst", "zst"
    raise RuntimeError(f"Automatic local AI setup is not yet supported on {system}/{machine}.")


def _safe_target(root: Path, member_name: str) -> Path:
    normalized = member_name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or any(part in {"..", ""} for part in pure.parts):
        raise RuntimeError("The AI runtime archive contains an unsafe path.")
    target = (root / Path(*pure.parts)).resolve()
    if root.resolve() not in target.parents and target != root.resolve():
        raise RuntimeError("The AI runtime archive attempted to write outside its install folder.")
    return target


def _extract_tar_members(tf, destination: Path) -> None:
    root = destination.resolve()
    for member in tf:
        target = _safe_target(destination, member.name)
        if member.isdir():
            target.mkdir(parents=True, exist_ok=True)
        elif member.isfile():
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tf.extractfile(member)
            if source:
                with source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
            try:
                target.chmod(member.mode & 0o755)
            except OSError:
                pass
        elif member.issym():
            link = Path(member.linkname)
            if link.is_absolute():
                raise RuntimeError("The AI runtime archive contains an absolute symbolic link.")
            resolved_link = (target.parent / link).resolve()
            if root not in resolved_link.parents and resolved_link != root:
                raise RuntimeError("The AI runtime archive contains an unsafe symbolic link.")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                try:
                    os.symlink(member.linkname, target)
                except (OSError, NotImplementedError):
                    pass
        elif member.islnk():
            link_target = _safe_target(destination, member.linkname)
            if link_target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    try:
                        os.link(link_target, target)
                    except OSError:
                        shutil.copy2(link_target, target)


def _extract_archive(archive: Path, kind: str, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if kind == "zip":
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                target = _safe_target(destination, info.filename)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
    elif kind == "tgz":
        with tarfile.open(archive, "r:gz") as tf:
            _extract_tar_members(tf, destination)
    elif kind == "zst":
        try:
            import zstandard
        except ImportError as exc:
            raise RuntimeError("The zstandard package is required to unpack the Linux AI runtime. Reinstall LibraryAI.") from exc
        with archive.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as reader:
            with tarfile.open(fileobj=reader, mode="r|") as tf:
                _extract_tar_members(tf, destination)
    else:
        raise RuntimeError("Unknown AI runtime archive format.")


def _bundled_ai_root() -> Path | None:
    """Locate the read-only AI payload shipped inside an offline edition."""
    candidates: list[Path] = []
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        candidates.append(Path(frozen_root) / "bundled-ai")
    executable_dir = Path(sys.executable).resolve().parent
    candidates.extend([
        executable_dir / "bundled-ai",
        executable_dir.parent / "Resources" / "bundled-ai",
        executable_dir.parent / "Frameworks" / "bundled-ai",
    ])
    for candidate in candidates:
        if (candidate / "runtime").is_dir() and (candidate / "models" / "manifests").is_dir():
            return candidate
    return None


def _install_bundled_payload() -> Path | None:
    """Copy bundled runtime/model to writable per-user storage; never needs network."""
    bundle = _bundled_ai_root()
    if bundle is None:
        return None
    runtime_dir = data_directory() / "ai-runtime" / "current"
    model_dir = data_directory() / "ai-models"
    runtime_dir.parent.mkdir(parents=True, exist_ok=True)
    if not runtime_dir.exists() or not any(runtime_dir.rglob("ollama*")):
        if runtime_dir.exists():
            shutil.rmtree(runtime_dir)
        shutil.copytree(bundle / "runtime", runtime_dir)
    if not (model_dir / "manifests").is_dir():
        if model_dir.exists():
            shutil.rmtree(model_dir)
        shutil.copytree(bundle / "models", model_dir)
    binary_name = "ollama.exe" if sys.platform == "win32" else "ollama"
    binary = next((p for p in runtime_dir.rglob(binary_name) if p.is_file()), None)
    if binary is None:
        raise RuntimeError("The offline AI package is missing its Ollama executable.")
    if sys.platform != "win32":
        binary.chmod(binary.stat().st_mode | 0o111)
    return binary


def _download_runtime() -> Path:
    asset_name, kind = _platform_asset()
    _set(status="downloading_runtime", stage="Downloading local AI engine",
         message=f"Downloading the official Ollama runtime ({asset_name}).",
         downloaded=0, total=0, percent=0)
    # Prefer API checksum metadata, but fall back to the official latest-download
    # redirect when shared CI runners exhaust GitHub's unauthenticated API quota.
    asset = None
    try:
        with _urlopen("https://api.github.com/repos/ollama/ollama/releases/latest",
                      timeout=20, headers={"Accept": "application/vnd.github+json",
                                           "User-Agent": "LibraryAI"}) as response:
            release = json.loads(response.read().decode("utf-8"))
        asset = next((a for a in release.get("assets", []) if a.get("name") == asset_name), None)
    except Exception:
        asset = None
    url = (asset or {}).get("browser_download_url") or f"https://github.com/ollama/ollama/releases/latest/download/{asset_name}"
    expected = ((asset or {}).get("digest") or "").removeprefix("sha256:")
    runtime_dir = data_directory() / "ai-runtime"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    install_dir = runtime_dir / "current"
    if install_dir.exists():
        cached = next((p for p in install_dir.rglob("ollama.exe" if sys.platform == "win32" else "ollama") if p.is_file()), None)
        if cached:
            return cached
    archive = runtime_dir / asset_name
    digest = hashlib.sha256()
    downloaded = 0
    total = int((asset or {}).get("size") or 0)
    temp = archive.with_suffix(archive.suffix + ".part")
    with _urlopen(url, timeout=90, headers={"User-Agent": "LibraryAI"}) as response, temp.open("wb") as output:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)
            digest.update(chunk)
            downloaded += len(chunk)
            _set(downloaded=downloaded, total=total,
                 percent=int(downloaded * 100 / total) if total else 0,
                 message=f"Downloading local AI engine: {downloaded // (1024*1024)} MB")
    if expected and digest.hexdigest().lower() != expected.lower():
        temp.unlink(missing_ok=True)
        raise RuntimeError("The downloaded AI runtime failed its SHA-256 integrity check.")
    temp.replace(archive)
    if install_dir.exists():
        shutil.rmtree(install_dir)
    _extract_archive(archive, kind, install_dir)
    archive.unlink(missing_ok=True)
    candidates = list(install_dir.rglob("ollama.exe" if sys.platform == "win32" else "ollama"))
    binary = next((p for p in candidates if p.is_file()), None)
    if binary is None:
        raise RuntimeError("The official runtime archive did not contain the Ollama executable.")
    if sys.platform != "win32":
        binary.chmod(binary.stat().st_mode | 0o111)
    return binary


def _start_managed_runtime(binary: Path) -> str:
    global _managed_process
    port = 11435
    url = f"http://127.0.0.1:{port}"
    if _api_version(url) >= MIN_OLLAMA_VERSION:
        return url
    env = os.environ.copy()
    env["OLLAMA_HOST"] = f"127.0.0.1:{port}"
    env["OLLAMA_MODELS"] = str(data_directory() / "ai-models")
    env["OLLAMA_KEEP_ALIVE"] = "5m"
    runtime_root = next((parent for parent in binary.parents if (parent / "lib" / "ollama").exists()), binary.parent)
    library_dir = runtime_root / "lib" / "ollama"
    env["PATH"] = str(binary.parent) + os.pathsep + str(library_dir) + os.pathsep + env.get("PATH", "")
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        _managed_process = subprocess.Popen([str(binary), "serve"], cwd=str(binary.parent),
                                            env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            creationflags=flags, close_fds=True)
    else:
        if sys.platform == "darwin":
            env["DYLD_LIBRARY_PATH"] = str(library_dir) + os.pathsep + env.get("DYLD_LIBRARY_PATH", "")
            env["DYLD_FRAMEWORK_PATH"] = str(library_dir) + os.pathsep + env.get("DYLD_FRAMEWORK_PATH", "")
        else:
            env["LD_LIBRARY_PATH"] = str(library_dir) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        _managed_process = subprocess.Popen([str(binary), "serve"], cwd=str(binary.parent),
                                            env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            start_new_session=True, close_fds=True)
    for _ in range(60):
        if _api_version(url) >= MIN_OLLAMA_VERSION:
            return url
        if _managed_process.poll() is not None:
            raise RuntimeError("The downloaded AI engine exited during startup. Check platform compatibility.")
        time.sleep(1)
    raise RuntimeError("The local AI engine did not start within 60 seconds.")


def _pull_model(url: str) -> None:
    if MODEL in _api_models(url):
        return
    _set(status="downloading_model", stage="Downloading AI model",
         message=f"Downloading {MODEL}. This is a one-time download (about 3.2 GB).",
         downloaded=0, total=0, percent=0)
    payload = json.dumps({"name": MODEL, "stream": True}).encode("utf-8")
    request = urllib.request.Request(url.rstrip("/") + "/api/pull", data=payload,
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=120) as response:
        for raw_line in response:
            if not raw_line.strip():
                continue
            item = json.loads(raw_line.decode("utf-8"))
            if item.get("error"):
                raise RuntimeError(item["error"])
            total = int(item.get("total") or 0)
            completed = int(item.get("completed") or 0)
            status_text = item.get("status", "Downloading model")
            percent = int(completed * 100 / total) if total else 0
            _set(downloaded=completed, total=total, percent=percent,
                 message=f"{status_text} ({completed // (1024*1024)} / {total // (1024*1024)} MB)" if total else status_text)
    if MODEL not in _api_models(url):
        raise RuntimeError("The model download ended, but Ollama does not list the model as installed.")


def _setup_worker() -> None:
    global _worker
    try:
        _set(status="checking", stage="Checking local AI", message="Checking for a compatible local AI engine.",
             error=None, started_at=time.time(), finished_at=None)
        from . import ollama as ollama_module
        existing_url = ollama_module.ollama_url()
        existing_host = (urlsplit(existing_url).hostname or "").lower()
        version = _api_version(existing_url) if existing_host in {"localhost", "127.0.0.1", "::1"} else (0,)
        if version >= MIN_OLLAMA_VERSION:
            url = existing_url
            source = "existing"
        else:
            _set(status="preparing_runtime", stage="Preparing local AI engine",
                 message="A compatible local AI engine was not found. LibraryAI is preparing its private runtime.")
            runtime = _install_bundled_payload()
            if runtime is not None:
                _set(status="preparing_runtime", stage="Preparing included AI",
                     message="Copying the included local AI engine and model into your user data folder. No internet download is required.")
                url = _start_managed_runtime(runtime)
                source = "bundled"
            else:
                runtime = _download_runtime()
                url = _start_managed_runtime(runtime)
                source = "managed"
        ollama_module.DEFAULT_URL = url
        os.environ["LIBRARYAI_OLLAMA_URL"] = url
        os.environ["LIBRARYAI_OLLAMA_MODEL"] = MODEL
        _set(runtime_source=source, status="downloading_model", stage="Preparing AI model",
             message="Checking whether the vision model is already installed.")
        _pull_model(url)
        _set(status="ready", stage="AI ready",
             message=f"{MODEL} is installed locally. AI processing stays on this computer.",
             downloaded=1, total=1, percent=100, error=None, finished_at=time.time())
    except Exception as exc:
        _set(status="error", stage="AI setup needs attention", error=str(exc)[:1000],
             message="Automatic AI setup could not finish. You can retry from the AI panel.",
             finished_at=time.time())


def start_setup() -> dict:
    global _worker
    with _lock:
        if _worker and _worker.is_alive():
            return dict(_state)
        if _state.get("status") == "ready":
            return dict(_state)
        _worker = threading.Thread(target=_setup_worker, name="LibraryAI-AI-setup", daemon=True)
        _worker.start()
        return dict(_state)


def auto_start_setup() -> None:
    # CI and controlled deployments can suppress network downloads during startup.
    if os.environ.get("LIBRARYAI_DISABLE_AI_AUTOSTART", "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    # Called on first app launch; all model/runtime downloads happen in a background thread.
    try:
        status = setup_status()
        if not status.get("model_ready") and _state.get("status") not in {"downloading_runtime", "downloading_model", "checking", "preparing_runtime"}:
            start_setup()
    except Exception as exc:
        _set(status="error", stage="AI setup needs attention", error=str(exc)[:1000])
