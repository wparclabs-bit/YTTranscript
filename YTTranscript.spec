# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)  # noqa: F821 - provided by PyInstaller when executing the spec

datas = []
binaries = []
hiddenimports = []

# Offline v1.1 assets live read-only inside the bundle (sys._MEIPASS/assets/...).
# Writable state (data/, Output/) stays beside the exe via config_manager.app_root().
for font in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
    datas.append((str(font), "assets/fonts"))
datas.append((str(ROOT / "assets" / "js" / "mermaid.min.js"), "assets/js"))

# Markdown extensions are loaded by name from strings; make them explicit.
hiddenimports += [
    "markdown",
    "markdown.extensions.fenced_code",
    "markdown.extensions.tables",
    "markdown.extensions.sane_lists",
    "markdown.extensions.attr_list",
]

tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['src/main.py'],
    pathex=['src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='YTTranscript',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='YTTranscript',
)
