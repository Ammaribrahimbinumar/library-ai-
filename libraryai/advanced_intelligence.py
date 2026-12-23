from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import zipfile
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
        CREATE TABLE IF NOT EXISTS drive_identity (
          root_id INTEGER PRIMARY KEY REFERENCES roots(id) ON DELETE CASCADE,
          device_id TEXT NOT NULL DEFAULT '', filesystem TEXT NOT NULL DEFAULT '',
          total_bytes INTEGER, free_bytes INTEGER, first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          last_verified_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, identity_changed INTEGER NOT NULL DEFAULT 0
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
            indexed += 1
        except Exception as exc:
            errors.append({"file_id": row["id"], "error": str(exc)[:160]})
    with connect() as db:
        _audit(db, "image_fingerprints_indexed", "images", root_id or "all", {"indexed": indexed, "errors": len(errors)})
    return {"indexed": indexed, "errors": errors[:100], "message": "Visual fingerprints only; no AI model or source-file changes."}


@router.get("/images/similar-groups")
def similar_image_groups(threshold: int = 8, limit: int = 3000):
    threshold = max(0, min(int(threshold), 16))
    limit = max(1, min(limit, 10000))
    with connect() as db:
        rows = db.execute("""SELECT im.file_id,im.perceptual_hash,f.name,f.path,f.root_id,r.label AS root_label
            FROM image_metadata im JOIN files f ON f.id=im.file_id JOIN roots r ON r.id=f.root_id
            WHERE f.scan_status<>'missing' AND im.perceptual_hash<>'' ORDER BY im.file_id LIMIT ?""", (limit,)).fetchall()
    data = [dict(x) for x in rows]
    groups, used = [], set()
    for i, a in enumerate(data):
        if a["file_id"] in used:
            continue
        matches = []
        for b in data[i+1:]:
            if b["file_id"] in used:
                continue
            distance = hash_distance(a["perceptual_hash"], b["perceptual_hash"])
            if distance <= threshold:
                matches.append({"file_id": b["file_id"], "name": b["name"], "path": b["path"],
                                "root_label": b["root_label"], "distance": distance})
                used.add(b["file_id"])
        if matches:
            used.add(a["file_id"])
            groups.append({"file": {"file_id": a["file_id"], "name": a["name"], "path": a["path"],
                                    "root_label": a["root_label"]}, "matches": matches})
    return {"threshold": threshold, "groups": groups,
            "note": "Perceptual matches can be false positives or miss rotated/cropped variants. Review manually."}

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
    elif sys.platform == "darwin":
        filesystem = "macOS volume"
    else:
        filesystem = "POSIX volume"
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
                      "platform_metadata", "archive_metadata", "image_metadata", "media_metadata",
                      "organisation_operations", "scan_jobs", "document_fingerprints", "drive_identity"):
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
    destination = backup_dir / f"libraryai-{stamp}.db"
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
