# LibraryAI release downloads and installers

The latest published release is **v0.1.2**. The README contains direct links using GitHub's `releases/latest/download` route.

| OS | Installer | Portable package |
|---|---|---|
| Windows 10/11 x64 | `LibraryAI-Windows-Setup.exe` | `LibraryAI-Windows-Portable.zip` |
| macOS (runner architecture) | `LibraryAI-macOS.dmg` | `LibraryAI-macOS-Portable.zip` |
| Debian/Ubuntu Linux (runner architecture) | `LibraryAI-Linux.deb` | `LibraryAI-Linux-Portable.tar.gz` |

## Install

- **Windows:** run the setup EXE. The installer is unsigned, so Windows SmartScreen may warn. Portable users must extract the complete ZIP folder before running `LibraryAI.exe`.
- **macOS:** open the DMG and move the app to Applications. The app is unsigned and not notarised; Gatekeeper may block it. Do not bypass platform security unless you trust the release source.
- **Debian/Ubuntu:** install with the package manager or `sudo apt install ./LibraryAI-Linux.deb`. The portable TAR.GZ contains the complete executable folder.

The packaged app launches a local web dashboard in the browser at `http://127.0.0.1:8000`; it is not yet a separate native WebView window. The server binds to localhost.

## First launch and AI setup

LibraryAI downloads a managed Ollama runtime and Qwen2.5-VL 3B model on first launch when a compatible local runtime/model is not already available. Internet is needed for this one-time setup. The model download is about 3.2 GB; allow roughly 8 GB free for download and extraction. Once ready, prompts and supported image analysis run locally and work offline. The AI panel shows status and retry controls. First-run model download is not covered by the packaged-app smoke test.

Optional external tools are separate: Tesseract OCR and language data (English/Urdu/Arabic), FFmpeg/FFprobe, ClamAV, msitools and unsquashfs. The app remains usable without them; the corresponding optional feature reports when a tool is unavailable.

## Build and release

Push a version tag such as `v0.2.0`, or run **Actions → Native desktop releases** with a version input. The workflow builds and smoke-tests Windows, macOS and Linux packages and attaches the assets to a GitHub Release. Builds target the architecture of the corresponding GitHub-hosted runner.

## Security and known packaging limitations

- Windows installer is not code-signed.
- macOS app is not Developer ID signed or notarised.
- Linux AppImage and RPM packages are not currently published.
- Release smoke tests verify packaged startup and API health, not every feature or the first-run AI download.
- Uninstalling does not intentionally remove the user's catalogue database or original library files.
- Duplicate files are never automatically deleted.
