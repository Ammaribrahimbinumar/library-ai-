from pathlib import Path
import hashlib

from libraryai import scanner
from libraryai.db import SCHEMA, connect


def test_classify_file():
    assert scanner.classify_file(Path("a-book.PDF")) == "books_documents"
    assert scanner.classify_file(Path("Windows.iso")) == "operating_system_images"
    assert scanner.classify_file(Path("setup.exe")) == "software_games"
    assert scanner.classify_file(Path("mystery")) == "unknown"


def test_sha256_file(tmp_path):
    sample = tmp_path / "sample.txt"
    sample.write_text("LibraryAI", encoding="utf-8")
    assert scanner.sha256_file(sample) == hashlib.sha256(b"LibraryAI").hexdigest()


def test_scan_is_read_only_and_indexes_files(tmp_path, monkeypatch):
    root = tmp_path / "drive"
    root.mkdir()
    source = root / "notes.txt"
    source.write_text("Do not modify me", encoding="utf-8")
    db_path = tmp_path / "libraryai.db"

    monkeypatch.setattr(scanner, "connect", lambda: connect(db_path))
    with connect(db_path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO collections(name) VALUES (?)", ("Test collection",))
        db.execute("INSERT INTO roots(collection_id,path,label) VALUES (1,?,?)", (str(root), "Test drive"))

    result = scanner.scan_root(1)
    assert result["files_seen"] == 1
    assert result["errors"] == 0
    assert source.read_text(encoding="utf-8") == "Do not modify me"
    with connect(db_path) as db:
        row = db.execute("SELECT name,category,sha256 FROM files").fetchone()
        assert row["name"] == "notes.txt"
        assert row["category"] == "books_documents"
        assert row["sha256"] == hashlib.sha256(b"Do not modify me").hexdigest()
