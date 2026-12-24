# LibraryAI release downloads and installers

The latest release is **v0.1.3**. The installer packages include the branded LibraryAI application icon. The README contains direct links using GitHub's `releases/latest/download` route.

| OS | Installer | Portable package |
|---|---|---|
| Windows 10/11 x64 | `LibraryAI-Windows-Setup.exe` | `LibraryAI-Windows-Portable.zip` |
| macOS (runner architecture) | `LibraryAI-macOS.dmg` | `LibraryAI-macOS-Portable.zip` |
| Debian/Ubuntu Linux (runner architecture) | `LibraryAI-Linux.deb` | `LibraryAI-Linux-Portable.tar.gz` |

## AI-included offline edition

Each platform release also builds an **AI-Included Offline** portable package. It bundles the platform's Ollama runtime and the Qwen2.5-VL 3B model. The compressed package is split into numbered parts because individual GitHub release assets are limited in size. Download every part for the same archive, plus the supplied join script, and reassemble it before extracting/installing. Windows uses `join_offline_windows.ps1` (PowerShell); macOS/Linux use `join_offline_unix.sh`. The Linux TAR.GZ and DEB are separate archives and must be joined in separate folders. After extraction or installation, first launch copies the included runtime/model into the user's writable LibraryAI data folder; it does not download the AI engine or model. Allow several GB of additional disk space for the local copy.

The standard editions remain smaller and retain the existing first-run or Windows install-time AI download flow.

## Install

- **Windows:** run the setup EXE. The installer includes a separate AI setup helper and, by default, downloads the official Ollama runtime and Qwen2.5-VL 3B model before the installation wizard finishes. This is a large one-time download (about 3.2 GB model; allow roughly 8 GB free). The AI setup task can be unchecked. The installer is unsigned, so Windows SmartScreen may warn. Portable users must extract the complete ZIP folder before running `LibraryAI.exe`; portable installs retain first-launch AI setup.
- **macOS:** open the DMG and move the app to Applications. The app is unsigned and not notarised; Gatekeeper may block it. Do not bypass platform security unless you trust the release source. AI runtime/model setup currently runs on first launch, not during DMG copying.
- **Debian/Ubuntu:** install with the package manager or `sudo apt install ./LibraryAI-Linux.deb`. The portable TAR.GZ contains the complete executable folder. AI runtime/model setup currently runs on first launch, not during DEB installation.

LibraryAI is an installed desktop program, not a hosted website. It starts a local server bound to `127.0.0.1` and opens its dashboard in the default browser at `http://127.0.0.1:8000`. Keep the program running while using the dashboard.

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
