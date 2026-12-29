from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from .config import database_path, host, port
from .db import connect, initialize_database
from .scanner import scan_root
from .document_intelligence import analyze_pdf
from .ocr import ocr_pdf, ocr_status
from .image_ocr import ocr_image
from .ollama import ollama_status
from .ai_provider import identify_document, identify_image, provider_settings, save_provider_settings, test_gemini_connection
from .ai_manager import setup_status as ai_setup_status, start_setup as start_ai_setup, auto_start_setup
from .library_assistant import make_plan as make_library_plan, validate_selection as validate_library_selection
from .book_identification import identify_book_pdf
from .media_intelligence import inspect_media, media_tool_status, MEDIA_EXTENSIONS
from .archive_intelligence import inspect_archive, ARCHIVE_EXTENSIONS
from .platform_intelligence import inspect_platform_file, inspect_app_bundle, PLATFORM_EXTENSIONS
from .organizer import destination_for, suggested_filename, classification_details
from .power_organiser import router as power_router
from .image_intelligence import inspect_image as inspect_image_file_data, hash_distance, thumbnail_bytes, SUPPORTED_IMAGE_EXTENSIONS
from .advanced_intelligence import router as advanced_router, initialize_advanced_database, start_backup_scheduler, assert_registered_drive_identity
import shutil
import threading

@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    initialize_advanced_database()
    # Recover jobs left active by a previous process; no source files are touched.
    from .advanced_intelligence import recover_stale_scans
    recover_stale_scans()
    start_backup_scheduler()
    threading.Thread(target=auto_start_setup, name="LibraryAI-AI-autostart", daemon=True).start()
    yield


app = FastAPI(title="LibraryAI", version="0.1.4",
              description="Local-first digital library organiser", lifespan=lifespan)

app.include_router(advanced_router)
app.include_router(power_router)


class CollectionInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)


class RootInput(BaseModel):
    collection_id: int
    path: str = Field(min_length=1, max_length=2000)
    label: str = Field(default="", max_length=120)

class DirectoryInput(BaseModel):
    root_id: int
    relative_path: str = Field(min_length=1, max_length=2000)

class StructureInput(BaseModel):
    root_id: int
    base_path: str = Field(default="", max_length=2000)
    template: str = Field(default="custom", max_length=40)
    paths: list[str] = Field(default_factory=list, max_length=200)

class OrganiseInput(BaseModel):
    root_id: int
    file_ids: list[int] = Field(default_factory=list, max_length=10000)
    rename_suggested: bool = False

class AssistantPlanInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)
    history: list[dict] = Field(default_factory=list, max_length=12)


class AssistantSelection(BaseModel):
    path: str = Field(min_length=1, max_length=2000)
    collection_name: str = Field(min_length=1, max_length=80)
    collection_description: str = Field(default="", max_length=500)
    label: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=500)


class AssistantApplyInput(BaseModel):
    selections: list[AssistantSelection] = Field(min_length=1, max_length=40)



@app.get("/api/health")
def health():
    return {"status": "ok", "app": "LibraryAI", "version": app.version, "database": str(database_path())}


@app.get("/api/collections")
def list_collections():
    with connect() as db:
        rows = db.execute("""SELECT c.*, COUNT(DISTINCT r.id) AS roots_count,
            COUNT(f.id) AS files_count FROM collections c
            LEFT JOIN roots r ON r.collection_id=c.id LEFT JOIN files f ON f.root_id=r.id
            GROUP BY c.id ORDER BY c.name""").fetchall()
        return [dict(row) for row in rows]


@app.post("/api/collections")
def create_collection(payload: CollectionInput):
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Collection name cannot be blank")
    with connect() as db:
        try:
            cursor = db.execute("INSERT INTO collections(name,description) VALUES (?,?)", (name,payload.description.strip()))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="A collection with that name already exists")
        return {"id": cursor.lastrowid, "name": name}


@app.get("/api/roots")
def list_roots():
    with connect() as db:
        rows = db.execute("""SELECT r.*, c.name AS collection_name,
            (SELECT COUNT(*) FROM files f WHERE f.root_id=r.id) AS files_count
            FROM roots r JOIN collections c ON c.id=r.collection_id ORDER BY c.name,r.path""").fetchall()
        return [dict(row) for row in rows]


@app.post("/api/roots")
def add_root(payload: RootInput):
    path = Path(payload.path).expanduser()
    if not path.exists() or not path.is_dir():
        raise HTTPException(status_code=400, detail="Path must be an existing directory")
    with connect() as db:
        if not db.execute("SELECT 1 FROM collections WHERE id=?", (payload.collection_id,)).fetchone():
            raise HTTPException(status_code=404, detail="Collection not found")
        try:
            cursor = db.execute("INSERT INTO roots(collection_id,path,label) VALUES (?,?,?)",
                                (payload.collection_id,str(path.resolve()),payload.label.strip()))
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="This folder is already registered in the collection")
        return {"id":cursor.lastrowid,"path":str(path.resolve())}


def _scan_worker(root_id: int, job_id: int, hash_files: bool) -> None:
    try:
        scan_root(root_id, job_id=job_id, hash_files=hash_files)
    except Exception as exc:
        with connect() as db:
            db.execute("UPDATE scan_jobs SET status='failed',finished_at=CURRENT_TIMESTAMP,message=? WHERE id=?",
                       (str(exc)[:500], job_id))


@app.post("/api/roots/{root_id}/scan")
def start_registered_root_scan(root_id: int, hash_files: bool = True):
    with connect() as db:
        root = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
        if root is None:
            raise HTTPException(status_code=404, detail="Unknown collection root")
        active = db.execute("SELECT id FROM scan_jobs WHERE root_id=? AND status IN ('queued','running','paused') ORDER BY id DESC LIMIT 1", (root_id,)).fetchone()
        if active:
            raise HTTPException(status_code=409, detail=f"Scan job {active['id']} is already active")
        path = Path(root["path"])
        if not path.exists() or not path.is_dir():
            db.execute("UPDATE roots SET is_available=0 WHERE id=?", (root_id,))
            raise HTTPException(status_code=409, detail="Registered drive or folder is unavailable")
        assert_registered_drive_identity(root_id, path)
        job_id = db.execute("INSERT INTO scan_jobs(root_id,status,message) VALUES (?,'queued','Waiting to start')", (root_id,)).lastrowid
    worker = threading.Thread(target=_scan_worker, args=(root_id,job_id,hash_files), daemon=True)
    worker.start()
    return {"job_id":job_id,"status":"queued","message":"Background scan started"}


@app.get("/api/scans/{job_id}")
def get_scan_job(job_id: int):
    with connect() as db:
        row = db.execute("""SELECT j.*,r.path AS root_path,r.label AS root_label,r.is_available
            FROM scan_jobs j JOIN roots r ON r.id=j.root_id WHERE j.id=?""", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scan job not found")
        return dict(row)


@app.post("/api/scans/{job_id}/pause")
def pause_scan_job(job_id: int):
    with connect() as db:
        row = db.execute("SELECT status FROM scan_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scan job not found")
        if row["status"] not in ("running","paused"):
            raise HTTPException(status_code=409, detail="Only an active scan can be paused")
        db.execute("UPDATE scan_jobs SET status='paused',message='Pause requested' WHERE id=?", (job_id,))
        return {"job_id":job_id,"status":"paused"}


@app.post("/api/scans/{job_id}/resume")
def resume_scan_job(job_id: int):
    with connect() as db:
        row = db.execute("SELECT status FROM scan_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scan job not found")
        if row["status"] != "paused":
            raise HTTPException(status_code=409, detail="Scan is not paused")
        db.execute("UPDATE scan_jobs SET status='running',message='Resumed' WHERE id=?", (job_id,))
        return {"job_id":job_id,"status":"running"}


@app.post("/api/scans/{job_id}/cancel")
def cancel_scan_job(job_id: int):
    with connect() as db:
        row = db.execute("SELECT status FROM scan_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Scan job not found")
        if row["status"] not in ("queued","running","paused"):
            raise HTTPException(status_code=409, detail="Scan is already finished")
        db.execute("UPDATE scan_jobs SET cancel_requested=1,message='Cancellation requested' WHERE id=?", (job_id,))
        return {"job_id":job_id,"status":"cancelling"}


@app.get("/api/drives")
def drive_status():
    with connect() as db:
        rows = db.execute("""SELECT r.id,r.path,r.label,r.is_available,r.last_seen_at,c.name AS collection_name,
            (SELECT status FROM scan_jobs j WHERE j.root_id=r.id ORDER BY j.id DESC LIMIT 1) AS last_scan_status,
            (SELECT MAX(f.indexed_at) FROM files f WHERE f.root_id=r.id) AS last_indexed_at
            FROM roots r JOIN collections c ON c.id=r.collection_id ORDER BY c.name,r.path""").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        path = Path(item["path"])
        item["is_available"] = bool(path.exists() and path.is_dir())
        if item["is_available"] != bool(row["is_available"]):
            with connect() as db:
                db.execute("UPDATE roots SET is_available=?,last_seen_at=CASE WHEN ?=1 THEN CURRENT_TIMESTAMP ELSE last_seen_at END WHERE id=?",
                           (int(item["is_available"]),int(item["is_available"]),item["id"]))
        result.append(item)
    return result


@app.get("/api/stats")
def stats():
    with connect() as db:
        total = db.execute("SELECT COUNT(*) AS n,COALESCE(SUM(size_bytes),0) AS bytes FROM files").fetchone()
        roots = db.execute("SELECT COUNT(*) AS n FROM roots").fetchone()["n"]
        dups = db.execute("""SELECT COUNT(*) AS groups_count,COALESCE(SUM(copies-1),0) AS extra_copies
            FROM (SELECT sha256,COUNT(*) AS copies FROM files WHERE sha256 IS NOT NULL
            GROUP BY sha256 HAVING COUNT(*)>1)""").fetchone()
        categories = db.execute("SELECT category,COUNT(*) AS count FROM files GROUP BY category ORDER BY count DESC").fetchall()
        return {"files":total["n"],"bytes":total["bytes"],"roots":roots,
                "duplicate_groups":dups["groups_count"],"duplicate_extra_copies":dups["extra_copies"],
                "categories":[dict(row) for row in categories]}


@app.get("/api/files")
def list_files(q: str = "", category: str = "", root_id: int | None = None,
               limit: int = 100, offset: int = 0):
    """Search the indexed catalogue. This endpoint never touches source files."""
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    clauses = []
    params = []
    if q.strip():
        clauses.append("""(f.name LIKE ? OR f.path LIKE ? OR EXISTS (
            SELECT 1 FROM document_metadata d WHERE d.file_id=f.id AND
            (d.title LIKE ? OR d.author LIKE ? OR d.extracted_text LIKE ? OR d.ocr_text LIKE ?))
            OR EXISTS (SELECT 1 FROM image_ocr io WHERE io.file_id=f.id AND io.text LIKE ?))""")
        term = "%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%"
        params.extend([term, term, term, term, term, term, term])
    if category.strip():
        clauses.append("f.category = ?")
        params.append(category.strip())
    if root_id is not None:
        clauses.append("f.root_id = ?")
        params.append(root_id)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    with connect() as db:
        total = db.execute("SELECT COUNT(*) AS n FROM files f" + where, params).fetchone()["n"]
        rows = db.execute("""SELECT f.id,f.root_id,f.path,f.name,f.extension,f.size_bytes,
            f.modified_at,f.sha256,f.category,f.scan_status,d.title AS document_title,
            d.author AS document_author,d.language_hint AS document_language,\n            r.label AS root_label,
            r.path AS root_path,c.name AS collection_name
            FROM files f JOIN roots r ON r.id=f.root_id
            JOIN collections c ON c.id=r.collection_id LEFT JOIN document_metadata d ON d.file_id=f.id""" + where +
            " ORDER BY f.name COLLATE NOCASE LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
        return {"total": total, "limit": limit, "offset": offset,
                "items": [dict(row) for row in rows]}


@app.post("/api/files/{file_id}/analyze-pdf")
def analyze_pdf_file(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files can be analyzed by this tool")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=403, detail="File is outside its registered folder")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Source PDF is unavailable")
    try:
        metadata = analyze_pdf(path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"PDF analysis failed: {str(exc)[:250]}")
    with connect() as db:
        db.execute("""INSERT INTO document_metadata
            (file_id,title,author,subject,keywords,page_count,language_hint,extracted_text,analysis_status,error)
            VALUES (?,?,?,?,?,?,?,?, 'complete', NULL)
            ON CONFLICT(file_id) DO UPDATE SET title=excluded.title,author=excluded.author,
            subject=excluded.subject,keywords=excluded.keywords,page_count=excluded.page_count,
            language_hint=excluded.language_hint,extracted_text=excluded.extracted_text,
            analyzed_at=CURRENT_TIMESTAMP,analysis_status='complete',error=NULL""",
            (file_id,metadata["title"],metadata["author"],metadata["subject"],metadata["keywords"],
             metadata["page_count"],metadata["language_hint"],metadata["extracted_text"]))
    return {"file_id": file_id, **{k:v for k,v in metadata.items() if k != "extracted_text"},
            "text_preview": metadata["extracted_text"][:1500]}


@app.get("/api/ocr/status")
def get_ocr_status():
    return ocr_status()


@app.post("/api/files/{file_id}/ocr")
def run_file_ocr(file_id: int, languages: str = "eng+urd+ara"):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="OCR currently supports PDF files only")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=403, detail="File is outside its registered folder")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Source PDF is unavailable")
    try:
        result = ocr_pdf(path, languages=languages)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"OCR failed: {str(exc)[:250]}")
    with connect() as db:
        db.execute("""INSERT INTO document_metadata
            (file_id,ocr_text,ocr_status,ocr_languages,ocr_analyzed_at,ocr_error)
            VALUES (?,?, 'complete', ?, CURRENT_TIMESTAMP, NULL)
            ON CONFLICT(file_id) DO UPDATE SET ocr_text=excluded.ocr_text,
            ocr_status='complete',ocr_languages=excluded.ocr_languages,
            ocr_analyzed_at=CURRENT_TIMESTAMP,ocr_error=NULL""",
            (file_id,result["ocr_text"],result["languages"]))
    return {"file_id":file_id, **{k:v for k,v in result.items() if k != "ocr_text"},
            "text_preview":result["ocr_text"][:2000]}




