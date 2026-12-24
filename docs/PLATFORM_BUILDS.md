# Native desktop builds

LibraryAI builds a native executable for each desktop operating system. Builds are platform- and CPU-architecture-specific; never copy an executable between operating systems or architectures.

## Windows

Run `build_windows.bat`. The portable application is created in `dist/LibraryAI/`; launch `dist/LibraryAI/LibraryAI.exe`. Keep the entire folder together because it contains runtime libraries.

The release workflow also creates an Inno Setup installer (`LibraryAI-Setup-0.1.0-x64.exe`) with Start Menu and optional desktop shortcuts. The installer is currently unsigned, so Windows SmartScreen may show a warning. This is an installer, not a Microsoft Store package.

## macOS

Run `sh build_macos.sh` on the Mac. The output is `dist/LibraryAI.app`. The release workflow packages it as both a ZIP and a DMG disk image.

The app is unsigned and not notarised, so macOS Gatekeeper may require approval before first launch. Intel and Apple Silicon builds are architecture-specific.

## Linux

Run `sh build_linux.sh` on the target Linux distribution. The executable is `dist/LibraryAI/LibraryAI`; keep the full directory together. The release workflow packages a portable TAR.GZ and a Debian/Ubuntu DEB package. The DEB installs the app under `/opt/libraryai` and adds an application-menu entry.

Fedora/RPM and AppImage packages are not yet provided. Linux packages are architecture-specific.

## Download prebuilt builds

The **Tests** workflow creates CI validation artifacts for Windows, macOS and Linux. Open the repository's Actions tab, choose a successful Tests run, and download the matching `LibraryAI-<platform>-py<version>` artifact.

Pushing a version tag such as `v0.2.0` starts the **Native desktop releases** workflow. It builds and smoke-tests each platform, creates portable packages and native installer formats, then attaches them to a GitHub Release. A manual workflow run builds artifacts but does not publish a versioned release.

## Runtime data and optional tools

Packaged builds store the database and backups in the standard per-user application-data folder for each operating system. Set `LIBRARYAI_DATA_DIR` to override this. Tesseract, Ollama, FFmpeg/FFprobe, ClamAV, `msiinfo` and `unsquashfs` are optional external tools and are not bundled.

## Validation limits

CI tests Python 3.11–3.13 on all three operating systems and smoke-tests the packaged executable by starting the local server and checking `/api/health`. Installer creation is part of the release workflow and still needs its first tagged-release validation. It does not validate personal external drives, OCR language packs, Ollama model downloads, antivirus signatures or every optional installer format. Windows signing and macOS Developer ID signing/notarisation are not configured.
