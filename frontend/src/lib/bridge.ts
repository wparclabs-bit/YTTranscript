import { MockBridge } from "./mockBridge";
import {
  DESKTOP_CAPABILITIES,
  normalizeCapabilities,
} from "./platformCapabilities";
import type { PlatformCapabilities } from "./types";
import type {
  AudioDevicesResponse,
  AudioTestPayload,
  Bridge,
  DeleteRecordingResult,
  Envelope,
  MediaFileInfo,
  MediaJobPayload,
  MediaJobResult,
  RecoverRecordingResult,
  RecorderStatus,
  RecordingSessionsResponse,
  ShutdownRecorderResult,
  StartMetaSummaryPayload,
  StartRecordingPayload,
  SttProvider,
  TranscribeRecordingPayload,
  TranscribeRecordingResult,
  UiLanguage,
  YtEvent,
} from "./types";

class RealBridge implements Bridge {
  readonly mode = "real" as const;
  private _capabilities: PlatformCapabilities = { ...DESKTOP_CAPABILITIES };

  get capabilities(): PlatformCapabilities {
    return this._capabilities;
  }
  private listeners = new Set<(event: YtEvent) => void>();

  constructor() {
    window.__ytEvent = (event: YtEvent) => {
      this.listeners.forEach((listener) => listener(event));
    };
  }

