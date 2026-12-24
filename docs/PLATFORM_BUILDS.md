# Platform build notes

LibraryAI is a Python local web application with platform-specific portable PyInstaller builds.

## Windows
Run `build_windows.bat`. It creates `dist/LibraryAI` and runs a startup/API health smoke test. The build is portable but unsigned; it is not an MSI installer.

## macOS and Linux
Run `sh build_unix.sh` on the target machine. The build output is platform-specific; do not copy a Linux binary to macOS or vice versa. macOS signing/notarisation and native Linux DEB/RPM/AppImage packages are not included.

## CI builds
The GitHub Actions workflow tests Python 3.11, 3.12 and 3.13 on Windows, macOS and Linux. It also builds and starts the packaged application on all three operating systems and uploads per-platform artifacts for 14 days. Open the repository's **Actions** tab, select the latest successful **Tests** run, and download the matching `LibraryAI-<platform>-py<version>` artifact.

## Runtime data
Packaged builds store the database and backups in the standard per-user application-data folder for each operating system. Source runs use `data/libraryai.db`. Set `LIBRARYAI_DATA_DIR` to override either location. Never place the live database inside the packaged executable folder.

## External tools
Tesseract, Ollama, FFmpeg/FFprobe, ClamAV, `msiinfo` and `unsquashfs` are optional external tools and are not bundled. Install only the tools you need, and keep their signatures/models updated where applicable.

## Validation limits
CI validates the automated tests and confirms the packaged server responds to `/api/health`. It does not validate your personal external drives, permissions, Tesseract language packs, Ollama model downloads, antivirus signatures or every optional installer format. Do a small first scan on a test folder and make a backup before organising important data.
