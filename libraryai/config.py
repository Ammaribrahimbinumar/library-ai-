from __future__ import annotations

import os
import sys
from pathlib import Path


def data_directory() -> Path:
    """Return a writable per-user data directory for both source and frozen builds."""
    override = os.environ.get("LIBRARYAI_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif getattr(sys, "frozen", False):
        if sys.platform == "win32":
            base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            path = base / "LibraryAI"
        elif sys.platform == "darwin":
            path = Path.home() / "Library" / "Application Support" / "LibraryAI"
        else:
            path = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "libraryai"
    else:
        path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_directory() / "libraryai.db"


def host() -> str:
    return os.environ.get("LIBRARYAI_HOST", "127.0.0.1")


def port() -> int:
    return int(os.environ.get("LIBRARYAI_PORT", "8000"))
