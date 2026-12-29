# LibraryAI v0.1.5

Build channel: cross-platform native release.

## New features

- **Prompt-based organisation:** describe your desired categories and generate a preview from indexed files. Review and selectively approve moves. The operation is restricted to the selected registered folder, rejects unsafe paths and never overwrites an existing destination. Preview batches include up to 500 files.
- **Assistant provider selection:** the conversational library setup assistant now uses the saved Local AI, Gemini Cloud or Hybrid provider setting. Gemini and Hybrid use the configured Gemini API key; Local AI uses the installed Ollama model.
- **Bulk PDF filename cleanup:** normalises plus signs, underscores, URL-encoded spaces and punctuation. When PDF title/author metadata exists, it can suggest a clean Title by Author.pdf name. Changes are previewed and selectively applied.
- **Exact duplicate cleanup:** manually select copies or quarantine all extras while keeping the suggested copy. Only matching SHA-256 files are accepted. Quarantine is reversible and includes a restore screen; files are not permanently deleted by this feature.

## Safety and limits

- Organisation preview is limited to 500 indexed files per request; run another batch for larger folders.
- Organisation and rename operations never overwrite existing files.
- Duplicate cleanup only operates on exact SHA-256 matches, not visually or textually similar files.
- Duplicate cleanup moves files into the LibraryAI quarantine folder in the app data directory. Restore is available from the Duplicate detection panel.
- Gemini usage requires a Gemini API key. A Google AI subscription does not automatically include API billing.