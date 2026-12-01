# Portable storage and root resolution

Status: accepted — **still enforced in v1.1/v1.2** (2026-12-02). The scrubbed `error.log` also resolves at the portable root (`app_root()/error.log`), never `data/` or `_internal/`.

All paths resolve from the folder containing `YTTranscript.exe` when frozen (`Path(sys.executable).parent`) and from the project root during development (`Path(__file__).resolve().parents[1]`); never `os.getcwd()`, `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry. We chose this because the app must run from any folder or USB drive without admin rights, and a future reader would otherwise assume the conventional Windows user-data locations. The trade-off is that settings do not follow a Windows user profile — portability is deliberately valued over per-user isolation.
