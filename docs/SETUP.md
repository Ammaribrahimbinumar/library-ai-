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

## Built-in local AI (automatic setup)

LibraryAI automatically checks for a compatible local Ollama engine on first launch. If one is not available, it downloads an official platform runtime into LibraryAI's per-user application-data folder, starts it locally, and downloads the Qwen2.5-VL 3B vision-language model (about 3.2 GB). The same model handles text and images, including book covers and circuit diagrams.

- Internet is required for the one-time runtime and model download. After setup, AI runs locally and works offline.
- The AI setup panel shows download progress and lets you retry if setup is interrupted.
- Existing compatible Ollama installations are reused. Older versions are left untouched; LibraryAI uses its own managed runtime on a separate local port.
- When LibraryAI manages the runtime, model files are stored in LibraryAI's application-data directory. If an existing Ollama service is reused, its configured model directory is used instead. Ensure several GB of free disk space.
- AI prompts, document text and images are sent only to the local Ollama service on your computer, not to a cloud AI API.
- Runtime packages are obtained from official Ollama GitHub releases and checked against the published SHA-256 digest where available.

Model speed depends on available RAM/VRAM and GPU drivers. A smaller GPU may offload only part of the model to system RAM.

## First use

1. Create separate collections for each owner's library (for example, personal and family).
2. Register one folder or drive at a time. Registration does not scan it.
3. Check drive availability and refresh drive identities before indexing important external drives. If a drive identity changes, LibraryAI blocks scanning until you physically verify the device and explicitly acknowledge it.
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
