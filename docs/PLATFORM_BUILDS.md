# Native desktop builds

LibraryAI builds a native executable for each desktop operating system. Builds are platform- and CPU-architecture-specific; never copy an executable between operating systems or architectures.

## Windows

Run `build_windows.bat`. The application is created in `dist/LibraryAI/`; launch `dist/LibraryAI/LibraryAI.exe`. Keep the entire `LibraryAI` folder together because it contains runtime libraries. This is a portable, unsigned executable bundle, not an MSI installer.

## macOS

Run `sh build_macos.sh` on the Mac (or `sh build_unix.sh`). The output is `dist/LibraryAI.app`. Open it like any other Mac application. The current bundle is unsigned and not notarised, so macOS Gatekeeper may require the user to approve it. The build is for the architecture of the Mac runner/machine used to build it; separate Intel and Apple Silicon builds may be required.

## Linux

Run `sh build_linux.sh` on the target Linux distribution (or `sh build_unix.sh`). The executable is `dist/LibraryAI/LibraryAI`; keep the full directory together. Launch it from a file manager or terminal. The portable build targets the Linux distribution and CPU architecture on which it was built; native DEB/RPM packages and AppImage are not yet provided.

## Download prebuilt builds

The **Tests** workflow creates CI validation artifacts for Windows, macOS and Linux. Open the repository's Actions tab, choose a successful Tests run, and download the matching `LibraryAI-<platform>-py<version>` artifact.

Pushing a version tag such as `v0.2.0` starts the **Native desktop releases** workflow. It builds, smoke-tests and packages Windows ZIP, macOS APP ZIP and Linux TAR.GZ downloads, then attaches them to a GitHub Release. A manual workflow run builds artifacts but does not publish a versioned release.

## Runtime data and optional tools

Packaged builds store the database and backups in the standard per-user application-data folder for each operating system. Set `LIBRARYAI_DATA_DIR` to override this. Tesseract, Ollama, FFmpeg/FFprobe, ClamAV, `msiinfo` and `unsquashfs` are optional external tools and are not bundled.

## Validation limits

CI tests Python 3.11–3.13 on all three operating systems and smoke-tests the packaged executable by starting the local server and checking `/api/health`. It does not validate personal external drives, OCR language packs, Ollama model downloads, antivirus signatures or every optional installer format. Builds are unsigned; no Windows installer, macOS notarisation or Linux package manager integration is included yet.
