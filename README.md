# LibraryAI

## Download latest release (v0.1.5)

> **v0.1.5:** adds prompt-defined organisation, Local/Gemini/Hybrid selection in the library setup assistant, bulk PDF filename cleanup, and safe duplicate quarantine with restore. Platform installers are published after GitHub Actions finishes building and uploading them.

The latest release is available. Choose your platform below.

| Platform | Installer | Portable package |
|---|---|---|
| **Windows 10/11 (64-bit)** | [Download Windows Setup](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-Windows-Setup.exe) | [Download Windows Portable ZIP](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-Windows-Portable.zip) |
| **macOS** | [Download macOS DMG](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-macOS.dmg) | [Download macOS Portable ZIP](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-macOS-Portable.zip) |
| **Debian / Ubuntu Linux** | [Download Linux DEB](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-Linux.deb) | [Download Linux Portable TAR.GZ](https://github.com/Ammaribrahimbinumar/library-ai-/releases/latest/download/LibraryAI-Linux-Portable.tar.gz) |

[Browse all releases and release notes](https://github.com/Ammaribrahimbinumar/library-ai-/releases)

> **Release notes:** v0.1.3 includes the Windows install-time AI setup and branded application icon. Windows setup is unsigned; macOS is unsigned and not notarised. On Windows, the setup installer can download and install the local AI engine/model during installation (about 3.2 GB model; allow roughly 8 GB free and keep internet connected). This step is selected by default and can be skipped. On macOS/Linux, the local AI setup currently runs automatically on first launch. Once downloaded, local AI works offline. Read [installation notes](docs/INSTALLERS.md) and [first-run setup](docs/SETUP.md).

---

A free, local-first digital library and multi-drive asset organiser for Windows, macOS and Linux.

## Features

- Catalogue books, PDFs, Urdu/Arabic documents, media, electronics projects, software, games, archives and OS images across multiple drives.
- Search indexed filenames, paths, extracted PDF text and saved OCR text.
- Detect exact duplicates using SHA-256, review every copy's full location and suggested keep copy, and quarantine selected or automatically selected extra copies. Quarantined files can be restored; similar-but-not-identical files are never included in automatic cleanup.
- Create directories safely inside registered roots, and delete empty directories only.
- Preview and build complete or custom folder structures for books, study resources, electronics, software, media and operating-system images.
- Preview and apply a conservative category-based file organisation plan, with a local operation journal and per-file undo.
- Keep separate collections for personal and family libraries; the conversational setup assistant discovers candidate folders/drives, asks clarifying questions, proposes collection names and registers selected folders. It uses the selected Local AI, Gemini or Hybrid provider.
- Describe a custom folder taxonomy in plain language and preview AI-proposed file placements for up to 500 indexed files per batch; selectively approve moves, with path validation and no overwrite.
- Batch-clean PDF filenames by replacing plus signs, underscores, URL-encoded spaces and unwanted punctuation. Use existing PDF title/author metadata when available, preview every proposed name and approve selected changes.
- Read scanned PDFs and extract diagram labels from images with local Tesseract OCR (English, Urdu and Arabic), preserving word boxes and line layout for searching.
- Inspect audio/video duration, codecs, resolution, audio streams and embedded tags using optional FFprobe.
- List ZIP, TAR, RAR and 7z archive contents without extracting files.
- Recognise Windows, macOS and Linux installers, executable signatures and operating-system disk images.
- Read package identity/version metadata from Debian packages, MSIX/APPX manifests, Java archives and macOS XAR PKGs; inspect APK manifests (text or binary XML), UDF volume labels, DMG UDIF metadata, Windows PE resources, ELF/Mach-O architectures and Snap metadata when optional tools are installed.
- Identify books from PDF metadata and opening pages using local Ollama; stop early when title and author are confidently recognised. Combine OCR labels with vision-model circuit analysis when available.
- Provide storage analytics by drive/category/extension, largest-file reports, a review queue and an audit log.
- Compare extracted document text to find same-content and near-duplicate books across differently named PDFs.
- Batch-index rotation- and centre-crop-aware image fingerprints, find visually similar image groups, and compare saved AI circuit descriptions for semantic circuit matches.
- Compare inspected audio/video duration and stream metadata to surface possible media duplicates for review.
- Record Windows volume serials, macOS volume/media UUIDs and Linux volume UUIDs/disk serials where available (with OS device-ID fallback), track capacity and flag changed identities without silently remapping drives.
- Run static executable/script risk triage without executing files, with optional user-triggered local ClamAV scanning (no auto-quarantine or deletion).
- Export the catalogue, create consistent local SQLite backups, schedule integrity-checked backups to a different registered volume, and restore local/off-drive backups with a pre-restore safety copy.
- Use a first-run setup status endpoint and native desktop builds: Windows `LibraryAI.exe`, macOS `LibraryAI.app`, and Linux `LibraryAI` executable.
- Build and package all three desktop platforms in GitHub Actions, with portable ZIP/TAR.GZ assets plus Windows installer, macOS DMG and Linux DEB packages on tagged releases.

## Prompt-driven library setup

Describe your drives and libraries in the **Set up your library with AI** panel. The local model discovers likely user folders and mounted data drives, asks questions when ownership or folder selection is ambiguous, and proposes collection names and folder choices. Review the selections and apply them to register folders and start read-only scans. Manual registration remains available. The assistant does not recursively inspect drives to build its suggestions and cannot access folders that your operating system denies.

## Cross-platform software and OS identification

The **Identify OS / software** action recognises common formats across all three desktop platforms:

| Platform | Formats and examples |
|---|---|
| Windows | EXE, DLL, SYS, MSI, MSIX, APPX, CAB, WIM, ESD and ISO |
| macOS | DMG, PKG, Mach-O binaries and APP bundle metadata (Info.plist) |
| Linux | DEB, RPM, AppImage, Flatpak, Snap, ELF binaries and Linux ISO labels |
| Shared / virtual media | ISO, IMG, VHD and VHDX |

LibraryAI reads file signatures and embedded metadata only. It does not launch executables, install packages, mount disk images or modify source files. It can read Debian package control fields, detect PE/ELF/Mach-O formats and architectures, inspect Apple disk-image/package signatures, and read Windows PE version resources when the optional `pefile` package is installed. RPM header reading requires optional `rpmfile`. Some installer formats expose little or no metadata without platform-specific tools; those are identified by format and marked as incomplete rather than guessed. ISO inspection recognises ISO 9660 and UDF volume descriptors; it does not mount images or enumerate their file trees.

Optional metadata readers and archive support:

```bash
python -m pip install -r requirements-optional.txt
```

For deeper installer metadata, optionally install `msiinfo` from `msitools` and `unsquashfs` from `squashfs-tools` on supported systems. LibraryAI reads package metadata only; it never installs or executes the package. Some formats still expose only partial metadata.

macOS `.app` bundle metadata can be read from its `Contents/Info.plist` without launching the app. The bundle must be inside a registered library root.

### Run the core app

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

## Native desktop applications

Each release also includes an **AI-Included Offline** package for Windows, macOS and Linux. These larger portable packages bundle the Ollama runtime and Qwen2.5-VL 3B model, so the AI engine/model do not need to be downloaded during setup or first launch. GitHub's per-file size limit means these archives are published as numbered parts; download all parts and use the platform join script supplied with the release before extracting. The first launch copies the bundled AI files into the user's writable application-data folder. Standard downloads remain available as smaller alternatives. See [offline installer instructions](docs/INSTALLERS.md).

LibraryAI can be built as a native desktop executable bundle:

- **Windows:** `dist/LibraryAI/LibraryAI.exe` (keep the complete folder).
- **macOS:** `dist/LibraryAI.app` (native application bundle).
- **Linux:** `dist/LibraryAI/LibraryAI` (keep the complete folder).

Use `build_windows.bat` on Windows, `sh build_macos.sh` on macOS, or `sh build_linux.sh` on Linux. Prebuilt CI artifacts are available from GitHub Actions. Tag a release with a new version such as `v0.2.0` to generate downloadable platform packages attached to a GitHub Release. See [Native desktop build instructions](docs/PLATFORM_BUILDS.md).

Tagged releases also produce an unsigned Windows setup installer, macOS DMG, and Linux DEB package. Stable direct-download links are listed at the top of this README. Windows code signing, macOS Developer ID signing/notarisation, Linux AppImage/RPM packages and additional CPU architecture variants remain future work. See [installer details](docs/INSTALLERS.md).

## Safety principles

Scanning and indexing remain read-only. The directory manager can create folders and remove empty folders only; it will not recursively delete files. Folder-structure creation is previewable and preserves existing folders. Duplicate recommendations are heuristic only: LibraryAI never deletes duplicate files. It does not execute installers or scripts, mount disk images, or extract archives. Uncertain AI identification is marked for review rather than guessed. The organiser moves files only within the same registered root, never overwrites an existing destination, previews planned moves first, and records each move for an undo attempt. Undo refuses to overwrite a file that has appeared at the original location.

## Windows quick start

Requires Python 3.11+.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python run_libraryai.py
```

LibraryAI opens http://127.0.0.1:8000 automatically. The server binds to localhost only. When run from source, data is stored in `data/libraryai.db`. Packaged builds use the OS per-user application-data folder. Set `LIBRARYAI_DATA_DIR` to override either location.

## Local OCR setup (optional)

LibraryAI's OCR feature uses the free Tesseract engine; installing the Python packages alone is not enough.

1. Install Tesseract OCR for Windows.
2. During installation, include the English (`eng`), Urdu (`urd`) and Arabic (`ara`) language data you need.
3. Ensure the Tesseract installation folder is on your Windows PATH. Alternatively, set `LIBRARYAI_TESSERACT_CMD` to the full path of `tesseract.exe`.
4. Restart the LibraryAI server.
5. Check `http://127.0.0.1:8000/api/ocr/status` to see which languages are available.

For normal book cataloguing, use **Identify Book (quick)**. It checks embedded PDF metadata first, then reads selectable text or OCRs the opening pages in small batches. It stops when title and author are identified with sufficient confidence, or after checking the first 12 pages and flags uncertain results for review. It does not OCR the entire book. Use **Full OCR** only when you genuinely need searchable text from the complete PDF. You can choose one or more languages and process every page in the PDF. There is no fixed page-count or PDF-size cap. Large documents can take a long time and require substantial disk space for the saved text; OCR processes one page at a time. OCR results are stored in LibraryAI's local database; the source PDF is never modified.

## Archive inspection

Use **Inspect archive (no extraction)** in File Explorer to list archive members, file sizes, folders and suspicious path-traversal names. ZIP and TAR formats work with Python's standard library. For 7z, install the optional package with `pip install py7zr`; for RAR, install `pip install rarfile` and a compatible unrar backend. LibraryAI only reads the archive directory listing; it never extracts or executes archive contents.

## Audio and video metadata (optional)

LibraryAI can inspect audio and video files without changing them. Install the free FFmpeg package for Windows (which includes `ffprobe.exe`), add its `bin` folder to PATH, and restart LibraryAI. The File Explorer **Inspect media** action reads container and stream metadata and saves it locally. LibraryAI does not transcode, play, extract or modify media. If FFprobe is not installed, the rest of the catalogue continues to work.


## Visual intelligence and circuit-diagram recognition

File Explorer can generate local, in-memory image thumbnails and inspect supported images (JPEG, PNG, WebP, BMP and TIFF). Inspection records dimensions, format and a 64-bit perceptual fingerprint in the local database. LibraryAI can compare fingerprints to find visually similar images and near-duplicate diagrams across all inspected registered roots. A smaller Hamming distance means a closer visual match; similarity is a review aid, not proof that two images are identical. Exact duplicates remain detected separately by SHA-256. Similar-image matching only includes images that have been inspected at least once.

Use **Inspect image / find similar** to create the fingerprint and compare it with the existing inspected catalogue. Use **Identify circuit / image with AI** to ask a local vision-capable Ollama model to analyse the image. For circuit diagrams and schematics, the model is specifically prompted to identify:

- What the circuit is intended to do and its likely circuit type.
- A concise descriptive circuit name suitable for a filename.
- Major visible components and any readable component labels/values.
- Apparent input/output and a high-level explanation of operation.
- A suggested filename and electronics category.

Examples of possible labels include regulated power supply, battery charger, amplifier, inverter, motor controller, sensor interface, LED driver, temperature controller, Arduino/ESP32 project and solar tracker. These are examples, not guaranteed classifications: the model must use the actual diagram as evidence and flag unclear or incomplete images instead of inventing components or circuit purpose.

The AI analysis is optional and runs locally through Ollama. Use a vision-capable model such as `qwen2.5vl:3b` (or another compatible vision model); text-only models cannot inspect image contents. Perceptual hashing and thumbnails do not require Ollama. Source images are never changed, renamed or deleted by these features. AI filenames and circuit descriptions are suggestions only and are not automatically applied.

## Built-in local AI

LibraryAI manages its local Ollama runtime and downloads the Qwen2.5-VL 3B vision-language model on first launch. No cloud API key or subscription is required. The AI setup panel reports progress and supports retry. Allow internet access and roughly 8 GB free during initial setup. After the one-time download, AI processing is local and works offline. Existing compatible local Ollama installations may be reused. You can check readiness at `/api/ai/setup`. AI outputs remain suggestions and never silently rename, move or overwrite files. See [first-run setup](docs/SETUP.md).

## Configuration

- `LIBRARYAI_DATA_DIR`: optional database directory.
- `LIBRARYAI_HOST`: defaults to `127.0.0.1`.
- `LIBRARYAI_PORT`: defaults to `8000`.

See [ROADMAP.md](ROADMAP.md) and [docs/SAFETY.md](docs/SAFETY.md).

## Status

The v0.1.3 release is published. The repository includes a nine-environment test matrix (Windows, macOS and Linux; Python 3.11, 3.12 and 3.13), plus frozen-app smoke tests. Passing CI validates automated tests and packaged startup, not every user's external-drive, OCR language-pack or optional native-tool setup.

Implemented foundation: dashboard, SQLite schema, collection/root registration, read-only scanner, duplicate reporting, PDF extraction, full-document OCR, local Ollama text/image identification, perceptual image matching and circuit-diagram analysis. Quick book identification checks metadata and opening pages, stopping early when confidence is sufficient.

## License

No license has been selected yet. The repository owner should choose and add a license before redistributing LibraryAI.


## Background scanning and drive status

Scanning a registered folder now runs in a background worker, so the dashboard remains responsive. The scan panel reports the job state, files indexed and errors, and provides pause, resume and cancel controls. Scan jobs are available through:

- `POST /api/roots/{root_id}/scan` — start a background scan; returns a job ID.
- `GET /api/scans/{job_id}` — read live job status and counters.
- `POST /api/scans/{job_id}/pause`, `/resume`, and `/cancel` — control an active job.
- `GET /api/drives` — check registered folder and drive availability.

The scanner reuses an existing SHA-256 hash when file size and modification time are unchanged. After a scan completes successfully, files not seen in that scan are marked `missing`; cancelled scans do not mark unseen files as missing. Progress is committed in batches so it can be read while scanning. A disconnected drive is reported unavailable and can be detected as available again when its registered path returns.

Pause and cancellation are cooperative: a file currently being hashed may finish before the requested action takes effect. This is still an inventory-only scanner; it does not delete or move missing files.


## Smart AI-assisted organisation

The organisation preview now combines available PDF metadata, extracted text, OCR text, language hints and the latest saved local-Ollama identification suggestion. It can suggest subject-oriented destinations for Islamic material, electronics resources, study documents, Urdu/Arabic/English books, Quran recitations, lectures, documentaries and movies, while keeping uncertain files in review or unsorted folders.

The preview also displays a descriptive filename suggestion when reliable title/author metadata exists. **Suggested filenames are not applied**: organisation moves files using their current names, so this feature cannot silently rename a file. Existing destination files are never overwritten, and completed moves remain individually undoable. Language detection from Arabic-script text alone is ambiguous between Urdu and Arabic, so such files are placed in a review folder unless metadata provides a clearer language hint.

All classification runs locally from information already stored in LibraryAI. No external AI service or paid API is required. Ollama suggestions are used only when they have already been generated and saved for a file.


## Advanced intelligence, backups and maintenance

The **Advanced intelligence & maintenance** dashboard includes:
- Storage analytics by registered root, category and extension, plus the 100 largest indexed files.
- Document fingerprints and near-duplicate book/document comparison. This uses text already extracted or OCRed into the database; it does not reopen PDFs or run OCR. Similarity results are review-only and can include different editions or translations.
- Batch image fingerprinting and visual similarity groups. These use original, rotated and centre-cropped perceptual hashes; they improve matching but may still produce false matches.
- A review queue for missing files, scan errors, unknown categories and PDF/OCR metadata issues.
- Static security triage for executable/script/installer extensions, macro-enabled Office files and misleading double extensions, plus optional user-triggered local ClamAV scans.
- Best-effort drive identity and capacity checks. A changed OS device identifier is flagged; the app does not silently remap a drive.
- JSON catalogue export, consistent SQLite database backups in `data/backups/`, and an audit log.

See [advanced feature documentation](docs/ADVANCED_FEATURES.md) and [first-run setup](docs/SETUP.md).

### Windows launch and build

Double-click `start_libraryai.bat` to create/use the local virtual environment, install requirements and launch LibraryAI. To create a PyInstaller onedir build, run `build_windows.bat`. Tagged GitHub releases additionally produce a Windows setup installer, macOS DMG and Linux DEB package. See [native build instructions](docs/PLATFORM_BUILDS.md) and [installer details](docs/INSTALLERS.md).


## Latest development additions

- Organisation preview now includes evidence-based confidence, matched topic signals and a manual-review indicator. Users can explicitly apply suggested filenames during organisation; moves and renames are undoable. AI confidence is combined with file metadata and extracted text; uncertain classifications remain reviewable.
- Perceptual image matching now compares original, rotated and centre-cropped variants to improve near-duplicate matching.
- MSIX/APPX manifests and Java archive manifests are read safely without installing or executing packages.
- Windows drive identity uses the volume serial number where Windows exposes it; macOS/Linux use OS device identifiers.
- Scheduled off-device database backups can target a registered external drive, check integrity, and retain a configurable number of copies. Local and external restore flows validate the database and create a pre-restore safety copy.
- Optional local ClamAV scanning can be launched for an individual file. LibraryAI never auto-quarantines or deletes detections.
- A macOS/Linux PyInstaller build script is provided. Windows setup, macOS DMG and Linux DEB packaging are configured in the release workflow; code signing and full target-platform validation remain outstanding.

- Duplicate groups can be marked reviewed with a selected keep-copy; semantic circuit similarity is available when local AI image descriptions have been saved.


## Built-in local AI

LibraryAI automatically sets up a local Ollama runtime and downloads Qwen2.5-VL 3B on first launch. After the one-time download, AI runs locally and works offline. See [First-run setup](docs/SETUP.md).


## Gemini Cloud and Hybrid AI (upcoming v0.1.4)

The development version adds three selectable AI modes in **AI Provider Settings**:

- **Local AI** keeps analysis on this computer using Ollama.
- **Gemini Cloud** sends only the selected document's extracted text or selected image to Google's Gemini API when the user explicitly starts identification.
- **Hybrid** tries Gemini first and falls back to local Ollama if the cloud request fails.

To use Gemini, create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey), open LibraryAI's dashboard, choose **Gemini Cloud** or **Hybrid**, enter the key, save, and use **Test Gemini connection**. The default model is `gemini-4-hydrogen`; the model ID can be changed in settings.

The API key is stored in the local LibraryAI data folder. On Windows it is protected using Windows DPAPI; on macOS/Linux the settings file is restricted to the current user where supported. The key is never returned to the browser after saving and must never be committed to source control.

Cloud mode is opt-in. LibraryAI does not upload whole folders, entire libraries, or background scans to Gemini. Before an individual text/image identification, the dashboard asks for confirmation that the selected content will be sent to Google. Gemini API usage and billing are separate from Google AI Pro subscription benefits; check the current [Gemini API documentation](https://ai.google.dev/gemini-api/docs) and AI Studio usage limits.
