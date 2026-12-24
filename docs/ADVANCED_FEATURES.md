# Advanced LibraryAI features

This document describes the implemented advanced tools and their limits. See [ROADMAP.md](../ROADMAP.md) for the full completion matrix.

## Document similarity and duplicate books
Run **Index document fingerprints** after extracting PDF text or running OCR. Indexing uses text already saved in the local database. Similarity can surface exact normalised-text matches and near-identical content even when filenames or PDF bytes differ. Editions, translations and revised printings must be reviewed manually. The current comparison is text-based; it does not yet understand page layout, tables or visual page structure.

## Image OCR and circuit analysis
Image OCR stores searchable text, word confidence, bounding boxes and basic line layout. It supports the installed Tesseract English, Urdu and Arabic language packs. Saved OCR text can assist the local vision model during image identification. Circuit analysis suggests circuit purpose/type, visible labels, components and likely input/output. It does not perform reliable symbol pin tracing, netlist reconstruction or electrical rule checking. Verify every component and connection against the source diagram.

## Visual similarity
Perceptual fingerprints and rotation/centre-crop variants find visually similar images. They can miss transformed images and produce false positives. Similarity is a review aid, not proof of duplication. Audio/video similarity compares duration and stream/codec signatures among files inspected with FFprobe; it is a weak candidate signal only.

## Exact duplicate review and semantic circuit matching
Exact SHA-256 duplicate groups show every indexed path and a heuristic keep suggestion. Review decisions can be saved with an optional keep-file choice and note. Semantic circuit matching compares saved AI descriptions and component terms; it requires images to have been analysed with a vision-capable local model. Neither tool deletes or moves duplicates.

## Storage analytics and review queue
Storage analytics groups indexed bytes and counts by registered root, category and extension and lists large files. The review queue surfaces missing/error files, uncertain categories, PDFs without extracted metadata and OCR errors. This is triage, not a safety verdict.

## Safe rename and organisation
Rename rejects directory paths, refuses collisions, preserves extensions where possible and journals changes for undo. Organisation previews destinations and suggested filenames, moves only within the selected registered root, never overwrites and supports per-operation undo. The classifier is conservative and may send ambiguous items to Unsorted or Review.

## Drive identity
Drive identity is best-effort. OS volume identifiers can change with filesystems, permissions, mount configuration or device changes; they are not cryptographically verified hardware identities. Verify the actual device before acknowledging a changed identity or remapping a root.

## Static security review and ClamAV
Static review flags selected executable/script/installer extensions, macro-enabled Office files and suspicious double extensions. Optional ClamAV scanning is user-triggered and requires the user to install ClamAV and maintain current signatures. LibraryAI does not execute, quarantine or delete scanned files. Static review is not antivirus or a safety guarantee.

## Backups and audit
- Database backup creates a consistent SQLite copy.
- Scheduled off-device backup requires a separate registered volume to be connected at the scheduled time.
- Restore creates a safety copy before replacing the catalogue and should be followed by an app restart.
- Catalogue JSON export contains catalogue records, not source file contents.
- Audit log records selected maintenance operations.

## Package metadata
Implemented readers include common PE/ELF/Mach-O signatures, Debian control metadata, optional PE/RPM readers, MSIX/APPX manifests, Java manifests, MSI properties via optional msitools, macOS XAR PackageInfo, APK manifest parsing, UDF volume descriptors and Snap metadata via optional unsquashfs. ISO inspection is metadata/volume-label focused.

Not implemented: complete DMG partition payload/resource-fork decoding, full Flatpak internals, comprehensive MSI tables, full ISO/UDF file-tree browsing and advanced package resource resolution. Package files are never installed, executed, mounted or extracted.

## Packaging and validation
The v0.1.2 release includes Windows Setup/portable ZIP, macOS DMG/portable ZIP and Debian/Ubuntu DEB/portable TAR.GZ. The packaged app opens a localhost dashboard in the browser, not a native WebView window. Windows is unsigned; macOS is unsigned/notarised. Linux AppImage/RPM are not available. CI smoke tests verify packaged startup and API health, not every optional integration or first-run model download.
