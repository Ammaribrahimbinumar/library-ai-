#!/usr/bin/env sh
set -eu
if [ "$(uname -s)" != "Linux" ]; then
  echo "Run this script on Linux; Linux binaries must be built on Linux."
  exit 1
fi
sh "$(dirname "$0")/build_unix.sh"
printf '\nLinux executable: dist/LibraryAI/LibraryAI\n'
