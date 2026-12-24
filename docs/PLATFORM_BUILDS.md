# Platform build notes

LibraryAI is a Python local web application. The same source runs on Windows, macOS and Linux, but a native installer must be built and tested on each target operating system.

## Windows
Run `build_windows.bat`. It creates an initial PyInstaller onedir distribution under `dist/LibraryAI`. It is not code-signed and is not an MSI installer.

## macOS and Linux
Run `sh build_unix.sh` on the target machine. The build output is platform-specific; do not copy a Linux binary to macOS or vice versa. macOS signing/notarisation and Linux DEB/RPM/AppImage packaging are not included yet.

## Runtime data
Keep `data/libraryai.db` and the `data/backups/` directory outside the packaged executable directory and back them up separately. The local web server should remain bound to `127.0.0.1` unless the operator deliberately configures a protected network deployment.

## Validation status
Build scripts are provided, but platform builds have not yet been executed or smoke-tested. Python, PyInstaller and optional native tools (Tesseract, FFmpeg/FFprobe, Ollama) must be installed separately as required. A generated executable is not a substitute for validating the API, file operations, permissions, drive handling and restore flow on the target OS.
