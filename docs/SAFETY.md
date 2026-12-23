# Safety and Privacy

LibraryAI is designed to catalogue files without putting them at risk.

## Initial scanner
- Reads file metadata and content only for hashing.
- Does not rename, move, delete, execute or extract files.
- Does not follow directory symlinks.
- Skips inaccessible files and records errors.
- Stores catalogue metadata in a local SQLite database.

## Duplicate handling
A matching SHA-256 digest indicates identical file content. Duplicate groups are reported; no copy is automatically deleted.

## Future organisation tools
Any future move/rename feature must support dry-run previews, collision checks, transaction journaling, hash verification and undo. Permanent deletion must never happen automatically.

## Privacy
The server binds to 127.0.0.1 by default. File names and extracted metadata may be sensitive. Do not expose the service to a public network. Local AI integrations must be opt-in and must not silently upload content.
