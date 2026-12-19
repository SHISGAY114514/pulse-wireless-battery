# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)
import runpy
from pathlib import Path

version = runpy.run_path(str(Path(SPECPATH) / "version.py"))["VERSION"]
tray_files = runpy.run_path(str(Path(SPECPATH) / "tray_art.py"))["bake"](workpath)
panel_files = runpy.run_path(str(Path(SPECPATH) / "glass_renderer.py"))["bake_panel"](workpath)
parts = tuple(map(int, version.split("."))) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=parts, prodvers=parts, OS=0x40004, fileType=1, flags=0),
    kids=[StringFileInfo([StringTable("080404B0", [
        StringStruct("FileDescription", "PULSE 无线设备电量"),
        StringStruct("ProductName", "PULSE"),
        StringStruct("FileVersion", version),
        StringStruct("ProductVersion", version),
        StringStruct("OriginalFilename", "PULSE.exe"),
        StringStruct("LegalCopyright", "PULSE contributors / MIT"),
    ])]), VarFileInfo([VarStruct("Translation", [2052, 1200])])],
)


a = Analysis(
    ['pulse_app.py'],
    pathex=[],
    binaries=[],
    datas=[('pulse.ico', '.'), ('docs/THIRD_PARTY_LICENSES.txt', 'docs'),
           ('assets/devices/zowie-ec2-dw.png', 'assets/devices'),
           ('assets/devices/zowie-u2-ew.png', 'assets/devices')]
          + [(path, '.') for path in tray_files]
          + [(path, 'assets/panel') for path in panel_files] + copy_metadata('Pillow'),
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PULSE',
    version=version_info,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['pulse.ico'],
)
