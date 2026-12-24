#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11 or newer is required"'
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller
python scripts/build_icons.py
pyinstaller --noconfirm --clean packaging/LibraryAI.spec
python scripts/smoke_frozen_app.py
printf '\nBuild complete. Check dist/LibraryAI for the platform-specific app bundle.\n'
