from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import database_path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS collections (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 name TEXT NOT NULL UNIQUE,
 description TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS roots (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
 path TEXT NOT NULL,
 label TEXT NOT NULL DEFAULT '',
 is_available INTEGER NOT NULL DEFAULT 0,
 last_seen_at TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(collection_id, path)
);
CREATE TABLE IF NOT EXISTS files (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
 path TEXT NOT NULL UNIQUE,
 name TEXT NOT NULL,
 extension TEXT NOT NULL DEFAULT '',
 size_bytes INTEGER NOT NULL DEFAULT 0,
 modified_at REAL,
 sha256 TEXT,
 category TEXT NOT NULL DEFAULT 'unknown',
 scan_status TEXT NOT NULL DEFAULT 'indexed',
 error TEXT,
 indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 last_seen_job_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_files_sha256 ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_files_category ON files(category);
CREATE INDEX IF NOT EXISTS idx_files_name ON files(name);
CREATE TABLE IF NOT EXISTS document_metadata (
 file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
 title TEXT NOT NULL DEFAULT '',
 author TEXT NOT NULL DEFAULT '',
 subject TEXT NOT NULL DEFAULT '',
 keywords TEXT NOT NULL DEFAULT '',
 page_count INTEGER,
 language_hint TEXT NOT NULL DEFAULT 'unknown',
 extracted_text TEXT NOT NULL DEFAULT '',
 analyzed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 analysis_status TEXT NOT NULL DEFAULT 'complete',
 error TEXT,
 ocr_text TEXT NOT NULL DEFAULT '',
 ocr_status TEXT NOT NULL DEFAULT 'not_run',
 ocr_languages TEXT NOT NULL DEFAULT '',
 ocr_analyzed_at TEXT,
 ocr_error TEXT
);
CREATE TABLE IF NOT EXISTS platform_metadata (
 file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
 metadata_json TEXT NOT NULL,
 inspected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 inspection_status TEXT NOT NULL DEFAULT 'complete',
 error TEXT
);
CREATE TABLE IF NOT EXISTS archive_metadata (
 file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
 metadata_json TEXT NOT NULL,
 inspected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 inspection_status TEXT NOT NULL DEFAULT 'complete',
 error TEXT
);
CREATE TABLE IF NOT EXISTS image_metadata (
 file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
 width INTEGER NOT NULL DEFAULT 0,
 height INTEGER NOT NULL DEFAULT 0,
 image_format TEXT NOT NULL DEFAULT '',
 perceptual_hash TEXT NOT NULL DEFAULT '',
 inspected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 inspection_status TEXT NOT NULL DEFAULT 'complete',
 error TEXT
);
CREATE INDEX IF NOT EXISTS idx_image_metadata_hash ON image_metadata(perceptual_hash);
CREATE TABLE IF NOT EXISTS media_metadata (
 file_id INTEGER PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
 metadata_json TEXT NOT NULL,
 inspected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 inspection_status TEXT NOT NULL DEFAULT 'complete',
 error TEXT
);
CREATE TABLE IF NOT EXISTS ai_identifications (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
 model TEXT NOT NULL,
 result_json TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_ai_identifications_file ON ai_identifications(file_id);
CREATE TABLE IF NOT EXISTS organisation_operations (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
 file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
 source_path TEXT NOT NULL,
 destination_path TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'moved',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 undone_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_org_ops_root ON organisation_operations(root_id,created_at);
CREATE TABLE IF NOT EXISTS scan_jobs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'queued',
 files_seen INTEGER NOT NULL DEFAULT 0,
 errors INTEGER NOT NULL DEFAULT 0,
 started_at TEXT,
 finished_at TEXT,
 message TEXT NOT NULL DEFAULT '',
 cancel_requested INTEGER NOT NULL DEFAULT 0
);
"""


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    db_path = path or database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def initialize_database() -> None:
    with connect() as connection:
        connection.executescript(SCHEMA)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(document_metadata)")}
        migrations = {
            "ocr_text": "TEXT NOT NULL DEFAULT ''",
            "ocr_status": "TEXT NOT NULL DEFAULT 'not_run'",
            "ocr_languages": "TEXT NOT NULL DEFAULT ''",
            "ocr_analyzed_at": "TEXT",
            "ocr_error": "TEXT",
        }
        for name, definition in migrations.items():
            if name not in columns:
                connection.execute(f"ALTER TABLE document_metadata ADD COLUMN {name} {definition}")
        file_columns = {row["name"] for row in connection.execute("PRAGMA table_info(files)")}
        if "last_seen_job_id" not in file_columns:
            connection.execute("ALTER TABLE files ADD COLUMN last_seen_job_id INTEGER")
        job_columns = {row["name"] for row in connection.execute("PRAGMA table_info(scan_jobs)")}
        if "cancel_requested" not in job_columns:
            connection.execute("ALTER TABLE scan_jobs ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0")
