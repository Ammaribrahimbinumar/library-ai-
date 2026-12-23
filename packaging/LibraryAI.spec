# PyInstaller onedir build. Local data remains outside the executable bundle.
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("uvicorn") + collect_submodules("fitz")
a = Analysis(
    ["run_libraryai.py"], pathex=[], binaries=[], datas=[], hiddenimports=hidden,
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LibraryAI", debug=False,
          bootloader_ignore_signals=False, strip=False, upx=True, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, name="LibraryAI")
