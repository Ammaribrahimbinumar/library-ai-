# PyInstaller onedir build. Runtime data is stored in the user's data directory.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

fitz_datas, fitz_binaries, fitz_hidden = collect_all("pymupdf")
hidden = (fitz_hidden + collect_submodules("uvicorn") + collect_submodules("fastapi")
          + collect_submodules("libraryai") + ["libraryai.main"])

a = Analysis(
    [str(ROOT / "run_libraryai.py")],
    pathex=[str(ROOT)],
    binaries=fitz_binaries,
    datas=fitz_datas,
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="LibraryAI",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=True,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LibraryAI")
