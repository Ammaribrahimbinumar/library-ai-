# First-run setup

## Windows

1. Install Python 3.11 or newer.
2. Double-click `start_libraryai.bat`. It creates a virtual environment and installs the required Python packages.
3. The launcher opens `http://127.0.0.1:8000` in your browser. Keep the terminal window open while using LibraryAI.

## macOS and Linux

1. Install Python 3.11 or newer.
2. From the repository folder, run:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python run_libraryai.py
```

3. The launcher opens `http://127.0.0.1:8000` in your browser. Keep the terminal window open.

## First use

1. Create separate collections for each owner's library (for example, personal and family).
2. Register one folder or drive at a time. Registration does not scan it.
3. Check drive availability and refresh drive identities before indexing important external drives.
4. Start a background scan. Wait for it to finish before disconnecting the drive.
5. Run PDF information extraction or OCR only when needed. OCR requires Tesseract plus the language packs you select.
6. Run local AI only after installing Ollama and a compatible local model.
7. Create a database backup before large organisation operations. Review the organisation preview and use undo if needed.

## Data and safety

- Source runs store data in `data/libraryai.db`.
- Packaged builds use the standard per-user application-data folder for Windows, macOS or Linux.
- `LIBRARYAI_DATA_DIR` overrides the data location.
- The server binds to `127.0.0.1` by default and is intended for local use.
- Do not register the same physical drive under unrelated collection roots unless duplicate catalogue entries are intentional.
- Never point LibraryAI at system folders or drives containing files you do not want indexed.
- Scanning is read-only. Duplicate detection never deletes files. Organiser moves are previewed and journalled for undo.
