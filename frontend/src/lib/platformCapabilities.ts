// M1.4 (ADR 0014 §2): PlatformCapabilities presets + normalization.
// Desktop (Windows today, macOS in M4) reports every desktop flag true so
// existing views behave identically to v1.14.0; mobile runtimes flip the
// desktop-only surfaces off. Views read `getBridge().capabilities` and
// hide/adapt only when a flag is false.

import type { HostPlatform, PlatformCapabilities } from "./types";

export const DESKTOP_WINDOWS_CAPABILITIES: PlatformCapabilities = {
  platform: "windows",
  can_download_media: true,
  can_transcribe_local_whisper: true,
  can_record_system_audio: true,
  can_export_pdf: true,
  can_export_html: true,
  can_open_output_folder: true,
  supports_watchlist: true,
  supports_share_intent: false,
};

export const MOBILE_STANDALONE_CAPABILITIES: PlatformCapabilities = {
  platform: "android",
  can_download_media: false,
  can_transcribe_local_whisper: false,
  can_record_system_audio: false,
  can_export_pdf: false,
  can_export_html: false,
  can_open_output_folder: false,
  supports_watchlist: false,
  supports_share_intent: true,
};

/** Backwards-friendly aliases (M1.4 first cut names). */
export const DESKTOP_CAPABILITIES = DESKTOP_WINDOWS_CAPABILITIES;
export const MOBILE_CAPABILITIES = MOBILE_STANDALONE_CAPABILITIES;

const HOST_PLATFORMS: HostPlatform[] = ["windows", "macos", "android", "ios", "web"];

/** Fill missing flags from desktop defaults; unknown platform → "web". */
export function normalizeCapabilities(
  input?: Partial<PlatformCapabilities> | null,
): PlatformCapabilities {
  const raw = (input ?? {}) as Partial<PlatformCapabilities>;
  const platform = HOST_PLATFORMS.includes(raw.platform as HostPlatform)
    ? (raw.platform as HostPlatform)
    : input
      ? "web"
      : DESKTOP_WINDOWS_CAPABILITIES.platform;
  const pick = (key: keyof PlatformCapabilities): boolean =>
    typeof raw[key] === "boolean"
      ? (raw[key] as boolean)
      : DESKTOP_WINDOWS_CAPABILITIES[key] as boolean;
  return {
    platform,
    can_download_media: pick("can_download_media"),
    can_transcribe_local_whisper: pick("can_transcribe_local_whisper"),
    can_record_system_audio: pick("can_record_system_audio"),
    can_export_pdf: pick("can_export_pdf"),
    can_export_html: pick("can_export_html"),
    can_open_output_folder: pick("can_open_output_folder"),
    supports_watchlist: pick("supports_watchlist"),
    supports_share_intent: pick("supports_share_intent"),
  };
}