  subscribe(listener: (event: YtEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(eventType: string, payload: Record<string, unknown>): void {
    const event = { type: eventType, payload };
    this.listeners.forEach((listener) => listener(event));
  }

  private async call<T = any>(method: string, ...args: unknown[]): Promise<Envelope<T>> {
    const api = window.pywebview?.api;
    if (!api || typeof api[method] !== "function") {
      return { ok: false, error: `Bridge method unavailable: ${method}` };
    }
    try {
      return (await api[method](...args)) as Envelope<T>;
    } catch (error) {
      return { ok: false, error: String(error) };
    }
  }

  async getPlatformCapabilities(): Promise<PlatformCapabilities> {
    try {
      const result = await this.call("get_platform_capabilities");
      if (result.ok && result.data) {
        this._capabilities = normalizeCapabilities(result.data);
      }
    } catch {
      // Fall through to the last known (desktop-default) capabilities.
    }
    return this._capabilities;
  }

  async get_bootstrap() {
    const result = await this.call("get_bootstrap");
    // M1.4: Python mirror is authoritative for the desktop host (e.g.
    // macOS in M4); adopt it once bootstrap lands. Desktop default
    // applies until then, so first paint is already regression-free.
    if (result.ok && result.data?.platform_capabilities) {
      this._capabilities = normalizeCapabilities(result.data.platform_capabilities);
    }
    return result;
  }
  save_settings(patch: Record<string, unknown>) { return this.call("save_settings", patch); }
  setUiLanguage(lang: UiLanguage) { return this.call("set_ui_language", lang); }
  inspect_urls(text: string) { return this.call("inspect_urls", text); }
  start_download_batch(text: string, overrides?: Record<string, unknown>) {
    return this.call("start_download_batch", text, overrides ?? null);
  }
  toggle_pause_download() { return this.call("toggle_pause_download"); }
  cancel_active_job() { return this.call("cancel_active_job"); }
  discover_transcripts_from_paths(paths: string[]) {
    return this.call("discover_transcripts_from_paths", paths);
  }
  start_summary_batch(
    paths: string[],
    presetId: string,
    customPromptText?: string | null,
    overwrite = false,
    exportPdf = true,
  ) {
    return this.call(
      "start_summary_batch",
      paths,
      presetId,
      customPromptText ?? null,
      overwrite,
      exportPdf,
    );
  }
  export_single_pdf(mdPath: string) { return this.call("export_single_pdf", mdPath); }
  inspectMetaSources(itemIds: string[]) { return this.call("inspect_meta_sources", itemIds); }
  startMetaSummary(payload: StartMetaSummaryPayload) { return this.call("start_meta_summary", payload); }
  export_markdown_to_html(mdPath: string, theme: "light" | "dark" = "light") {
    return this.call("export_markdown_to_html", mdPath, theme);
  }
  export_document_bundle(mdPath: string, folder = "") {
    return this.call("export_document_bundle", mdPath, folder);
  }
  render_mermaid_editorial_batch(
    items: { id: string; source: string }[],
    theme: "light" | "dark" = "light",
  ) {
    return this.call("render_mermaid_editorial_batch", items, theme);
  }
  render_flowchart(text: string, theme: "light" | "dark" = "light") {
    return this.call("render_flowchart", text, theme);
  }
  render_mermaid_editorial(
    source: string,
    theme: "light" | "dark" = "light",
    title = "",
  ) {
    return this.call("render_mermaid_editorial", source, theme, title);
  }
  export_flowchart_svg(mdPath: string, theme: "light" | "dark" = "light") {
    return this.call("export_flowchart_svg", mdPath, theme);
  }
  export_flowchart_html(mdPath: string, theme: "light" | "dark" = "light") {
    return this.call("export_flowchart_html", mdPath, theme);
  }
  list_presets() { return this.call("list_presets"); }
  save_preset(
    presetId: string,
    systemPrompt: string,
    name?: string | null,
    fileTag?: string | null,
  ) {
    return this.call("save_preset", presetId, systemPrompt, name ?? null, fileTag ?? null);
  }
  reset_preset(presetId: string) { return this.call("reset_preset", presetId); }
  reset_all_presets() { return this.call("reset_all_presets"); }
  delete_preset(preset_id: string) { return this.call("delete_preset", preset_id); }
  export_presets_pack() { return this.call("export_presets_pack"); }
  import_presets_pack() { return this.call("import_presets_pack"); }
  open_user_guide(lang?: "en" | "id") { return this.call("open_user_guide", lang ?? null); }
  get_library(query = "", channel = "") { return this.call("get_library", query, channel); }
  rename_library_item(itemId: string, newTitle: string) {
    return this.call("rename_library_item", itemId, newTitle);
  }
  delete_library_item(itemId: string) { return this.call("delete_library_item", itemId); }
  read_library_document(path: string) { return this.call("read_library_document", path); }
  get_thumbnail_data_url(path: string) { return this.call("get_thumbnail_data_url", path); }
  test_ai_connection(payload: Record<string, unknown>) {
    return this.call("test_ai_connection", payload);
  }
  fetch_ai_models(payload: Record<string, unknown>) {
    return this.call("fetch_ai_models", payload);
  }
  upsert_ai_profile(payload: Record<string, unknown>) {
    return this.call("upsert_ai_profile", payload);
  }
  delete_ai_profile(profileId: string) {
    return this.call("delete_ai_profile", profileId);
  }
  set_profile_api_key(profileId: string, apiKey: string) {
    return this.call("set_profile_api_key", profileId, apiKey);
  }
  clear_profile_api_key(profileId: string) {
    return this.call("clear_profile_api_key", profileId);
  }
  reset_corrupt_vault() {
    return this.call("reset_corrupt_vault");
  }
  set_active_ai_selection(profileId: string, model = "") {
    return this.call("set_active_ai_selection", profileId, model);
  }
  toggle_saved_model(profileId: string, model: string, label: string | null = null) {
    return this.call("toggle_saved_model", profileId, model, label);
  }
  update_saved_model_preset(
    savedId: string,
    updates: import("./types").AiSavedModelPresetUpdates,
  ) {
    return this.call("update_saved_model_preset", savedId, updates);
  }
  remove_recent_model(profileId: string, model: string) {
    return this.call("remove_recent_model", profileId, model);
  }
  check_app_update(force = false) { return this.call("check_app_update", force); }
  dismiss_app_update(version: string) { return this.call("dismiss_app_update", version); }
  pick_obsidian_vault_dir() { return this.call("pick_obsidian_vault_dir"); }
  export_summary_to_obsidian(mdPath: string) { return this.call("export_summary_to_obsidian", mdPath); }
  set_notion_token(token: string) { return this.call("set_notion_token", token); }
  clear_notion_token() { return this.call("clear_notion_token"); }
  test_notion_connection(payload: Record<string, unknown>) {
    return this.call("test_notion_connection", payload);
  }
  export_summary_to_notion(mdPath: string) { return this.call("export_summary_to_notion", mdPath); }
  list_watchlist() { return this.call("list_watchlist"); }
  add_watch_item(payload: { url: string; label?: string; max_items?: number }) {
    return this.call("add_watch_item", payload);
  }
  update_watch_item(
    itemId: string,
    patch: Partial<Pick<import("./types").WatchItem, "label" | "url" | "kind" | "max_items" | "enabled">>,
  ) {
    return this.call("update_watch_item", itemId, patch);
  }
  delete_watch_item(itemId: string) { return this.call("delete_watch_item", itemId); }
  dismiss_watch_videos(itemId: string, videoIds: string[]) {
    return this.call("dismiss_watch_videos", itemId, videoIds);
  }
  sync_watchlist(itemId: string | null = null) {
    return this.call("sync_watchlist", itemId);
  }
  update_ytdlp() { return this.call("update_ytdlp"); }
  get_ffmpeg_status() { return this.call("get_ffmpeg_status"); }
  install_ffmpeg() { return this.call("install_ffmpeg"); }
  get_whisper_status() { return this.call("get_whisper_status"); }
  install_whisper_binary(variant: string) { return this.call("install_whisper_binary", variant); }
  install_whisper_model(modelId: string) { return this.call("install_whisper_model", modelId); }
  delete_whisper_model(modelId: string) { return this.call("delete_whisper_model", modelId); }
  cancel_whisper_download() { return this.call("cancel_whisper_download"); }
  pick_media_file() { return this.call<MediaFileInfo | null>("pick_media_file"); }
  start_media_job(payload: MediaJobPayload) {
    return this.call<MediaJobResult>("start_media_job", payload);
  }
  list_audio_devices() {
    return this.call<AudioDevicesResponse>("list_audio_devices");
  }
  get_recorder_status() {
    return this.call<RecorderStatus>("get_recorder_status");
  }
  start_recording(payload: StartRecordingPayload) {
    return this.call<RecorderStatus>("start_recording", payload);
  }
  pause_recording() { return this.call<RecorderStatus>("pause_recording"); }
  resume_recording() { return this.call<RecorderStatus>("resume_recording"); }
  stop_recording() { return this.call<RecorderStatus>("stop_recording"); }
  start_audio_test(payload: AudioTestPayload) {
    return this.call<RecorderStatus>("start_audio_test", payload);
  }
  stop_audio_test() { return this.call<RecorderStatus>("stop_audio_test"); }
  list_recording_sessions() {
    return this.call<RecordingSessionsResponse>("list_recording_sessions");
  }
  recover_recording_session(sessionId: string) {
    return this.call<RecoverRecordingResult>("recover_recording_session", sessionId);
  }
  delete_recording_session(sessionId: string) {
    return this.call<DeleteRecordingResult>("delete_recording_session", sessionId);
  }
  transcribe_recording_session(payload: TranscribeRecordingPayload) {
    return this.call<TranscribeRecordingResult>(
      "transcribe_recording_session",
      payload,
    );
  }
  shutdown_recorder() {
    return this.call<ShutdownRecorderResult>("shutdown_recorder");
  }
  set_stt_api_key(provider: SttProvider, apiKey: string) {
    return this.call("set_stt_api_key", provider, apiKey);
  }
  clear_stt_api_key(provider: SttProvider) { return this.call("clear_stt_api_key", provider); }
  test_stt_connection(provider: SttProvider, modelId?: string) {
    return modelId
      ? this.call("test_stt_connection", provider, modelId)
      : this.call("test_stt_connection", provider);
  }
  clear_archive() { return this.call("clear_archive"); }
  open_output_folder() { return this.call("open_output_folder"); }
  open_result_folder(path?: string) { return this.call("open_result_folder", path ?? ""); }
  open_archive_file() { return this.call("open_archive_file"); }
  open_path(path: string) { return this.call("open_path", path); }
  reveal_in_explorer(path: string) { return this.call("reveal_in_explorer", path); }
  open_external_url(url: string) { return this.call("open_external_url", url); }
  read_clipboard() { return this.call("read_clipboard"); }
  report_probe(payload: Record<string, unknown>) { return this.call("report_probe", payload); }
  pick_url_txt_file() { return this.call("pick_url_txt_file"); }
  pick_cookies_file() { return this.call("pick_cookies_file"); }
  pick_transcript_files() { return this.call("pick_transcript_files"); }
  pick_transcript_folder() { return this.call("pick_transcript_folder"); }
  shutdown() { return this.call("shutdown"); }
}

let singleton: Bridge | null = null;

export function getBridge(): Bridge {
  if (!singleton) {
    singleton = window.pywebview?.api ? new RealBridge() : new MockBridge();
  }
  return singleton;
}

export const bridge = {
  get current(): Bridge {
    return getBridge();
  },
};

export type { Bridge, Envelope };
