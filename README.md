# LibraryAI

A free, local-first digital library and multi-drive asset organiser for Windows.

## What it will do

- Catalogue books, PDFs, Urdu/Arabic documents, media, electronics projects, software, games, archives and OS images across multiple drives.
- Detect exact duplicates using SHA-256 without deleting anything.
- Keep separate collections for personal and family libraries.
- Add OCR and optional local Ollama AI enrichment in later milestones.
- Provide searchable inventory, storage analytics and a safe activity journal.

## Safety principles

The first release is read-only: it inventories and hashes files, but never renames, moves, deletes, extracts or executes them. Uncertain AI identification will be marked for review rather than guessed. Keep backups before enabling any future organisation tools.

## Windows quick start

Requires Python 3.11+.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn libraryai.main:app --reload
```

Open http://127.0.0.1:8000. The server binds to localhost only. Local data is stored in `data/libraryai.db`.

## Configuration

- `LIBRARYAI_DATA_DIR`: optional database directory.
- `LIBRARYAI_HOST`: defaults to `127.0.0.1`.
- `LIBRARYAI_PORT`: defaults to `8000`.

See [ROADMAP.md](ROADMAP.md) and [docs/SAFETY.md](docs/SAFETY.md).

## Status

Initial foundation: dashboard, SQLite schema, collection/root registration, read-only scanner and duplicate reporting. OCR, local AI and reversible file organisation are planned milestones.

## License

MIT. See [LICENSE](LICENSE).
