from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path


ARCHIVE_EXTENSIONS = {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".tgz", ".tbz2", ".txz"}


def inspect_archive(path: Path) -> dict:
    """List archive directory entries without extracting or executing any member."""
    if not path.is_file() or path.suffix.lower() not in ARCHIVE_EXTENSIONS:
        raise ValueError("Unsupported archive file")
    members: list[dict] = []
    archive_type = ""
    total_uncompressed = 0

    def add_member(name: str, size: int, compressed: int | None = None, is_dir: bool = False):
        nonlocal total_uncompressed
        safe_name = str(name).replace("\\", "/")[:2000]
        if safe_name.startswith("/") or (len(safe_name) > 1 and safe_name[1] == ":") or any(part == ".." for part in safe_name.split("/")):
            flagged = True
        else:
            flagged = False
        total_uncompressed += max(0, int(size or 0))
        members.append({
            "name": safe_name, "size_bytes": max(0, int(size or 0)),
            "compressed_size_bytes": compressed, "is_directory": bool(is_dir),
            "path_traversal_name": flagged,
            "extension": Path(safe_name).suffix.lower()
        })

    try:
        if zipfile.is_zipfile(path):
            archive_type = "zip"
            with zipfile.ZipFile(path) as archive:
                for item in archive.infolist():
                    add_member(item.filename, item.file_size, item.compress_size, item.is_dir())
        elif tarfile.is_tarfile(path):
            archive_type = "tar"
            with tarfile.open(path, mode="r:*") as archive:
                for item in archive:
                    add_member(item.name, item.size, None, item.isdir())
        elif path.suffix.lower() == ".7z":
            try:
                import py7zr
            except ImportError as exc:
                raise RuntimeError("7z support requires the optional package: pip install py7zr") from exc
            archive_type = "7z"
            with py7zr.SevenZipFile(path, mode="r") as archive:
                for item in archive.list():
                    add_member(item.filename, getattr(item, "uncompressed", 0),
                               getattr(item, "compressed", None), getattr(item, "is_directory", False))
        elif path.suffix.lower() == ".rar":
            try:
                import rarfile
            except ImportError as exc:
                raise RuntimeError("RAR support requires the optional package: pip install rarfile") from exc
            archive_type = "rar"
            with rarfile.RarFile(path) as archive:
                for item in archive.infolist():
                    add_member(item.filename, item.file_size, item.compress_size, item.is_dir())
        else:
            raise ValueError("The archive format could not be recognised")
    except (zipfile.BadZipFile, tarfile.TarError, OSError) as exc:
        raise ValueError(f"Could not read archive directory: {exc}") from exc

    files = [item for item in members if not item["is_directory"]]
    return {
        "archive_type": archive_type,
        "member_count": len(members),
        "file_count": len(files),
        "directory_count": len(members) - len(files),
        "total_uncompressed_bytes": total_uncompressed,
        "members": members,
        "extracted": False
    }
