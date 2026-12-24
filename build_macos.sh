#!/usr/bin/env sh
set -eu
if [ "$(uname -s)" != "Darwin" ]; then
  echo "Run this script on macOS; macOS apps must be built on macOS."
  exit 1
fi
sh "$(dirname "$0")/build_unix.sh"
printf '\nmacOS app bundle: dist/LibraryAI.app\n'
