from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable

from .db import connect

CHUNK_SIZE = 1024 * 1024
SKIP_DIR_NAMES = {"$recycle.bin", "system volume information", "$windows.~bt"}


def classify_file(path: Path) -> str:
    ext = path.suffix.lower()
    groups = {
        "books_documents": {".pdf", ".epub", ".mobi", ".azw", ".azw3", ".djvu", ".doc", ".docx", ".odt", ".rtf", ".txt"},
        "images_designs": {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".svg", ".psd", ".ai", ".dxf", ".sch", ".kicad_pcb", ".brd"},
        "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
        "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".mpeg", ".mpg"},
        "archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz"},
        "software_games": {".exe", ".dll", ".sys", ".msi", ".msix", ".appx", ".cab", ".apk", ".deb", ".rpm", ".jar", ".dmg", ".pkg", ".appimage", ".flatpak", ".snap", ".run", ".bin", ".bat", ".cmd", ".ps1"},
        "operating_system_images": {".iso", ".img", ".vhd", ".vhdx", ".wim", ".esd"},
        "code_projects": {".py", ".js", ".ts", ".html", ".css", ".cpp", ".c", ".h", ".ino", ".java", ".cs", ".json", ".yaml", ".yml"},
    }
    for category, extensions in groups.items():
        if ext in extensions:
            return category
    return "other" if ext else "unknown"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(root: Path):
    for current, dirs, filenames in os.walk(root, topdown=True, followlinks=False):
        dirs[:] = [name for name in dirs if name.lower() not in SKIP_DIR_NAMES and not (Path(current) / name).is_symlink()]
        for filename in filenames:
            path = Path(current) / filename
            try:
                if not path.is_symlink() and path.is_file():
                    yield path
            except OSError:
                continue


def scan_root(root_id: int, *, hash_files: bool = True, progress: Callable[[int, int], None] | None = None) -> dict:
    """Index a registered root. Source files are never modified."""
    with connect() as db:
        row = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown collection root")
        root = Path(row["path"])
        if not root.exists() or not root.is_dir():
            db.execute("UPDATE roots SET is_available=0 WHERE id=?", (root_id,))
            raise FileNotFoundError(f"Registered root is unavailable: {root}")
        db.execute("UPDATE roots SET is_available=1, last_seen_at=CURRENT_TIMESTAMP WHERE id=?", (root_id,))
        job_id = db.execute("INSERT INTO scan_jobs(root_id,status,started_at) VALUES (?, 'running', CURRENT_TIMESTAMP)", (root_id,)).lastrowid
        seen = errors = 0
        for path in iter_files(root):
            seen += 1
            try:
                stat = path.stat()
                digest = sha256_file(path) if hash_files else None
                db.execute("""INSERT INTO files(root_id,path,name,extension,size_bytes,modified_at,sha256,category,scan_status,error)
                    VALUES (?,?,?,?,?,?,?,?,'indexed',NULL)
                    ON CONFLICT(path) DO UPDATE SET root_id=excluded.root_id,name=excluded.name,extension=excluded.extension,
                    size_bytes=excluded.size_bytes,modified_at=excluded.modified_at,sha256=COALESCE(excluded.sha256,files.sha256),
                    category=excluded.category,scan_status='indexed',error=NULL,indexed_at=CURRENT_TIMESTAMP""",
                    (root_id,str(path),path.name,path.suffix.lower(),stat.st_size,stat.st_mtime,digest,classify_file(path)))
            except OSError as exc:
                errors += 1
                db.execute("""INSERT INTO files(root_id,path,name,extension,category,scan_status,error)
                    VALUES (?,?,?,?,?,'error',?) ON CONFLICT(path) DO UPDATE SET scan_status='error',error=excluded.error""",
                    (root_id,str(path),path.name,path.suffix.lower(),classify_file(path),str(exc)[:500]))
            if progress and seen % 100 == 0:
                progress(seen, errors)
        db.execute("UPDATE scan_jobs SET status='completed',files_seen=?,errors=?,finished_at=CURRENT_TIMESTAMP WHERE id=?", (seen,errors,job_id))
        return {"job_id": job_id, "files_seen": seen, "errors": errors}
