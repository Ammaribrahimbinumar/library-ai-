# First-run setup

## Recommended installation

1. Download the latest published installer from the [GitHub releases page](https://github.com/Ammaribrahimbinumar/library-ai-/releases). The v0.1.3 installer includes the Windows install-time AI setup helper and the branded application icon.
2. During Windows setup, leave **Download and install the local AI engine and model now** selected if you want AI ready before the installer finishes. The helper downloads the official local Ollama runtime and Qwen2.5-VL 3B model (about 3.2 GB); allow roughly 8 GB free and keep internet connected. You can uncheck this option and let the app set up AI on first launch instead.
3. On macOS and Linux, the local AI runtime/model is currently downloaded automatically on first launch; installer-time AI setup is not yet integrated into the DMG/DEB installation flow.
4. Launch LibraryAI from the Start Menu (Windows), Applications (macOS) or app launcher (Linux). The desktop program starts a local-only server and opens `http://127.0.0.1:8000` in your default browser. Keep LibraryAI running while using it.
5. If AI setup was skipped or interrupted, use the dashboard's AI panel to retry.

## Run from source (developers)

**Windows PowerShell**
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run_libraryai.py
```

**macOS / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run_libraryai.py
```

## AI privacy and offline use

- The managed Ollama runtime and model are stored in the per-user application-data directory.
- AI prompts, document text and images are sent to the local Ollama service on this computer, not a cloud AI API.
- The one-time runtime/model download requires internet. Windows can perform it during installation; macOS/Linux currently do it on first launch. After setup, local inference works offline.
- Existing compatible local Ollama installations may be reused. The app checks the local service and model status.
- Model speed depends on available RAM/VRAM and GPU drivers. Large models may use system RAM when GPU memory is insufficient.
- Check `/api/ai/setup` and `/api/ai/ollama` for diagnostics.

## Add your libraries

1. Use **Set up your library with AI** and describe the drives and collections you want, for example: keep personal study material separate from a family member's external drive.
2. The assistant discovers candidate folders, asks clarifying questions when needed and proposes collection names and roots.
3. Review the proposed selections and apply them. Applying registers folders and starts read-only catalogue scans; it does not move, rename or delete source files.
4. Alternatively, create a collection manually, then register one or more existing folders under it. If a new collection does not appear in the selector, click **Refresh collections**; newly created collections are selected automatically.
5. Wait for scans to complete. Reconnect external drives at their original paths before rescanning. A changed drive identity requires explicit verification.

The conversational folder discovery is intentionally bounded and does not recursively enumerate every directory on every drive. It skips system/hidden folders and cannot access paths denied by the operating system.

## OCR and optional native tools

- PDF and image OCR require Tesseract plus the language data you need: `eng`, `urd`, and/or `ara`. Set `LIBRARYAI_TESSERACT_CMD` if Tesseract is not on PATH.
- Audio/video metadata uses FFprobe (provided by FFmpeg).
- RAR/7z archive listing and some package metadata readers need optional Python packages or system tools listed in `requirements-optional.txt` and the README.
- ClamAV scanning is optional and user-triggered. It is not automatically installed or used.

## Data locations

- Source-run database: `data/libraryai.db`.
- Packaged builds use the OS per-user application-data folder.
- Set `LIBRARYAI_DATA_DIR` to override the database/data directory.
- The server binds to `127.0.0.1` by default.

## Safety and backups

- Scanning and indexing are read-only.
- Organisation previews moves first, never overwrites, and records operations for undo.
- Directory deletion only removes empty directories.
- Duplicate and similarity results are review-only; no duplicate files are automatically deleted.
- LibraryAI does not execute installers/scripts or mount disk images.
- Back up the catalogue before major organisation work. Off-device scheduled backups require the destination drive to be connected at the scheduled time.


## Gemini Cloud AI (upcoming v0.1.4 source build)

The published v0.1.3 installer does not yet include Gemini support. Once you install a v0.1.4-or-later build:

1. Create an API key at [Google AI Studio](https://aistudio.google.com/apikey).
2. Open **AI Provider Settings** in the LibraryAI dashboard.
3. Choose **Gemini Cloud** or **Hybrid**, paste the key, and save.
4. Select **Test Gemini connection** before analysing files.

Cloud mode sends only the selected file's extracted text or image after an explicit confirmation. Hybrid tries Gemini first and uses local Ollama if Gemini is unavailable. Local mode remains the default. Your Gemini API key is stored locally (Windows DPAPI protection; user-only file permissions where supported on macOS/Linux). Gemini API use is billed/limited separately from a Google AI Pro subscription.
