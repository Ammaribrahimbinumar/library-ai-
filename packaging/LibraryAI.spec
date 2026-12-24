# Native PyInstaller builds: Windows/Linux executable folder, macOS .app bundle.
from pathlib import Path
import sys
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
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LibraryAI")

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="LibraryAI.app",
        bundle_identifier="org.paksparks.libraryai",
        info_plist={
            "CFBundleName": "LibraryAI",
            "CFBundleDisplayName": "LibraryAI",
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "LSMinimumSystemVersion": "10.15",
            "NSHighResolutionCapable": True,
        },
    )
