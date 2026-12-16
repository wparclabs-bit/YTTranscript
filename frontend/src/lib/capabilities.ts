// M1.4 (ADR 0014 §2): pure capability-gating helpers.
// Kept DOM-free so nav/settings/view visibility is unit-testable without
// rendering. Desktop caps (all true) leave every surface visible — the
// zero-regression guarantee for the Windows runtime.

import type { PlatformCapabilities, SettingsSection, ViewId } from "./types";

export type NavVisibility = {
  batch: boolean;
  live: boolean;
  import: boolean;
  manual: boolean;
  watchlist: boolean;
};

/** Rail nav visibility. Meetings entries hide only when the host can do
 * none of record/transcribe-local/download (spec M1.4 §3.1). */
export function visibleNavItems(caps: PlatformCapabilities): NavVisibility {
  const meetings = caps.can_record_system_audio || caps.can_transcribe_local_whisper || caps.can_download_media;
  return {
    batch: true,
    live: caps.can_record_system_audio,
    import: meetings,
    manual: true,
    watchlist: caps.supports_watchlist,
  };
}

/** Settings sections: Transcription (local Whisper surface) is desktop-only. */
export function visibleSettingsSections(
  caps: PlatformCapabilities,
): { transcription: boolean } {
  return { transcription: caps.can_transcribe_local_whisper };
}

export function canShowPdfExport(caps: PlatformCapabilities): boolean {
  return caps.can_export_pdf;
}

export function canShowHtmlExport(caps: PlatformCapabilities): boolean {
  return caps.can_export_html;
}

export function canShowOpenFolder(caps: PlatformCapabilities): boolean {
  return caps.can_open_output_folder;
}

export function canShowAutoTranscribeNoCaption(caps: PlatformCapabilities): boolean {
  return caps.can_transcribe_local_whisper;
}

export function canShowYtdlpUpdate(caps: PlatformCapabilities): boolean {
  return caps.can_download_media;
}

/** Fall back to the always-available New Batch view when the active view
 * becomes unavailable under the current capabilities. */
export function fallbackView(view: ViewId, caps: PlatformCapabilities): ViewId {
  if (view === "watchlist" && !caps.supports_watchlist) return "batch";
  if (view === "meetings") {
    const nav = visibleNavItems(caps);
    if (!nav.live && !nav.import) return "batch";
  }
  return view;
}

export type ModelDiscoveryNotice = "soft" | "error" | null;

/**
 * M2.2: classify a /models fetch outcome. `soft` = endpoint offers no
 * model listing (404/405/501/empty) — manual model entry still works, so
 * the UI shows a neutral notice instead of an error. `error` = hard
 * failure (auth/network/vault) that the user must fix.
 */
export function modelDiscoveryNotice(result: {
  ok: boolean;
  discovery_unsupported?: boolean;
}): ModelDiscoveryNotice {
  if (result.ok) return null;
  return result.discovery_unsupported ? "soft" : "error";
}

/** Section shown when the requested settings section is gated off. */
export function fallbackSettingsSection(
  section: SettingsSection,
  caps: PlatformCapabilities,
): SettingsSection {
  if (section === "transcription" && !visibleSettingsSections(caps).transcription) {
    return "ai";
  }
  return section;
}
