# Anti-429 queue policy

Status: accepted — **still enforced in v1.1/v1.2** (2026-12-02). Never parallelize video fetches, relax the 10-video cap, or remove the sleep flags in the PyWebView bridge.

Videos are fetched sequentially by one worker thread, capped at 10 new unarchived videos per batch, with both `--sleep-requests 1.5` and `--sleep-subtitles 5` on every yt-dlp call plus a randomized 45–75 second cooldown between videos; an HTTP 429 detection halts the queue and notifies the user with no auto-retry. We chose this over parallel fetching and automatic backoff because a 429 from YouTube is a hard signal to stop, and the utility's value depends on not getting the user's IP throttled. The trade-off is slow batches and a deliberately minimized concurrency ceiling.
