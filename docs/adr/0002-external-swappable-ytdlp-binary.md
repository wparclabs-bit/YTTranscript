# External, swappable yt-dlp binary

Status: accepted

`bin/yt-dlp.exe` stays an external subprocess invoked by `ytdlp_engine.py`; it is never imported into Python and never bundled into the Python package internals. We rejected folding yt-dlp into the app (and rejected ffmpeg, Node, and Deno dependencies) because the deliverable must be a small portable folder with no heavy binaries, downloaded once and replaceable by the user or the SHA-256-verified updater. The cost is subprocess parsing and Windows console suppression (`CREATE_NO_WINDOW`) that an in-process library would not need.
