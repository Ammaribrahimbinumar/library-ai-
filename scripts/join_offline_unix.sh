#!/usr/bin/env sh
set -eu
if [ "$#" -ne 1 ]; then
  echo "Usage: $0 ARCHIVE-NAME (without .partNNN)" >&2
  exit 2
fi
name="$1"
set -- "$name".part???
[ -f "$1" ] || { echo "No numbered parts found for $name" >&2; exit 1; }
cat "$name".part??? > "$name"
echo "Joined $name"
