# LibraryAI release downloads and installers

The README at the repository root contains stable direct-download links for the latest release.

Each successful version-tag release is intended to publish these exact assets:

| OS | Installer | Portable package |
|---|---|---|
| Windows 10/11 x64 | `LibraryAI-Windows-Setup.exe` | `LibraryAI-Windows-Portable.zip` |
| macOS (runner architecture) | `LibraryAI-macOS.dmg` | `LibraryAI-macOS-Portable.zip` |
| Debian/Ubuntu Linux (runner architecture) | `LibraryAI-Linux.deb` | `LibraryAI-Linux-Portable.tar.gz` |

Direct links use GitHub's `releases/latest/download/<asset-name>` route. They automatically point to the newest published release, so the README does not need to change for every version. They return 404 until a first release containing these assets exists.

## Publish a release

Push a version tag such as `v0.2.0`, or open **Actions → Native desktop releases → Run workflow** and enter a version such as `v0.2.0`. Both routes build and smoke-test each OS, package the installer and portable version, and attach all packages to a GitHub Release. The manual workflow creates the release tag if it does not already exist.

## Installation notes

- **Windows:** run `LibraryAI-Windows-Setup.exe`. The installer is unsigned, so SmartScreen may display a warning. Portable ZIP users should extract the complete folder and run `LibraryAI.exe`.
- **macOS:** open `LibraryAI-macOS.dmg` and move/open the app. The app is unsigned and not notarised, so Gatekeeper may block it. Only proceed if you trust the source and verify the release.
- **Debian/Ubuntu:** install the DEB using the system package installer or `sudo apt install ./LibraryAI-Linux.deb`. The portable TAR.GZ contains the executable folder.

These packages do not include optional external tools such as Tesseract, Ollama, FFmpeg/FFprobe or ClamAV. They do not delete the user's catalogue or original files when the app is uninstalled. No duplicate files are automatically deleted.

## Current limitations

Windows setup is not code-signed. macOS is not Developer ID signed or notarised. Linux AppImage and RPM packages are not yet provided. Releases target the architecture of the corresponding GitHub-hosted runner; architecture availability is recorded in release notes.
