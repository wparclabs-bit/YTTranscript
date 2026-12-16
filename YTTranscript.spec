# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = Path(SPECPATH)  # noqa: F821 - provided by PyInstaller when executing the spec

datas = []
binaries = []
hiddenimports = []

# Offline assets live read-only inside the bundle (sys._MEIPASS/...).
# Writable state (data/, Output/) stays beside the exe via config_manager.app_root().
for font in sorted((ROOT / "assets" / "fonts").glob("*.ttf")):
    datas.append((str(font), "assets/fonts"))

# Shared provider/model catalogs (M1.3, ADR 0014 §4):
# shared_catalog.shared_dir() reads sys._MEIPASS/shared in frozen mode.
datas.append((str(ROOT / "shared"), "shared"))

# Built React Studio (v1.3). resolve_frontend_dist() reads sys._MEIPASS/frontend/dist.
frontend_dist = ROOT / "frontend" / "dist"
if not (frontend_dist / "index.html").is_file():
    raise SystemExit("frontend/dist/index.html is missing; run `npm run build` in frontend/")
datas.append((str(frontend_dist), "frontend/dist"))

# Pure-Python PDF runtime: collect only the native libs, not optional layout data.
binaries += collect_dynamic_libs("pymupdf")
hiddenimports += ["pymupdf", "pymupdf.mupdf"]

# Phase C WASAPI recorder (ADR 0013): PyAudioWPatch is a single extension
# module (_portaudiowpatch.cp312-win_amd64.pyd, PortAudio statically linked);
# no contrib hook exists, so name both modules explicitly. numpy stays excluded.
hiddenimports += ["pyaudiowpatch", "_portaudiowpatch"]

# Markdown extensions are loaded by name from strings; make them explicit.
hiddenimports += [
    "markdown",
    "markdown.extensions.fenced_code",
    "markdown.extensions.tables",
    "markdown.extensions.sane_lists",
    "markdown.extensions.attr_list",
]

# PyWebView + Edge WebView2 stack (pythonnet/clr_loader + WebView2 native DLLs
# and the webview/js bridge assets). collect_all keeps package-relative paths so
# webview can locate lib/runtimes/win-x64/native/WebView2Loader.dll at runtime.
for package in ("webview", "pythonnet", "clr_loader"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

# M2.1 modular bridge package (also discovered via ui_bridge imports).
hiddenimports += [
    "bridge", "bridge.core", "bridge.settings_bridge", "bridge.ai_bridge",
    "bridge.jobs_bridge", "bridge.library_bridge", "bridge.media_bridge",
    "bridge.watchlist_bridge", "bridge.recorder_bridge",
]

hiddenimports += [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "bottle",
    "proxy_tools",
    "clr",
    "pythonnet",
    "clr_loader",
]


a = Analysis(
    ['src/main.py'],
    pathex=['src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'numpy', 'onnxruntime', 'networkx', 'pymupdf_layout', 'pymupdf4llm',
        # Optional PyMuPDF helpers (to_pandas) must not drag in heavy extras.
        'pandas', 'pyarrow', 'jedi', 'pydantic', 'pydantic_core',
        # v1.1 CustomTkinter/Tk is not imported by the v1.2 PyWebView entrypoint.
        'customtkinter', 'tkinter', '_tkinter', 'tcl', 'tk',
    ],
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
