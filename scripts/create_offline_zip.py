"""Create a ZIP64 offline package without PowerShell's 2 GB Compress-Archive limit."""
from __future__ import annotations
import argparse
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("output")
    args = parser.parse_args()
    root = Path(args.folder)
    output = Path(args.output)
    files = [p for p in root.rglob("*") if p.is_file()]
    with ZipFile(output, "w", compression=ZIP_STORED, allowZip64=True) as archive:
        for path in files:
            archive.write(path, Path(root.name) / path.relative_to(root))
            print(f"Added {path.relative_to(root)}", flush=True)
    print(f"Created ZIP64 archive {output} ({output.stat().st_size} bytes)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