@app.post("/api/files/{file_id}/inspect-archive")
def inspect_archive_file(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.name,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() not in ARCHIVE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="This file is not a supported archive format")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Archive is unavailable inside its registered folder")
    try:
        metadata = inspect_archive(path)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        db.execute("""INSERT INTO archive_metadata(file_id,metadata_json,inspected_at,inspection_status,error)
            VALUES (?,?,CURRENT_TIMESTAMP,'complete',NULL)
            ON CONFLICT(file_id) DO UPDATE SET metadata_json=excluded.metadata_json,
            inspected_at=CURRENT_TIMESTAMP,inspection_status='complete',error=NULL""",
            (file_id, json.dumps(metadata, ensure_ascii=False)))
    return {"file_id": file_id, "filename": row["name"], **metadata}


@app.get("/api/files/{file_id}/archive-metadata")
def get_archive_metadata(file_id: int):
    with connect() as db:
        row = db.execute("SELECT metadata_json,inspected_at,inspection_status,error FROM archive_metadata WHERE file_id=?",
                         (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No archive listing has been saved for this file")
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json"))
    return result



@app.post("/api/files/{file_id}/inspect-platform")
def inspect_platform(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.name,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() not in PLATFORM_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported software or operating-system format")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="File is unavailable inside its registered folder")
    try:
        metadata = inspect_platform_file(path)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        db.execute("""INSERT INTO platform_metadata(file_id,metadata_json,inspected_at,inspection_status,error)
            VALUES (?,?,CURRENT_TIMESTAMP,'complete',NULL)
            ON CONFLICT(file_id) DO UPDATE SET metadata_json=excluded.metadata_json,
            inspected_at=CURRENT_TIMESTAMP,inspection_status='complete',error=NULL""",
            (file_id, json.dumps(metadata, ensure_ascii=False)))
    return {"file_id": file_id, **metadata}


@app.get("/api/files/{file_id}/platform-metadata")
def get_platform_metadata(file_id: int):
    with connect() as db:
        row = db.execute("SELECT metadata_json,inspected_at,inspection_status,error FROM platform_metadata WHERE file_id=?",
                         (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No platform metadata has been saved for this file")
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json"))
    return result


@app.post("/api/platform/inspect-app-bundle")
def inspect_macos_app_bundle(root_id: int, relative_path: str):
    with connect() as db:
        row = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Registered root not found")
    root = Path(row["path"]).resolve()
    bundle = (root / relative_path).resolve()
    if not bundle.is_relative_to(root) or not bundle.is_dir():
        raise HTTPException(status_code=400, detail="App bundle path must be a directory inside the registered root")
    try:
        return inspect_app_bundle(bundle)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.get("/api/media/status")
def get_media_tool_status():
    return media_tool_status()


@app.post("/api/files/{file_id}/inspect-media")
def inspect_media_file(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.name,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() not in MEDIA_EXTENSIONS:
        raise HTTPException(status_code=400, detail="This file is not a supported audio/video format")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Media file is unavailable inside its registered folder")
    try:
        metadata = inspect_media(path)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        db.execute("""INSERT INTO media_metadata(file_id,metadata_json,inspected_at,inspection_status,error)
            VALUES (?,?,CURRENT_TIMESTAMP,'complete',NULL)
            ON CONFLICT(file_id) DO UPDATE SET metadata_json=excluded.metadata_json,
            inspected_at=CURRENT_TIMESTAMP,inspection_status='complete',error=NULL""",
            (file_id, json.dumps(metadata, ensure_ascii=False)))
    return {"file_id": file_id, "filename": row["name"], **metadata}


@app.get("/api/files/{file_id}/media-metadata")
def get_media_metadata(file_id: int):
    with connect() as db:
        row = db.execute("SELECT metadata_json,inspected_at,inspection_status,error FROM media_metadata WHERE file_id=?",
                         (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No media metadata has been saved for this file")
    result = dict(row)
    result["metadata"] = json.loads(result.pop("metadata_json"))
    return result

@app.get("/api/ai/ollama")
def get_ollama_status():
    return ollama_status()

@app.get("/api/ai/setup")
def get_ai_setup_status():
    return ai_setup_status()


@app.post("/api/ai/setup/start")
def begin_ai_setup():
    return start_ai_setup()


class AIProviderSettingsInput(BaseModel):
    provider: str = Field(default="local", max_length=20)
    model: str = Field(default="gemini-4-hydrogen", max_length=100)
    api_key: str | None = Field(default=None, max_length=500)
    remove_api_key: bool = False


def _require_local_client(request):
    host_value = (request.client.host if request.client else "")
    if host_value not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=403, detail="AI provider settings are available only from this computer.")


@app.get("/api/ai/provider")
def get_ai_provider(request: Request):
    _require_local_client(request)
    return provider_settings()


@app.post("/api/ai/provider")
def update_ai_provider(payload: AIProviderSettingsInput, request: Request):
    _require_local_client(request)
    try:
        return save_provider_settings(payload.provider, payload.model, payload.api_key, payload.remove_api_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/ai/provider/test")
def test_ai_provider(request: Request):
    _require_local_client(request)
    try:
        return test_gemini_connection()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

@app.get("/api/assistant/candidates")
def assistant_candidates():
    from .library_assistant import discover_candidates
    return discover_candidates()


@app.post("/api/assistant/plan")
def assistant_plan(payload: AssistantPlanInput):
    if provider_settings().get("provider") == "local" and not ai_setup_status().get("model_ready"):
        raise HTTPException(status_code=503, detail="Local AI is still setting up. Wait until the AI panel says AI ready.")
    try:
        return make_library_plan(payload.prompt, payload.history)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/assistant/apply")
def assistant_apply(payload: AssistantApplyInput):
    results = []
    for selection in payload.selections:
        path = Path(selection.path).expanduser()
        if not validate_library_selection(str(path.resolve())) or not path.is_dir():
            raise HTTPException(status_code=400, detail=f"Folder is no longer available or was not discovered: {selection.path}")
        name = selection.collection_name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Collection name cannot be blank.")
        with connect() as db:
            collection = db.execute("SELECT id FROM collections WHERE name=?", (name,)).fetchone()
            if collection is None:
                collection_id = db.execute("INSERT INTO collections(name,description) VALUES (?,?)",
                    (name, selection.collection_description.strip())).lastrowid
            else:
                collection_id = collection["id"]
            existing = db.execute("SELECT id,collection_id FROM roots WHERE path=? ORDER BY id LIMIT 1",
                                  (str(path.resolve()),)).fetchone()
            if existing:
                root_id = existing["id"]
                already_registered = True
            else:
                root_id = db.execute("INSERT INTO roots(collection_id,path,label) VALUES (?,?,?)",
                    (collection_id, str(path.resolve()), selection.label.strip() or path.name)).lastrowid
                already_registered = False
        try:
            scan = start_registered_root_scan(root_id)
            results.append({"path": str(path.resolve()), "collection": name, "root_id": root_id,
                            "already_registered": already_registered, "scan": scan})
        except HTTPException as exc:
            results.append({"path": str(path.resolve()), "collection": name, "root_id": root_id,
                            "already_registered": already_registered, "scan_error": exc.detail})
    return {"message": "AI-selected folders have been registered. Read-only scans have been started where possible.",
            "items": results}



@app.post("/api/files/{file_id}/identify")
def identify_file(file_id: int, model: str = ""):
    with connect() as db:
        row = db.execute("""SELECT f.name,d.title,d.author,d.extracted_text,d.ocr_text
            FROM files f LEFT JOIN document_metadata d ON d.file_id=f.id WHERE f.id=?""",
            (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    source_text = (row["ocr_text"] or "").strip() or (row["extracted_text"] or "").strip()
    if not source_text:
        raise HTTPException(status_code=400, detail="No extracted text. Run PDF information extraction or OCR first.")
    try:
        result = identify_document(source_text, model=model or None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    with connect() as db:
        db.execute("INSERT INTO ai_identifications(file_id,model,result_json) VALUES (?,?,?)",
                   (file_id,result["model"],json.dumps(result["suggestion"],ensure_ascii=False)))
    return {"file_id":file_id,"filename":row["name"],**result}


@app.post("/api/files/{file_id}/identify-book")
def identify_book_file(file_id: int, model: str = ""):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.name,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files can be identified as books")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="PDF is unavailable inside its registered folder")
    try:
        result = identify_book_pdf(path, model=model or None)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    suggestion = result.get("suggestion", {})
    with connect() as db:
        db.execute("INSERT INTO ai_identifications(file_id,model,result_json) VALUES (?,?,?)",
                   (file_id, result.get("model", "pdf_metadata"),
                    json.dumps(suggestion, ensure_ascii=False)))
    return {"file_id": file_id, "filename": row["name"], **result}



def _registered_image(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.id,f.path,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if row["extension"].lower() not in SUPPORTED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="This file type is not supported as an image")
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Image is unavailable inside its registered folder")
    return row, path


@app.post("/api/files/{file_id}/inspect-image")
def inspect_image_metadata(file_id: int):
    row, path = _registered_image(file_id)
    try:
        metadata = inspect_image_file_data(path)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with connect() as db:
        db.execute("""INSERT INTO image_metadata(file_id,width,height,image_format,perceptual_hash)
            VALUES (?,?,?,?,?) ON CONFLICT(file_id) DO UPDATE SET width=excluded.width,
            height=excluded.height,image_format=excluded.image_format,
            perceptual_hash=excluded.perceptual_hash,inspected_at=CURRENT_TIMESTAMP,
            inspection_status='complete',error=NULL""",
            (file_id, metadata["width"], metadata["height"], metadata["format"], metadata["perceptual_hash"]))
        db.execute("DELETE FROM image_hash_variants WHERE file_id=?", (file_id,))
        db.executemany("INSERT INTO image_hash_variants(file_id,variant,perceptual_hash) VALUES (?,?,?)",
            [(file_id, key, value) for key, value in metadata.get("variant_hashes", {}).items()])
    return {"file_id": file_id, "filename": path.name, **metadata}


@app.get("/api/files/{file_id}/similar-images")
def similar_images(file_id: int, threshold: int = 10):
    threshold = max(0, min(16, threshold))
    with connect() as db:
        current = db.execute("""SELECT im.perceptual_hash,f.id,f.name,f.path,f.root_id
            FROM image_metadata im JOIN files f ON f.id=im.file_id WHERE im.file_id=?""", (file_id,)).fetchone()
        if current is None:
            raise HTTPException(status_code=404, detail="Inspect this image first")
        rows = db.execute("""SELECT im.perceptual_hash,f.id,f.name,f.path,f.root_id,r.label
            FROM image_metadata im JOIN files f ON f.id=im.file_id
            JOIN roots r ON r.id=f.root_id WHERE f.id<>? AND f.scan_status<>'missing'""", (file_id,)).fetchall()
        current_variants = [x["perceptual_hash"] for x in db.execute(
            "SELECT perceptual_hash FROM image_hash_variants WHERE file_id=?", (file_id,)).fetchall()] or [current["perceptual_hash"]]
        variant_rows = db.execute("SELECT file_id,perceptual_hash FROM image_hash_variants").fetchall()
    variant_map = {}
    for variant_row in variant_rows:
        variant_map.setdefault(variant_row["file_id"], []).append(variant_row["perceptual_hash"])
    matches = []
    for item in rows:
        other_variants = variant_map.get(item["id"], [item["perceptual_hash"]])
        distance = min(hash_distance(x, y) for x in current_variants for y in other_variants)
        if distance <= threshold:
            matches.append({"file_id": item["id"], "name": item["name"], "path": item["path"],
                            "root_id": item["root_id"], "root_label": item["label"],
                            "distance": distance, "similarity_percent": round((64-distance)/64*100)})
    matches.sort(key=lambda item: item["distance"])
    return {"file_id": file_id, "threshold": threshold, "matches": matches}


@app.get("/api/files/{file_id}/thumbnail")
def get_image_thumbnail(file_id: int):
    row, path = _registered_image(file_id)
    try:
        content = thumbnail_bytes(path)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Thumbnail creation failed: {str(exc)[:200]}")
    return Response(content=content, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.post("/api/files/{file_id}/ocr-image")
def ocr_image_file(file_id: int, languages: str = "eng+urd+ara"):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Indexed file not found")
    if row["extension"].lower() not in SUPPORTED_IMAGE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="This file type is not supported for image OCR")
    path = Path(row["path"]).resolve()
    root = Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Image is unavailable inside its registered folder")
    try:
        result = ocr_image(path, languages=languages)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    with connect() as db:
        db.execute("""INSERT INTO image_ocr(file_id,text,words_json,layout_json,languages,word_count,ocr_at)
            VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(file_id) DO UPDATE SET
            text=excluded.text,words_json=excluded.words_json,layout_json=excluded.layout_json,
            languages=excluded.languages,word_count=excluded.word_count,ocr_at=CURRENT_TIMESTAMP""",
            (file_id, result["text"], json.dumps(result["words"], ensure_ascii=False),
             json.dumps(result["layout"], ensure_ascii=False), result["languages"], result["word_count"]))
    return {"file_id": file_id, "filename": path.name, **result}


@app.get("/api/files/{file_id}/image-ocr")
def get_image_ocr(file_id: int):
    with connect() as db:
        row = db.execute("SELECT * FROM image_ocr WHERE file_id=?", (file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No image OCR result has been saved for this file")
    data = dict(row)
    data["words"] = json.loads(data.pop("words_json"))
    data["layout"] = json.loads(data.pop("layout_json"))
    return data


@app.post("/api/files/{file_id}/identify-image")
def identify_image_file(file_id: int, model: str = ""):
    with connect() as db:
        row = db.execute("""SELECT f.path,f.extension,r.path AS root_path
            FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id=?""",(file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404,detail="Indexed file not found")
    if row["extension"].lower() not in {".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff"}:
        raise HTTPException(status_code=400,detail="This file type is not supported for image identification")
    path=Path(row["path"]).resolve()
    root=Path(row["root_path"]).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(status_code=404,detail="Image is unavailable inside its registered folder")
    with connect() as db:
        ocr_row = db.execute("SELECT text FROM image_ocr WHERE file_id=?", (file_id,)).fetchone()
    try:
        result=identify_image(path,model=model or None,visible_text=ocr_row["text"] if ocr_row else "")
    except ValueError as exc:
        raise HTTPException(status_code=422,detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503,detail=str(exc))
    with connect() as db:
        db.execute("INSERT INTO ai_identifications(file_id,model,result_json) VALUES (?,?,?)",
                   (file_id,result["model"],json.dumps(result["suggestion"],ensure_ascii=False)))
    return {"file_id":file_id,"filename":path.name,**result}


@app.get("/api/files/{file_id}/identification")
def get_file_identification(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT id,file_id,model,result_json,created_at FROM ai_identifications
            WHERE file_id=? ORDER BY id DESC LIMIT 1""",(file_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404,detail="No AI identification has been saved for this file")
    result=dict(row)
    result["suggestion"]=json.loads(result.pop("result_json"))
    return result


@app.get("/api/files/{file_id}/metadata")
def get_file_metadata(file_id: int):
    with connect() as db:
        row = db.execute("""SELECT f.id,f.name,f.path,f.size_bytes,f.category,
            d.title,d.author,d.subject,d.keywords,d.page_count,d.language_hint,
            d.extracted_text,d.analyzed_at,d.analysis_status,d.error,
            d.ocr_text,d.ocr_status,d.ocr_languages,d.ocr_analyzed_at,d.ocr_error
            FROM files f LEFT JOIN document_metadata d ON d.file_id=f.id WHERE f.id=?""",
            (file_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Indexed file not found")
        result = dict(row)
        if result.get("ocr_text"):
            result["ocr_text_preview"] = result["ocr_text"][:1500]
            del result["ocr_text"]
        if result.get("extracted_text"):
            result["text_preview"] = result["extracted_text"][:1500]
            del result["extracted_text"]
        return result



@app.get("/api/duplicates")
def duplicates():
    with connect() as db:
        groups = db.execute("""SELECT sha256,COUNT(*) AS copies,SUM(size_bytes) AS total_bytes
            FROM files WHERE sha256 IS NOT NULL AND scan_status<>'missing' GROUP BY sha256 HAVING COUNT(*)>1
            ORDER BY copies DESC,total_bytes DESC""").fetchall()
        result = []
        for group in groups:
            rows = db.execute("""SELECT f.id,f.name,f.path,f.size_bytes,f.modified_at,
                r.path AS root_path,r.label AS root_label,r.is_available,c.name AS collection_name
                FROM files f JOIN roots r ON r.id=f.root_id JOIN collections c ON c.id=r.collection_id
                WHERE f.sha256=? AND f.scan_status<>'missing' ORDER BY r.is_available DESC,f.path COLLATE NOCASE""",
                (group["sha256"],)).fetchall()
            files = [dict(row) for row in rows]
            def score(item):
                p = item["path"].replace(chr(92), "/").lower()
                avoid = ("/downloads/", "/temp/", "/tmp/", "/cache/", "/recycle")
                return (100 if item["is_available"] else 0) + (10 if item["root_label"] else 0) + (5 if len(Path(item["name"]).stem)>3 else 0) - (30 if any(x in p for x in avoid) else 0) - len(p)/10000
            keep = max(files, key=score)
            review_row = db.execute("SELECT keep_file_id,status,note,reviewed_at FROM duplicate_reviews WHERE sha256=?",
                                    (group["sha256"],)).fetchone()
            result.append({"sha256":group["sha256"],"copies":group["copies"],
                "total_bytes":group["total_bytes"],"files":files,
                "recommended_keep_id":keep["id"],"recommended_keep_path":keep["path"],
                "review":dict(review_row) if review_row else None,
                "recommendation_reason":"Heuristic suggestion: prioritises an available registered drive and avoids obvious temporary/cache locations. Review before making changes."})
        return result


def registered_root(root_id: int) -> Path:
    with connect() as db:
        row = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Registered folder not found")
    root = Path(row["path"]).expanduser().resolve()
    if not root.is_dir():
        raise HTTPException(status_code=409, detail="Registered folder is unavailable")
    return root


def safe_child(root: Path, relative_path: str) -> Path:
    rel = Path(relative_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise HTTPException(status_code=400, detail="Path must be relative and cannot contain '..'")
    candidate = root / rel
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise HTTPException(status_code=400, detail="Symbolic-link paths are not allowed for directory operations")
    target = candidate.resolve()
    if target == root or not target.is_relative_to(root):
        raise HTTPException(status_code=400, detail="Cannot operate on the registered root itself")
    return target


@app.post("/api/directories")
def create_directory(payload: DirectoryInput):
    root = registered_root(payload.root_id)
    target = safe_child(root, payload.relative_path)
    if target.exists() and not target.is_dir():
        raise HTTPException(status_code=409, detail="A file already exists at this path")
    target.mkdir(parents=True, exist_ok=True)
    return {"created": True, "path": str(target)}


@app.delete("/api/directories")
def delete_directory(root_id: int, relative_path: str):
    root = registered_root(root_id)
    target = safe_child(root, relative_path)
    if target.is_symlink() or not target.is_dir():
        raise HTTPException(status_code=404, detail="Directory not found or unsafe")
    try:
        target.rmdir()
    except OSError:
        raise HTTPException(status_code=409, detail="Directory is not empty. LibraryAI will not recursively delete its contents.")
    return {"deleted": True, "path": str(target)}


STRUCTURE_TEMPLATES = {
    "books": ["Books/English","Books/Urdu","Books/Arabic","Books/Unsorted","Notes","Reference"],
    "electronics": ["Electronics/Projects","Electronics/PCBs","Electronics/Circuit-Diagrams","Electronics/Components","Electronics/Datasheets","Electronics/Unsorted"],
    "software": ["Software/Windows","Software/macOS","Software/Linux","Software/Android","Software/Drivers","Software/Tools","Software/Unsorted"],
    "media": ["Media/Movies","Media/Documentaries","Media/Lectures","Media/Quran-Recitation","Media/Audio","Media/Unsorted"],
    "study": ["Study/O-Level","Study/A-Level","Study/LLB","Study/Computing","Study/Notes","Study/Past-Papers"],
    "complete": ["Books/English","Books/Urdu","Books/Arabic","Books/Unsorted","Study/Notes","Electronics/Projects","Electronics/PCBs","Electronics/Datasheets","Software/Windows","Software/macOS","Software/Linux","Software/Android","Media/Movies","Media/Documentaries","Media/Lectures","Media/Quran-Recitation","Media/Audio","Archives/Unsorted","OS-Images/Windows","OS-Images/Linux","OS-Images/macOS","Documents/Personal","Documents/Unsorted"]
}


@app.post("/api/structure/preview")
def preview_structure(payload: StructureInput):
    root = registered_root(payload.root_id)
    if payload.template == "custom":
        paths = payload.paths
    elif payload.template in STRUCTURE_TEMPLATES:
        paths = STRUCTURE_TEMPLATES[payload.template]
    else:
        raise HTTPException(status_code=400, detail="Unknown folder structure template")
    folders = []
    for item in paths:
        if not item.strip():
            continue
        combined = str(Path(payload.base_path) / item) if payload.base_path.strip() else item
        target = safe_child(root, combined)
        rel = target.relative_to(root).as_posix()
        if rel not in [x["path"] for x in folders]:
            folders.append({"path":rel,"exists":target.is_dir()})
    return {"root":str(root),"folders":folders,"to_create":sum(not x["exists"] for x in folders)}


@app.post("/api/structure/apply")
def apply_structure(payload: StructureInput):
    preview = preview_structure(payload)
    root = Path(preview["root"])
    created = []
    for item in preview["folders"]:
        target = safe_child(root, item["path"])
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
            created.append(item["path"])
    return {"created_count":len(created),"created":created,"already_existed":len(preview["folders"])-len(created)}



@app.post("/api/organise/preview")
def preview_organisation(payload: OrganiseInput):
    root = registered_root(payload.root_id)
    with connect() as db:
        sql = """SELECT f.id,f.name,f.path,f.category,d.title,d.author,d.subject,d.keywords,
                   d.language_hint,substr(d.extracted_text,1,12000) AS extracted_text,substr(d.ocr_text,1,12000) AS ocr_text,
                   (SELECT a.result_json FROM ai_identifications a WHERE a.file_id=f.id ORDER BY a.id DESC LIMIT 1) AS ai_json
            FROM files f LEFT JOIN document_metadata d ON d.file_id=f.id
            WHERE f.root_id=?"""
        params = [payload.root_id]
        if payload.file_ids:
            marks = ",".join("?" for _ in payload.file_ids)
            sql += f" AND f.id IN ({marks})"
            params.extend(payload.file_ids)
        rows = db.execute(sql + " ORDER BY f.path", params).fetchall()
    plan = []
    for row in rows:
        source = Path(row["path"]).resolve()
        if not source.is_file() or not source.is_relative_to(root):
            plan.append({"file_id":row["id"],"source":row["path"],"status":"skipped","reason":"Source is missing or outside the registered folder"})
            continue
        try:
            ai_suggestion = json.loads(row["ai_json"]) if row["ai_json"] else {}
            if not isinstance(ai_suggestion, dict):
                ai_suggestion = {}
        except (TypeError, ValueError):
            ai_suggestion = {}
        content = (row["extracted_text"] or "") + "\\n" + (row["ocr_text"] or "")
        classification = classification_details(
            row["name"], row["category"], row["title"] or "", row["author"] or "",
            subject=row["subject"] or "", keywords=row["keywords"] or "",
            language_hint=row["language_hint"] or "unknown", content=content,
            ai_suggestion=ai_suggestion,
        )
        folder = classification["destination"]
        proposed_name = suggested_filename(row["name"], row["title"] or "", row["author"] or "", ai_suggestion)
        target_dir = safe_child(root, folder)
        destination_name = proposed_name if payload.rename_suggested and proposed_name else source.name
        target = target_dir / destination_name
        details = {"language":row["language_hint"] or "unknown",
                   "title":row["title"] or ai_suggestion.get("title") or "",
                   "author":row["author"] or ai_suggestion.get("author") or "",
                   "suggested_name":proposed_name if proposed_name != source.name else "",
                   "rename_will_apply":bool(payload.rename_suggested and proposed_name != source.name),
                   "ai_used":bool(ai_suggestion), "classification_confidence":classification["confidence"], "classification_reason":classification["reason"], "needs_review":classification["needs_review"]}
        if source.parent == target_dir and target == source:
            plan.append({"file_id":row["id"],"source":str(source),"destination":str(target),"status":"already_organised",**details})
        elif target.exists():
            plan.append({"file_id":row["id"],"source":str(source),"destination":str(target),"status":"conflict","reason":"A file with this name already exists at the destination",**details})
        else:
            plan.append({"file_id":row["id"],"source":str(source),"destination":str(target),"status":"ready",**details})
    return {"root":str(root),"total":len(plan),"ready":sum(x["status"]=="ready" for x in plan),
            "already_organised":sum(x["status"]=="already_organised" for x in plan),
            "conflicts":sum(x["status"]=="conflict" for x in plan),"skipped":sum(x["status"]=="skipped" for x in plan),"items":plan}


@app.post("/api/organise/apply")
def apply_organisation(payload: OrganiseInput):
    preview = preview_organisation(payload)
    root = Path(preview["root"])
    moved = []
    for item in preview["items"]:
        if item["status"] != "ready":
            continue
        source = Path(item["source"])
        destination = Path(item["destination"])
        if not source.is_file() or not source.resolve().is_relative_to(root):
            continue
        safe_child(root, destination.parent.relative_to(root).as_posix())
        if destination.exists():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(source), str(destination))
            with connect() as db:
                db.execute("UPDATE files SET path=?,name=?,indexed_at=CURRENT_TIMESTAMP WHERE id=?",
                           (str(destination),destination.name,item["file_id"]))
                db.execute("""INSERT INTO organisation_operations(root_id,file_id,source_path,destination_path,status)
                    VALUES (?,?,?,?,'moved')""",
                    (payload.root_id,item["file_id"],str(source),str(destination)))
            moved.append({"file_id":item["file_id"],"from":str(source),"to":str(destination)})
        except Exception as exc:
            if destination.exists() and not source.exists():
                try:
                    source.parent.mkdir(parents=True,exist_ok=True)
                    shutil.move(str(destination),str(source))
                except OSError:
                    pass
            raise HTTPException(status_code=500,detail=f"Organisation stopped after {len(moved)} moves: {str(exc)[:180]}")
    return {"moved_count":len(moved),"moved":moved,"conflicts":preview["conflicts"],
            "message":"Files moved and any explicitly selected suggested filenames applied within the registered folder. Operation history is available for undo."}


@app.get("/api/organise/history")
def organisation_history(root_id: int | None = None, limit: int = 100):
    limit = max(1,min(limit,500))
    with connect() as db:
        if root_id is None:
            rows = db.execute("""SELECT o.*,f.name,r.label AS root_label FROM organisation_operations o
                JOIN files f ON f.id=o.file_id JOIN roots r ON r.id=o.root_id
                ORDER BY o.id DESC LIMIT ?""",(limit,)).fetchall()
        else:
            rows = db.execute("""SELECT o.*,f.name,r.label AS root_label FROM organisation_operations o
                JOIN files f ON f.id=o.file_id JOIN roots r ON r.id=o.root_id
                WHERE o.root_id=? ORDER BY o.id DESC LIMIT ?""",(root_id,limit)).fetchall()
        return [dict(row) for row in rows]


@app.post("/api/organise/undo/{operation_id}")
def undo_organisation(operation_id: int):
    with connect() as db:
        row = db.execute("SELECT * FROM organisation_operations WHERE id=?",(operation_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404,detail="Organisation operation not found")
    if row["status"] != "moved" or row["undone_at"]:
        raise HTTPException(status_code=409,detail="This operation has already been undone or is not reversible")
    root = registered_root(row["root_id"])
    source = Path(row["source_path"])
    current = Path(row["destination_path"])
    if not current.is_file() or not current.resolve().is_relative_to(root):
        raise HTTPException(status_code=409,detail="Moved file is unavailable at its recorded destination")
    if source.exists():
        raise HTTPException(status_code=409,detail="Original location now contains a file; undo will not overwrite it")
    source.parent.mkdir(parents=True,exist_ok=True)
    shutil.move(str(current),str(source))
    with connect() as db:
        db.execute("UPDATE files SET path=?,name=?,indexed_at=CURRENT_TIMESTAMP WHERE id=?",
                   (str(source),source.name,row["file_id"]))
        db.execute("UPDATE organisation_operations SET status='undone',undone_at=CURRENT_TIMESTAMP WHERE id=?",(operation_id,))
    return {"undone":True,"restored_to":str(source),"operation_id":operation_id}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse(DASHBOARD)


DASHBOARD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LibraryAI</title><style>
:root{color-scheme:light;--bg:#f1f3f5;--panel:#fff;--line:#d5d9df;--muted:#68717d;--text:#20252b;--accent:#2675c9;--accent-dark:#185da7;--soft:#e8edf3;--green:#21864b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 "Segoe UI",Tahoma,Arial,sans-serif}
header{padding:12px 3vw;background:#fff;border-bottom:1px solid #c9ced5;box-shadow:0 1px 2px #0000000b;display:flex;justify-content:space-between;align-items:center;gap:15px}
.brand{display:flex;gap:10px;align-items:center}.logo{width:36px;height:36px;border:1px solid #b9cce0;border-radius:5px;background:linear-gradient(#fafdff,#dce9f6);display:grid;place-items:center;color:#1b5e9e;font-weight:800;font-size:21px}
h1{font-size:19px;margin:0;font-weight:650}header p,.muted{color:var(--muted);margin:3px 0 0;font-size:12px}.status{border:1px solid #b8dec7;color:#176b38;background:#effaf3;border-radius:3px;padding:5px 10px;font-size:12px}
main{max-width:1440px;margin:auto;padding:20px 3vw 45px}.welcome{margin-bottom:16px}.welcome h2{font-size:23px;margin:0 0 3px;font-weight:600}.welcome p{color:var(--muted);margin:0}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:14px 0}.metric,.panel{background:var(--panel);border:1px solid var(--line);border-radius:4px;padding:14px;box-shadow:0 1px 2px #17212b0a}
.metric .value{font-size:25px;font-weight:650;margin-top:5px;color:#243b53}.metric .label{font-size:11px;color:var(--muted);font-weight:650;letter-spacing:.35px}
.columns{display:grid;grid-template-columns:1.1fr .9fr;gap:10px}.panel h3{margin:0 0 11px;font-size:15px;font-weight:650;display:flex;align-items:center;gap:7px}
.panel h3:before{content:none}.heading-icon{display:inline-grid;place-items:center;width:23px;height:23px;border:1px solid #d8e0e8;background:#f2f6fa;border-radius:3px;font-size:14px;font-weight:400}
button{background:var(--accent);border:1px solid var(--accent-dark);color:#fff;font-weight:600;padding:7px 11px;border-radius:3px;cursor:pointer;font:600 13px "Segoe UI",Tahoma,Arial,sans-serif;box-shadow:inset 0 1px #ffffff30}
button:hover{background:var(--accent-dark)}button:active{transform:translateY(1px)}button:disabled{opacity:.45;cursor:not-allowed}
button.secondary{background:linear-gradient(#fff,#e9edf2);border:1px solid #c5cbd3;color:#263442;box-shadow:inset 0 1px #fff}
button.secondary:hover{background:#e3ebf4;border-color:#9eb6cf}
input,select,textarea{width:100%;background:#fff;border:1px solid #bfc6ce;color:var(--text);padding:7px 9px;border-radius:3px;margin:4px 0 10px;font:13px "Segoe UI",Tahoma,Arial,sans-serif;box-shadow:inset 0 1px 2px #00000008}
input:focus,select:focus,textarea:focus{outline:2px solid #9bc5ed;outline-offset:0;border-color:#438acb}
label{display:block;color:#4e5965;font-size:11px;font-weight:650;letter-spacing:.25px}form{margin-top:10px}.row{display:flex;gap:7px;align-items:center;flex-wrap:wrap}
.item{padding:9px 8px;border-bottom:1px solid #e5e8ec;background:#fff}.item:last-child{border:0}.item:hover{background:#f7faff}.empty{color:var(--muted);padding:12px 0}
.progress{height:8px;background:#e1e5ea;border:1px solid #cbd1d8;border-radius:2px;overflow:hidden;margin:9px 0}.progress>div{height:100%;width:0;background:#3b8bd4;transition:width .2s}
.note{margin-top:14px;padding:10px 12px;border:1px solid #e6d28d;background:#fff9e5;border-radius:3px;color:#725b1b;font-size:12px}
#fileResults .item{border:1px solid #e0e4e8;border-radius:3px;margin:7px 0;padding:10px}
#advancedOutput{background:#f8fafc;border:1px solid #e0e4e8;padding:10px;border-radius:3px;color:#344252}
pre{font:12px/1.45 Consolas,"Courier New",monospace}
@media(max-width:850px){.grid{grid-template-columns:repeat(2,1fr)}.columns{grid-template-columns:1fr}}@media(max-width:480px){header{align-items:flex-start;flex-direction:column}.metric{padding:11px}.metric .value{font-size:21px}.grid{gap:7px}}
/* Classic desktop utility appearance: restrained Windows/WinRAR-style chrome. */
:root{color-scheme:light;--bg:#f0f0f0;--panel:#fff;--line:#c8c8c8;--muted:#606060;--text:#202020;--accent:#e5e5e5;--accent-dark:#a8a8a8;--soft:#ededed;--green:#397347}
body{background:#f0f0f0;color:#202020;font-family:"Segoe UI",Tahoma,Arial,sans-serif}
header{background:#f7f7f7;border-bottom:1px solid #c7c7c7;box-shadow:none;padding:9px 2.5vw}
.logo{border:1px solid #b8b8b8;border-radius:2px;background:linear-gradient(#fff,#e5e5e5);color:#333}
h1{font-size:18px;font-weight:600}
main{max-width:1500px;padding:16px 2.5vw 36px}
.welcome h2{font-size:21px;font-weight:600}
.metric,.panel{border:1px solid #c9c9c9;border-radius:2px;box-shadow:none;background:#fff;padding:12px}
.metric .value{color:#252525;font-size:23px}
.panel h3{font-size:14px;font-weight:600}
.heading-icon{filter:grayscale(1);opacity:.8;border:1px solid #d0d0d0;background:#f1f1f1;border-radius:2px}
button{background:linear-gradient(#fff,#e7e7e7);border:1px solid #a9a9a9;color:#202020;border-radius:2px;box-shadow:inset 0 1px #fff;font-weight:500}
button:hover{background:linear-gradient(#fff,#dcdcdc);border-color:#888}
button:active{background:#dedede;transform:none}
button.secondary{background:linear-gradient(#fff,#e7e7e7);border:1px solid #aaa;color:#222;box-shadow:inset 0 1px #fff}
button.secondary:hover{background:linear-gradient(#fff,#dcdcdc);border-color:#888}
input,select,textarea{border:1px solid #aaa;border-radius:2px;box-shadow:inset 0 1px 1px #0000000a;background:#fff;color:#202020}
input:focus,select:focus,textarea:focus{outline:1px solid #5b9dd9;outline-offset:0;border-color:#3984c6}
.item{background:#fff}
.item:hover{background:#f2f6fa}
.progress{background:#e6e6e6;border:1px solid #c5c5c5;border-radius:1px}
.progress>div{background:#6c9ac5}
.note{border:1px solid #d6c68e;background:#fffdf4;border-radius:2px;color:#665522}
#advancedOutput{background:#f7f7f7;border:1px solid #d0d0d0;border-radius:2px;color:#333}
#libraryAssistant,#aiSetupPanel{border-color:#c9c9c9!important}
.status{border:1px solid #b9c9b9;background:#f4faf4;color:#315b36;border-radius:2px}
</style></head><body>
<header><div class="brand"><div class="logo">L</div><div><h1>LibraryAI</h1><p>Your private, intelligent digital library</p></div></div><div class="status">● Running locally</div></header>
<main><section class="welcome"><h2>Your library, in one place.</h2><p>Build one searchable catalogue across books, drives, media and projects.</p></section>
<section class="panel" id="libraryAssistant" style="margin:16px 0;border:1px solid #b9cce5">
<div class="row" style="justify-content:space-between;align-items:center"><h3><span class="heading-icon">✨</span> Set up your library with AI</h3><span class="muted" id="assistantStatus">Ready using the selected AI provider</span></div>
<p class="muted">Describe what you have in plain language. LibraryAI will discover likely folders and drives, ask questions if needed, then suggest collection names and select folders for you. No manual path entry or collection creation.</p>
<textarea id="assistantPrompt" rows="3" placeholder="Example: I have my personal study books and notes, plus my uncle's external SSD with Urdu/Arabic books, Islamic lectures, Quran audio, movies and electronics projects. Keep our libraries separate."></textarea>
<div class="row" style="justify-content:flex-end;margin-top:8px"><button id="assistantAsk">Ask LibraryAI</button></div>
<div id="assistantConversation" style="margin-top:12px"></div>
<div id="assistantPlan" style="margin-top:12px"></div>
</section>
<section class="grid">
<div class="metric"><div class="label">INDEXED FILES</div><div class="value" id="files">—</div></div>
<div class="metric"><div class="label">REGISTERED FOLDERS</div><div class="value" id="rootsCount">—</div></div>
<div class="metric"><div class="label">DUPLICATE GROUPS</div><div class="value" id="dups">—</div></div>
<div class="metric"><div class="label">CATALOGUED SIZE</div><div class="value" id="size">—</div></div>
</section><section class="columns">
<div class="panel"><h3><span class="heading-icon">📚</span> Collections</h3><div id="collections" class="empty">Loading…</div>
<form id="collectionForm"><label>NEW COLLECTION NAME</label><input id="collectionName" placeholder="e.g. Personal Library" required maxlength="80">
<label>DESCRIPTION (OPTIONAL)</label><input id="collectionDesc" placeholder="Books, notes and study material"><button type="submit">Create collection</button></form></div>
<div class="panel"><h3><span class="heading-icon">💽</span> Register a folder or drive</h3><p class="muted">Registration does not scan or change files.</p>
<form id="rootForm"><div class="row" style="justify-content:space-between;align-items:center"><label for="collectionSelect">COLLECTION</label><button type="button" class="secondary" id="refreshCollections" style="padding:5px 9px">Refresh collections</button></div><select id="collectionSelect" required><option value="">Loading collections…</option></select><label>FOLDER PATH</label><input id="rootPath" placeholder="e.g. E:\\Books" required>
<label>LABEL (OPTIONAL)</label><input id="rootLabel" placeholder="Uncle's external SSD"><button type="submit">Register folder</button></form><div id="rootList" class="muted"></div></div>
</section>
<section class="panel" id="aiSetupPanel" style="margin-top:16px;border-color:#c8d8ee">
<div class="row" style="justify-content:space-between;align-items:center"><h3><span class="heading-icon">🧠</span> Built-in local AI</h3><span class="muted" id="aiSetupBadge">Checking…</span></div>
<p class="muted">LibraryAI can prepare its own local AI engine and download a vision model once. After setup, analysis runs on this computer and works offline. No API key or subscription.</p>
<div id="aiSetupMessage" class="muted">Checking AI engine and model…</div>
<div style="height:10px;background:#e8edf3;border-radius:8px;overflow:hidden;margin:12px 0"><div id="aiSetupBar" style="height:100%;width:0;background:#356fba;transition:width .3s"></div></div>
<div class="row" style="justify-content:space-between;align-items:center"><span id="aiSetupProgress" class="muted">One-time download: AI engine + 3.2 GB model. Keep about 6 GB free.</span><button id="aiSetupRetry" class="secondary">Set up / Retry AI</button></div>
<p class="muted" style="font-size:12px;margin-top:8px">The one-time setup needs several GB of free disk space (the runtime plus the 3.2 GB model). LibraryAI verifies the runtime download before installing it.</p>
</section>
<section class="panel" id="aiProviderPanel" style="margin-top:16px">
<div class="row" style="justify-content:space-between;align-items:center"><h3><span class="heading-icon">☁️</span> AI Provider Settings</h3><span class="muted" id="providerKeyStatus">Checking…</span></div>
<p class="muted">Choose where AI analysis runs. Gemini Cloud sends only the file text or image you explicitly ask it to analyse. Hybrid tries Gemini first and falls back to your local Ollama model if the cloud request fails.</p>
<label for="aiProvider">AI PROVIDER</label>
<select id="aiProvider"><option value="local">Local AI — Ollama (private, offline)</option><option value="gemini">Gemini Cloud — Google API</option><option value="hybrid">Hybrid — Gemini with local fallback</option></select>
<label for="geminiModel">GEMINI MODEL ID</label>
<input id="geminiModel" value="gemini-4-hydrogen" maxlength="100">
<label for="geminiApiKey">GEMINI API KEY</label>
<input id="geminiApiKey" type="password" autocomplete="new-password" placeholder="Paste your API key here (never shown again)">
<div class="muted" id="providerKeyHint">The key is stored in your local LibraryAI data folder and is never sent to the browser after saving.</div>
<div class="row" style="margin-top:8px">
<button id="saveAIProvider">Save AI settings</button>
<button class="secondary" id="testGemini">Test Gemini connection</button>
<button class="secondary" id="removeGeminiKey">Remove saved key</button>
</div>
<div class="muted" id="providerMessage" style="margin-top:8px" aria-live="polite"></div>
<p class="muted" style="margin-top:8px">Privacy: Local AI keeps analysis on this computer. Gemini and Hybrid may send the selected document text or image to Google. LibraryAI never uploads your whole library or scans files to Gemini automatically.</p>
</section>
<section class="panel" style="margin-top:16px">
<div class="row" style="justify-content:space-between"><h3><span class="heading-icon">📁</span> File Explorer</h3><span class="muted" id="fileCount">Search your indexed catalogue</span></div>
<div class="row"><input id="fileQuery" placeholder="Search names, paths or extracted document text…" style="flex:2;min-width:220px">
<select id="fileCategory" style="flex:1;min-width:180px"><option value="">All file types</option>
<option value="books_documents">Books & documents</option><option value="images_designs">Images & designs</option>
<option value="audio">Audio</option><option value="video">Video</option><option value="archives">Archives</option>
<option value="software_games">Software & games</option><option value="operating_system_images">Operating system images</option>
<option value="code_projects">Code projects</option><option value="other">Other</option><option value="unknown">Unknown</option></select>
<button id="searchFiles">Search</button></div>
<div id="fileResults" class="empty">Search after scanning a folder to browse indexed files.</div>
<div class="row" style="justify-content:space-between;margin-top:12px"><button class="secondary" id="prevFiles">Previous</button><span class="muted" id="filePage">Page 1</span><button class="secondary" id="nextFiles">Next</button></div>
</section>

<section class="panel" style="margin-top:16px"><div class="row" style="justify-content:space-between"><h3><span class="heading-icon">⧉</span> Duplicate detection</h3><button class="secondary" id="refreshDuplicates">Refresh</button></div>
<div id="duplicateList" class="empty">Scan a folder to identify exact duplicates. No files are ever deleted automatically.</div></section>
<section class="panel" id="powerTools" style="margin-top:16px">
<h3>Prompt-based organisation & PDF cleanup</h3>
<p class="muted">Choose a registered folder. Ask AI to build your own categories and preview file moves. You approve every move. PDF filename cleanup is separate and also preview-first.</p>
<label>REGISTERED FOLDER</label><select id="powerRoot"></select>
<label>YOUR ORGANISATION INSTRUCTIONS</label>
<textarea id="powerPrompt" rows="3" placeholder="Create folders for Islamic books, Urdu literature, English books, Quran recitations, Islamic lectures, software, electronics projects and circuit diagrams. Categorise the indexed files by their actual content."></textarea>
<div class="row"><button id="promptPreview">Generate organisation preview</button><button class="secondary" id="renamePreview">Preview PDF filename cleanup</button></div>
<div id="powerPreview" style="margin-top:12px"></div>
<div id="renamePreviewBox" style="margin-top:12px"></div>
<div style="margin-top:12px"><button class="secondary" id="showQuarantine">View quarantined duplicates / restore</button><div id="quarantineList"></div></div>
</section>
<section class="panel" style="margin-top:16px"><h3><span class="heading-icon">🗂️</span> Directory manager</h3><p class="muted">Create directories in registered folders. Delete only works on empty directories.</p><label>REGISTERED FOLDER</label><select id="directoryRoot"></select><label>RELATIVE DIRECTORY PATH</label><input id="directoryPath" placeholder="Books/Urdu/Fiqh"><div class="row"><button id="createDirectory">Create directory</button><button class="secondary" id="deleteDirectory">Delete empty directory</button></div></section>
<section class="panel" style="margin-top:16px"><h3><span class="heading-icon">🏗️</span> Build a folder structure</h3><p class="muted">Preview a template or custom folder plan before creating it. Existing folders are preserved.</p><label>REGISTERED FOLDER</label><select id="structureRoot"></select><label>BASE DIRECTORY (OPTIONAL)</label><input id="structureBase" placeholder="MyLibrary"><label>TEMPLATE</label><select id="structureTemplate"><option value="complete">Complete library</option><option value="books">Books</option><option value="electronics">Electronics</option><option value="software">Software & OS</option><option value="media">Media</option><option value="study">Study resources</option><option value="custom">Custom</option></select><label>CUSTOM PATHS (ONE PER LINE)</label><textarea id="customPaths" rows="3" placeholder="Books/Urdu&#10;Books/English&#10;Notes"></textarea><div class="row"><button class="secondary" id="previewStructure">Preview</button><button id="applyStructure">Create folders</button></div><div id="structurePreview" class="muted"></div></section>
<section class="panel" style="margin-top:16px"><h3><span class="heading-icon">✨</span> Automatic file organiser</h3><p class="muted">Use document metadata, OCR and saved local-AI suggestions to classify files. Preview first; file moves are reversible and suggested renames are not applied.</p><label>REGISTERED FOLDER</label><select id="organiseRoot"></select><label style="display:flex;gap:8px;align-items:center;margin:10px 0"><input type="checkbox" id="renameSuggested"> Apply suggested filenames shown in preview</label><div class="row"><button class="secondary" id="previewOrganise">Preview organisation</button><button id="applyOrganise">Apply organisation</button><button class="secondary" id="showOrganiseHistory">Operation history</button></div><div id="organisePreview" class="muted" style="margin-top:12px">No plan generated yet.</div></section>
<section class="panel" id="scanProgress" style="display:none;margin-top:16px"><h3><span class="heading-icon">⏳</span> Background scan progress</h3></section><section class="panel" style="margin-top:16px"><h3><span class="heading-icon">💾</span> Drive availability</h3><div id="driveStatus" class="muted">Checking registered drives…</div></section><section class="panel" style="margin-top:16px"><h3><span class="heading-icon">🧠</span> Advanced intelligence & maintenance</h3><p class="muted">Document similarity, storage analytics, review queues, static software-risk flags, drive identity, backups and audit history. These tools analyse catalogue metadata; they do not execute or delete files.</p><div class="row"><button class="secondary" id="setupChecklist">First-run checklist</button><button class="secondary" id="storageAnalytics">Storage analytics</button><button class="secondary" id="indexImages">Index all image fingerprints</button><button class="secondary" id="similarImages">Find similar image groups</button><button class="secondary" id="semanticCircuits">Find semantically similar circuits</button><button class="secondary" id="similarMedia">Find similar media</button><button class="secondary" id="indexDocs">Index document fingerprints</button><button class="secondary" id="similarDocs">Find similar books/documents</button><button class="secondary" id="reviewQueue">Review queue</button><button class="secondary" id="securityReview">Static security review</button><button class="secondary" id="clamavStatus">ClamAV status</button><button class="secondary" id="driveIdentity">Refresh drive identities</button><button class="secondary" id="confirmDriveIdentity">Acknowledge verified drive</button><button class="secondary" id="remapRoot">Remap drive path</button><button class="secondary" id="dbBackup">Backup database</button><button class="secondary" id="scheduleBackup">Schedule off-drive backup</button><button class="secondary" id="backupStatus">Backup schedule / list</button><button class="secondary" id="restoreBackup">Restore local backup</button><button class="secondary" id="restoreExternalBackup">Restore external backup</button><button class="secondary" id="catalogExport">Export catalogue</button><button class="secondary" id="auditLog">Audit log</button></div><pre id="advancedOutput" class="muted" style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:420px;overflow:auto;margin-top:12px">Choose an advanced tool to view its results.</pre></section><div class="note">Safety first: the current scanner only inventories and hashes files. It never renames, moves, deletes, extracts or executes anything.</div>
</main>
<script>
const fmt=n=>new Intl.NumberFormat().format(n||0);
const bytes=n=>{if(!n)return "0 B";const u=["B","KB","MB","GB","TB"];let i=0;while(n>=1024&&i<u.length-1){n/=1024;i++}return n.toFixed(1)+" "+u[i]};
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(url,opts){const r=await fetch(url,{headers:{"Content-Type":"application/json"},...opts});const d=await r.json();if(!r.ok)throw Error(d.detail||"Request failed");return d}
let assistantHistory=[];
let assistantSelections=[];
function renderAssistantPlan(){
 const box=document.getElementById("assistantPlan");
 if(!assistantSelections.length){box.innerHTML="";return}
 box.innerHTML='<div class="item"><strong>AI-selected folders</strong><p class="muted">Review the suggested selections. Uncheck anything you do not want included.</p>'+assistantSelections.map((x,i)=>'<label style="display:block;border-top:1px solid #e3e8ef;padding:10px 0"><input type="checkbox" class="assistantChoice" data-index="'+i+'" checked> <strong>'+esc(x.label||x.path)+'</strong><div class="muted">'+esc(x.path)+'</div><div class="muted">Collection: '+esc(x.collection_name)+' · '+esc(x.reason||"")+'</div></label>').join("")+'<button id="assistantApply" style="margin-top:10px">Register selected folders & start read-only scans</button></div>';
 document.getElementById("assistantApply").onclick=applyAssistantPlan;
}
async function askLibraryAssistant(){
 const input=document.getElementById("assistantPrompt"),promptText=input.value.trim();
 if(!promptText)return alert("Describe your libraries or answer LibraryAI’s question first.");
 const status=document.getElementById("assistantStatus"),conversation=document.getElementById("assistantConversation");
 status.textContent="Thinking with "+(document.getElementById("aiProvider")?.selectedOptions[0]?.textContent||"selected AI provider")+"…";
 assistantHistory.push({role:"user",content:promptText});
 conversation.innerHTML+='<div class="item"><strong>You</strong><div>'+esc(promptText)+'</div></div>';
 input.value="";
 try{
  const result=await api("/api/assistant/plan",{method:"POST",body:JSON.stringify({prompt:promptText,history:assistantHistory.slice(0,-1)})});
  assistantHistory.push({role:"assistant",content:[result.message||"",...(result.questions||[])].join("\\n")});
  conversation.innerHTML+='<div class="item"><strong>LibraryAI</strong><div>'+esc(result.message||"")+'</div>'+(result.questions||[]).map(q=>'<p><strong>'+esc(q)+'</strong></p>').join("")+'</div>';
  assistantSelections=result.selections||[];
  if(result.questions&&result.questions.length){
   status.textContent="I need a little more information";
   document.getElementById("assistantPrompt").placeholder="Type your answer here…";
  }else if(assistantSelections.length){
   status.textContent="Folder choices ready — "+(result.provider||"selected AI")+"; review below";
   renderAssistantPlan();
  }else status.textContent="No folders selected yet";
 }catch(e){
  assistantHistory.pop();
  status.textContent="Could not prepare a plan";
  conversation.innerHTML+='<div class="item" style="color:#a33">'+esc(e.message)+'</div>';
 }
}
async function applyAssistantPlan(){
 const checked=[...document.querySelectorAll(".assistantChoice:checked")].map(el=>assistantSelections[Number(el.dataset.index)]);
 if(!checked.length)return alert("Select at least one folder.");
 if(!confirm("Register "+checked.length+" AI-selected folder(s) and start read-only scans? LibraryAI will catalogue files but will not move, rename or delete them."))return;
 const btn=document.getElementById("assistantApply");btn.disabled=true;btn.textContent="Registering and starting scans…";
 try{
  const result=await api("/api/assistant/apply",{method:"POST",body:JSON.stringify({selections:checked})});
  document.getElementById("assistantConversation").innerHTML+='<div class="item"><strong>Setup started</strong><div>'+esc(result.message)+'</div>'+result.items.map(x=>'<div class="muted">'+esc(x.path)+' · '+esc(x.collection)+(x.scan?' · Scan '+esc(x.scan.status):' · '+esc(x.scan_error||""))+'</div>').join("")+'</div>';
  assistantSelections=[];document.getElementById("assistantPlan").innerHTML="";await load();await loadDriveStatus();
 }catch(e){alert(e.message);btn.disabled=false;btn.textContent="Register selected folders & start read-only scans"}
}
document.getElementById("assistantAsk").onclick=askLibraryAssistant;
document.getElementById("assistantPrompt").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)){e.preventDefault();askLibraryAssistant()}});
async function load(preferredCollectionId=null){const current=document.getElementById("collectionSelect")?.value||"";const values=await Promise.all([api("/api/stats"),api("/api/collections",{cache:"no-store"}),api("/api/roots")]);const s=values[0],c=values[1],r=values[2];
document.getElementById("files").textContent=fmt(s.files);document.getElementById("rootsCount").textContent=fmt(s.roots);document.getElementById("dups").textContent=fmt(s.duplicate_groups);document.getElementById("size").textContent=bytes(s.bytes);
document.getElementById("collections").innerHTML=c.length?c.map(x=>'<div class="item"><strong>'+esc(x.name)+'</strong><div class="muted">'+fmt(x.files_count)+' files · '+fmt(x.roots_count)+' folders</div></div>').join(""):'<div class="empty">Create a collection to get started.</div>';
const collectionSelect=document.getElementById("collectionSelect");collectionSelect.innerHTML=c.length?'<option value="">Choose a collection…</option>'+c.map(x=>'<option value="'+x.id+'">'+esc(x.name)+'</option>').join(""):'<option value="">No collections yet — create one first</option>';collectionSelect.disabled=!c.length;const wanted=preferredCollectionId!=null?String(preferredCollectionId):current;if(wanted&&c.some(x=>String(x.id)===wanted))collectionSelect.value=wanted;
document.getElementById("rootList").innerHTML=r.length?r.map(x=>'<div class="item">'+esc(x.label||x.path)+' <span class="muted">· '+esc(x.collection_name)+' · '+fmt(x.files_count)+' files</span><div style="margin-top:7px"><button class="secondary" onclick="scanRoot('+x.id+')">Scan folder</button></div></div>').join(""):'No folders registered yet.';
const rootOpts=r.map(x=>'<option value="'+x.id+'">'+esc(x.label||x.path)+'</option>').join("");
document.getElementById("directoryRoot").innerHTML=rootOpts;
document.getElementById("structureRoot").innerHTML=rootOpts;
document.getElementById("organiseRoot").innerHTML=rootOpts;
}
let activeScanTimer=null;
async function scanRoot(id){
 if(!confirm("Start a background inventory scan? You can pause or cancel it while it runs."))return;
 try{
  const started=await api("/api/roots/"+id+"/scan",{method:"POST"});
  const job=started.job_id;
  const panel=document.getElementById("scanProgress");
  panel.style.display="block";
  panel.innerHTML='<strong>Scan job #'+job+'</strong><div id="scanStatus">Starting…</div><div class="progress"><div id="scanBar"></div></div><div id="scanCount">0 files indexed</div><div class="row"><button class="secondary" onclick="controlScan('+job+',\\'pause\\')">Pause</button><button class="secondary" onclick="controlScan('+job+',\\'resume\\')">Resume</button><button class="secondary" onclick="controlScan('+job+',\\'cancel\\')">Cancel</button></div>';
  if(activeScanTimer)clearInterval(activeScanTimer);
  const poll=async()=>{
   try{
    const j=await api("/api/scans/"+job);
    document.getElementById("scanStatus").textContent=j.status+" · "+(j.message||"");
    document.getElementById("scanCount").textContent=fmt(j.files_seen)+" files indexed · "+fmt(j.errors)+" errors";
    document.getElementById("scanBar").style.width=(j.status==="completed"?"100%":j.status==="queued"?"2%":"") ;
    if(["completed","cancelled","failed"].includes(j.status)){
     clearInterval(activeScanTimer);activeScanTimer=null;
     await load();await loadDuplicates();await searchFiles();
    }
   }catch(e){document.getElementById("scanStatus").textContent=e.message}
  };
  await poll();activeScanTimer=setInterval(poll,1000);
 }catch(e){alert(e.message)}
}
async function controlScan(id,action){try{await api("/api/scans/"+id+"/"+action,{method:"POST"});}catch(e){alert(e.message)}}
document.getElementById("collectionForm").onsubmit=async e=>{e.preventDefault();const button=e.target.querySelector("button[type=submit]");button.disabled=true;try{const created=await api("/api/collections",{method:"POST",body:JSON.stringify({name:document.getElementById("collectionName").value,description:document.getElementById("collectionDesc").value})});e.target.reset();await load(created.id);document.getElementById("collectionSelect").value=String(created.id);document.getElementById("collectionSelect").focus()}catch(x){alert(x.message)}finally{button.disabled=false}};
document.getElementById("refreshCollections").onclick=async()=>{try{await load();const select=document.getElementById("collectionSelect");if(select.options.length>1)select.focus();else alert("No collections found. Create a collection first.")}catch(e){alert("Could not refresh collections: "+e.message)}};
document.getElementById("rootForm").onsubmit=async e=>{e.preventDefault();try{await api("/api/roots",{method:"POST",body:JSON.stringify({collection_id:Number(document.getElementById("collectionSelect").value),path:document.getElementById("rootPath").value,label:document.getElementById("rootLabel").value})});document.getElementById("rootPath").value="";document.getElementById("rootLabel").value="";await load()}catch(x){alert(x.message)}};

async function loadPowerRoots(){
 const roots=await api("/api/roots");
 const html=roots.map(r=>'<option value="'+r.id+'">'+esc(r.label||r.path)+' · '+esc(r.collection_name)+'</option>').join("");
 document.getElementById("powerRoot").innerHTML=html||'<option value="">Register a folder first</option>';
}
let promptMoves=[],renameItems=[];
document.getElementById("promptPreview").onclick=async()=>{
 const root_id=Number(document.getElementById("powerRoot").value),prompt=document.getElementById("powerPrompt").value.trim();
 if(!root_id||!prompt)return alert("Choose a registered folder and describe your categories.");
 const box=document.getElementById("powerPreview");box.textContent="Generating preview with selected AI provider…";
 try{
  const d=await api("/api/prompt-organise/preview",{method:"POST",body:JSON.stringify({root_id,prompt})});
  promptMoves=d.moves;
  box.innerHTML='<div class="item"><strong>Preview · '+d.total+' files · '+d.ready+' ready</strong><div class="muted">Provider: '+esc(d.provider)+' · '+esc(d.model)+' · No files moved yet.</div>'+d.moves.map((x,i)=>'<label style="display:block;padding:7px 0;border-top:1px solid var(--line)"><input type="checkbox" class="promptMove" data-i="'+i+'" '+(x.status==="ready"?'checked disabled':'disabled')+'> <strong>'+esc(x.source.split(/[\\\\/]/).pop())+'</strong><div class="muted">'+esc(x.folder)+' · '+Math.round(x.confidence*100)+'% · '+esc(x.reason)+'</div><div class="muted">'+esc(x.status)+'</div></label>').join("")+'<button id="applyPromptMoves" '+(!promptMoves.length?'disabled':'')+'>Apply '+promptMoves.length+' approved moves</button></div>';
  document.getElementById("applyPromptMoves").onclick=async()=>{if(!confirm("Move "+promptMoves.length+" files into the proposed folders? Existing files will never be overwritten."))return;const chosen=[...document.querySelectorAll(".promptMove:checked")].map(x=>promptMoves[Number(x.dataset.i)]).filter(x=>x&&x.status==="ready");if(!chosen.length)return alert("Select at least one ready move.");const a=await api("/api/prompt-organise/apply",{method:"POST",body:JSON.stringify({root_id,moves:chosen})});alert("Moved "+a.moved_count+" files. Skipped: "+a.skipped.length);box.textContent="Organisation finished. Refresh the catalogue to update results.";await load()};
 }catch(e){box.textContent="Preview failed: "+e.message}
};
document.getElementById("renamePreview").onclick=async()=>{
 const root_id=Number(document.getElementById("powerRoot").value);if(!root_id)return alert("Choose a registered folder.");
 const box=document.getElementById("renamePreviewBox");box.textContent="Preparing PDF filename preview…";
 try{
  const d=await api("/api/bulk-rename/preview",{method:"POST",body:JSON.stringify({root_id})});renameItems=d.items.filter(x=>x.status==="ready");
  box.innerHTML='<div class="item"><strong>PDF rename preview · '+d.total+' PDFs · '+d.ready+' ready</strong>'+d.items.map(x=>'<label style="display:block;padding:7px 0;border-top:1px solid var(--line)"><input type="checkbox" class="renamePick" value="'+x.file_id+'" '+(x.status==="ready"?'checked':'disabled')+'> <div class="muted">Before: '+esc(x.current_name)+'</div><strong>After: '+esc(x.proposed_name)+'</strong><div class="muted">'+(x.metadata_used?'Used PDF title/author metadata':'Basic filename cleanup')+' · '+esc(x.status)+'</div></label>').join("")+'<button id="applyRenames" '+(!renameItems.length?'disabled':'')+'>Apply selected PDF renames</button></div>';
  document.getElementById("applyRenames").onclick=async()=>{const ids=[...document.querySelectorAll(".renamePick:checked")].map(x=>Number(x.value));const items=renameItems.filter(x=>ids.includes(x.file_id));if(!items.length)return;if(!confirm("Rename "+items.length+" PDF files?"))return;const a=await api("/api/bulk-rename/apply",{method:"POST",body:JSON.stringify({root_id,items})});alert("Renamed "+a.renamed_count+" PDFs. Skipped: "+a.skipped.length);box.textContent="Rename operation complete.";await load()};
 }catch(e){box.textContent="Rename preview failed: "+e.message}
};
document.getElementById("showQuarantine").onclick=async()=>{
 const box=document.getElementById("quarantineList");
 try{const items=await api("/api/duplicates/quarantine");box.innerHTML=items.length?items.map(x=>'<div class="item">'+esc(x.original_path)+' <button class="secondary" data-token="'+x.quarantine_path.split(/[\\\\/]/).pop()+'">Restore</button></div>').join(""):'<p class="muted">No quarantined files.</p>';box.querySelectorAll("button[data-token]").forEach(b=>b.onclick=async()=>{try{await api("/api/duplicates/quarantine/"+b.dataset.token+"/restore",{method:"POST"});alert("File restored.");document.getElementById("showQuarantine").click();await loadDuplicates()}catch(e){alert(e.message)}})}catch(e){box.textContent=e.message}
};
async function loadDuplicates(){
 const d=await api("/api/duplicates");
 document.getElementById("duplicateList").innerHTML=d.length?d.slice(0,100).map(x=>'<div class="item"><strong>'+fmt(x.copies)+' identical copies</strong><div class="muted">'+bytes(x.total_bytes)+' total · SHA-256 '+esc(x.sha256.slice(0,16))+'…</div><div class="note" style="margin:8px 0">Suggested to keep: <strong>'+esc(x.recommended_keep_path)+'</strong><div>'+esc(x.recommendation_reason)+'</div></div><div class="muted">Saved review: '+(x.review?esc(x.review.status)+(x.review.keep_file_id?' · keep file #'+x.review.keep_file_id:''):'not reviewed')+'</div><button class="secondary" data-hash="'+x.sha256+'" data-keep="'+x.recommended_keep_id+'" data-ids="'+x.files.map(f=>f.id).join(',')+'">Record keep decision</button> <button data-auto-hash="'+x.sha256+'" data-keep="'+x.recommended_keep_id+'" data-ids="'+x.files.filter(f=>f.id!==x.recommended_keep_id).map(f=>f.id).join(',')+'">Quarantine all extras (keep suggestion)</button>'+x.files.map(f=>'<label style="display:block;padding:7px 0;border-top:1px solid var(--line)"><input type="checkbox" class="dupPick" data-hash="'+x.sha256+'" value="'+f.id+'" '+(f.id===x.recommended_keep_id?'disabled':'')+'> <strong>#'+f.id+' · '+esc(f.name)+'</strong> · '+bytes(f.size_bytes)+(f.id===x.recommended_keep_id?' <span class="status">KEEP SUGGESTION</span>':'')+'<div class="muted">'+esc(f.collection_name)+' · '+esc(f.root_label||f.root_path)+'</div><div class="muted" style="overflow-wrap:anywhere">'+esc(f.path)+'</div></label>').join('')+'<button class="secondary" data-manual-hash="'+x.sha256+'" data-keep="'+x.recommended_keep_id+'">Quarantine checked files in this group</button></div>').join(""):'<div class="empty">No duplicate groups found in the current catalogue.</div>';
 document.querySelectorAll("#duplicateList button[data-hash]").forEach(button=>{button.onclick=()=>reviewDuplicate(button.dataset.hash,Number(button.dataset.keep),button.dataset.ids.split(",").map(Number));});
 document.querySelectorAll("#duplicateList button[data-auto-hash]").forEach(button=>{button.onclick=()=>quarantineIds(button.dataset.ids.split(",").filter(Boolean).map(Number),Number(button.dataset.keep));});
 document.querySelectorAll("#duplicateList button[data-manual-hash]").forEach(button=>{button.onclick=()=>{const ids=[...document.querySelectorAll('.dupPick[data-hash="'+button.dataset.manualHash+'"]:checked')].map(x=>Number(x.value));quarantineIds(ids,Number(button.dataset.keep));};});
}
async function quarantineIds(ids,keep){
 if(!ids.length)return alert("Select at least one duplicate copy to quarantine.");
 if(ids.includes(keep))return alert("The suggested keep copy is protected.");
 if(!confirm("Move "+ids.length+" exact duplicate file(s) into LibraryAI quarantine? They will not be permanently deleted and can be restored."))return;
 try{const d=await api("/api/duplicates/quarantine",{method:"POST",body:JSON.stringify({file_ids:ids,keep_file_id:keep})});alert(d.message+"\nMoved: "+d.count+" · Skipped: "+d.skipped.length);await loadDuplicates();}catch(e){alert(e.message)}
}
async function reviewDuplicate(hash,suggested,ids){
 const keep=prompt("Enter the file ID to keep (listed below), or leave blank to record that you reviewed the group without choosing.",String(suggested));
 if(keep===null)return;
 const keepId=keep.trim()?Number(keep.trim()):null;
 if(keepId!==null&&!ids.includes(keepId))return alert("That file ID is not in this duplicate group.");
 const note=prompt("Optional review note:","")||"";
 const status=keepId===null?"reviewed":"keep_selected";
 try{const q=new URLSearchParams({sha256:hash,status,note});if(keepId!==null)q.set("keep_file_id",String(keepId));const d=await api("/api/duplicates/review?"+q.toString(),{method:"POST"});alert(d.message);await loadDuplicates()}catch(e){alert(e.message)}
}
document.getElementById("refreshDuplicates").onclick=()=>loadDuplicates().catch(e=>alert(e.message));
document.getElementById("createDirectory").onclick=async()=>{const root_id=Number(document.getElementById("directoryRoot").value),relative_path=document.getElementById("directoryPath").value.trim();if(!root_id||!relative_path)return alert("Choose a folder and enter a path.");try{const d=await api("/api/directories",{method:"POST",body:JSON.stringify({root_id,relative_path})});alert("Created: "+d.path)}catch(e){alert(e.message)}};
document.getElementById("deleteDirectory").onclick=async()=>{const root_id=Number(document.getElementById("directoryRoot").value),relative_path=document.getElementById("directoryPath").value.trim();if(!root_id||!relative_path)return alert("Choose a folder and enter a path.");if(!confirm("Delete this directory only if it is empty?"))return;try{const d=await api("/api/directories?root_id="+root_id+"&relative_path="+encodeURIComponent(relative_path),{method:"DELETE"});alert("Deleted: "+d.path)}catch(e){alert(e.message)}};
function structurePayload(){return {root_id:Number(document.getElementById("structureRoot").value),base_path:document.getElementById("structureBase").value.trim(),template:document.getElementById("structureTemplate").value,paths:document.getElementById("customPaths").value.split(/\\r?\\n/).map(x=>x.trim()).filter(Boolean)}}
document.getElementById("previewStructure").onclick=async()=>{try{const d=await api("/api/structure/preview",{method:"POST",body:JSON.stringify(structurePayload())});document.getElementById("structurePreview").innerHTML='<strong>'+d.to_create+' folders to create</strong><pre style="white-space:pre-wrap">'+d.folders.map(x=>(x.exists?'[EXISTS] ':'[NEW] ')+esc(x.path)).join('\\n')+'</pre>'}catch(e){alert(e.message)}};
document.getElementById("applyStructure").onclick=async()=>{try{const p=structurePayload(),d=await api("/api/structure/preview",{method:"POST",body:JSON.stringify(p)});if(!confirm("Create "+d.to_create+" folders under "+d.root+"?"))return;const r=await api("/api/structure/apply",{method:"POST",body:JSON.stringify(p)});alert("Created "+r.created_count+" folders. Existing folders preserved.")}catch(e){alert(e.message)}};
function organisePayload(){return {root_id:Number(document.getElementById("organiseRoot").value),file_ids:[],rename_suggested:document.getElementById("renameSuggested").checked}}
document.getElementById("previewOrganise").onclick=async()=>{try{const d=await api("/api/organise/preview",{method:"POST",body:JSON.stringify(organisePayload())});document.getElementById("organisePreview").innerHTML='<strong>'+d.ready+' files ready to move</strong> · '+d.already_organised+' already organised · '+d.conflicts+' conflicts · '+d.skipped+' skipped<pre style="white-space:pre-wrap;max-height:360px;overflow:auto">'+d.items.slice(0,300).map(x=>'['+x.status.toUpperCase()+'] '+esc(x.source)+(x.destination?' → '+esc(x.destination):'')+(x.title?'\\n  Title: '+esc(x.title):'')+(x.author?' · Author: '+esc(x.author):'')+(x.language?' · Language: '+esc(x.language):'')+(x.ai_used?' · AI metadata':'')+' · Confidence '+Math.round((x.classification_confidence||0)*100)+'% '+(x.needs_review?'[REVIEW]':'')+(x.classification_reason?'\\n  '+esc(x.classification_reason):'')+(x.suggested_name?'\\n  '+(x.rename_will_apply?'Will apply filename: ':'Suggested filename: ')+esc(x.suggested_name):'')+(x.reason?' · '+esc(x.reason):'')).join('\\n')+'</pre>'}catch(e){alert(e.message)}};
document.getElementById("applyOrganise").onclick=async()=>{try{
 const p=organisePayload(),d=await api("/api/organise/preview",{method:"POST",body:JSON.stringify(p)});
 if(!d.ready)return alert("There are no files ready to move.");
 const renameItems=d.items.filter(x=>x.rename_will_apply);
 const renameList=renameItems.slice(0,15).map(x=>x.suggested_name).join(" | ");
 const more=renameItems.length>15?" | and "+(renameItems.length-15)+" more":"";
 const detail=p.rename_suggested?(renameItems.length?" Suggested names: "+renameList+more:" No files have a safe suggested name."):"";
 if(!confirm((p.rename_suggested?"Move and rename ":"Move ")+d.ready+" files into category folders under "+d.root+"?"+detail+" Existing destination files will not be overwritten. You can undo every recorded move/rename."))return;
 const r=await api("/api/organise/apply",{method:"POST",body:JSON.stringify(p)});
 alert("Moved "+r.moved_count+" files. "+(p.rename_suggested?"Suggested filenames were applied where available. ":"")+"You can review operation history and undo individual moves.");
 await load();await searchFiles()
}catch(e){alert(e.message)}};
document.getElementById("showOrganiseHistory").onclick=async()=>{try{const d=await api("/api/organise/history?root_id="+Number(document.getElementById("organiseRoot").value));document.getElementById("organisePreview").innerHTML=d.length?d.map(x=>'<div class="item">'+esc(x.name)+' · '+esc(x.status)+'<div class="muted">'+esc(x.source_path)+' → '+esc(x.destination_path)+'</div>'+(x.status==="moved"&&!x.undone_at?'<button class="secondary" onclick="undoOrganisation('+x.id+')">Undo move</button>':'')+'</div>').join(""):'No organisation operations yet.'}catch(e){alert(e.message)}};
async function undoOrganisation(id){if(!confirm("Restore this file to its original location? No existing file will be overwritten."))return;try{const d=await api("/api/organise/undo/"+id,{method:"POST"});alert("Restored to "+d.restored_to);document.getElementById("showOrganiseHistory").click()}catch(e){alert(e.message)}}



async function analyzePdf(id){
 if(!confirm("Read PDF metadata and extract a short text sample? The original PDF will not be changed."))return;
 try{
  const d=await api("/api/files/"+id+"/analyze-pdf",{method:"POST"});
  alert("PDF analysis complete\\nTitle: "+(d.title||"Not embedded")+
   "\\nAuthor: "+(d.author||"Not embedded")+"\\nPages: "+d.page_count+
   "\\nLanguage hint: "+d.language_hint);
 }catch(e){alert(e.message)}
}




async function inspectPlatform(id){
 try{
  const d=await api("/api/files/"+id+"/inspect-platform",{method:"POST"});
  alert("Platform inspection complete\\nPlatform: "+(d.platform||"Unknown")+"\\nType: "+(d.item_type||"Unknown")+"\\nName: "+(d.name||"Not embedded")+"\\nVersion: "+(d.version||"Not embedded")+"\\nPublisher: "+(d.publisher||"Not embedded")+"\\nArchitecture: "+(d.architecture||"Unknown")+"\\nFormat: "+(d.format||d.extension)+"\\nConfidence: "+d.confidence+"\\nSources: "+(d.metadata_source||[]).join(", ")+"\\nNotes: "+(d.notes||[]).join(" "));
 }catch(e){alert(e.message)}
}

async function inspectArchive(id){
 try{
  const d=await api("/api/files/"+id+"/inspect-archive",{method:"POST"});
  const suspicious=(d.members||[]).filter(x=>x.path_traversal_name).length;
  const preview=(d.members||[]).slice(0,30).map(x=>x.name+" · "+bytes(x.size_bytes)).join("\\n");
  alert("Archive listing complete (nothing extracted)\\nFormat: "+d.archive_type+"\\nFiles: "+d.file_count+"\\nFolders: "+d.directory_count+"\\nUncompressed size: "+bytes(d.total_uncompressed_bytes)+"\\nPath-traversal names: "+suspicious+"\\n\\nFirst entries:\\n"+preview);
 }catch(e){alert(e.message)}
}

async function inspectMedia(id){
 const status=await api("/api/media/status");
 if(!status.available){alert("FFprobe is not installed or not on PATH. Install FFmpeg, add its bin folder to PATH, and restart LibraryAI.");return}
 try{
  const d=await api("/api/files/"+id+"/inspect-media",{method:"POST"});
  const streams=(d.streams||[]).map(s=>[s.codec_type,s.codec_name,s.width&&s.height?(s.width+"x"+s.height):"",s.sample_rate?(s.sample_rate+" Hz"):"",s.channels?(s.channels+" channels"):""].filter(Boolean).join(" · ")).join("\\n");
  alert("Media inspection complete\\nFormat: "+d.format_name+"\\nDuration: "+(d.duration_seconds===null?"Unknown":Math.round(d.duration_seconds)+" seconds")+"\\nSize: "+bytes(d.size_bytes)+"\\nStreams: "+d.stream_count+"\\n"+streams+"\\nTags: "+JSON.stringify(d.tags));
 }catch(e){alert(e.message)}
}

async function identifyBook(id){
 const settings=await api("/api/ai/provider");
 if(settings.provider!=="local"&&!confirm("Gemini will receive text from up to the opening 12 pages of this selected PDF. Continue?"))return;
 let model="";
 if(settings.provider==="local"){
  const status=await api("/api/ai/ollama");
  const defaultModel=status.available?(status.default_model||status.models[0]||""):"";
  if(status.available){
   model=prompt("Choose a local model. It will examine the opening pages and stop once title and author are identified.",defaultModel);
   if(model===null||!model.trim())return;
  }else if(!confirm("Ollama is not reachable. Continue and let LibraryAI report the local AI error?"))return;
 }
 if(!confirm("Identify this book? LibraryAI will examine only its opening pages and will not modify the PDF."))return;
 try{
  const d=await api("/api/files/"+id+"/identify-book?model="+encodeURIComponent(model),{method:"POST"});
  const s=d.suggestion||{};
  alert("Book identification complete via "+(d.provider||"AI")+"\\nTitle: "+(s.title||"Unknown")+"\\nAuthor: "+(s.author||"Unknown")+"\\nPublisher: "+(s.publisher||"Unknown")+"\\nEdition: "+(s.edition||"Unknown")+"\\nConfidence: "+Math.round((s.confidence||0)*100)+"%\\nPages examined: "+d.pages_examined+"\\nMethod: "+d.method+(d.fallback_reason?"\\nGemini unavailable; local fallback used: "+d.fallback_reason:"")+(d.needs_review?"\\nNeeds manual review.":""));
 }catch(e){alert(e.message)}
}


async function inspectVisual(id){
 try{
  const d=await api("/api/files/"+id+"/inspect-image",{method:"POST"});
  const matches=await api("/api/files/"+id+"/similar-images?threshold=10");
  let message="Image inspected: "+d.width+" × "+d.height+" "+d.format+"\\nVisual fingerprint saved.\\n";
  message+=matches.matches.length+" visually similar image(s) found in the already-inspected catalogue.";
  if(matches.matches.length) message+="\\n\\n"+matches.matches.slice(0,12).map(x=>x.name+" (distance "+x.distance+"/64)\\n"+x.path).join("\\n\\n");
  alert(message);
 }catch(e){alert(e.message)}
}
async function runImageOcr(id){
 const status=await api("/api/ocr/status");
 if(!status.available){alert("Tesseract is not available. Install Tesseract and language data first.");return}
 const installed=(status.installed_languages||[]).filter(x=>["eng","urd","ara"].includes(x));
 const defaults=["eng","urd","ara"].filter(x=>installed.includes(x));
 if(!defaults.length)return alert("No supported OCR language packs are installed.");
 const languages=prompt("Enter OCR languages joined by +. Installed: "+installed.join(", "),defaults.join("+"));
 if(languages===null||!languages.trim())return;
 try{
  const d=await api("/api/files/"+id+"/ocr-image?languages="+encodeURIComponent(languages.trim()),{method:"POST"});
  alert("Image OCR complete. "+d.word_count+" words extracted in "+d.layout.length+" lines. Searchable text saved locally.\\n\\n"+d.text.slice(0,2500));
 }catch(e){alert(e.message)}
}
async function runAiImage(id){
 const settings=await api("/api/ai/provider");
 if(settings.provider!=="local"&&!confirm("This will send the selected image to Google Gemini for analysis. Continue?"))return;
 let model="";
 if(settings.provider==="local"){
  const status=await api("/api/ai/ollama");
  if(!status.available){alert("Ollama is not reachable at "+status.url+". Start Ollama first.");return}
  model=prompt("Choose an Ollama vision model. Installed models:\\n"+status.models.join("\\n"),status.default_model||status.models[0]||"");
  if(model===null||!model.trim())return;
 }
 if(!confirm("Analyse this image using the selected AI provider? The image file will not be changed."))return;
 try{
  const d=await api("/api/files/"+id+"/identify-image?model="+encodeURIComponent(model),{method:"POST"});
  const s=d.suggestion;
  alert("AI suggestion via "+(d.provider||"AI")+" (confidence "+Math.round(s.confidence*100)+"%)\\nImage type: "+(s.image_type||"Unknown")+"\\nCategory: "+(s.category||"Unknown")+"\\nCircuit name: "+(s.circuit_name||"Not identified")+"\\nCircuit type: "+(s.circuit_type||"")+"\\nPurpose: "+(s.circuit_purpose||"")+"\\nMajor components: "+((s.major_components||[]).join(", ")||"Not clear")+"\\nInput / output: "+(s.input_output||"Not clear")+"\\nSuggested filename: "+(s.suggested_filename||s.title||"Needs review")+"\\nVisible labels: "+((s.visible_labels||[]).join(", ")||"None read")+"\\n\\n"+(s.reasoning||"")+(d.fallback_reason?"\\n\\nGemini unavailable; local fallback used: "+d.fallback_reason:""));
 }catch(e){alert(e.message)}
}
async function runAiIdentify(id){
 const settings=await api("/api/ai/provider");
 if(settings.provider!=="local"&&!confirm("This will send the selected document's extracted/OCR text to Google Gemini for analysis. Continue?"))return;
 let model="";
 if(settings.provider==="local"){
  const status=await api("/api/ai/ollama");
  if(!status.available){alert("Ollama is not reachable at "+status.url+". Start Ollama first.");return}
  model=prompt("Choose a local Ollama model. Installed models:\\n"+status.models.join("\\n"),status.default_model||status.models[0]||"");
  if(model===null||!model.trim())return;
 }
 if(!confirm("Ask the selected AI provider to identify this document? Suggestions are saved separately and will not rename or modify files."))return;
 try{
  const d=await api("/api/files/"+id+"/identify?model="+encodeURIComponent(model),{method:"POST"});
  const s=d.suggestion;
  alert("AI suggestion via "+(d.provider||"AI")+" (confidence "+Math.round(s.confidence*100)+"%)\\nTitle: "+s.title+"\\nAuthor: "+s.author+"\\nPublisher: "+s.publisher+"\\nEdition: "+s.edition+"\\nLanguage: "+s.language+"\\nCategory: "+s.category+"\\n\\n"+s.reasoning+(d.fallback_reason?"\\n\\nGemini unavailable; local fallback used: "+d.fallback_reason:""));
 }catch(e){alert(e.message)}
}
async function runOcr(id){
 const languages=prompt("OCR languages: eng, urd, ara. Use + between languages.", "eng+urd+ara");
 if(languages===null)return;
 if(!confirm("OCR the entire PDF? Large books may take a long time. The source PDF will not be changed."))return;
 try{
  const d=await api("/api/files/"+id+"/ocr?languages="+encodeURIComponent(languages),{method:"POST"});
  alert("OCR complete: "+d.pages_processed+" of "+d.total_pages+" pages.\\nLanguages: "+d.languages+"\\n\\n"+(d.text_preview||"No text recognised."));
 }catch(e){alert(e.message)}
}

async function scanWithClamAV(id){
 try{const status=await api("/api/security/antivirus/status");if(!status.available)return alert("ClamAV is not installed or not on PATH. Install it and update signatures first.");
 if(!confirm("Scan this file with local ClamAV? LibraryAI will not quarantine or delete anything."))return;
 const d=await api("/api/security/scan-file/"+id,{method:"POST"});
 alert("ClamAV result: "+d.status+"\\n"+d.output+"\\n\\nNo file was modified.");
 }catch(e){alert(e.message)}
}
async function renameFile(id){
 const next=prompt("Enter a new filename (no folders). The original extension is kept if omitted.");
 if(next===null||!next.trim())return;
 if(!confirm("Rename this file to "+next.trim()+"? The operation will be recorded and can be undone from operation history."))return;
 try{const d=await api("/api/files/"+id+"/rename?new_name="+encodeURIComponent(next.trim()),{method:"POST"});alert(d.message+"\\n"+(d.to||d.path||""));await searchFiles()}catch(e){alert(e.message)}
}
let fileOffset=0;
async function searchFiles(){
 const q=document.getElementById("fileQuery").value;
 const category=document.getElementById("fileCategory").value;
 const params=new URLSearchParams({q,category,limit:"50",offset:String(fileOffset)});
 try{
  const d=await api("/api/files?"+params.toString());
  document.getElementById("fileCount").textContent=fmt(d.total)+" indexed files";
  document.getElementById("filePage").textContent="Showing "+(d.total?fileOffset+1:0)+"–"+Math.min(fileOffset+d.items.length,d.total)+" of "+fmt(d.total);
  document.getElementById("prevFiles").disabled=fileOffset===0;
  document.getElementById("nextFiles").disabled=fileOffset+50>=d.total;
  document.getElementById("fileResults").innerHTML=d.items.length?d.items.map(x=>'<div class="item">'+([".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff"].includes(x.extension.toLowerCase())?'<img src="/api/files/'+x.id+'/thumbnail" loading="lazy" style="display:block;max-width:180px;max-height:130px;object-fit:contain;border-radius:8px;margin:6px 0" alt="Image preview">':'')+'<strong>'+esc(x.name)+'</strong> <button class="secondary" onclick="renameFile('+x.id+')">Rename safely</button> <button class="secondary" onclick="scanWithClamAV('+x.id+')">Scan with ClamAV</button><div class="muted">'+esc(x.category)+' · '+bytes(x.size_bytes)+' · '+esc(x.collection_name)+'</div><div class="muted" style="overflow-wrap:anywhere">'+esc(x.path)+'</div>'+(x.extension.toLowerCase()===".pdf"?'<div style="margin-top:7px"><button class="secondary" onclick="identifyBook('+x.id+')">Identify Book (quick)</button><button class="secondary" onclick="analyzePdf('+x.id+')">Extract PDF information</button><button class="secondary" onclick="runOcr('+x.id+')">Full OCR</button><button class="secondary" onclick="runAiIdentify('+x.id+')">AI Identify text</button></div>':([".jpg",".jpeg",".png",".webp",".bmp",".tif",".tiff"].includes(x.extension.toLowerCase())?'<div style="margin-top:7px"><button class="secondary" onclick="inspectVisual('+x.id+')">Inspect image / find similar</button><button class="secondary" onclick="runImageOcr('+x.id+')">OCR diagram labels</button><button class="secondary" onclick="runAiImage('+x.id+')">Identify circuit / image with AI</button></div>':""))+([".mp3",".wav",".flac",".aac",".ogg",".m4a",".wma",".mp4",".mkv",".avi",".mov",".wmv",".webm",".mpeg",".mpg"].includes(x.extension.toLowerCase())?'<div style="margin-top:7px"><button class="secondary" onclick="inspectMedia('+x.id+')">Inspect media</button></div>':"")+([".exe",".dll",".sys",".msi",".msix",".appx",".cab",".wim",".esd",".iso",".img",".vhd",".vhdx",".dmg",".pkg",".appimage",".deb",".rpm",".flatpak",".snap",".run",".bin",".apk",".jar"].includes(x.extension.toLowerCase())?'<div style="margin-top:7px"><button class="secondary" onclick="inspectPlatform('+x.id+')">Identify OS / software</button></div>':"")+([ ".zip",".7z",".rar",".tar",".gz",".bz2",".xz",".tgz",".tbz2",".txz" ].includes(x.extension.toLowerCase())?'<div style="margin-top:7px"><button class="secondary" onclick="inspectArchive('+x.id+')">Inspect archive (no extraction)</button></div>':"")+'</div>').join(""):'<div class="empty">No matching indexed files.</div>';
 }catch(e){alert(e.message)}
}
document.getElementById("searchFiles").onclick=()=>{fileOffset=0;searchFiles()};
document.getElementById("fileQuery").addEventListener("keydown",e=>{if(e.key==="Enter"){fileOffset=0;searchFiles()}});
document.getElementById("fileCategory").onchange=()=>{fileOffset=0;searchFiles()};
document.getElementById("prevFiles").onclick=()=>{fileOffset=Math.max(0,fileOffset-50);searchFiles()};
document.getElementById("nextFiles").onclick=()=>{fileOffset+=50;searchFiles()};

async function refreshAiSetup(){
 try{
  const s=await api("/api/ai/setup");
  const badge=document.getElementById("aiSetupBadge"),msg=document.getElementById("aiSetupMessage"),bar=document.getElementById("aiSetupBar"),progress=document.getElementById("aiSetupProgress"),btn=document.getElementById("aiSetupRetry");
  const assistantStatus=document.getElementById("assistantStatus");if(assistantStatus)assistantStatus.textContent=(s.model_ready||s.status==="ready")?"Local AI ready":("AI "+(s.status||"setting up").replaceAll("_"," "));
  if(s.model_ready||s.status==="ready"){
   badge.textContent="AI ready";msg.textContent=s.message||"Local AI is ready. Your prompts and files stay on this computer.";bar.style.width="100%";progress.textContent="Model installed: "+(s.recommended_model||"Qwen vision model");btn.textContent="Check AI status";btn.disabled=false;
  }else{
   const busy=["checking","preparing_runtime","downloading_runtime","downloading_model"].includes(s.status);
   badge.textContent=busy?"Setting up…":(s.status==="error"?"Needs attention":"Not ready");
   msg.textContent=s.error?("Setup error: "+s.error):(s.message||"Preparing local AI setup.");
   bar.style.width=Math.max(0,Math.min(100,s.percent||0))+"%";
   progress.textContent=s.total?Math.round((s.downloaded||0)/1048576)+" / "+Math.round(s.total/1048576)+" MB · "+(s.percent||0)+"%":"The first-time setup downloads the local runtime and a 3.2 GB vision model.";
   btn.textContent=busy?"Setup running…":"Set up / Retry AI";btn.disabled=busy;
  }
 }catch(e){document.getElementById("aiSetupMessage").textContent=e.message}
}
document.getElementById("aiSetupRetry").onclick=async()=>{
 try{await api("/api/ai/setup/start",{method:"POST"});await refreshAiSetup()}catch(e){alert(e.message)}
};
refreshAiSetup();setInterval(refreshAiSetup,2500);

async function refreshAIProvider(){
 try{
  const s=await api("/api/ai/provider");
  document.getElementById("aiProvider").value=s.provider;
  document.getElementById("geminiModel").value=s.model||"gemini-4-hydrogen";
  document.getElementById("providerKeyStatus").textContent=s.has_api_key?"Gemini key saved":"Gemini key not set";
  document.getElementById("providerKeyHint").textContent=s.has_api_key?"API key saved securely on this computer. Enter a new key only to replace it.":"No API key saved yet.";
 }catch(e){document.getElementById("providerKeyStatus").textContent=e.message}
}
document.getElementById("saveAIProvider").onclick=async()=>{
 const provider=document.getElementById("aiProvider").value;
 const model=document.getElementById("geminiModel").value.trim()||"gemini-4-hydrogen";
 const key=document.getElementById("geminiApiKey").value;
 const message=document.getElementById("providerMessage");
 try{
  const saved=await api("/api/ai/provider",{method:"POST",body:JSON.stringify({provider,model,api_key:key||null})});
  document.getElementById("geminiApiKey").value="";
  message.textContent="Saved. Provider: "+saved.provider+". "+(saved.has_api_key?"Gemini key is stored locally.":"No Gemini key is stored.");
  await refreshAIProvider();
 }catch(e){message.textContent="Could not save: "+e.message}
};
document.getElementById("testGemini").onclick=async()=>{
 const message=document.getElementById("providerMessage");
 try{
  const key=document.getElementById("geminiApiKey").value;
  if(key){
   await api("/api/ai/provider",{method:"POST",body:JSON.stringify({provider:document.getElementById("aiProvider").value,model:document.getElementById("geminiModel").value.trim()||"gemini-4-hydrogen",api_key:key})});
   document.getElementById("geminiApiKey").value="";
  }
  message.textContent="Testing Gemini connection…";
  const result=await api("/api/ai/provider/test",{method:"POST"});
  message.textContent=result.message+" Model: "+result.model;
  await refreshAIProvider();
 }catch(e){message.textContent="Gemini test failed: "+e.message}
};
document.getElementById("removeGeminiKey").onclick=async()=>{
 if(!confirm("Remove the Gemini API key saved on this computer?"))return;
 try{
  await api("/api/ai/provider",{method:"POST",body:JSON.stringify({provider:"local",remove_api_key:true})});
  document.getElementById("geminiApiKey").value="";
  document.getElementById("providerMessage").textContent="Saved Gemini API key removed. Local AI selected.";
  await refreshAIProvider();
 }catch(e){alert(e.message)}
};
refreshAIProvider();

async function loadDriveStatus(){try{const d=await api("/api/drives");document.getElementById("driveStatus").innerHTML=d.length?d.map(x=>'<div class="item"><strong>'+esc(x.label||x.path)+'</strong> · <span class="'+(x.is_available?'status':'muted')+'">'+(x.is_available?'Available':'Disconnected')+'</span><div class="muted">'+esc(x.collection_name)+' · Last scan: '+esc(x.last_scan_status||'Never')+'</div><div class="muted" style="overflow-wrap:anywhere">'+esc(x.path)+'</div></div>').join(""):'No drives registered.'}catch(e){document.getElementById("driveStatus").textContent=e.message}}
async function advancedRequest(url,opts){const out=document.getElementById("advancedOutput");out.textContent="Working…";try{const d=await api(url,opts);out.textContent=JSON.stringify(d,null,2);return d}catch(e){out.textContent="Error: "+e.message;throw e}}
document.getElementById("setupChecklist").onclick=()=>advancedRequest("/api/setup/status");
document.getElementById("storageAnalytics").onclick=()=>advancedRequest("/api/storage/analytics");
document.getElementById("indexImages").onclick=()=>advancedRequest("/api/images/index-fingerprints",{method:"POST"});
document.getElementById("similarImages").onclick=()=>advancedRequest("/api/images/similar-groups?threshold=8");
document.getElementById("semanticCircuits").onclick=()=>advancedRequest("/api/images/semantic-similar");
document.getElementById("similarMedia").onclick=()=>advancedRequest("/api/media/similar");
document.getElementById("indexDocs").onclick=()=>advancedRequest("/api/documents/index-fingerprints",{method:"POST"});
document.getElementById("similarDocs").onclick=()=>advancedRequest("/api/documents/similar?threshold=0.82");
document.getElementById("reviewQueue").onclick=()=>advancedRequest("/api/review-queue");
document.getElementById("securityReview").onclick=()=>advancedRequest("/api/security/static-review");
document.getElementById("clamavStatus").onclick=()=>advancedRequest("/api/security/antivirus/status");
document.getElementById("driveIdentity").onclick=async()=>{await advancedRequest("/api/drives/refresh-identities",{method:"POST"});await loadDriveStatus()};
document.getElementById("remapRoot").onclick=async()=>{
 try{
  const roots=await api("/api/roots");if(!roots.length)return alert("No registered roots.");
  const list=roots.map(x=>x.id+": "+(x.label||x.path)+" ["+x.path+"]").join("\\n");
  const rootId=Number(prompt("Choose the registered root ID to remap:\\n"+list));
  const root=roots.find(x=>x.id===rootId);if(!root)return;
  const newPath=prompt("Enter the new existing folder/drive path. Files must already be present there with the same relative folder structure:",root.path);
  if(!newPath||!newPath.trim())return;
  if(!confirm("Update the catalogue path from "+root.path+" to "+newPath+"? This does NOT copy, move or delete any files. It updates indexed paths and undo history only."))return;
  const result=await api("/api/roots/"+rootId+"/remap?new_path="+encodeURIComponent(newPath.trim())+"&confirm=true",{method:"POST"});
  alert(result.message+"\\n"+result.files_present_at_new_path+" indexed files were found at the new location.");
  await loadDriveStatus();await advancedRequest("/api/drives/identities");
 }catch(e){alert(e.message)}
};
document.getElementById("confirmDriveIdentity").onclick=async()=>{
 try{
  const roots=await api("/api/roots");if(!roots.length)return alert("No registered drives.");
  const list=roots.map(x=>x.id+": "+(x.label||x.path)).join("\\n");
  const rootId=Number(prompt("Enter the ID of the drive you have physically verified:\\n"+list));
  if(!roots.some(x=>x.id===rootId))return;
  const identities=await api("/api/drives/identities"),entry=identities.find(x=>x.root_id===rootId);
  if(!entry)return alert("Refresh drive identities first.");
  if(!confirm("Confirm the device currently connected at "+entry.path+" is the correct drive for "+(entry.label||"this library")+"? This accepts its current identity as the new baseline."))return;
  const result=await api("/api/drives/acknowledge-identity?root_id="+rootId,{method:"POST"});
  alert(result.message);await advancedRequest("/api/drives/identities");await loadDriveStatus();
 }catch(e){alert(e.message)}
};

document.getElementById("dbBackup").onclick=()=>advancedRequest("/api/backup/database",{method:"POST"});
document.getElementById("scheduleBackup").onclick=async()=>{
 const roots=await api("/api/roots");if(!roots.length)return alert("Register your external backup drive first.");
 const list=roots.map(x=>x.id+": "+(x.label||x.path)).join("\\n");
 const rootId=Number(prompt("Choose registered destination drive by ID:\\n"+list,String(roots[0].id)));
 if(!roots.some(x=>x.id===rootId))return;
 const folder=prompt("Folder inside that drive for backups:","LibraryAI-Backups");if(folder===null)return;
 const hours=Number(prompt("Backup interval in hours:","24"));if(!Number.isFinite(hours)||hours<1)return;
 const keep=Number(prompt("How many backup copies to retain:","10"));if(!Number.isFinite(keep)||keep<1)return;
 try{const d=await api("/api/backup/schedule?root_id="+rootId+"&relative_path="+encodeURIComponent(folder)+"&interval_hours="+hours+"&retention="+keep+"&enabled=true",{method:"POST"});alert(d.message)}catch(e){alert(e.message)}
};
document.getElementById("backupStatus").onclick=async()=>{try{const s=await api("/api/backup/schedule"),b=await api("/api/backup/list");document.getElementById("advancedOutput").textContent=JSON.stringify({schedule:s,local_backups:b},null,2)}catch(e){alert(e.message)}};
document.getElementById("restoreBackup").onclick=async()=>{try{const b=await api("/api/backup/list");if(!b.length)return alert("No local database backups found.");const names=b.map(x=>x.filename);const choice=prompt("Enter the exact backup filename to restore:\\n"+names.join("\\n"),names[0]);if(!choice||!names.includes(choice))return;if(!confirm("Restore "+choice+"? Current database will first be backed up automatically. Restart LibraryAI afterwards."))return;const d=await api("/api/backup/restore?filename="+encodeURIComponent(choice),{method:"POST"});alert(d.message+"\\nSafety copy: "+(d.safety_backup||"not applicable"))}catch(e){alert(e.message)}};

document.getElementById("restoreExternalBackup").onclick=async()=>{try{
 const roots=await api("/api/roots");if(!roots.length)return alert("Register the external backup drive first.");
 const listing=roots.map(x=>x.id+": "+(x.label||x.path)).join("\\n");
 const rootId=Number(prompt("Backup drive ID:\\n"+listing,String(roots[0].id)));if(!roots.some(x=>x.id===rootId))return;
 const folder=prompt("Backup folder relative to that drive:","LibraryAI-Backups");if(folder===null)return;
 const backups=await api("/api/backup/list-external?root_id="+rootId+"&relative_path="+encodeURIComponent(folder));
 if(!backups.length)return alert("No scheduled backups found in that folder.");
 const names=backups.map(x=>x.filename),filename=prompt("Exact backup filename:\\n"+names.join("\\n"),names[0]);
 if(!filename||!names.includes(filename))return;
 if(!confirm("Restore "+filename+"? A safety copy of your current database will be created first. Restart LibraryAI afterwards."))return;
 const d=await api("/api/backup/restore-external?root_id="+rootId+"&relative_path="+encodeURIComponent(folder)+"&filename="+encodeURIComponent(filename),{method:"POST"});
 alert(d.message+"\\nSafety copy: "+(d.safety_backup||"not applicable"));
}catch(e){alert(e.message)}};
document.getElementById("catalogExport").onclick=()=>window.open("/api/backup/catalog.json","_blank");
document.getElementById("auditLog").onclick=()=>advancedRequest("/api/audit-log");
load().catch(e=>console.error(e));loadDuplicates().catch(e=>console.error(e));loadPowerRoots().catch(e=>console.error(e));searchFiles();loadDriveStatus();
</script></body></html>"""


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("libraryai.main:app", host=host(), port=port(), reload=False)
