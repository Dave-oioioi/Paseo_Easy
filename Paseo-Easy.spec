# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for single-file portable Paseo-Easy.exe."""
from PyInstaller.utils.hooks import collect_all

block_cipher = None

extra_datas = [
    ('paseo/managed.json', 'paseo'),
    ('paseo/legacy.json', 'paseo'),
    ('codex/AGENTS.template.md', 'codex'),
    ('engine/ui/wizard.html', 'engine/ui'),
    ('assets/icon.svg', 'assets'),
    ('assets/icon.ico', 'assets'),
]
extra_binaries = []
extra_hidden = []

for pkg in ('webview', 'clr_loader', 'pythonnet'):
    try:
        d, b, h = collect_all(pkg)
        extra_datas += d
        extra_binaries += b
        extra_hidden += h
    except Exception:
        pass

a = Analysis(
    ['engine/entry.py'],
    pathex=['.'],
    binaries=extra_binaries,
    datas=extra_datas,
    hiddenimports=extra_hidden,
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
    icon='assets/icon.ico',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
