import type { Bootstrap } from "./types";

/**
 * Merge a background `get_bootstrap()` poll into the live snapshot.
 *
 * `onSaved` in App.tsx refreshes STT readiness/status after a key save or a
 * settings save. Replacing the whole bootstrap replaces `config` with a new
 * object identity even when nothing changed; SettingsModal treats that as a
 * fresh snapshot and resets its draft/profile selection.
 */
export function mergeBootstrapStatus(current: Bootstrap, fresh: Bootstrap): Bootstrap {
  return {
    ...current,
    ...(fresh.ffmpeg_status ? { ffmpeg_status: fresh.ffmpeg_status } : {}),
    ...(fresh.stt_key_statuses ? { stt_key_statuses: fresh.stt_key_statuses } : {}),
    ...(fresh.stt_readiness ? { stt_readiness: fresh.stt_readiness } : {}),
    ...(fresh.whisper_status ? { whisper_status: fresh.whisper_status } : {}),
    ...(fresh.recorder_status ? { recorder_status: fresh.recorder_status } : {}),
    ...(fresh.recoverable_sessions
      ? { recoverable_sessions: fresh.recoverable_sessions }
      : {}),
  };
}
