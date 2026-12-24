# LibraryAI Roadmap

## Milestone 1 — Safe catalogue foundation
- [x] Repository structure and safety principles
- [x] Local web dashboard and health endpoint
- [x] SQLite schema for collections, roots, files and scan jobs
- [x] Read-only inventory scanner and SHA-256 exact duplicate groups
- [x] Background scan controls, missing-file marking and drive availability checks
- [x] Automated regression tests across Windows, macOS and Linux (Python 3.11, 3.12 and 3.13)
- [x] Portable PyInstaller builds and startup/API health smoke tests on all three operating systems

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
- [x] Rotation- and centre-crop-aware perceptual image matching
- [x] Image OCR with word bounding boxes and reading-order line layout
- [ ] Advanced OCR layout understanding and semantic circuit-component recognition

## Milestone 3 — Storage and safe organisation
- [x] Storage analytics by root, category and extension
- [x] Largest-file report
- [x] Dry-run organisation preview, collision-safe rename/move, transaction journal and undo
- [x] Directory manager and folder structure templates
- [x] JSON catalogue export and consistent SQLite database backups
- [x] Audit log for advanced maintenance events
- [x] Scheduled integrity-checked off-device backups with retention
- [x] Validated local/external restore with pre-restore safety copy
- [x] Batch duplicate review decisions and keep-copy annotations (never automatic deletion)
- [x] Semantic circuit similarity review using saved local-AI descriptions
- [ ] OCR layout-aware semantic duplicate review

## Milestone 4 — Media, archives and software
- [x] Audio/video metadata via optional FFprobe
- [x] Archive listing without automatic extraction (ZIP/TAR built-in; optional 7z/RAR support)
- [x] Cross-platform package/executable format recognition (Windows, macOS and Linux)
- [x] Debian package metadata and PE/ELF/Mach-O architecture inspection; optional PE/RPM readers
- [x] ISO 9660 volume-label inspection and basic OS-family hints
- [x] Static executable/script/installer risk triage (not antivirus)
- [x] MSIX/APPX manifest and Java archive manifest extraction
- [x] MSI property metadata via optional msitools; macOS XAR PKG PackageInfo metadata
- [x] APK text/binary AndroidManifest.xml package/version metadata
- [x] UDF filesystem/volume-label descriptor reading; Snap metadata via optional unsquashfs
- [ ] DMG payload/resource-fork analysis, Flatpak internals and deeper MSI tables
- [x] Optional user-triggered local ClamAV scanning (no auto-quarantine or deletion)

## Milestone 5 — Drive and desktop experience
- [x] Windows volume serial, macOS volume/media UUID and Linux volume UUID/disk serial where available; OS device-ID fallback, drive capacity and changed-identity warning
- [x] Drive availability/reconnect checks at registered paths
- [x] First-run setup status endpoint and setup documentation
- [x] Windows launcher and portable PyInstaller build recipe
- [x] Native Windows executable bundle, macOS .app bundle and Linux executable
- [x] macOS/Linux portable PyInstaller build script
- [x] GitHub Actions release workflow for downloadable Windows/macOS/Linux packages
- [x] Best-effort persistent volume identity on Windows, macOS and Linux
- [x] Explicit user acknowledgement for changed drive identities
- [x] Block scans when a registered path points to an unacknowledged device
- [x] Guided root remapping with explicit confirmation and undo-journal path updates
- [x] Unsigned Windows setup installer, macOS DMG and Linux DEB package release packaging
- [ ] Windows code signing, macOS notarisation, Linux AppImage/RPM packages
- [x] Cross-platform automated test matrix for Windows/macOS/Linux and Python 3.11, 3.12 and 3.13
- [ ] Full manual smoke tests with actual user drives, OCR language packs, Ollama and native optional tools

## Safety constraints (permanent)
- [x] Never automatically delete duplicate files
- [x] Never execute scanned installers, scripts or applications
- [x] Never overwrite a destination during organisation
- [x] Preview moves and journal them for undo
- [x] Keep local catalogue and AI processing on-device
- [x] Flag uncertain classification instead of inventing metadata
