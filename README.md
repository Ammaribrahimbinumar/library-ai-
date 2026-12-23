# LibraryAI

A free, local-first digital library and multi-drive asset organiser for Windows.

## What it will do

- Catalogue books, PDFs, Urdu/Arabic documents, media, electronics projects, software, games, archives and OS images across multiple drives.
- Search indexed filenames, paths, extracted PDF text and saved OCR text.
- Detect exact duplicates using SHA-256 without deleting anything.
- Keep separate collections for personal and family libraries.
- Read scanned PDFs with local Tesseract OCR (English, Urdu and Arabic).
- Add optional local Ollama AI enrichment in a later milestone.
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

## Local OCR setup (optional)

LibraryAI's OCR feature uses the free Tesseract engine; installing the Python packages alone is not enough.

1. Install Tesseract OCR for Windows.
2. During installation, include the English (`eng`), Urdu (`urd`) and Arabic (`ara`) language data you need.
3. Ensure the Tesseract installation folder is on your Windows PATH. Alternatively, set `LIBRARYAI_TESSERACT_CMD` to the full path of `tesseract.exe`.
4. Restart the LibraryAI server.
5. Check `http://127.0.0.1:8000/api/ocr/status` to see which languages are available.

In File Explorer, use **Run OCR** on a PDF. You can choose one or more languages and process every page in the PDF. There is no fixed page-count or PDF-size cap. Large documents can take a long time and require substantial disk space for the saved text; OCR processes one page at a time. OCR results are stored in LibraryAI's local database; the source PDF is never modified.

## Local AI with Ollama (optional)

LibraryAI can use a locally running Ollama model to suggest document titles, authors, publishers, editions, languages and categories.

1. Install and start Ollama for Windows.
2. Download a model that fits your computer's memory, for example with `ollama pull qwen2.5:3b`.
3. Keep Ollama running.
4. Open `http://127.0.0.1:8000/api/ai/ollama` to check the connection and installed models.
5. In File Explorer, first extract PDF text or run OCR, then choose **AI Identify**.

You can set `LIBRARYAI_OLLAMA_MODEL` to choose a default model and `LIBRARYAI_OLLAMA_URL` to change the local Ollama address. For image understanding, install a vision-capable model such as `qwen2.5vl:3b`; a text-only model cannot analyse covers or circuit images. File Explorer offers **AI Identify** for PDFs and **AI Identify Image** for supported image files. AI suggestions are stored separately and never automatically overwrite metadata, rename files or move files. A confidence score is provided, but suggestions still need human review.

## Configuration

- `LIBRARYAI_DATA_DIR`: optional database directory.
- `LIBRARYAI_HOST`: defaults to `127.0.0.1`.
- `LIBRARYAI_PORT`: defaults to `8000`.

See [ROADMAP.md](ROADMAP.md) and [docs/SAFETY.md](docs/SAFETY.md).

## Status

Initial foundation: dashboard, SQLite schema, collection/root registration, read-only scanner and duplicate reporting. Local OCR and full-text PDF search are implemented; local AI and reversible file organisation are planned milestones.

## License

MIT. See [LICENSE](LICENSE).
