# PyInstaller spec for the Windows release (one-folder build, so Qt's LGPL DLLs stay replaceable).
# Build:  pyinstaller packaging/sarredact.spec
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

root = Path(SPECPATH).parent

a = Analysis(
    [str(root / "packaging" / "launch.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("pypdfium2_raw"),
    datas=[],
    hiddenimports=["pypdfium2_raw"],
    excludes=["tkinter", "matplotlib", "numpy", "spacy", "PySide6.QtWebEngineCore",
              "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf"],
    noarchive=False,
)
_unused = ("opengl32sw.dll", "qt6qml", "qt6quick", "qt6pdf", "qt6virtualkeyboard", "qt6opengl.dll")
a.binaries = [b for b in a.binaries if not os.path.basename(b[0]).lower().startswith(_unused)]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SARRedact", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="SARRedact", upx=False)
