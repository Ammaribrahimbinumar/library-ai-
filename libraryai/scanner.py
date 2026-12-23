from __future__ import annotations

import hashlib
import os
import time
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


def scan_root(root_id: int, *, job_id: int | None = None, hash_files: bool = True,
              progress: Callable[[int, int], None] | None = None) -> dict:
    """Incrementally index a root. Each batch is committed so progress is visible."""
    with connect() as db:
        row = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown collection root")
        root = Path(row["path"])
        if not root.exists() or not root.is_dir():
            db.execute("UPDATE roots SET is_available=0 WHERE id=?", (root_id,))
            raise FileNotFoundError(f"Registered root is unavailable: {root}")
        db.execute("UPDATE roots SET is_available=1,last_seen_at=CURRENT_TIMESTAMP WHERE id=?", (root_id,))
        if job_id is None:
            job_id = db.execute("INSERT INTO scan_jobs(root_id,status,started_at) VALUES (?,'running',CURRENT_TIMESTAMP)", (root_id,)).lastrowid
        db.execute("UPDATE scan_jobs SET status='running',started_at=COALESCE(started_at,CURRENT_TIMESTAMP),message='Scanning files' WHERE id=?", (job_id,))
        db.commit()
        seen = errors = reused = 0
        cancelled = False
        try:
            for path in iter_files(root):
                control = db.execute("SELECT status,cancel_requested FROM scan_jobs WHERE id=?", (job_id,)).fetchone()
                db.commit()
                if control is None or control["cancel_requested"]:
                    cancelled = True
                    break
                while control["status"] == "paused":
                    time.sleep(0.5)
                    control = db.execute("SELECT status,cancel_requested FROM scan_jobs WHERE id=?", (job_id,)).fetchone()
                    db.commit()
                    if control is None or control["cancel_requested"]:
                        cancelled = True
                        break
                if cancelled:
                    break
                seen += 1
                try:
                    stat = path.stat()
                    old = db.execute("SELECT size_bytes,modified_at,sha256 FROM files WHERE path=?", (str(path),)).fetchone()
                    unchanged = bool(old and old["size_bytes"] == stat.st_size and old["modified_at"] == stat.st_mtime)
                    if unchanged and old["sha256"]:
                        digest = old["sha256"]
                        reused += 1
                    else:
                        digest = sha256_file(path) if hash_files else None
                    db.execute("""INSERT INTO files(root_id,path,name,extension,size_bytes,modified_at,sha256,category,scan_status,error,last_seen_job_id)
                        VALUES (?,?,?,?,?,?,?,?,'indexed',NULL,?)
                        ON CONFLICT(path) DO UPDATE SET root_id=excluded.root_id,name=excluded.name,extension=excluded.extension,
                        size_bytes=excluded.size_bytes,modified_at=excluded.modified_at,
                        sha256=CASE WHEN excluded.sha256 IS NOT NULL THEN excluded.sha256 ELSE files.sha256 END,
                        category=excluded.category,scan_status='indexed',error=NULL,indexed_at=CURRENT_TIMESTAMP,last_seen_job_id=excluded.last_seen_job_id""",
                        (root_id,str(path),path.name,path.suffix.lower(),stat.st_size,stat.st_mtime,digest,classify_file(path),job_id))
                except OSError as exc:
                    errors += 1
                    db.execute("""INSERT INTO files(root_id,path,name,extension,category,scan_status,error,last_seen_job_id)
                        VALUES (?,?,?,?,?,'error',?,?) ON CONFLICT(path) DO UPDATE SET scan_status='error',error=excluded.error,last_seen_job_id=excluded.last_seen_job_id""",
                        (root_id,str(path),path.name,path.suffix.lower(),classify_file(path),str(exc)[:500],job_id))
                if seen % 50 == 0:
                    db.execute("UPDATE scan_jobs SET files_seen=?,errors=?,message=? WHERE id=?",
                               (seen,errors,f"Indexed {seen} files; reused {reused} existing hashes",job_id))
                    db.commit()
                    if progress:
                        progress(seen,errors)
            if cancelled:
                db.execute("UPDATE scan_jobs SET status='cancelled',files_seen=?,errors=?,finished_at=CURRENT_TIMESTAMP,message='Scan cancelled; catalogue was not marked stale' WHERE id=?",
                           (seen,errors,job_id))
            else:
                db.execute("UPDATE files SET scan_status='missing' WHERE root_id=? AND (last_seen_job_id IS NULL OR last_seen_job_id<>?)",
                           (root_id,job_id))
                db.execute("UPDATE scan_jobs SET status='completed',files_seen=?,errors=?,finished_at=CURRENT_TIMESTAMP,message=? WHERE id=?",
                           (seen,errors,f"Completed. Reused {reused} existing hashes.",job_id))
            return {"job_id":job_id,"files_seen":seen,"errors":errors,"hashes_reused":reused,
                    "status":"cancelled" if cancelled else "completed"}
        except Exception as exc:
            db.execute("UPDATE scan_jobs SET status='failed',files_seen=?,errors=?,finished_at=CURRENT_TIMESTAMP,message=? WHERE id=?",
                       (seen,errors,str(exc)[:500],job_id))
            raise
