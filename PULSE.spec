# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import copy_metadata


a = Analysis(
    ['pulse_app.py'],
    pathex=[],
    binaries=[],
    datas=[('pulse.ico', '.'), ('docs/THIRD_PARTY_LICENSES.txt', 'docs'),
           ('assets/devices/zowie-ec2-dw.png', 'assets/devices'),
           ('assets/devices/zowie-u2-ew.png', 'assets/devices')]
          + copy_metadata('Pillow'),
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
