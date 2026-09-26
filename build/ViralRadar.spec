# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_submodules,
)


# SPECPATH points to:
#   <project>\build
#
# Therefore the project root is ONE level above it.
ROOT = Path(SPECPATH).parent

hiddenimports = (
    collect_submodules(
        "keyring.backends"
    )
)

datas = [
    (
        str(
            ROOT
            / "resources"
            / "default_profiles"
        ),
        "resources/default_profiles",
    ),
]

a = Analysis(
    [
        str(
            ROOT
            / "run_gui.py"
        )
    ],
    pathex=[
        str(ROOT)
    ],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "tkinter",
    ],
    noarchive=False,
)

pyz = PYZ(
    a.pure
)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ViralRadar",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ViralRadar",
)
