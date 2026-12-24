# Installable LibraryAI packages

The native builds can also be packaged for easier installation. These packages are unsigned/unnotarised and are built on native GitHub runners.

## Windows

The release workflow creates:
- `LibraryAI-windows-<architecture>.zip`: portable folder; extract it and run `LibraryAI.exe`.
- `LibraryAI-Setup-0.1.0-x64.exe`: Inno Setup installer with Start Menu shortcut and optional desktop shortcut.

Windows may show SmartScreen because the installer is not code-signed. Only install builds downloaded from this repository's Releases page.

## macOS

The release workflow creates:
- `LibraryAI-macos-<architecture>.zip`: the `.app` bundle.
- `LibraryAI-macos-<architecture>.dmg`: a disk image containing the app.

The app is not Developer ID signed or notarised. Gatekeeper may block first launch; do not bypass this warning unless you trust the downloaded build and have verified its source. Intel and Apple Silicon builds are architecture-specific.

## Linux

The release workflow creates:
- `LibraryAI-linux-<architecture>.tar.gz`: portable executable folder.
- `LibraryAI-linux-<architecture>.deb`: Debian/Ubuntu package installing the app under `/opt/libraryai` and adding an application-menu entry.

The DEB package is architecture-specific and targets Debian-based distributions. Fedora/RPM and AppImage packages are not yet included.

## Data safety

Installing or uninstalling the application does not intentionally remove the user's LibraryAI catalogue or source files. The database location is managed separately by the application. The app does not automatically delete duplicate files.
