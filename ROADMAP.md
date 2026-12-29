# LibraryAI Roadmap and completion status

This roadmap distinguishes implemented code from work that still requires engineering or real-device validation. The v0.1.3 release is published; that does not mean every advanced item below is complete.

## Completed and included in v0.1.2

### Catalogue and search
- [x] Local dashboard, SQLite catalogue, collections and multiple registered roots
- [x] Read-only scanning, SHA-256 duplicate detection, background scan controls and missing-file tracking
- [x] File Explorer search/filter/pagination and extracted/OCR text search
- [x] Drive availability and best-effort identity checks, changed-device acknowledgement and root remapping

### Documents, books and images
- [x] PDF metadata/text extraction and quick book identification
- [x] Full-document PDF OCR and image OCR using Tesseract (English, Urdu and Arabic language packs)
- [x] Local Ollama text/vision identification and circuit-diagram descriptions
- [x] Image thumbnails, perceptual fingerprints, similar-image groups and rotation/crop-aware variants
- [x] Document text fingerprints and near-duplicate review
- [x] OCR word boxes and basic line/reading-order layout
- [x] Review queue for uncertain catalogue records

### Organisation and maintenance
- [x] Prompt-based library setup assistant with clarifying questions and collection/root suggestions
- [x] Folder structure templates and directory management
- [x] Organisation preview, conservative categorisation, collision-safe moves/renames, operation journal and undo
- [x] Duplicate review decisions and keep-copy annotations (no automatic deletion)
- [x] Storage analytics, largest-file reports, JSON export, SQLite backup/restore and audit log
- [x] Scheduled integrity-checked off-device backups with retention
- [x] Static security triage and optional user-triggered ClamAV scanning

### Media and software
- [x] Audio/video metadata and candidate similarity via FFprobe
- [x] ZIP/TAR archive listing; optional RAR/7z listing without extraction
- [x] Windows/macOS/Linux/Android package and executable format recognition
- [x] PE/ELF/Mach-O architecture, Debian metadata, MSIX/APPX manifests, Java manifests, APK manifest parsing, macOS XAR PKG metadata
- [x] UDF descriptors, Snap metadata (optional unsquashfs), ISO volume-label hints
- [x] Static package inspection only; no install, execution, mounting or extraction

### Distribution and testing
- [x] Windows, macOS and Linux portable builds and release packages (Windows Setup, macOS DMG, Linux DEB)
- [x] CI matrix for Python 3.11/3.12/3.13 on Windows/macOS/Linux
- [x] Frozen-app startup/API smoke tests on all three platforms
- [x] v0.1.2 GitHub Release publication

## Not yet implemented / partial

- [ ] Deep recursive AI folder discovery and whole-drive semantic inventory before registration; current assistant uses bounded candidate discovery
- [ ] Advanced OCR layout understanding (tables, columns, reading order across complex pages) beyond current word boxes and basic line grouping
- [ ] Semantic circuit-component recognition with reliable symbol pin/connectivity interpretation; current vision model produces suggestions only
- [ ] OCR-layout-aware duplicate comparison that understands page structure rather than comparing extracted text
- [ ] Full DMG payload/resource-fork decoding, Flatpak internal bundle analysis and comprehensive MSI database/table coverage
- [ ] Full ISO/UDF filesystem tree browsing without mounting; current inspection is metadata/volume-descriptor focused
- [ ] Native WebView desktop window; current packaged app opens a localhost web dashboard in the browser
- [ ] Windows code signing, macOS Developer ID signing/notarisation, Linux AppImage/RPM and additional CPU architectures

## Manual validation still required

- [ ] Install and use the Windows installer on a clean Windows machine
- [ ] Complete first-run managed Ollama/model download and verify offline restart
- [ ] Test with copies of real external-drive data, including Urdu/Arabic PDFs, circuit diagrams, large media and duplicate-heavy folders
- [ ] Validate Tesseract language packs and optional FFprobe/ClamAV/msitools/unsquashfs integrations on target machines
- [ ] Test backup/restore and organiser undo using disposable test data on separate drives

## Permanent safety rules

- Never automatically delete duplicate files.
- Never execute scanned installers, scripts or applications.
- Never overwrite an existing destination during organisation.
- Preview file moves and journal them for undo.
- Keep catalogue and AI inference local; the one-time runtime/model download uses the internet.
- Mark uncertain identification for review rather than inventing metadata.


## Added to main branch for v0.1.4

- Gemini Developer API provider using the current stable `gemini-helium` model ID.
- Local / Gemini Cloud / Hybrid provider selection.
- Hybrid fallback to Ollama on Gemini errors.
- Local dashboard controls for API-key setup, connection testing, and key removal.
- Windows DPAPI protection for the saved key; restrictive local file permissions on POSIX.
- Explicit per-file confirmation before cloud text/image analysis. No background or whole-library uploads.
- Automated provider settings tests added; a packaged v0.1.4 build and real API-key validation are still required before publishing a release.


## v0.1.4 release build

Release candidate branch for the Gemini Cloud and Hybrid provider integration. Desktop installers are being built and validated by GitHub Actions before publication.
