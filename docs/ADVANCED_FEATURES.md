# Advanced LibraryAI features

## Exact duplicate review and semantic circuit matching
Exact SHA-256 duplicate groups can be marked reviewed with an optional keep-file decision and note. Decisions are saved in the catalogue; files are never automatically removed. Semantic circuit matching compares saved local-AI circuit names, types and visible component lists. It only works after images have been analysed with a vision-capable local model, and matches must be checked against the original diagrams.

## Document similarity and duplicate books
Run Index document fingerprints after extracting PDF text or running OCR. This indexes only text already saved in the local database; it does not reopen PDFs or run OCR. Find similar books/documents compares normalized text and five-token shingles. It can surface exact normalized-text matches and near-identical content even when filenames or PDF bytes differ. Same-title/author matches are also surfaced for review. Similarity is not proof of duplication: editions, translations, revised printings and different scans must be checked manually.

## Storage analytics
The storage report groups indexed bytes and file counts by registered root, category and extension, and lists the largest files. Missing files are excluded. The catalogue is an inventory, not a live filesystem accounting tool; rescan drives after external changes.

## Review queue
The review queue surfaces missing/error files, unknown/other categories, PDFs without extracted metadata and document/OCR errors. It is a triage queue, not an AI claim that the file is unsafe or unidentifiable.

## Image OCR and visual similarity
- File Explorer can run local Tesseract OCR on images and circuit diagrams, storing searchable text, word confidence, bounding boxes and line layout in the local database.
- Saved OCR text is included in catalogue search and supplied as a cautious additional clue to the local vision model during image/circuit identification.
- Image OCR supports the same English, Urdu and Arabic Tesseract language packs as PDF OCR.

## Visual similarity
Batch fingerprinting generates lightweight perceptual hashes for supported images. Similar-image groups compare already-indexed images. Perceptual matching can miss rotated/cropped versions and can produce false positives. Circuit interpretation still requires a locally installed vision-capable Ollama model and is deliberately user-triggered. For audio/video, metadata similarity compares duration and stream/codec signatures among files already inspected with FFprobe; it is only a candidate signal and cannot establish that two media files contain the same content.

## Safe rename
The File Explorer rename action rejects directory paths, refuses collisions, preserves the original extension when one is not supplied, and records the rename in the same journal used by organiser moves. Use the existing operation-history Undo action to restore the original name.

## Drive identity
Drive refresh records the OS-provided device identifier (st_dev), availability and capacity for each registered root. A changed identifier is flagged instead of silently remapping a root. These IDs are not guaranteed hardware serial numbers and can differ across operating systems, filesystems, permissions or mount configurations. Reconnect detection still depends on the registered path becoming available. If a drive letter or mount point is reassigned, verify the drive contents before scanning.

## Static security review and ClamAV
Static review flags executable/script/installer extensions, macro-enabled Office files and a few misleading double extensions. Optional ClamAV integration can run a user-triggered scan on one selected file when `clamscan` is installed and its signatures are current. It does not auto-quarantine or delete detections. Static review alone is not antivirus, malware scanning, certificate validation or a safety guarantee. Install ClamAV and update its signature database separately; the File Explorer action runs `clamscan` only when you explicitly request it. LibraryAI never executes, quarantines or deletes scanned files.

## Backups and audit
- POST /api/backup/database creates a consistent SQLite backup in data/backups/.
- Configure a scheduled backup to a separate registered volume from the dashboard. Retention only removes LibraryAI-created `libraryai-auto-*.db` backups. A restore is refused while a scan is active; a pre-restore safety copy is created.
- GET /api/backup/catalog.json exports catalogue records as JSON.
- GET /api/audit-log shows advanced maintenance and export events.
- Keep a copy of database backups on another physical drive. The catalogue export does not include source file contents.

## Packaging
start_libraryai.bat creates/uses a virtual environment and launches the local server. build_windows.bat uses PyInstaller to create an onedir Windows build. Packaging is an initial build path, not a signed installer; Windows Defender/SmartScreen may still display warnings. A packaged build and cross-platform installers must be smoke-tested on their target operating systems before being called production-ready.

## Package metadata readers
- `pip install -r requirements-optional.txt` adds optional PE, RPM, 7z and RAR readers.
- MSI property extraction can use `msiinfo` from the free `msitools` system package.
- Snap metadata can use `unsquashfs` from `squashfs-tools`; it reads `meta/snap.yaml` to stdout and does not extract the package.
- macOS PKG files with XAR containers can expose PackageInfo identifier/version/title. APK metadata is read from text or binary AndroidManifest.xml. UDF volume descriptors can expose the filesystem and volume label.

## Known limitations
- DMG partition payload decoding and full resource-fork interpretation, Flatpak bundle internals, some MSI tables, complex APK resource references and full UDF file-tree enumeration remain incomplete. DMG trailer metadata is read without mounting the image. LibraryAI identifies many formats and reads selected static metadata, but it does not unpack or install them.
- ClamAV is optional and must be installed with current signatures by the user; no online reputation service is included.
- Drive identity is best-effort, not a cryptographically verified hardware identity.
- Similarity results are review-only. No duplicate deletion is implemented.
- Off-drive backups require the external volume to be connected at the scheduled time. A disconnected destination records an error and retries on a later scheduler check.
- The UI is a local web dashboard. Platform-specific PyInstaller build scripts exist, but macOS/Linux packages, code signing and native installers still need target-platform validation.


## Improved package metadata
MSIX/APPX package manifests are read from the ZIP container without installing or executing the package. Java archive manifests are read for implementation name, version and vendor. MSI database internals, APK binary XML, macOS installer payloads, Flatpak/Snap and UDF internals remain incomplete; no package is mounted, installed or executed.

## Evidence-scored organisation
Organisation previews now include classification confidence, matched topic evidence and a manual-review flag. Local AI confidence is blended with file metadata and text evidence; it does not override the safety preview or silently apply suggested filenames. Low-evidence items remain visibly reviewable.
