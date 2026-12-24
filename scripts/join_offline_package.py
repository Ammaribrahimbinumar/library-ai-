"""Join all .partNNN chunks in this folder into their original archive."""
from pathlib import Path
import re

def main() -> int:
    here = Path(__file__).resolve().parent
    groups = {}
    for item in here.iterdir():
        match = re.match(r"^(.*)\.part(\d{3})$", item.name)
        if match:
            groups.setdefault(match.group(1), []).append((int(match.group(2)), item))
    if not groups:
        raise SystemExit("No .partNNN files found. Put every downloaded part beside this script.")
    if len(groups) != 1:
        raise SystemExit("More than one split archive found. Join one archive at a time in a separate folder.")
    name, parts = next(iter(groups.items()))
    parts.sort()
    expected = list(range(1, len(parts) + 1))
    actual = [n for n, _ in parts]
    if actual != expected:
        raise SystemExit(f"Missing archive part(s). Found {actual}; expected {expected}.")
    output = here / name
    with output.open("wb") as target:
        for _, part in parts:
            with part.open("rb") as source:
                while chunk := source.read(8 * 1024 * 1024):
                    target.write(chunk)
    print(f"Joined archive: {output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
