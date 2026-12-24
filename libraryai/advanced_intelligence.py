from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import shutil
import sqlite3
import sys
import zipfile
import threading
import subprocess
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from .config import data_directory
from .db import connect
from .image_intelligence import inspect_image, SUPPORTED_IMAGE_EXTENSIONS, hash_distance

router = APIRouter(prefix="/api", tags=["advanced-library-intelligence"])


def initialize_advanced_database() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS document_fingerprints (
          file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
          content_hash TEXT NOT NULL, title_key TEXT NOT NULL DEFAULT '',
          author_key TEXT NOT NULL DEFAULT '', token_count INTEGER NOT NULL DEFAULT 0,
          shingles_json TEXT NOT NULL DEFAULT '[]', indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_doc_fingerprint_hash ON document_fingerprints(content_hash);
        CREATE INDEX IF NOT EXISTS idx_doc_title_author ON document_fingerprints(title_key,author_key);
        CREATE TABLE IF NOT EXISTS image_ocr (
          file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
          text TEXT NOT NULL DEFAULT '', words_json TEXT NOT NULL DEFAULT '[]',
          layout_json TEXT NOT NULL DEFAULT '[]', languages TEXT NOT NULL DEFAULT '',
          word_count INTEGER NOT NULL DEFAULT 0, ocr_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS image_hash_variants (
          file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
          variant TEXT NOT NULL, perceptual_hash TEXT NOT NULL,
          PRIMARY KEY(file_id,variant)
        );
        CREATE INDEX IF NOT EXISTS idx_image_variant_hash ON image_hash_variants(perceptual_hash);
        CREATE TABLE IF NOT EXISTS drive_identity (
          root_id INTEGER PRIMARY KEY REFERENCES roots(id) ON DELETE CASCADE,
          device_id TEXT NOT NULL DEFAULT '', filesystem TEXT NOT NULL DEFAULT '',
          total_bytes INTEGER, free_bytes INTEGER, first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          last_verified_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, identity_changed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS duplicate_reviews (
          sha256 TEXT PRIMARY KEY, keep_file_id INTEGER, status TEXT NOT NULL DEFAULT 'reviewed',
          note TEXT NOT NULL DEFAULT '', reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS backup_settings (
          id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
          root_id INTEGER, relative_path TEXT NOT NULL DEFAULT 'LibraryAI-Backups',
          interval_hours INTEGER NOT NULL DEFAULT 24, retention INTEGER NOT NULL DEFAULT 10,
          last_success_at TEXT, last_error TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS audit_log (
          id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, entity_type TEXT NOT NULL,
          entity_id TEXT NOT NULL DEFAULT '', details_json TEXT NOT NULL DEFAULT '{}',
          created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
        """)


def _audit(db: sqlite3.Connection, event: str, entity_type: str, entity_id: Any = "", details: dict | None = None) -> None:
    db.execute("INSERT INTO audit_log(event,entity_type,entity_id,details_json) VALUES (?,?,?,?)",
               (event, entity_type, str(entity_id), json.dumps(details or {}, ensure_ascii=False)))


def _normalise(text: str) -> str:
    text = (text or "").casefold()
    text = re.sub(r"[^\w\u0600-\u06ff]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _fingerprint(text: str) -> tuple[str, list[str], int]:
    normal = _normalise(text)
    digest = hashlib.sha256(normal.encode("utf-8")).hexdigest()
    words = normal.split()
    # Five-token shingles keep this light and tolerate small layout differences.
    shingles = sorted({" ".join(words[i:i+5]) for i in range(max(1, len(words)-4))}) if len(words) >= 5 else ([" ".join(words)] if words else [])
    return digest, shingles[:12000], len(words)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / max(1, len(a | b))


@router.post("/documents/index-fingerprints")
def index_document_fingerprints(root_id: int | None = None, limit: int = 10000):
    limit = max(1, min(limit, 50000))
    sql = """SELECT f.id,f.name,d.title,d.author,d.extracted_text,d.ocr_text
             FROM files f JOIN document_metadata d ON d.file_id=f.id
             WHERE f.scan_status<>'missing' AND (length(d.extracted_text)>0 OR length(d.ocr_text)>0)"""
    params: list[Any] = []
    if root_id is not None:
        sql += " AND f.root_id=?"
        params.append(root_id)
    sql += " ORDER BY f.id LIMIT ?"
    params.append(limit)
    indexed = 0
    with connect() as db:
        rows = db.execute(sql, params).fetchall()
        for row in rows:
            text = (row["extracted_text"] or "") + "\n" + (row["ocr_text"] or "")
            digest, shingles, tokens = _fingerprint(text)
            title_key = _normalise(row["title"] or Path(row["name"]).stem)
            author_key = _normalise(row["author"] or "")
            db.execute("""INSERT INTO document_fingerprints(file_id,content_hash,title_key,author_key,token_count,shingles_json,indexed_at)
                VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)
                ON CONFLICT(file_id) DO UPDATE SET content_hash=excluded.content_hash,title_key=excluded.title_key,
                author_key=excluded.author_key,token_count=excluded.token_count,shingles_json=excluded.shingles_json,indexed_at=CURRENT_TIMESTAMP""",
                (row["id"], digest, title_key, author_key, tokens, json.dumps(shingles, ensure_ascii=False)))
            indexed += 1
        _audit(db, "document_fingerprints_indexed", "documents", root_id or "all", {"count": indexed})
    return {"indexed": indexed, "root_id": root_id, "message": "Only already-extracted/OCR text was used; PDFs were not reopened or OCRed."}


@router.get("/documents/similar")
def similar_documents(threshold: float = 0.82, limit: int = 500):
    threshold = max(0.5, min(float(threshold), 1.0))
    limit = max(1, min(limit, 2000))
    with connect() as db:
        rows = db.execute("""SELECT f.id,f.name,f.path,f.root_id,f.size_bytes,d.title,d.author,
            x.content_hash,x.title_key,x.author_key,x.token_count,x.shingles_json,r.label AS root_label
            FROM document_fingerprints x JOIN files f ON f.id=x.file_id
            LEFT JOIN document_metadata d ON d.file_id=f.id JOIN roots r ON r.id=f.root_id
            WHERE f.scan_status<>'missing' ORDER BY x.token_count DESC LIMIT ?""", (limit,)).fetchall()
    items = [dict(row) for row in rows]
    sets = {x["id"]: set(json.loads(x["shingles_json"] or "[]")) for x in items}
    groups, seen = [], set()
    for i, a in enumerate(items):
        if a["id"] in seen:
            continue
        matches = []
        for b in items[i+1:]:
            if b["id"] in seen:
                continue
            if a["content_hash"] == b["content_hash"]:
                score, kind = 1.0, "same_normalised_text"
            elif a["title_key"] and a["title_key"] == b["title_key"] and (not a["author_key"] or not b["author_key"] or a["author_key"] == b["author_key"]):
                score, kind = max(threshold, _jaccard(sets[a["id"]], sets[b["id"]])), "same_title_author_review"
            else:
                score = _jaccard(sets[a["id"]], sets[b["id"]])
                kind = "similar_text"
            if score >= threshold:
                matches.append({"file_id": b["id"], "name": b["name"], "path": b["path"],
                                "root_label": b["root_label"], "title": b["title"], "author": b["author"],
                                "similarity": round(score, 4), "match_type": kind})
                seen.add(b["id"])
        if matches:
            seen.add(a["id"])
            groups.append({"file": {"file_id": a["id"], "name": a["name"], "path": a["path"],
                                    "root_label": a["root_label"], "title": a["title"], "author": a["author"]},
                           "matches": matches})
    return {"threshold": threshold, "groups": groups,
            "note": "Similarity is a review signal. Different editions, translations and scans may be related without being duplicates. Nothing is deleted."}



@router.post("/images/index-fingerprints")
def index_image_fingerprints(root_id: int | None = None, limit: int = 10000):
    limit = max(1, min(limit, 50000))
    sql = "SELECT f.id,f.path,f.extension,r.path AS root_path FROM files f JOIN roots r ON r.id=f.root_id WHERE f.scan_status<>'missing'"
    params: list[Any] = []
    if root_id is not None:
        sql += " AND f.root_id=?"
        params.append(root_id)
    sql += " AND lower(f.extension) IN (" + ",".join("?" for _ in SUPPORTED_IMAGE_EXTENSIONS) + ") ORDER BY f.id LIMIT ?"
    params.extend(sorted(SUPPORTED_IMAGE_EXTENSIONS))
    params.append(limit)
    with connect() as db:
        rows = db.execute(sql, params).fetchall()
    indexed, errors = 0, []
    for row in rows:
        path, root = Path(row["path"]).resolve(), Path(row["root_path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            continue
        try:
            meta = inspect_image(path)
            with connect() as db:
                db.execute("""INSERT INTO image_metadata(file_id,width,height,image_format,perceptual_hash)
                    VALUES (?,?,?,?,?) ON CONFLICT(file_id) DO UPDATE SET width=excluded.width,height=excluded.height,
                    image_format=excluded.image_format,perceptual_hash=excluded.perceptual_hash,
                    inspected_at=CURRENT_TIMESTAMP,inspection_status='complete',error=NULL""",
                    (row["id"], meta["width"], meta["height"], meta["format"], meta["perceptual_hash"]))
                db.execute("DELETE FROM image_hash_variants WHERE file_id=?", (row["id"],))
                db.executemany("INSERT INTO image_hash_variants(file_id,variant,perceptual_hash) VALUES (?,?,?)",
                    [(row["id"], key, value) for key, value in meta.get("variant_hashes", {}).items()])
            indexed += 1
        except Exception as exc:
            errors.append({"file_id": row["id"], "error": str(exc)[:160]})
    with connect() as db:
        _audit(db, "image_fingerprints_indexed", "images", root_id or "all", {"indexed": indexed, "errors": len(errors)})
    return {"indexed": indexed, "errors": errors[:100], "message": "Visual fingerprints only; no AI model or source-file changes."}


@router.get("/images/similar-groups")
def similar_image_groups(threshold: int = 8, limit: int = 1200):
    threshold = max(0, min(int(threshold), 16))
    limit = max(1, min(limit, 2000))
    with connect() as db:
        rows = db.execute("""SELECT im.file_id,im.perceptual_hash,f.name,f.path,f.root_id,r.label AS root_label
            FROM image_metadata im JOIN files f ON f.id=im.file_id JOIN roots r ON r.id=f.root_id
            WHERE f.scan_status<>'missing' AND im.perceptual_hash<>'' ORDER BY im.file_id LIMIT ?""", (limit,)).fetchall()
        variant_rows = db.execute("""SELECT v.file_id,v.perceptual_hash FROM image_hash_variants v
            JOIN files f ON f.id=v.file_id WHERE f.scan_status<>'missing'""").fetchall()
    data = [dict(x) for x in rows]
    variants: dict[int, list[str]] = {}
    for row in variant_rows:
        variants.setdefault(row["file_id"], []).append(row["perceptual_hash"])
    for item in data:
        variants.setdefault(item["file_id"], [item["perceptual_hash"]])
    groups, used = [], set()
    for i, first in enumerate(data):
        if first["file_id"] in used:
            continue
        matches = []
        first_hashes = variants[first["file_id"]]
        for second in data[i+1:]:
            if second["file_id"] in used:
                continue
            distance = min(hash_distance(x, y) for x in first_hashes for y in variants[second["file_id"]])
            if distance <= threshold:
                matches.append({"file_id": second["file_id"], "name": second["name"], "path": second["path"],
                                "root_label": second["root_label"], "distance": distance})
                used.add(second["file_id"])
        if matches:
            used.add(first["file_id"])
            groups.append({"file": {"file_id": first["file_id"], "name": first["name"], "path": first["path"],
                                    "root_label": first["root_label"]}, "matches": matches})
    return {"threshold": threshold, "groups": groups,
            "note": "Rotation and center-crop variants improve matching but may increase false positives. Review manually."}

@router.get("/media/similar")
def similar_media(limit: int = 1000):
    limit = max(1, min(limit, 3000))
    with connect() as db:
        rows = db.execute("""SELECT f.id,f.name,f.path,f.size_bytes,m.metadata_json,r.label AS root_label
            FROM media_metadata m JOIN files f ON f.id=m.file_id JOIN roots r ON r.id=f.root_id
            WHERE f.scan_status<>'missing' ORDER BY f.id LIMIT ?""", (limit,)).fetchall()
    items = []
    for row in rows:
        try:
            meta = json.loads(row["metadata_json"])
        except (TypeError, ValueError):
            continue
        duration = meta.get("duration_seconds")
        if duration is None:
            continue
        streams = meta.get("streams") or []
        signature = sorted((str(x.get("codec_type","")), str(x.get("codec_name",""))) for x in streams if isinstance(x, dict))
        items.append({"file_id": row["id"], "name": row["name"], "path": row["path"],
                      "size_bytes": row["size_bytes"], "root_label": row["root_label"],
                      "duration": float(duration), "signature": signature})
    groups, used = [], set()
    for i, a in enumerate(items):
        if a["file_id"] in used:
            continue
        matches = []
        for b in items[i+1:]:
            if b["file_id"] in used:
                continue
            delta = abs(a["duration"] - b["duration"])
            tolerance = max(1.5, min(a["duration"], b["duration"]) * 0.01)
            if delta <= tolerance and (not a["signature"] or not b["signature"] or a["signature"] == b["signature"]):
                matches.append({"file_id": b["file_id"], "name": b["name"], "path": b["path"],
                                "root_label": b["root_label"], "duration_difference_seconds": round(delta, 3)})
                used.add(b["file_id"])
        if matches:
            used.add(a["file_id"])
            groups.append({"file": {"file_id": a["file_id"], "name": a["name"], "path": a["path"],
                                    "root_label": a["root_label"]}, "matches": matches})
    return {"groups": groups, "note": "Duration/stream similarity is a weak candidate signal, not proof of duplicate media. Review manually."}


@router.post("/duplicates/review")
def record_duplicate_review(sha256: str, keep_file_id: int | None = None,
                            status: str = "reviewed", note: str = ""):
    digest = (sha256 or "").strip().lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise HTTPException(status_code=400, detail="A valid SHA-256 group hash is required")
    if status not in {"reviewed", "keep_selected", "needs_review"}:
        raise HTTPException(status_code=400, detail="Unsupported review status")
    with connect() as db:
        group = db.execute("SELECT id FROM files WHERE sha256=? AND scan_status<>'missing'", (digest,)).fetchall()
        if len(group) < 2:
            raise HTTPException(status_code=404, detail="Duplicate group is no longer present")
        if keep_file_id is not None and keep_file_id not in {row["id"] for row in group}:
            raise HTTPException(status_code=400, detail="Selected keep-file is not part of this duplicate group")
        db.execute("""INSERT INTO duplicate_reviews(sha256,keep_file_id,status,note,reviewed_at)
            VALUES (?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(sha256) DO UPDATE SET
            keep_file_id=excluded.keep_file_id,status=excluded.status,note=excluded.note,reviewed_at=CURRENT_TIMESTAMP""",
            (digest, keep_file_id, status, (note or "")[:1000]))
        _audit(db, "duplicate_group_reviewed", "duplicate_group", digest,
               {"keep_file_id": keep_file_id, "status": status})
    return {"saved": True, "sha256": digest, "keep_file_id": keep_file_id, "status": status,
            "message": "Review decision recorded. No duplicate files were deleted or moved."}


@router.get("/duplicates/reviews")
def list_duplicate_reviews(limit: int = 500):
    limit = max(1, min(limit, 2000))
    with connect() as db:
        rows = db.execute("""SELECT d.*,f.name AS keep_filename,f.path AS keep_path
            FROM duplicate_reviews d LEFT JOIN files f ON f.id=d.keep_file_id
            ORDER BY d.reviewed_at DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(row) for row in rows]


@router.get("/images/semantic-similar")
def semantic_similar_images(limit: int = 1500):
    limit = max(1, min(limit, 3000))
    with connect() as db:
        rows = db.execute("""SELECT f.id,f.name,f.path,a.result_json,r.label AS root_label
            FROM ai_identifications a JOIN files f ON f.id=a.file_id JOIN roots r ON r.id=f.root_id
            WHERE f.scan_status<>'missing' ORDER BY a.id DESC LIMIT ?""", (limit,)).fetchall()
    items, seen = [], set()
    for row in rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        try:
            data = json.loads(row["result_json"])
            suggestion = data.get("suggestion", data) if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            continue
        if not isinstance(suggestion, dict):
            continue
        circuit_type = _normalise(str(suggestion.get("circuit_type") or ""))
        circuit_name = _normalise(str(suggestion.get("circuit_name") or ""))
        raw_components = suggestion.get("major_components") or []
        if isinstance(raw_components, str):
            raw_components = re.split(r"[,;\\n]+", raw_components)
        if not isinstance(raw_components, (list, tuple, set)):
            raw_components = []
        components = {_normalise(str(x)) for x in raw_components if str(x).strip()}
        if circuit_type or circuit_name:
            items.append({"file_id": row["id"], "name": row["name"], "path": row["path"],
                          "root_label": row["root_label"], "circuit_type": circuit_type,
                          "circuit_name": circuit_name, "components": components})
    groups, used = [], set()
    for i, first in enumerate(items):
        if first["file_id"] in used:
            continue
        matches = []
        for second in items[i+1:]:
            if second["file_id"] in used:
                continue
            overlap = len(first["components"] & second["components"]) / max(1, len(first["components"] | second["components"]))
            same_type = bool(first["circuit_type"] and first["circuit_type"] == second["circuit_type"])
            same_name = bool(first["circuit_name"] and first["circuit_name"] == second["circuit_name"])
            if same_name or (same_type and overlap >= 0.25):
                matches.append({"file_id": second["file_id"], "name": second["name"], "path": second["path"],
                                "root_label": second["root_label"], "same_circuit_type": same_type,
                                "component_overlap": round(overlap, 3)})
                used.add(second["file_id"])
        if matches:
            used.add(first["file_id"])
            groups.append({"file": {"file_id": first["file_id"], "name": first["name"], "path": first["path"],
                                    "root_label": first["root_label"], "circuit_type": first["circuit_type"],
                                    "circuit_name": first["circuit_name"]}, "matches": matches})
    return {"groups": groups, "note": "Semantic matches use saved local-AI descriptions and are suggestions only. Different circuits may share components; review the actual diagrams."}


@router.get("/storage/analytics")
def storage_analytics():
    with connect() as db:
        totals = db.execute("SELECT COUNT(*) AS files,COALESCE(SUM(size_bytes),0) AS bytes FROM files WHERE scan_status<>'missing'").fetchone()
        by_root = db.execute("""SELECT r.id,r.label,r.path,COUNT(f.id) AS files,COALESCE(SUM(f.size_bytes),0) AS bytes
            FROM roots r LEFT JOIN files f ON f.root_id=r.id AND f.scan_status<>'missing'
            GROUP BY r.id ORDER BY bytes DESC""").fetchall()
        by_category = db.execute("""SELECT category,COUNT(*) AS files,COALESCE(SUM(size_bytes),0) AS bytes
            FROM files WHERE scan_status<>'missing' GROUP BY category ORDER BY bytes DESC""").fetchall()
        by_extension = db.execute("""SELECT CASE WHEN extension='' THEN '[no extension]' ELSE lower(extension) END AS extension,
            COUNT(*) AS files,COALESCE(SUM(size_bytes),0) AS bytes FROM files
            WHERE scan_status<>'missing' GROUP BY lower(extension) ORDER BY bytes DESC LIMIT 40""").fetchall()
        largest = db.execute("""SELECT f.id,f.name,f.path,f.size_bytes,f.category,r.label AS root_label
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.scan_status<>'missing'
            ORDER BY f.size_bytes DESC LIMIT 100""").fetchall()
    return {"totals": dict(totals), "by_root": [dict(x) for x in by_root],
            "by_category": [dict(x) for x in by_category], "by_extension": [dict(x) for x in by_extension],
            "largest_files": [dict(x) for x in largest]}


@router.post("/files/{file_id}/rename")
def safe_rename_file(file_id: int, new_name: str):
    new_name = (new_name or "").strip()
    if not new_name or new_name in {".", ".."} or Path(new_name).name != new_name or "/" in new_name or chr(92) in new_name or chr(0) in new_name:
        raise HTTPException(status_code=400, detail="Enter a filename only; directory paths are not allowed")
    if len(new_name) > 240:
        raise HTTPException(status_code=400, detail="Filename is too long")
    with connect() as db:
        row = db.execute("""SELECT f.path,f.name,f.root_id,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    source, root = Path(row["path"]).resolve(), Path(row["root_path"]).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        raise HTTPException(status_code=409, detail="Source file is unavailable or outside its registered root")
    destination = source.with_name(new_name)
    if destination == source:
        return {"renamed": False, "message": "Filename is unchanged", "path": str(source)}
    if destination.exists():
        raise HTTPException(status_code=409, detail="A file already exists with that name; nothing was overwritten")
    # Preserve the original suffix unless the caller explicitly supplies one.
    if not Path(new_name).suffix and source.suffix:
        destination = destination.with_name(new_name + source.suffix)
    try:
        source.rename(destination)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Rename failed: {str(exc)[:180]}")
    with connect() as db:
        db.execute("UPDATE files SET path=?,name=?,indexed_at=CURRENT_TIMESTAMP WHERE id=?",
                   (str(destination), destination.name, file_id))
        db.execute("""INSERT INTO organisation_operations(root_id,file_id,source_path,destination_path,status)
            VALUES (?,?,?,?,'moved')""", (row["root_id"], file_id, str(source), str(destination)))
        _audit(db, "file_renamed", "file", file_id, {"from": str(source), "to": str(destination)})
    return {"renamed": True, "from": str(source), "to": str(destination),
            "message": "Rename recorded in the organisation journal and can be undone from operation history."}


@router.get("/review-queue")
def review_queue(limit: int = 500):
    limit = max(1, min(limit, 2000))
    with connect() as db:
        rows = db.execute("""SELECT f.id,f.name,f.path,f.category,f.scan_status,f.error,
            d.title,d.author,d.analysis_status,d.ocr_status,d.language_hint,
            (SELECT a.result_json FROM ai_identifications a WHERE a.file_id=f.id ORDER BY a.id DESC LIMIT 1) AS ai_json
            FROM files f LEFT JOIN document_metadata d ON d.file_id=f.id
            WHERE f.scan_status IN ('error','missing') OR f.category IN ('unknown','other')
               OR (f.extension='.pdf' AND d.file_id IS NULL)
               OR (d.analysis_status='error') OR (d.ocr_status='error')
            ORDER BY f.scan_status DESC,f.name COLLATE NOCASE LIMIT ?""", (limit,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                ai = json.loads(item.pop("ai_json") or "{}")
            except ValueError:
                ai = {}
            reasons = []
            if item["scan_status"] in ("error", "missing"): reasons.append("file_unavailable_or_scan_error")
            if item["category"] in ("unknown", "other"): reasons.append("uncertain_file_category")
            if item["analysis_status"] == "error": reasons.append("document_analysis_error")
            if item["ocr_status"] == "error": reasons.append("ocr_error")
            if ai and float(ai.get("confidence", 1) or 0) < 0.7: reasons.append("low_ai_confidence")
            item["review_reasons"] = reasons
            result.append(item)
    return {"count": len(result), "items": result}


def _device_identity(path: Path) -> tuple[str, str, int | None, int | None]:
    """Best-effort persistent volume identity; never silently remaps a registered root."""
    stat = path.stat()
    device = str(getattr(stat, "st_dev", "unknown"))
    filesystem = "unknown"
    total = free = None
    try:
        usage = shutil.disk_usage(path)
        total, free = int(usage.total), int(usage.free)
    except OSError:
        pass
    if os.name == "nt":
        filesystem = "Windows volume"
        try:
            import ctypes
            from ctypes import wintypes
            drive = path.resolve().anchor
            serial, max_component, flags = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            fs_name, volume_name = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            ok = ctypes.windll.kernel32.GetVolumeInformationW(
                wintypes.LPCWSTR(drive), volume_name, len(volume_name),
                ctypes.byref(serial), ctypes.byref(max_component), ctypes.byref(flags),
                fs_name, len(fs_name))
            if ok:
                device = f"windows-volume-serial:{serial.value:08X}"
                filesystem = fs_name.value or filesystem
        except Exception:
            pass
    elif sys.platform == "darwin":
        filesystem = "macOS volume (st_dev fallback)"
        executable = shutil.which("diskutil")
        if executable:
            try:
                completed = subprocess.run([executable, "info", "-plist", str(path)],
                    capture_output=True, timeout=10, check=False, shell=False)
                if completed.returncode == 0 and len(completed.stdout) <= 1024 * 1024:
                    info = plistlib.loads(completed.stdout)
                    volume_uuid = str(info.get("VolumeUUID") or "").strip()
                    media_uuid = str(info.get("MediaUUID") or "").strip()
                    identifier = str(info.get("DeviceIdentifier") or "").strip()
                    if volume_uuid:
                        device = "mac-volume-uuid:" + volume_uuid
                    elif identifier:
                        device = "mac-device:" + identifier
                    if media_uuid:
                        device += "|media-uuid:" + media_uuid
                    filesystem = str(info.get("FilesystemType") or info.get("FilesystemName") or filesystem)
            except (OSError, subprocess.TimeoutExpired, plistlib.InvalidFileException, ValueError):
                pass
    else:
        filesystem = "Linux volume (st_dev fallback)"
        findmnt = shutil.which("findmnt")
        if findmnt:
            try:
                completed = subprocess.run([findmnt, "--json", "--target", str(path),
                    "--output", "SOURCE,TARGET,FSTYPE,UUID,PARTUUID"],
                    capture_output=True, text=True, timeout=10, check=False, shell=False)
                if completed.returncode == 0 and len(completed.stdout) <= 1024 * 1024:
                    records = json.loads(completed.stdout).get("filesystems", [])
                    if records:
                        item = records[0]
                        volume_uuid = str(item.get("uuid") or item.get("partuuid") or "").strip()
                        source = str(item.get("source") or "").strip()
                        if volume_uuid:
                            device = "linux-volume-uuid:" + volume_uuid
                        elif source:
                            device = "linux-source:" + source
                        filesystem = str(item.get("fstype") or filesystem)
                        lsblk = shutil.which("lsblk")
                        if lsblk and source.startswith("/dev/"):
                            block = subprocess.run([lsblk, "--json", "--output", "PATH,TYPE,SERIAL,MODEL"],
                                capture_output=True, text=True, timeout=10, check=False, shell=False)
                            if block.returncode == 0 and len(block.stdout) <= 4 * 1024 * 1024:
                                nodes = json.loads(block.stdout).get("blockdevices", [])
                                def find_serial(entries, inherited=""):
                                    for entry in entries:
                                        serial = str(entry.get("serial") or inherited).strip()
                                        if str(entry.get("path") or "") == source:
                                            return serial
                                        found = find_serial(entry.get("children") or [], serial)
                                        if found:
                                            return found
                                    return ""
                                serial = find_serial(nodes)
                                if serial:
                                    device += "|disk-serial:" + serial
            except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
                pass
    return device, filesystem, total, free


@router.post("/drives/refresh-identities")
def refresh_drive_identities():
    results = []
    with connect() as db:
        roots = db.execute("SELECT id,path,label FROM roots").fetchall()
        for root in roots:
            path = Path(root["path"])
            if not path.exists() or not path.is_dir():
                results.append({"root_id": root["id"], "available": False, "path": root["path"]})
                continue
            try:
                device, fs, total, free = _device_identity(path)
                old = db.execute("SELECT device_id FROM drive_identity WHERE root_id=?", (root["id"],)).fetchone()
                changed = bool(old and old["device_id"] and old["device_id"] != device) or bool(db.execute("SELECT identity_changed FROM drive_identity WHERE root_id=?", (root["id"],)).fetchone()[0] if old else False)
                db.execute("""INSERT INTO drive_identity(root_id,device_id,filesystem,total_bytes,free_bytes,last_verified_at,identity_changed)
                    VALUES (?,?,?,?,?,CURRENT_TIMESTAMP,?)
                    ON CONFLICT(root_id) DO UPDATE SET device_id=excluded.device_id,filesystem=excluded.filesystem,
                    total_bytes=excluded.total_bytes,free_bytes=excluded.free_bytes,last_verified_at=CURRENT_TIMESTAMP,
                    identity_changed=excluded.identity_changed""", (root["id"], device, fs, total, free, int(changed)))
                results.append({"root_id": root["id"], "available": True, "path": root["path"],
                                "device_id": device, "filesystem": fs, "total_bytes": total,
                                "free_bytes": free, "identity_changed": changed})
            except OSError as exc:
                results.append({"root_id": root["id"], "available": False, "error": str(exc)[:200]})
        _audit(db, "drive_identity_refresh", "roots", "all", {"checked": len(results)})
    return {"roots": results, "note": "Device IDs are OS-provided volume identifiers, not guaranteed hardware serial numbers. A changed ID is flagged; LibraryAI never silently remaps a drive."}


def assert_registered_drive_identity(root_id: int, path: Path) -> None:
    """Block scans when a previously identified volume has changed at its registered path."""
    with connect() as db:
        expected = db.execute("SELECT device_id,identity_changed FROM drive_identity WHERE root_id=?",
                              (root_id,)).fetchone()
    if expected is None:
        return
    current, filesystem, total, free = _device_identity(Path(path))
    if expected["identity_changed"] or (expected["device_id"] and expected["device_id"] != current):
        with connect() as db:
            db.execute("UPDATE drive_identity SET identity_changed=1,last_verified_at=CURRENT_TIMESTAMP WHERE root_id=?",
                       (root_id,))
            _audit(db, "drive_identity_mismatch_blocked_scan", "root", root_id,
                   {"expected": expected["device_id"], "actual": current})
        raise HTTPException(status_code=409,
            detail="The device connected at this registered path does not match the acknowledged drive identity. Refresh identities, physically verify the drive, then explicitly acknowledge it before scanning.")


@router.post("/roots/{root_id}/remap")
def remap_registered_root(root_id: int, new_path: str, confirm: bool = False):
    if not confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required. This changes catalogue paths only; it does not copy or move files.")
    with connect() as db:
        root = db.execute("SELECT path,label FROM roots WHERE id=?", (root_id,)).fetchone()
        other_roots = db.execute("SELECT id,path FROM roots WHERE id<>?", (root_id,)).fetchall()
        files = db.execute("SELECT id,path,scan_status FROM files WHERE root_id=?", (root_id,)).fetchall()
        operations = db.execute("SELECT id,source_path,destination_path FROM organisation_operations WHERE root_id=?", (root_id,)).fetchall()
        active = db.execute("SELECT id FROM scan_jobs WHERE root_id=? AND status IN ('queued','running','paused') LIMIT 1", (root_id,)).fetchone()
    if root is None:
        raise HTTPException(status_code=404, detail="Registered root not found")
    if active:
        raise HTTPException(status_code=409, detail="Finish or cancel active scans before remapping this root")
    target_root = Path(new_path).expanduser().resolve()
    if not target_root.is_dir():
        raise HTTPException(status_code=400, detail="The new drive/folder must already exist")
    if any(Path(item["path"]).expanduser().resolve() == target_root for item in other_roots):
        raise HTTPException(status_code=409, detail="That path is already registered as another root")
    old_root = Path(root["path"]).expanduser().resolve()
    if target_root == old_root:
        raise HTTPException(status_code=400, detail="The new path is identical to the current registered path")
    if target_root.is_relative_to(old_root) or old_root.is_relative_to(target_root):
        raise HTTPException(status_code=400, detail="Old and new root paths must not overlap")
    file_updates = []
    for item in files:
        old_file = Path(item["path"]).resolve(strict=False)
        try:
            relative = old_file.relative_to(old_root)
        except ValueError:
            raise HTTPException(status_code=409, detail=f"Indexed path escapes the registered root: {item['path']}")
        new_file = (target_root / relative).resolve(strict=False)
        if not new_file.is_relative_to(target_root):
            raise HTTPException(status_code=400, detail="A remapped path would escape the new root")
        next_status = ("error" if item["scan_status"] == "error" else "indexed") if new_file.is_file() else "missing"
        file_updates.append((str(new_file), next_status, item["id"]))
    operation_updates = []
    for item in operations:
        mapped = []
        for value in (item["source_path"], item["destination_path"]):
            old_value = Path(value).resolve(strict=False)
            try:
                relative = old_value.relative_to(old_root)
            except ValueError:
                raise HTTPException(status_code=409, detail=f"Undo journal path escapes the registered root: {value}")
            new_value = (target_root / relative).resolve(strict=False)
            if not new_value.is_relative_to(target_root):
                raise HTTPException(status_code=400, detail="An undo journal path would escape the new root")
            mapped.append(str(new_value))
        operation_updates.append((mapped[0], mapped[1], item["id"]))
    device, filesystem, total, free = _device_identity(target_root)
    with connect() as db:
        db.execute("UPDATE roots SET path=?,is_available=1 WHERE id=?", (str(target_root), root_id))
        db.executemany("UPDATE files SET path=?,scan_status=?,sha256=NULL,indexed_at=CURRENT_TIMESTAMP WHERE id=?", file_updates)
        db.executemany("UPDATE organisation_operations SET source_path=?,destination_path=? WHERE id=?", operation_updates)
        db.execute("""INSERT INTO drive_identity(root_id,device_id,filesystem,total_bytes,free_bytes,last_verified_at,identity_changed)
            VALUES (?,?,?,?,?,CURRENT_TIMESTAMP,0) ON CONFLICT(root_id) DO UPDATE SET
            device_id=excluded.device_id,filesystem=excluded.filesystem,total_bytes=excluded.total_bytes,
            free_bytes=excluded.free_bytes,last_verified_at=CURRENT_TIMESTAMP,identity_changed=0""",
            (root_id, device, filesystem, total, free))
        _audit(db, "registered_root_remapped", "root", root_id,
               {"old_path": str(old_root), "new_path": str(target_root), "file_records_updated": len(file_updates)})
    return {"remapped": True, "root_id": root_id, "old_path": str(old_root),
            "new_path": str(target_root), "file_records_updated": len(file_updates),
            "files_present_at_new_path": sum(1 for item in file_updates if item[1] == "indexed"),
            "message": "Catalogue paths and undo journal were updated. No source files were copied, moved or deleted."}


@router.post("/drives/acknowledge-identity")
def acknowledge_drive_identity(root_id: int):
    with connect() as db:
        row = db.execute("SELECT path,label FROM roots WHERE id=?", (root_id,)).fetchone()
        existing = db.execute("SELECT root_id FROM drive_identity WHERE root_id=?", (root_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Registered drive not found")
    if existing is None:
        raise HTTPException(status_code=409, detail="Refresh drive identities before acknowledging a drive")
    path = Path(row["path"]).resolve()
    if not path.is_dir():
        raise HTTPException(status_code=409, detail="Drive is unavailable; reconnect it before acknowledging its identity")
    try:
        device, filesystem, total, free = _device_identity(path)
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"Could not verify the drive: {exc}")
    with connect() as db:
        db.execute("""UPDATE drive_identity SET device_id=?,filesystem=?,total_bytes=?,free_bytes=?,
            identity_changed=0,last_verified_at=CURRENT_TIMESTAMP WHERE root_id=?""",
            (device, filesystem, total, free, root_id))
        _audit(db, "drive_identity_acknowledged", "root", root_id,
               {"device_id": device, "label": row["label"], "path": str(path)})
    return {"acknowledged": True, "root_id": root_id, "path": str(path),
            "device_id": device, "message": "You confirmed the device currently connected at this registered path. Future identity checks will compare against it."}


@router.get("/drives/identities")
def list_drive_identities():
    with connect() as db:
        rows = db.execute("""SELECT r.id AS root_id,r.path,r.label,r.is_available,
            d.device_id,d.filesystem,d.total_bytes,d.free_bytes,d.first_seen_at,d.last_verified_at,d.identity_changed
            FROM roots r LEFT JOIN drive_identity d ON d.root_id=r.id ORDER BY r.id""").fetchall()
    return [dict(x) for x in rows]


RISKY_EXTENSIONS = {
    ".exe": "Windows executable", ".dll": "Loadable Windows library", ".sys": "Windows driver",
    ".msi": "Installer package", ".bat": "Batch script", ".cmd": "Command script",
    ".ps1": "PowerShell script", ".vbs": "VBScript", ".js": "JavaScript file",
    ".scr": "Windows screensaver executable", ".com": "DOS/Windows executable",
    ".jar": "Java archive (may contain executable code)", ".appimage": "Linux executable image",
    ".run": "Linux installer or executable", ".sh": "Shell script", ".dmg": "Disk image",
    ".pkg": "macOS installer package", ".apk": "Android application package",
}
MACRO_EXTENSIONS = {".docm", ".xlsm", ".pptm", ".xlam", ".dotm"}
DOUBLE_EXTENSIONS = {".pdf.exe", ".jpg.exe", ".png.exe", ".txt.exe", ".doc.exe", ".docx.exe"}


@router.get("/security/antivirus/status")
def antivirus_status():
    executable = shutil.which("clamscan")
    return {"available": bool(executable), "engine": "ClamAV" if executable else None,
            "executable": executable,
            "message": "Install the free ClamAV command-line scanner and update its signatures before scanning." if not executable else "ClamAV is available. Scans are user-triggered and do not quarantine or delete files."}


@router.post("/security/scan-file/{file_id}")
def scan_file_with_clamav(file_id: int, timeout_seconds: int = 180):
    executable = shutil.which("clamscan")
    if not executable:
        raise HTTPException(status_code=503, detail="ClamAV clamscan is not installed or not on PATH")
    timeout_seconds = max(10, min(int(timeout_seconds), 900))
    with connect() as db:
        row = db.execute("""SELECT f.path,r.path AS root_path FROM files f
            JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    path, root = Path(row["path"]).resolve(), Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=409, detail="File is unavailable or outside its registered root")
    try:
        result = subprocess.run([executable, "--no-summary", str(path)],
            capture_output=True, text=True, timeout=timeout_seconds, check=False)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=408, detail="ClamAV scan timed out; no file was changed")
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not start ClamAV: {exc}")
    output = (result.stdout + "\n" + result.stderr).strip()[-12000:]
    if result.returncode == 0:
        status = "clean"
    elif result.returncode == 1:
        status = "detection"
    else:
        status = "scanner_error"
    with connect() as db:
        _audit(db, "clamav_file_scan", "file", file_id, {"status": status, "return_code": result.returncode})
    return {"file_id": file_id, "filename": path.name, "status": status,
            "return_code": result.returncode, "output": output,
            "message": "ClamAV only reported results. LibraryAI did not delete, quarantine, repair or execute the file."}


@router.get("/security/static-review")
def static_security_review(limit: int = 1000):
    limit = max(1, min(limit, 5000))
    with connect() as db:
        rows = db.execute("""SELECT id,name,path,extension,size_bytes,category FROM files
            WHERE scan_status<>'missing' ORDER BY name COLLATE NOCASE LIMIT ?""", (limit,)).fetchall()
    findings = []
    for row in rows:
        name = row["name"].lower()
        ext = row["extension"].lower()
        flags = []
        if ext in RISKY_EXTENSIONS: flags.append({"level": "caution", "reason": RISKY_EXTENSIONS[ext]})
        if ext in MACRO_EXTENSIONS: flags.append({"level": "warning", "reason": "Office macro-enabled document"})
        if any(name.endswith(x) for x in DOUBLE_EXTENSIONS): flags.append({"level": "high", "reason": "Potentially misleading double extension"})
        if name.startswith("._") or name in {"autorun.inf"}: flags.append({"level": "caution", "reason": "Special metadata or autorun-related filename"})
        if flags:
            findings.append({"file_id": row["id"], "name": row["name"], "path": row["path"], "size_bytes": row["size_bytes"], "flags": flags})
    return {"count": len(findings), "items": findings,
            "limitations": "Static filename/extension triage only. This is not antivirus, malware scanning, signature verification or a safety guarantee. Files are never executed."}


@router.get("/backup/catalog.json")
def export_catalog():
    with connect() as db:
        output = {}
        for table in ("collections", "roots", "files", "document_metadata", "ai_identifications",
                      "platform_metadata", "archive_metadata", "image_metadata", "image_ocr", "media_metadata",
                      "organisation_operations", "scan_jobs", "document_fingerprints", "drive_identity", "image_hash_variants", "backup_settings", "duplicate_reviews"):
            output[table] = [dict(row) for row in db.execute(f"SELECT * FROM {table}").fetchall()]
        output["exported_at"] = datetime.now(timezone.utc).isoformat()
        _audit(db, "catalog_exported", "catalog", "all", {"tables": len(output)-1})
    return JSONResponse(output, headers={"Content-Disposition": 'attachment; filename="libraryai-catalog.json"'})


@router.post("/backup/database")
def create_database_backup():
    source = data_directory() / "libraryai.db"
    if not source.exists():
        raise HTTPException(status_code=404, detail="LibraryAI database does not exist yet")
    backup_dir = data_directory() / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = backup_dir / f"libraryai-auto-{stamp}-{datetime.now().microsecond:06d}.db"
    try:
        src = sqlite3.connect(source)
        dst = sqlite3.connect(destination)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    except sqlite3.Error as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Database backup failed: {exc}")
    with connect() as db:
        _audit(db, "database_backup_created", "backup", destination.name, {"bytes": destination.stat().st_size})
    return {"created": True, "filename": destination.name, "path": str(destination),
            "size_bytes": destination.stat().st_size, "message": "A consistent SQLite backup was created. Keep a copy on another physical drive."}


@router.get("/audit-log")
def get_audit_log(limit: int = 200):
    limit = max(1, min(limit, 1000))
    with connect() as db:
        rows = db.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try: item["details"] = json.loads(item.pop("details_json"))
        except ValueError: item["details"] = {}
        result.append(item)
    return result


@router.get("/setup/status")
def setup_status():
    with connect() as db:
        collections = db.execute("SELECT COUNT(*) FROM collections").fetchone()[0]
        roots = db.execute("SELECT COUNT(*) FROM roots").fetchone()[0]
        files = db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    return {"first_run": collections == 0, "collections": collections, "registered_roots": roots,
            "indexed_files": files, "steps": [
                {"step": 1, "name": "Create separate collections for each library owner or purpose", "complete": collections > 0},
                {"step": 2, "name": "Register each drive or folder", "complete": roots > 0},
                {"step": 3, "name": "Run a background scan", "complete": files > 0},
                {"step": 4, "name": "Optionally install OCR and local Ollama models", "complete": True}
            ]}


@router.post("/maintenance/recover-stale-scans")
def recover_stale_scans():
    with connect() as db:
        cursor = db.execute("""UPDATE scan_jobs SET status='interrupted',finished_at=CURRENT_TIMESTAMP,
            message='Previous LibraryAI process stopped before this scan completed. Start a new scan to continue.'
            WHERE status IN ('queued','running','paused')""")
        count = cursor.rowcount
        _audit(db, "stale_scan_recovery", "scan_jobs", "all", {"interrupted": count})
    return {"interrupted_jobs": count, "message": "Interrupted jobs are safely marked; no files were moved or deleted."}


# Scheduled off-device backups. The destination must be inside a registered root.
_backup_scheduler_started = False
_backup_scheduler_lock = threading.Lock()


def _ensure_restore_idle() -> None:
    with connect() as db:
        active = db.execute("""SELECT COUNT(*) AS n FROM scan_jobs
            WHERE status IN ('queued','running','paused')""").fetchone()["n"]
    if active:
        raise HTTPException(status_code=409,
            detail="Stop or finish active scans before restoring a database backup.")


def _scheduled_backup_once(settings: dict) -> dict:
    with connect() as db:
        root = db.execute("SELECT path FROM roots WHERE id=?", (settings["root_id"],)).fetchone()
    if root is None:
        raise ValueError("Backup destination root is no longer registered")
    root_path = Path(root["path"]).resolve()
    relative = Path(settings["relative_path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("Backup destination must be a relative folder inside the registered drive")
    destination_dir = (root_path / relative).resolve()
    if not destination_dir.is_relative_to(root_path):
        raise ValueError("Backup destination escapes its registered drive")
    if not root_path.is_dir():
        raise ValueError("Backup drive is disconnected")
    destination_dir.mkdir(parents=True, exist_ok=True)
    source = data_directory() / "libraryai.db"
    if not source.is_file():
        raise ValueError("LibraryAI database does not exist")
    if source.parent.stat().st_dev == destination_dir.stat().st_dev:
        raise ValueError("Scheduled backup destination is on the same volume as the live database")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = destination_dir / f"libraryai-{stamp}.db"
    temporary = destination.with_suffix(".db.tmp")
    src, dst = sqlite3.connect(source), sqlite3.connect(temporary)
    try:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("Backup integrity check failed")
    finally:
        dst.close()
        src.close()
    temporary.replace(destination)
    backups = sorted(destination_dir.glob("libraryai-auto-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in backups[max(1, int(settings["retention"])):]:
        try:
            old.unlink()
        except OSError:
            pass
    with connect() as db:
        db.execute("UPDATE backup_settings SET last_success_at=CURRENT_TIMESTAMP,last_error=NULL WHERE id=1")
        _audit(db, "scheduled_backup_created", "backup", destination.name,
               {"path": str(destination), "size_bytes": destination.stat().st_size})
    return {"created": True, "path": str(destination), "size_bytes": destination.stat().st_size}


def _backup_scheduler_loop() -> None:
    while True:
        try:
            with connect() as db:
                row = db.execute("SELECT * FROM backup_settings WHERE id=1 AND enabled=1").fetchone()
            if row:
                settings = dict(row)
                last = settings.get("last_success_at")
                due = True
                if last:
                    try:
                        last_dt = datetime.fromisoformat(last.replace(" ", "T"))
                        due = (datetime.now() - last_dt).total_seconds() >= int(settings["interval_hours"]) * 3600
                    except ValueError:
                        due = True
                if due:
                    try:
                        _scheduled_backup_once(settings)
                    except Exception as exc:
                        with connect() as db:
                            db.execute("UPDATE backup_settings SET last_error=? WHERE id=1", (str(exc)[:500],))
                            _audit(db, "scheduled_backup_failed", "backup", settings.get("root_id"), {"error": str(exc)[:300]})
        except Exception:
            pass
        time.sleep(60)


def start_backup_scheduler() -> None:
    global _backup_scheduler_started
    with _backup_scheduler_lock:
        if _backup_scheduler_started:
            return
        _backup_scheduler_started = True
        threading.Thread(target=_backup_scheduler_loop, name="libraryai-backup-scheduler", daemon=True).start()


@router.post("/backup/schedule")
def configure_backup_schedule(root_id: int, relative_path: str = "LibraryAI-Backups",
                              interval_hours: int = 24, retention: int = 10, enabled: bool = True):
    interval_hours = max(1, min(int(interval_hours), 720))
    retention = max(1, min(int(retention), 100))
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise HTTPException(status_code=400, detail="Backup folder must be relative to the selected registered drive")
    with connect() as db:
        root = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
        if root is None:
            raise HTTPException(status_code=404, detail="Registered drive not found")
        root_path = Path(root["path"]).resolve()
        if not root_path.is_dir():
            raise HTTPException(status_code=409, detail="Selected backup drive is disconnected")
        target = (root_path / relative).resolve()
        if not target.is_relative_to(root_path):
            raise HTTPException(status_code=400, detail="Backup folder escapes the registered drive")
        target.mkdir(parents=True, exist_ok=True)
        try:
            if data_directory().stat().st_dev == target.stat().st_dev:
                raise HTTPException(status_code=400, detail="Choose a different volume from the live database")
        except OSError as exc:
            raise HTTPException(status_code=400, detail=f"Cannot verify backup drive: {exc}")
        db.execute("""INSERT INTO backup_settings(id,enabled,root_id,relative_path,interval_hours,retention,last_error,updated_at)
            VALUES(1,?,?,?,?,?,NULL,CURRENT_TIMESTAMP)
            ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled,root_id=excluded.root_id,
            relative_path=excluded.relative_path,interval_hours=excluded.interval_hours,
            retention=excluded.retention,last_error=NULL,updated_at=CURRENT_TIMESTAMP""",
            (int(enabled), root_id, str(relative), interval_hours, retention))
        _audit(db, "backup_schedule_updated", "backup", root_id,
               {"enabled": enabled, "relative_path": str(relative), "interval_hours": interval_hours, "retention": retention})
    return {"enabled": enabled, "root_id": root_id, "relative_path": str(relative),
            "interval_hours": interval_hours, "retention": retention,
            "message": "Scheduled backup settings saved. The local scheduler checks every minute."}


@router.get("/backup/schedule")
def get_backup_schedule():
    with connect() as db:
        row = db.execute("SELECT * FROM backup_settings WHERE id=1").fetchone()
    return dict(row) if row else {"enabled": 0, "configured": False}


@router.get("/backup/list")
def list_database_backups():
    folder = data_directory() / "backups"
    if not folder.exists():
        return []
    items = []
    for path in sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            items.append({"filename": path.name, "size_bytes": path.stat().st_size,
                          "modified_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat()})
        except OSError:
            continue
    return items


@router.post("/backup/run-scheduled")
def run_scheduled_backup_now():
    with connect() as db:
        row = db.execute("SELECT * FROM backup_settings WHERE id=1 AND enabled=1").fetchone()
    if not row:
        raise HTTPException(status_code=409, detail="Configure and enable an off-drive backup schedule first")
    try:
        return _scheduled_backup_once(dict(row))
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/backup/list-external")
def list_external_database_backups(root_id: int, relative_path: str = "LibraryAI-Backups"):
    with connect() as db:
        root = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
    if root is None:
        raise HTTPException(status_code=404, detail="Registered backup drive not found")
    root_path = Path(root["path"]).resolve()
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(status_code=400, detail="Backup folder must be relative")
    folder = (root_path / relative).resolve()
    if not folder.is_relative_to(root_path):
        raise HTTPException(status_code=400, detail="Backup folder escapes registered drive")
    if not folder.is_dir():
        return []
    items = []
    for path in sorted(folder.glob("libraryai-auto-*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            items.append({"filename": path.name, "size_bytes": path.stat().st_size,
                          "modified_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat()})
        except OSError:
            continue
    return items


@router.post("/backup/restore-external")
def restore_external_database_backup(root_id: int, relative_path: str, filename: str):
    _ensure_restore_idle()
    if not filename or Path(filename).name != filename or not filename.endswith(".db"):
        raise HTTPException(status_code=400, detail="Enter a backup filename only")
    with connect() as db:
        root = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
    if root is None:
        raise HTTPException(status_code=404, detail="Registered backup drive not found")
    root_path = Path(root["path"]).resolve()
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(status_code=400, detail="Backup folder must be relative to the registered drive")
    folder = (root_path / relative).resolve()
    source = (folder / filename).resolve()
    if not folder.is_relative_to(root_path) or not source.is_relative_to(folder) or not source.is_file():
        raise HTTPException(status_code=404, detail="External backup file was not found inside the registered drive")
    try:
        check = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        try:
            integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {x[0] for x in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            check.close()
        if integrity != "ok" or not {"collections", "roots", "files", "scan_jobs"}.issubset(tables):
            raise ValueError("Backup failed integrity or schema validation")
    except (sqlite3.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Backup cannot be restored: {exc}")
    live = data_directory() / "libraryai.db"
    safety = data_directory() / "backups" / f"pre-restore-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.db"
    if live.exists():
        src, dst = sqlite3.connect(live), sqlite3.connect(safety)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    temp = live.with_suffix(".restore.tmp")
    src, dst = sqlite3.connect(source), sqlite3.connect(temp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    temp.replace(live)
    return {"restored": True, "filename": filename, "source": str(source),
            "safety_backup": safety.name if safety.exists() else None,
            "message": "External database backup restored. Restart LibraryAI before continuing."}


@router.post("/backup/restore")
def restore_database_backup(filename: str):
    _ensure_restore_idle()
    if not filename or Path(filename).name != filename or not filename.endswith(".db"):
        raise HTTPException(status_code=400, detail="Select a backup filename, not a path")
    backup_dir = data_directory() / "backups"
    source = (backup_dir / filename).resolve()
    if not source.is_relative_to(backup_dir.resolve()) or not source.is_file():
        raise HTTPException(status_code=404, detail="Backup file not found in LibraryAI backups")
    try:
        check = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        try:
            integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {x[0] for x in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            check.close()
        if integrity != "ok" or not {"collections", "roots", "files", "scan_jobs"}.issubset(tables):
            raise ValueError("Backup failed integrity or schema validation")
    except (sqlite3.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Backup cannot be restored: {exc}")
    live = data_directory() / "libraryai.db"
    safety = backup_dir / f"pre-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    if live.exists():
        src, dst = sqlite3.connect(live), sqlite3.connect(safety)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    temp = live.with_suffix(".restore.tmp")
    src, dst = sqlite3.connect(source), sqlite3.connect(temp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    temp.replace(live)
    return {"restored": True, "filename": filename,
            "safety_backup": safety.name if safety.exists() else None,
            "message": "Database restored. A pre-restore safety backup was retained. Restart LibraryAI before continuing."}
