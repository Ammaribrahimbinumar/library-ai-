# LibraryAI Roadmap

## Milestone 1 — Safe catalogue foundation
- [x] Repository structure and safety principles
- [x] Local web dashboard and health endpoint
- [x] SQLite schema for collections, roots, files and scan jobs
- [x] Read-only inventory scanner and SHA-256 exact duplicate groups
- [x] Background scan controls, missing-file marking and drive availability checks
- [ ] Automated tests and Windows smoke test

## Milestone 2 — Search, document and visual intelligence
- [x] Search and filters, including extracted PDF/OCR text
- [x] PDF metadata and first-page text extraction
- [x] Image dimensions, in-memory thumbnails and perceptual fingerprints
- [x] Batch image fingerprinting and similar-image groups
- [x] Audio/video metadata similarity review (duration and stream signatures)
- [x] Local OCR for English, Urdu and Arabic
- [x] Quick book identification and local Ollama document/image suggestions
- [x] Normalized document fingerprints and near-duplicate book/document review
- [x] Unsorted/review queue for uncertain catalogue items
- [ ] More robust crop/rotation-invariant visual matching and OCR layout understanding

## Milestone 3 — Storage and safe organisation
- [x] Storage analytics by root, category and extension
- [x] Largest-file report
- [x] Dry-run organisation preview, collision-safe rename/move, transaction journal and undo
- [x] Directory manager and folder structure templates
- [x] JSON catalogue export and consistent SQLite database backups
- [x] Audit log for advanced maintenance events
- [ ] Scheduled off-device backup and guided restore workflow
- [ ] Batch duplicate review actions (never automatic deletion)

## Milestone 4 — Media, archives and software
- [x] Audio/video metadata via optional FFprobe
- [x] Archive listing without automatic extraction (ZIP/TAR built-in; optional 7z/RAR support)
- [x] Cross-platform package/executable format recognition (Windows, macOS and Linux)
- [x] Debian package metadata and PE/ELF/Mach-O architecture inspection; optional PE/RPM readers
- [x] ISO 9660 volume-label inspection and basic OS-family hints
- [x] Static executable/script/installer risk triage (not antivirus)
- [ ] Deeper MSI/MSIX, macOS PKG/DMG, RPM, Flatpak/Snap and UDF metadata extraction
- [ ] Optional integration with a reputable local antivirus scanner

## Milestone 5 — Drive and desktop experience
- [x] Best-effort OS device ID, drive capacity and changed-identity warning
- [x] Drive availability/reconnect checks at registered paths
- [x] First-run setup status endpoint and setup documentation
- [x] Windows launcher script and initial PyInstaller build recipe
- [ ] Hardware-serial-level drive identity and safe remapping wizard
- [ ] Signed Windows installer and native macOS/Linux packages
- [ ] Full cross-platform smoke tests and automated regression suite

## Safety constraints (permanent)
- [x] Never automatically delete duplicate files
- [x] Never execute scanned installers, scripts or applications
- [x] Never overwrite a destination during organisation
- [x] Preview moves and journal them for undo
- [x] Keep local catalogue and AI processing on-device
- [x] Flag uncertain classification instead of inventing metadata
