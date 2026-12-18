# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for single-file portable Paseo-Easy.exe."""

block_cipher = None

a = Analysis(
    ['engine/entry.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('paseo/managed.json', 'paseo'),
        ('paseo/legacy.json', 'paseo'),
        ('codex/AGENTS.template.md', 'codex'),
        ('engine/ui/wizard.html', 'engine/ui'),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'pydoc'],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Paseo-Easy',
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
)
