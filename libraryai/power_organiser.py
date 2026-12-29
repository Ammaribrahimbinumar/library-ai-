from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .config import data_directory
from .db import connect
from .ai_provider import generate_text
from .ollama import ollama_status

router = APIRouter()
INVALID = re.compile(r'[<>:"/\\\\|?*]')
RESERVED = {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}


class PromptPlan(BaseModel):
    root_id: int
    prompt: str = Field(min_length=5, max_length=4000)
    file_ids: list[int] = Field(default_factory=list, max_length=500)


class ApplyMoves(BaseModel):
    root_id: int
    moves: list[dict] = Field(min_length=1, max_length=500)


class RenameRequest(BaseModel):
    root_id: int
    file_ids: list[int] = Field(default_factory=list, max_length=5000)


class RenameApply(BaseModel):
    root_id: int
    items: list[dict] = Field(min_length=1, max_length=5000)


class DuplicateDelete(BaseModel):
    file_ids: list[int] = Field(min_length=1, max_length=5000)
    keep_file_id: int


def _root(root_id: int) -> Path:
    with connect() as db:
        row = db.execute("SELECT path FROM roots WHERE id=?", (root_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Registered folder not found")
    root = Path(row["path"]).resolve()
    if not root.is_dir():
        raise HTTPException(409, "Registered folder is unavailable")
    return root


def _child(root: Path, rel: str) -> Path:
    p = Path(str(rel).replace("\\\\", "/"))
    if p.is_absolute() or not p.parts or any(x in {"..", "."} for x in p.parts):
        raise HTTPException(400, "Destination must be a safe relative path")
    if any(INVALID.search(x) or x.rstrip(" .") != x or x.split(".")[0].upper() in RESERVED for x in p.parts):
        raise HTTPException(400, "Destination contains an invalid folder or filename")
    target = (root / p).resolve()
    if not target.is_relative_to(root) or target == root:
        raise HTTPException(400, "Destination escapes the registered folder")
    return target


def _files(root_id: int, file_ids: list[int]) -> list[dict]:
    with connect() as db:
        sql = """SELECT f.id,f.name,f.path,f.extension,f.size_bytes,f.category,
                 d.title,d.author,d.subject,d.keywords,d.language_hint,
                 substr(d.extracted_text,1,700) AS text_preview,
                 substr(d.ocr_text,1,700) AS ocr_preview
                 FROM files f LEFT JOIN document_metadata d ON d.file_id=f.id
                 WHERE f.root_id=? AND f.scan_status<>'missing'"""
        args: list = [root_id]
        if file_ids:
            sql += " AND f.id IN (" + ",".join("?" for _ in file_ids) + ")"
            args.extend(file_ids)
        sql += " ORDER BY f.path LIMIT 5000"
        rows = db.execute(sql, args).fetchall()
    return [dict(x) for x in rows]


@router.post("/api/prompt-organise/preview")
def prompt_organise_preview(payload: PromptPlan):
    root = _root(payload.root_id)
    files = _files(payload.root_id, payload.file_ids)[:500]
    if not files:
        raise HTTPException(404, "No indexed files found in this registered folder")
    # Keep prompts bounded; the preview is explicitly limited to 500 indexed files.
    catalogue = [{"id":f["id"],"name":f["name"],"extension":f["extension"],
                  "title":f.get("title") or "","author":f.get("author") or "",
                  "subject":f.get("subject") or "","keywords":f.get("keywords") or "",
                  "language":f.get("language_hint") or "","text":f.get("text_preview") or f.get("ocr_preview") or ""}
                 for f in files]
    base_prompt = """You are a careful digital archivist. Create a folder taxonomy from the user's instructions and classify every supplied file.
Return ONLY JSON: {"categories":["relative/folder"],"moves":[{"file_id":integer,"folder":"relative/folder","confidence":0.0,"reason":"short"}]}.
Every file must appear exactly once. Use only category paths that you define. Keep uncertain files in a clearly named Review/Unsorted folder. Never invent metadata. Paths must be relative and must not contain '..'. Do not rename files.
USER INSTRUCTIONS:
""" + payload.prompt + "\nINDEXED FILES:\n"
    categories, moves, providers, models = [], [], [], []
    try:
        # Small batches keep JSON responses within provider output-token limits.
        for offset in range(0, len(catalogue), 35):
            chunk = catalogue[offset:offset + 35]
            raw, provider, model = generate_text(base_prompt + json.dumps(chunk, ensure_ascii=False))
            parsed = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            if not isinstance(parsed, dict):
                raise RuntimeError("AI returned a non-object organisation plan.")
            if isinstance(parsed.get("categories"), list):
                categories.extend(str(x)[:180] for x in parsed["categories"][:80])
            if isinstance(parsed.get("moves"), list):
                moves.extend(parsed["moves"][:35])
            providers.append(provider)
            models.append(model)
    except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
        raise HTTPException(502, f"AI could not produce a valid organisation preview: {str(exc)[:250]}")
    categories = list(dict.fromkeys(categories))
    provider = ", ".join(dict.fromkeys(providers))
    model = ", ".join(dict.fromkeys(models))
    allowed = {f["id"]:f for f in files}
    clean, seen = [], set()
    for item in moves:
        if not isinstance(item,dict): continue
        try: fid=int(item.get("file_id"))
        except (TypeError,ValueError): continue
        if fid not in allowed or fid in seen: continue
        folder=str(item.get("folder") or "Review/Unsorted").strip()
        try:
            target_dir=_child(root,folder)
        except HTTPException:
            folder="Review/Unsorted"; target_dir=_child(root,folder)
        src=Path(allowed[fid]["path"]).resolve()
        if not src.is_file() or not src.is_relative_to(root): continue
        target=target_dir/src.name
        try: confidence=max(0.0,min(1.0,float(item.get("confidence",0))))
        except (TypeError,ValueError): confidence=0.0
        clean.append({"file_id":fid,"source":str(src),"folder":folder,
                      "destination":str(target),"confidence":confidence,
                      "reason":str(item.get("reason") or "")[:300],
                      "status":"conflict" if target.exists() else "ready"})
        seen.add(fid)
    for fid,f in allowed.items():
        if fid not in seen:
            src=Path(f["path"]).resolve()
            if src.is_file() and src.is_relative_to(root):
                dest=_child(root,"Review/Unsorted")/src.name
                clean.append({"file_id":fid,"source":str(src),"folder":"Review/Unsorted",
                              "destination":str(dest),"confidence":0,"reason":"AI did not classify this file",
                              "status":"conflict" if dest.exists() else "ready"})
    return {"provider":provider,"model":model,"root":str(root),"categories":categories,
            "total":len(clean),"ready":sum(x["status"]=="ready" for x in clean),"moves":clean,
            "limit_note":"Preview covers at most 500 indexed files. Select a subset or run another batch for larger libraries."}


@router.post("/api/prompt-organise/apply")
def prompt_organise_apply(payload: ApplyMoves):
    root=_root(payload.root_id); moved=[]; skipped=[]
    with connect() as db:
        for item in payload.moves:
            try: fid=int(item["file_id"]); source=Path(item["source"]).resolve(); destination=Path(item["destination"])
            except (KeyError,TypeError,ValueError): skipped.append({"item":item,"reason":"Invalid move"}); continue
            row=db.execute("SELECT path FROM files WHERE id=? AND root_id=? AND scan_status<>'missing'",(fid,payload.root_id)).fetchone()
            if not row or source != Path(row["path"]).resolve() or not source.is_file() or not source.is_relative_to(root):
                skipped.append({"file_id":fid,"reason":"Source changed or is outside the registered folder"}); continue
            try:
                rel=destination.relative_to(root).as_posix()
                safe_dest=_child(root,rel)
            except (ValueError,HTTPException):
                skipped.append({"file_id":fid,"reason":"Unsafe destination"}); continue
            if safe_dest.exists(): skipped.append({"file_id":fid,"reason":"Destination already exists"}); continue
            safe_dest.parent.mkdir(parents=True,exist_ok=True)
            try:
                shutil.move(str(source),str(safe_dest))
                db.execute("UPDATE files SET path=?,name=?,indexed_at=CURRENT_TIMESTAMP WHERE id=?",(str(safe_dest),safe_dest.name,fid))
                db.execute("INSERT INTO organisation_operations(root_id,file_id,source_path,destination_path,status) VALUES (?,?,?,?,'moved')",
                           (payload.root_id,fid,str(source),str(safe_dest)))
                moved.append({"file_id":fid,"from":str(source),"to":str(safe_dest)})
            except OSError as exc:
                skipped.append({"file_id":fid,"reason":str(exc)[:180]})
    return {"moved":moved,"skipped":skipped,"moved_count":len(moved)}


def clean_filename(name: str) -> str:
    stem=unquote(Path(name).stem).replace("+"," ").replace("_"," ")
    stem=re.sub(r"[{}\[\]()]+", " ", stem)
    stem=re.sub(r"\s+", " ", stem).strip(" .-_")
    stem=INVALID.sub(" ",stem)
    stem=re.sub(r"\s+", " ", stem).strip(" .")
    if not stem: stem="Untitled"
    if stem.split(".")[0].upper() in RESERVED: stem="_"+stem
    return stem[:180]+Path(name).suffix.lower()

@router.post("/api/bulk-rename/preview")
def bulk_rename_preview(payload: RenameRequest):
    root=_root(payload.root_id)
    files=_files(payload.root_id,payload.file_ids)
    items=[]
    for f in files:
        if f["extension"].lower()!=".pdf": continue
        source=Path(f["path"]).resolve()
        if not source.is_file() or not source.is_relative_to(root): continue
        title=(f.get("title") or "").strip(); author=(f.get("author") or "").strip()
        proposed=(re.sub(r"\s+"," ",f"{title} by {author}").strip() if title else clean_filename(f["name"]))
        if title and not author: proposed=re.sub(r"\s+"," ",title).strip()
        proposed=INVALID.sub(" ",proposed).strip(" .")[:180]+".pdf"
        target=source.with_name(proposed)
        items.append({"file_id":f["id"],"source":str(source),"current_name":source.name,
                      "proposed_name":proposed,"destination":str(target),
                      "status":"unchanged" if target==source else ("conflict" if target.exists() else "ready"),
                      "metadata_used":bool(title),"title":title,"author":author})
    return {"total":len(items),"ready":sum(x["status"]=="ready" for x in items),"items":items}


@router.post("/api/bulk-rename/apply")
def bulk_rename_apply(payload: RenameApply):
    root=_root(payload.root_id); renamed=[]; skipped=[]
    with connect() as db:
        for item in payload.items:
            try: fid=int(item["file_id"]); src=Path(item["source"]).resolve(); name=str(item["proposed_name"])
            except (KeyError,TypeError,ValueError): skipped.append({"item":item,"reason":"Invalid rename"}); continue
            row=db.execute("SELECT path,extension FROM files WHERE id=? AND root_id=?",(fid,payload.root_id)).fetchone()
            if not row or row["extension"].lower()!=".pdf" or Path(row["path"]).resolve()!=src or not src.is_file() or not src.is_relative_to(root):
                skipped.append({"file_id":fid,"reason":"PDF changed or unavailable"}); continue
            if Path(name).name!=name or not name.lower().endswith(".pdf") or INVALID.search(name):
                skipped.append({"file_id":fid,"reason":"Invalid filename"}); continue
            dst=src.with_name(name)
            if dst.exists(): skipped.append({"file_id":fid,"reason":"Filename already exists"}); continue
            src.rename(dst); db.execute("UPDATE files SET path=?,name=?,indexed_at=CURRENT_TIMESTAMP WHERE id=?",(str(dst),dst.name,fid))
            renamed.append({"file_id":fid,"from":str(src),"to":str(dst)})
    return {"renamed":renamed,"skipped":skipped,"renamed_count":len(renamed)}


def _trash_dir() -> Path:
    path=data_directory()/"quarantine"; path.mkdir(parents=True,exist_ok=True); return path


@router.post("/api/duplicates/quarantine")
def quarantine_duplicates(payload: DuplicateDelete):
    if payload.keep_file_id is not None and payload.keep_file_id in payload.file_ids:
        raise HTTPException(400,"The keep copy cannot also be deleted")
    moved=[]; skipped=[]
    with connect() as db:
        keep_row=db.execute("SELECT sha256 FROM files WHERE id=?",(payload.keep_file_id,)).fetchone()
        if not keep_row or not keep_row["sha256"]:
            raise HTTPException(400,"The selected keep file has no exact-duplicate hash.")
        rows=db.execute("SELECT f.id,f.path,f.sha256,r.path AS root_path FROM files f JOIN roots r ON r.id=f.root_id WHERE f.id IN ("+",".join("?" for _ in payload.file_ids)+")",payload.file_ids).fetchall()
        if any(row["sha256"] != keep_row["sha256"] for row in rows):
            raise HTTPException(400,"Only files with the same SHA-256 hash can be quarantined together.")
        for row in rows:
            if row["id"]==payload.keep_file_id: continue
            src=Path(row["path"]).resolve(); root=Path(row["root_path"]).resolve()
            if not src.is_file() or not src.is_relative_to(root):
                skipped.append({"file_id":row["id"],"reason":"File unavailable or outside registered root"}); continue
            token=uuid.uuid4().hex; dest=_trash_dir()/token
            try:
                shutil.move(str(src),str(dest))
                manifest={"file_id":row["id"],"original_path":str(src),"quarantine_path":str(dest),"sha256":row["sha256"]}
                (dest.with_suffix(".json")).write_text(json.dumps(manifest),encoding="utf-8")
                db.execute("UPDATE files SET scan_status='missing',error='Moved to LibraryAI quarantine' WHERE id=?",(row["id"],))
                moved.append({"file_id":row["id"],"original_path":str(src),"quarantine_id":token})
            except OSError as exc: skipped.append({"file_id":row["id"],"reason":str(exc)[:180]})
    return {"quarantined":moved,"skipped":skipped,"count":len(moved),
            "message":"Files were moved to LibraryAI quarantine, not permanently deleted. Use Restore quarantined files to undo."}


@router.get("/api/duplicates/quarantine")
def list_quarantine():
    folder=_trash_dir(); items=[]
    for manifest_path in folder.glob("*.json"):
        try: items.append(json.loads(manifest_path.read_text(encoding="utf-8")))
        except (OSError,ValueError): pass
    return items


@router.post("/api/duplicates/quarantine/{token}/restore")
def restore_quarantined(token: str):
    if not re.fullmatch(r"[0-9a-f]{32}",token): raise HTTPException(400,"Invalid quarantine ID")
    folder=_trash_dir(); manifest_path=folder/(token+".json")
    if not manifest_path.is_file(): raise HTTPException(404,"Quarantined file not found")
    manifest=json.loads(manifest_path.read_text(encoding="utf-8")); src=Path(manifest["quarantine_path"]); dst=Path(manifest["original_path"])
    if not src.is_file(): raise HTTPException(404,"Quarantined content is missing")
    if dst.exists(): raise HTTPException(409,"Original path is occupied; move the conflicting file before restoring")
    dst.parent.mkdir(parents=True,exist_ok=True); shutil.move(str(src),str(dst))
    with connect() as db: db.execute("UPDATE files SET scan_status='indexed',error=NULL,path=?,name=? WHERE id=?",(str(dst),dst.name,manifest["file_id"]))
    manifest_path.unlink(missing_ok=True)
    return {"restored":True,"path":str(dst)}
