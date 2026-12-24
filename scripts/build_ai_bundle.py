"""Prepare a self-contained, platform-specific Ollama runtime and Qwen model for offline builds."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "bundled-ai"
sys.path.insert(0, str(ROOT))
os.environ["LIBRARYAI_DATA_DIR"] = str(ROOT / ".ai-build-cache")

from libraryai import ai_manager  # noqa: E402
from libraryai.config import data_directory  # noqa: E402


def main() -> int:
    cache = data_directory()
    print("Preparing the official Ollama runtime for", sys.platform, flush=True)
    binary = ai_manager._download_runtime()
    print("Starting local Ollama and pulling", ai_manager.MODEL, flush=True)
    url = ai_manager._start_managed_runtime(binary)
    try:
        ai_manager._pull_model(url)
        runtime_root = next((p for p in binary.parents if (p / "lib" / "ollama").exists()), binary.parent)
        model_root = cache / "ai-models"
        if not (model_root / "manifests").is_dir() or not any((model_root / "blobs").glob("*")):
            raise RuntimeError("The model pull completed but its Ollama model store is incomplete.")
        if OUTPUT.exists():
            shutil.rmtree(OUTPUT)
        OUTPUT.mkdir(parents=True)
        shutil.copytree(runtime_root, OUTPUT / "runtime")
        shutil.copytree(model_root, OUTPUT / "models")
        print(f"Offline AI payload ready: {OUTPUT}", flush=True)
        return 0
    finally:
        process = ai_manager._managed_process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except Exception:
                process.kill()
                process.wait(timeout=10)
        shutil.rmtree(cache, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
