from __future__ import annotations

import os
from pathlib import Path


def data_directory() -> Path:
    override = os.environ.get("LIBRARYAI_DATA_DIR")
    path = Path(override).expanduser() if override else Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_directory() / "libraryai.db"


def host() -> str:
    return os.environ.get("LIBRARYAI_HOST", "127.0.0.1")


def port() -> int:
    return int(os.environ.get("LIBRARYAI_PORT", "8000"))
