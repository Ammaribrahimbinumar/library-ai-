# LibraryAI Roadmap

## Milestone 1 — Safe catalogue foundation
- [x] Repository structure and safety principles
- [x] Local web dashboard and health endpoint
- [x] SQLite schema for collections, roots, files and scan jobs
- [x] Read-only inventory scanner
- [x] SHA-256 exact duplicate groups
- [ ] Automated tests and Windows smoke test

## Milestone 2 — Search and metadata
- [x] Search and filters, including extracted PDF/OCR text
- [x] PDF metadata and first-page text extraction
- [ ] Image dimensions and thumbnails
- [ ] Storage analytics and large-file view

## Milestone 3 — Local OCR and AI
- [x] Local Tesseract OCR API and File Explorer action for English, Urdu and Arabic (external engine install required)
- [x] Ollama connection and installed-model status
- [x] Local title/author/publisher/edition/language/category suggestions with confidence scores
- [x] Quick PDF book identification that stops after confident title/author recognition
- [x] Local vision-model support for cover and circuit-image identification
- [ ] Unsorted queue for uncertain results

## Milestone 4 — Media, archives and software
- [x] Audio/video metadata via optional FFprobe
- [x] Archive listing without automatic extraction (ZIP/TAR built-in; optional 7z/RAR support)
- [x] Cross-platform package/executable format recognition (Windows, macOS and Linux)
- [x] Debian package metadata and PE/ELF/Mach-O architecture inspection; optional Windows PE version and RPM metadata readers
- [x] ISO 9660 volume-label inspection and basic OS-family hints
- [ ] Deeper MSI/MSIX, macOS PKG/DMG, RPM, Flatpak/Snap and UDF metadata extraction
- [ ] Executable risk flags (never execute scanned files)

## Milestone 5 — Safe organisation
- [ ] Dry-run folder plans
- [ ] Collision-safe rename/move
- [ ] Transaction journal and undo
- [ ] Backup/export and audit log

## Milestone 6 — Windows experience
- [ ] Drive reconnect detection
- [ ] First-run setup wizard
- [ ] Background scan controls
- [ ] Windows launcher and packaged build
