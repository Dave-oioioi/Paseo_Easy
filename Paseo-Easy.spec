# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Windows executable and macOS app."""
import sys
from PyInstaller.utils.hooks import collect_all

mac = sys.platform == 'darwin'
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

for pkg in (() if mac else ('webview', 'clr_loader', 'pythonnet')):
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
    excludes=['tkinter', 'unittest', 'pydoc'] + (['webview'] if mac else []),
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [] if mac else a.binaries,
    [] if mac else a.datas,
    [],
    exclude_binaries=mac,
    name='Paseo-Easy',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=None if mac else 'assets/icon.ico',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

if mac:
    dist = COLLECT(exe, a.binaries, a.datas, name='Paseo-Easy', strip=False, upx=False)
    app = BUNDLE(dist, name='Paseo-Easy.app', bundle_identifier='com.paseoeasy.wizard')
