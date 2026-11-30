# Portable storage and root resolution

Status: accepted

All paths resolve from the folder containing `YTTranscript.exe` when frozen (`Path(sys.executable).parent`) and from the project root during development (`Path(__file__).resolve().parents[1]`); never `os.getcwd()`, `%APPDATA%`, `LocalAppData`, `ProgramData`, or the registry. We chose this because the app must run from any folder or USB drive without admin rights, and a future reader would otherwise assume the conventional Windows user-data locations. The trade-off is that settings do not follow a Windows user profile — portability is deliberately valued over per-user isolation.
