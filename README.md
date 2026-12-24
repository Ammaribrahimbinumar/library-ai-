# LibraryAI

## Download LibraryAI

Pick your operating system and download the installer. Portable versions are also provided.

| Platform | Recommended installer | Portable version |
|---|---|---|
| 🪟 **Windows 10/11 (64-bit)** | [Windows installer — pending first release](https://github.com/Ammaribrahimbinumar/library-ai-/releases) | [Windows portable ZIP — pending](https://github.com/Ammaribrahimbinumar/library-ai-/releases) |
| 🍎 **macOS** | [macOS installer — pending first release](https://github.com/Ammaribrahimbinumar/library-ai-/releases) | [macOS portable ZIP — pending](https://github.com/Ammaribrahimbinumar/library-ai-/releases) |
| 🐧 **Debian / Ubuntu Linux** | [Linux installer — pending first release](https://github.com/Ammaribrahimbinumar/library-ai-/releases) | [Linux portable archive — pending](https://github.com/Ammaribrahimbinumar/library-ai-/releases) |

[**Browse all releases, versions and release notes**](https://github.com/Ammaribrahimbinumar/library-ai-/releases)

> **Release status:** the installers have not been published yet, so all platform links currently open the Releases page instead of returning a broken download. Once the first release is published, replace these temporary links with direct asset downloads. To create the first release, open [**Actions → Native desktop releases**](https://github.com/Ammaribrahimbinumar/library-ai-/actions/workflows/release.yml), choose **Run workflow**, and enter `v0.1.0`. Windows and macOS builds are currently unsigned; macOS is not notarised. Linux installer targets Debian-based distributions. See [installer and safety notes](docs/INSTALLERS.md).

---

A free, local-first digital library and multi-drive asset organiser for Windows, macOS and Linux.

## What it will do

- Catalogue books, PDFs, Urdu/Arabic documents, media, electronics projects, software, games, archives and OS images across multiple drives.
- Search indexed filenames, paths, extracted PDF text and saved OCR text.
- Detect exact duplicates using SHA-256 without deleting anything.
- Review duplicate groups with every copy's full location, a suggested copy to keep and saved review decisions; recommendations are heuristic and never delete files.
- Create directories safely inside registered roots, and delete empty directories only.
- Preview and build complete or custom folder structures for books, study resources, electronics, software, media and operating-system images.
- Preview and apply a conservative category-based file organisation plan, with a local operation journal and per-file undo.
- Keep separate collections for personal and family libraries; a conversational local-AI setup assistant discovers candidate folders/drives, asks clarifying questions, proposes collection names and registers the selected folders in one step.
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

LibraryAI can be built as a native desktop executable bundle:

- **Windows:** `dist/LibraryAI/LibraryAI.exe` (keep the complete folder).
- **macOS:** `dist/LibraryAI.app` (native application bundle).
- **Linux:** `dist/LibraryAI/LibraryAI` (keep the complete folder).

Use `build_windows.bat` on Windows, `sh build_macos.sh` on macOS, or `sh build_linux.sh` on Linux. Prebuilt CI artifacts are available from GitHub Actions. Tag a release with a version such as `v0.2.0` to generate downloadable platform packages attached to a GitHub Release. See [Native desktop build instructions](docs/PLATFORM_BUILDS.md).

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

## Local AI with Ollama (optional)

LibraryAI can use a locally running Ollama model to suggest document titles, authors, publishers, editions, languages and categories.

1. Install and start Ollama for Windows.
2. Download a model that fits your computer's memory, for example with `ollama pull qwen2.5:3b`.
3. Keep Ollama running.
4. Open `http://127.0.0.1:8000/api/ai/ollama` to check the connection and installed models.
5. In File Explorer, choose **Identify Book (quick)** to identify a book from the opening pages, or **AI Identify text** if you already have extracted text.

You can set `LIBRARYAI_OLLAMA_MODEL` to choose a default model and `LIBRARYAI_OLLAMA_URL` to change the local Ollama address. For image understanding, install a vision-capable model such as `qwen2.5vl:3b`; a text-only model cannot analyse covers or circuit images. File Explorer offers **AI Identify** for PDFs and **AI Identify Image** for supported image files. AI suggestions are stored separately and never automatically overwrite metadata, rename files or move files. A confidence score is provided, but suggestions still need human review.

## Configuration

- `LIBRARYAI_DATA_DIR`: optional database directory.
- `LIBRARYAI_HOST`: defaults to `127.0.0.1`.
- `LIBRARYAI_PORT`: defaults to `8000`.

See [ROADMAP.md](ROADMAP.md) and [docs/SAFETY.md](docs/SAFETY.md).

## Status

The repository now includes a nine-environment test matrix (Windows, macOS and Linux; Python 3.11, 3.12 and 3.13), plus platform-specific frozen builds. Passing CI validates the automated suite, not every user's external-drive, OCR, Ollama or optional native-tool setup.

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
