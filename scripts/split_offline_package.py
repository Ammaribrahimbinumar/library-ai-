"""Split large offline archives into GitHub-release-safe chunks."""
from __future__ import annotations
import argparse
from pathlib import Path

CHUNK_SIZE = 1_800 * 1024 * 1024

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    args = parser.parse_args()
    source = Path(args.archive)
    total = source.stat().st_size
    count = (total + CHUNK_SIZE - 1) // CHUNK_SIZE
    with source.open("rb") as stream:
        for index in range(1, count + 1):
            part = source.with_name(f"{source.name}.part{index:03d}")
            remaining = CHUNK_SIZE
            with part.open("wb") as output:
                while remaining:
                    chunk = stream.read(min(8 * 1024 * 1024, remaining))
                    if not chunk:
                        break
                    output.write(chunk)
                    remaining -= len(chunk)
            print(f"Created {part.name}")
    print(f"{count} parts; download every part, then join them in filename order.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
