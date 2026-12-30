# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for NestCast Studio Portable (builds BOTH fast portable folder & single-file EXE)."""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = [
    ("ui", "ui"),
    ("assets", "assets"),
]
binaries = []
hiddenimports = [
    "pystray._win32",
    "segno",
    "lameenc",
    "aiohttp",
    "cryptography",
    "scipy.signal",
    "scipy.fft",
    "scipy.special._ufuncs_cxx",
    "scipy.linalg.cython_blas",
    "scipy.linalg.cython_lapack",
]

for pkg in ("webview", "pythonnet", "clr_loader", "av", "pyaudiowpatch", "lameenc"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

for pkg in ("zeroconf", "pychromecast", "pycaw", "comtypes", "nestcast"):
    hiddenimports += collect_submodules(pkg)
    datas += collect_data_files(pkg)

excludes = [
    "tkinter",
    "_tkinter",
    "matplotlib",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "wx",
    "gi",
    "gtk",
    "cefpython3",
    "scipy.tests",
    "numpy.tests",
]

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=list(dict.fromkeys(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# 1. Fast-start Portable Folder build (dist/NestCastStudio-Portable/)
exe_dir = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NestCastStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico",
)

coll = COLLECT(
    exe_dir,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NestCastStudio-Portable",
)

# 2. Single-file Portable EXE build (dist/NestCastStudio-Portable.exe)
exe_onefile = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="NestCastStudio-Portable",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico",
)
