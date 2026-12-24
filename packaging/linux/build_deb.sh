#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${LIBRARYAI_VERSION:-0.1.0}"
VERSION="${VERSION#v}"
ARCH="$(dpkg --print-architecture)"
PKG_ROOT="$(mktemp -d)"
trap 'rm -rf "$PKG_ROOT"' EXIT

APP_DIR="$PKG_ROOT/opt/libraryai"
mkdir -p "$APP_DIR" "$PKG_ROOT/usr/bin" "$PKG_ROOT/usr/share/applications" "$PKG_ROOT/usr/share/icons/hicolor/512x512/apps"
DIST_DIR="${LIBRARYAI_DIST_DIR:-$ROOT_DIR/dist}"
cp -a "$DIST_DIR/LibraryAI/." "$APP_DIR/"

cat > "$PKG_ROOT/usr/bin/libraryai" <<'LAUNCHER'
#!/bin/sh
exec /opt/libraryai/LibraryAI "$@"
LAUNCHER
chmod 755 "$PKG_ROOT/usr/bin/libraryai"

install -m 644 "$ROOT_DIR/packaging/linux/libraryai.desktop" "$PKG_ROOT/usr/share/applications/libraryai.desktop"
install -m 644 "$ROOT_DIR/assets/libraryai.png" "$PKG_ROOT/usr/share/icons/hicolor/512x512/apps/libraryai.png"

mkdir -p "$PKG_ROOT/DEBIAN"
cat > "$PKG_ROOT/DEBIAN/control" <<CONTROL
Package: libraryai
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: LibraryAI
Description: Local-first digital library and file intelligence manager
 A desktop application for cataloguing, searching and organising local files.
CONTROL

dpkg-deb --root-owner-group --build "$PKG_ROOT" "$ROOT_DIR/LibraryAI-Linux.deb"
echo "Created $ROOT_DIR/LibraryAI-Linux.deb"
