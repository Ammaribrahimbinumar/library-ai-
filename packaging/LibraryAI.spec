# Native PyInstaller builds: Windows/Linux executable folder, macOS .app bundle.
from pathlib import Path
import sys
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ASSETS = ROOT / "assets"
if sys.platform == "win32":
    APP_ICON = str(ASSETS / "libraryai.ico")
elif sys.platform == "darwin":
    APP_ICON = str(ASSETS / "libraryai.icns")
else:
    APP_ICON = None
fitz_datas, fitz_binaries, fitz_hidden = collect_all("pymupdf")
zstd_datas, zstd_binaries, zstd_hidden = collect_all("zstandard")
bundled_ai_datas = []
if __import__("os").environ.get("LIBRARYAI_INCLUDE_AI_BUNDLE") == "1":
    bundled_ai = ROOT / "bundled-ai"
    if not (bundled_ai / "runtime").is_dir() or not (bundled_ai / "models" / "manifests").is_dir():
        raise SystemExit("AI-included build requested, but bundled-ai runtime/model payload is missing.")
    bundled_ai_datas.append((str(bundled_ai), "bundled-ai"))
hidden = (fitz_hidden + collect_submodules("uvicorn") + collect_submodules("fastapi")
          + collect_submodules("libraryai") + ["libraryai.main"])

a = Analysis(
    [str(ROOT / "run_libraryai.py")],
    pathex=[str(ROOT)],
    binaries=fitz_binaries + zstd_binaries,
    datas=fitz_datas + zstd_datas + bundled_ai_datas,
    hiddenimports=hidden + zstd_hidden,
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
    console=False, icon=APP_ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="LibraryAI")


# Separate console helper used by the Windows installer to download and install
# the local Ollama runtime/model before the installer finishes.
ai_a = Analysis(
    [str(ROOT / "install_ai.py")],
    pathex=[str(ROOT)],
    binaries=fitz_binaries + zstd_binaries,
    datas=fitz_datas + zstd_datas,
    hiddenimports=hidden + zstd_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
ai_pyz = PYZ(ai_a.pure)
ai_exe = EXE(
    ai_pyz, ai_a.scripts, ai_a.binaries, ai_a.datas, [],
    name="LibraryAI-AI-Setup",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=True,
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="LibraryAI.app",
        bundle_identifier="org.paksparks.libraryai",
        icon=str(ASSETS / "libraryai.icns"),
        info_plist={
            "CFBundleName": "LibraryAI",
            "CFBundleDisplayName": "LibraryAI",
            "CFBundleIconFile": "libraryai.icns",
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "LSMinimumSystemVersion": "10.15",
            "NSHighResolutionCapable": True,
        },
    )
