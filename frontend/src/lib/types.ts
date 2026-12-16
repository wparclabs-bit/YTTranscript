export type AiProviderKind = "openai_compatible" | "anthropic" | "gemini";

/** v1.12.0 Wave 1: application interface language only (never content language). */
export type UiLanguage = "en" | "id";

/**
 * v1.13.0 Wave 1 contract: actual token counts reported by the provider.
 * Never estimated; `partial` means some calls reported no usage.
 */
export type TokenUsage = {
  provider: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  calls: number;
  partial: boolean;
};

export type AiApiKeyStatus = "configured" | "missing" | "locked_other_pc" | "corrupt";

/** M1.4 (ADR 0014 §2): host runtime identity for capability gating. */
export type HostPlatform = "windows" | "macos" | "android" | "ios" | "web";

/**
 * M1.4: serializable cross-platform capability contract. Desktop runtimes
 * report every desktop flag true; mobile runtimes (M3+) report the
 * desktop-only surfaces false so views can hide them without forking.
 */
export interface PlatformCapabilities {
  platform: HostPlatform;
  can_download_media: boolean;
  can_transcribe_local_whisper: boolean;
  can_record_system_audio: boolean;
  can_export_pdf: boolean;
  can_export_html: boolean;
  can_open_output_folder: boolean;
  supports_watchlist: boolean;
  supports_share_intent: boolean;
}

/** Non-secret Provider Profile metadata. Keys never appear here (ADR 0009). */
export type AiProfile = {
  id: string;
  label: string;
  kind: AiProviderKind;
  base_url: string;
  default_model: string;
  requires_key: boolean;
  api_key_status?: AiApiKeyStatus;
  api_key_hint?: string;
};

export type AiSavedModel = {
  id: string;
  profile_id: string;
  model: string;
  label: string;
  pinned_at: string;
  /** M2.3 rich overrides (all optional; absent/null = provider default). */
  chunk_char_limit?: number | null;
  max_tokens?: number | null;
  temperature?: number | null;
  prompt_preset_id?: string | null;
};

/** M2.3: allowlisted fields writable via ``update_saved_model_preset``. */
export type AiSavedModelPresetUpdates = {
  chunk_char_limit?: number | null;
  max_tokens?: number | null;
  temperature?: number | null;
  prompt_preset_id?: string | null;
};

export type AiRecentModel = {
  profile_id: string;
  model: string;
  last_used_at: string;
};

export type AiConnectionPayload = {
  profile_id?: string;
  kind?: AiProviderKind;
  base_url?: string;
  model?: string;
  transient_api_key?: string;
};

export type Config = {
  cooldown_min_sec: number;
  cooldown_max_sec: number;
  max_batch_size: number;
  use_archive: boolean;
  cookies_path: string;
  output_dir: string;
  strip_non_speech: boolean;
  paragraph_pause_sec: number;
  ai_auto_summarize: boolean;
  config_schema_version: number;
  ai_profiles: AiProfile[];
  ai_active_profile_id: string;
  ai_active_model: string;
  ai_saved_models: AiSavedModel[];
  ai_recent_models: AiRecentModel[];
  /** Legacy mirrors synced from the active profile; no key field exists. */
  ai_api_base_url: string;
  ai_model: string;
  ai_selected_preset: string;
  ai_chunk_char_limit: number;
  ai_export_pdf: boolean;
  ai_export_html: boolean;
  ai_overwrite_existing: boolean;
  app_update_check_on_startup: boolean;
  app_update_dismissed_version: string;
  obsidian_vault_dir: string;
  obsidian_subfolder: string;
  obsidian_auto_export: boolean;
  notion_parent_id: string;
  notion_parent_type: "page" | "database";
  notion_auto_export: boolean;
  /** Write-only Notion token fields (v1.7.0 Stage 2): status/hint only, never the token. */
  notion_token_status?: AiApiKeyStatus;
  notion_token_hint?: string;
  /** v1.8.0 Stage 2 cloud STT (ADR 0011): non-secret choices only. */
  stt_provider: SttProvider;
  stt_model: string;
  stt_language: SttLanguage;
  stt_diarize: boolean;
  stt_speechmatics_region: SttRegion;
  stt_chunk_minutes: number;
  stt_reuse_gemini_ai_key: boolean;
  stt_delete_temp_audio: boolean;
  /** Phase B Slice B1 (ADR 0012): installed local whisper.cpp sidecar variant. */
  stt_whisper_variant: WhisperVariant;
  /** v1.8.0 Stage 3: transcribe YouTube videos that have no captions. */
  auto_transcribe_no_caption: boolean;
  /** v1.12.0 Wave 1: interface language only; never transcript/summary output language. */
  ui_language: UiLanguage;
  /** M1.2: vault health surfaced on the safe config payload (read-only). */
  vault_status?: string;
  vault_warning?: string;
};

export type SttProvider =
  | "gemini"
  | "speechmatics"
  | "deepgram"
  | "assemblyai"
  | "whisper_local";
export type SttLanguage = "id_en" | "id" | "en" | "auto";
export type SttRegion = "eu1" | "us1" | "au1";
export type SttKeyStatus = AiApiKeyStatus | "reusing_ai_profile";

/** Write-only STT key metadata: status + masked hint only, never a raw key. */
export type SttKeyInfo = {
  status: SttKeyStatus;
  hint: string;
  reused_from_ai: boolean;
};

export type SttKeyStatuses = Record<SttProvider, SttKeyInfo>;

/** Boolean-only readiness for the pre-flight UI. Never a key, hint or length. */
export type SttReadiness = {
  ready: boolean;
  configured: boolean;
  reused_from_ai: boolean;
  locked: boolean;
};

export type SttReadinessMap = Record<SttProvider, SttReadiness>;

export type SttKeyResult = {
  provider: SttProvider;
  stt_key_statuses: SttKeyStatuses;
  stt_readiness: SttReadinessMap;
  config: Config;
};

export type SttConnectionResult = {
  ok: boolean;
  message: string;
  status_code: number | null;
  provider: SttProvider;
  api_key_status: SttKeyStatus;
  reused_from_ai: boolean;
};

/** Phase B Slice B1 (ADR 0012): local whisper.cpp sidecar variants. */
export type WhisperVariant = "cpu" | "blas" | "cuda12" | "cuda11";

export type WhisperHardwareInfo = {
  cpu_threads: number;
  gpu_name: string | null;
  driver_version: string | null;
  cuda_version: string | null;
  nvidia_smi: boolean;
  recommended_variant: WhisperVariant;
};

export type WhisperBinaryManifest = {
  tag?: string;
  variant?: string;
  asset?: string;
  sha256?: string;
  bytes?: number;
  installed_at?: string;
};

export type WhisperBinaryStatus = {
  available: boolean;
  variant: string;
  path: string;
  version: string;
  manifest: WhisperBinaryManifest;
};

export type WhisperModelItem = {
  id: string;
  file: string;
  size: number;
  sha256: string;
  url: string;
  downloaded: boolean;
  path: string;
  size_bytes: number;
};

/** Breakdown behind the boolean readiness entry for ``whisper_local``. */
export type WhisperReadiness = {
  ready: boolean;
  binary: boolean;
  model: boolean;
  ffmpeg: boolean;
};

/**
 * Payload of ``get_whisper_status`` (full, with hardware) and the lighter
 * ``whisper_status`` bootstrap field (hardware omitted there).
 */
export type WhisperStatusPayload = {
  hardware?: WhisperHardwareInfo | null;
  binary: WhisperBinaryStatus;
  models: WhisperModelItem[];
  readiness: WhisperReadiness;
  active_model: string;
  active_variant: string;
};

export type NotionParentType = "page" | "database";

/** Payload for `test_notion_connection`; a transient token is never saved by testing. */
export type NotionConnectionPayload = {
  notion_parent_id?: string;
  notion_parent_type?: NotionParentType;
  parent_id?: string;
  parent_type?: NotionParentType;
  transient_notion_token?: string;
};

export type NotionConnectionResult = {
  ok: boolean;
  message: string;
  status_code: number | null;
  parent_id: string;
  parent_type: NotionParentType;
};

export type NotionTokenResult = {
  ok: boolean;
  notion_token_status: AiApiKeyStatus;
  notion_token_hint: string;
  config: Config;
};

export type ObsidianExportResult = {
  ok: boolean;
  path: string | null;
  message: string;
  assets: string[];
};

export type NotionExportResult = {
  ok: boolean;
  page_id: string;
  page_url: string;
  url: string;
  message: string;
  status_code: number | null;
  blocks_count: number;
};

export type AppUpdateStatus = "up_to_date" | "update_available" | "error";

/** Structured app-update check result (mirrors `updater.AppUpdateResult`). */
export type AppUpdateResult = {
  status: AppUpdateStatus;
  current_version: string;
  latest_version: string;
  release_url: string;
  release_notes_excerpt: string;
  published_at: string;
  checked_at: string;
  message: string;
};

export type FfmpegSource = "bundled_sidecar" | "system_path" | "missing";

/** Structured audio-engine status (mirrors `audio_engine.FfmpegStatus`). */
export type FfmpegStatus = {
  available: boolean;
  source: FfmpegSource;
  path: string;
  version: string;
  can_install: boolean;
};

/** v1.8.0 Stage 3 meeting / local-media intake. */
export type MediaMode = "meeting" | "local_media";

export type MediaFileInfo = {
  path: string;
  name: string;
  ext: string;
  size_bytes: number;
  title: string;
};

export type MediaJobPayload = {
  file_path: string;
  mode: MediaMode;
  title?: string;
  participants?: string;
  preset_id?: string;
  auto_summarize?: boolean;
  provider_profile_id?: string;
};

export type MediaJobResult = {
  started: boolean;
  title: string;
  mode: MediaMode;
  document_dir: string;
};

/** Phase C (ADR 0013): live WASAPI recorder types. */
export type RecorderState =
  | "idle"
  | "recording"
  | "paused"
  | "testing"
  | "stopped"
  | "error"
  | "unknown";

export type CaptureMode = "dual" | "mic_only" | "system_only";

/** Device metadata from the device picker (ADR 0013 §3). */
export type AudioDeviceInfo = {
  index: number;
  name: string;
  host_api: string;
  sample_rate: number;
  channels: number;
  max_output_channels: number;
  is_loopback: boolean;
  is_default: boolean;
};

export type AudioDevicesResponse = {
  available: boolean;
  error: string | null;
  mics: AudioDeviceInfo[];
  loopbacks: AudioDeviceInfo[];
  default_mic_index: number | null;
  default_loopback_index: number | null;
};

/** Device reference stored inside a session manifest (no host/loopback flags). */
export type RecorderDeviceRef = {
  index: number;
  name: string;
  sample_rate: number;
  channels: number;
};

/** Normalized RMS/peak/dBFS for one track. */
export type TrackLevel = {
  rms: number;
  peak: number;
  dbfs: number;
};

/** Dedicated ~7 Hz meter event — never routed through the log buffer. */
export type RecorderLevelEvent = {
  state: RecorderState | string;
  session_id: string | null;
  active_duration_sec: number;
  mic: TrackLevel | null;
  system: TrackLevel | null;
  mic_silent_warning: boolean;
};

export type RecorderTrackStatus = {
  device_index: number;
  format: string;
  channels: number;
  sample_rate: number;
  frames_written: number;
};

/** One local recording session summary (bridge contract). */
export type RecordingSessionSummary = {
  session_id: string;
  status: string;
  mode: CaptureMode | null;
  started_at: string | null;
  ended_at: string | null;
  active_duration_sec: number;
  segments: number;
  size_bytes: number;
  has_mic_signal: boolean;
  has_system_signal: boolean;
  transcribed_at: string | null;
  output_dir: string | null;
  devices: Record<string, RecorderDeviceRef | null>;
};

/** Full recorder status snapshot (bridge `get_recorder_status`). */
export type RecorderStatus = {
  state: RecorderState;
  session_id: string | null;
  mode: CaptureMode | null;
  active_duration_sec: number;
  levels: { mic: TrackLevel | null; system: TrackLevel | null };
  devices: { mic: RecorderDeviceRef | null; system: RecorderDeviceRef | null };
  tracks: Partial<Record<"mic" | "system", RecorderTrackStatus>>;
  mic_silent_warning: boolean;
  disk_warning: boolean;
  disk_free_bytes: number | null;
  error: string | null;
  backend_available: boolean;
  worker_alive: boolean;
  manifest_status: string | null;
  segments: number;
  warnings: string[];
  recoverable_sessions: RecordingSessionSummary[];
};

export type StartRecordingPayload = {
  mode: CaptureMode;
  mic_device_index?: number | null;
  loopback_device_index?: number | null;
};

export type AudioTestPayload = StartRecordingPayload & {
  duration_sec?: number;
};

export type TranscribeRecordingPayload = {
  session_id: string;
  title?: string;
  participants?: string;
  preset_id?: string;
  auto_summarize?: boolean;
  delete_recording_after?: boolean;
  local_speaker?: string;
};

export type RecordingSessionsResponse = {
  sessions: RecordingSessionSummary[];
};

export type RecoverRecordingResult = {
  session: RecordingSessionSummary;
  recoverable_sessions: RecordingSessionSummary[];
};

export type DeleteRecordingResult = {
  deleted: boolean;
  session_id: string;
};

export type TranscribeRecordingResult = {
  started: boolean;
  session_id: string;
  title: string;
  preset_id: string;
  auto_summarize: boolean;
  delete_recording_after: boolean;
};

export type ShutdownRecorderResult = {
  stopped: boolean;
  status?: RecorderStatus;
};

export type Preset = {
  id: string;
  name: string;
  file_tag: string;
  system_prompt: string;
  customized?: boolean;
};

export type PresetDeleteResult = {
  presets: Preset[];
  ai_selected_preset: string;
};

export type PresetPackExportResult =
  | { cancelled: true }
  | { cancelled: false; path: string; count: number; schema_version: number };

export type PresetPackImportResult =
  | { cancelled: true }
  | {
      cancelled: false;
      imported: number;
      updated: number;
      skipped: number;
      total: number;
      presets: Preset[];
    };

export type UserGuideOpenResult = {
  path: string;
  lang: "en" | "id";
};

export type LibrarySummary = {
  preset_tag: string;
  md_path: string;
  pdf_path: string | null;
  mtime: number;
};

export type MetaSourceType = "youtube" | "meeting" | "local_media" | "meta_summary";

export type MetaSummaryModeId =
  | "master_guide"
  | "comparison_matrix"
  | "actionable_playbook"
  | "consensus_debate"
  | "study_qa";

export type MetaSourceBrief = {
  ref: string;
  id: string;
  title: string;
  channel: string;
  date: string;
  source_type: string;
  url: string;
};

export type LibraryItem = {
  id: string;
  title: string;
  channel: string;
  date: string;
  url: string;
  video_id: string;
  transcript_path: string | null;
  thumbnail_path: string | null;
  summaries: LibrarySummary[];
  updated_at: number;
  source_type?: MetaSourceType;
  meta?: {
    mode?: string;
    mode_label?: string;
    focus_topic?: string;
    output_language?: string;
    strategy?: string;
    source_count?: number;
    sources?: MetaSourceBrief[];
  };
};

export type Bootstrap = {
  version: string;
  /** M1.2: "ok" | "corrupt" vault health + sanitized recovery warning. */
  vault_status?: string;
  vault_warning?: string;
  /** M1.4: Python-mirrored platform capabilities (RealBridge adopts these). */
  platform_capabilities?: PlatformCapabilities;
  ytdlp_version: string;
  ffmpeg_status?: FfmpegStatus;
  stt_key_statuses?: SttKeyStatuses;
  stt_readiness?: SttReadinessMap;
  /** Phase B: lightweight local-whisper status (no hardware probe). */
  whisper_status?: WhisperStatusPayload;
  config: Config;
  presets: Preset[];
  archive_count: number;
  active_job: string | null;
  output_dir: string;
  watchlist?: WatchItem[];
  watchlist_new_count?: number;
  /** Phase C: live recorder snapshot + crash-recovery banner. */
  recorder_status?: RecorderStatus;
  recoverable_sessions?: RecordingSessionSummary[];
};

/** One unseen video discovered on a watched source (metadata only). */
export type WatchVideo = {
  video_id: string;
  title: string;
  url: string;
  channel: string;
  duration_sec: number | null;
  upload_date: string;
};

export type WatchItemKind = "playlist" | "channel";

/** A watched playlist/channel plus its cached unseen new videos. */
export type WatchItem = {
  id: string;
  label: string;
  url: string;
  kind: WatchItemKind;
  max_items: number;
  enabled: boolean;
  last_checked_at: string;
  last_new_count: number;
  dismissed_video_ids: string[];
  new_videos: WatchVideo[];
};

export type WatchlistPayload = {
  items: WatchItem[];
  new_count: number;
};

export type WatchItemPayload = WatchlistPayload & { item: WatchItem };

export type WatchCheckResult = {
  item_id: string;
  ok: boolean;
  error: string;
  new_videos: WatchVideo[];
  new_count: number;
  halted: boolean;
};

export type WatchSyncResult = WatchlistPayload & {
  results: WatchCheckResult[];
  halted: boolean;
};

export type TranscriptItem = {
  path: string;
  title: string;
  channel: string;
  date: string;
  /** M2.3: transcript body size for the pre-flight context estimate. */
  char_count?: number;
};

export type JobCounts = {
  success: number;
  skipped: number;
  failed: number;
  cancelled: number;
};

export type JobState = {
  job: string | null;
  status: string;
  active_index: number;
  total: number;
  current_title: string;
  stage: string;
  stage_label: string;
  progress: number;
  paused: boolean;
  counts: JobCounts;
  result_dir?: string;
  result_path?: string;
  result_item_id?: string;
  created_item_ids?: string[];
  error_code?: string;
  error?: string;
  ytdlp_version?: string;
  message?: string;
  /** Phase B: refreshed whisper status riding the done job_state event. */
  whisper_status?: WhisperStatusPayload;
  /** v1.13.0: actual usage of the finished job (done frame only, when known). */
  token_usage?: TokenUsage | null;
};

export type LogEvent = {
  level: string;
  scope: string;
  message: string;
  ts: number;
};

export type YtEvent = {
  type: string;
  payload: Record<string, unknown>;
};

export type Envelope<T = unknown> = {
  ok: boolean;
  data?: T;
  error?: string;
  error_code?: string;
};

export type MetaPreflightWarning = {
  code: string;
  severity: string;
  detail: string;
  duplicate_of?: string;
};

export type MetaPreflightSource = {
  source_ref: string;
  ref?: string;
  id: string;
  item_id: string;
  title: string;
  channel: string;
  date: string;
  url: string;
  video_id?: string;
  source_type: string;
  transcript_path?: string | null;
  content_origin?: string;
  word_count: number;
  char_count: number;
  est_tokens: number;
  detected_language: string;
  warnings: MetaPreflightWarning[];
  recommended_selected: boolean;
  duplicate_of?: string | null;
};

export type MetaPreflightResult = {
  sources: MetaPreflightSource[];
  total_chars: number;
  total_est_tokens: number;
  char_limit: number;
  strategy: string;
  flagged_count: number;
  usable_count: number;
  recommended_output_language: string;
};

export type StartMetaSummaryPayload = {
  item_ids: string[];
  mode?: string;
  focus_topic?: string;
  output_language?: string;
  custom_instructions?: string;
  title?: string;
};

export type LibraryResponse = {
  items: LibraryItem[];
  channels: string[];
  count: number;
};

export type DeleteLibraryItemResult = {
  deleted: boolean;
  item_id: string;
  title: string;
  removed_files: number;
};

/** Studio metadata for one opened document; `usage` is null on legacy files. */
export type DocumentMetadata = {
  title?: string;
  channel?: string;
  date?: string;
  url?: string;
  video_id?: string;
  usage?: TokenUsage | null;
};

export type DocumentResponse = {
  path: string;
  text: string;
  metadata: DocumentMetadata;
  flowchart?: boolean;
  diagram_count?: number;
};

export type FlowchartDiagram = {
  title: string;
  direction?: string;
  svg: string;
  width: number;
  height: number;
};

export type FlowchartRender = {
  theme: "light" | "dark";
  diagrams: FlowchartDiagram[];
  malformed: boolean;
};

export type ExportHtmlResult = {
  started: boolean;
};

export type BundleExportResult = {
  started: boolean;
  folder: string;
};

export type MermaidEditorialRender = {
  supported: boolean;
  skill: string | null;
  title: string;
  direction: string | null;
  svg: string;
  width: number;
  height: number;
};

export type MermaidEditorialBatchItem = {
  id: string;
  source: string;
};

export type MermaidEditorialBatchResult = MermaidEditorialRender & {
  id: string | null;
};

export type MermaidEditorialBatch = {
  theme: "light" | "dark";
  results: MermaidEditorialBatchResult[];
};

export type Bridge = {
  /** M1.4: host platform capabilities (synchronous; safe before bootstrap). */
  readonly capabilities: PlatformCapabilities;
  /** M1.4: fetch host capabilities from the backend (envelope-resolved). */
  getPlatformCapabilities(): Promise<PlatformCapabilities>;
  subscribe(listener: (event: YtEvent) => void): () => void;
  get_bootstrap(): Promise<Envelope<Bootstrap>>;
  save_settings(patch: Partial<Config>): Promise<Envelope<{ config: Config }>>;
  setUiLanguage(
    lang: UiLanguage,
  ): Promise<Envelope<{ ui_language: UiLanguage }> & { ui_language?: UiLanguage }>;
  inspect_urls(text: string): Promise<
    Envelope<{ video_ids: string[]; container_urls: string[]; detected_count: number; cap: number }>
  >;
  start_download_batch(
    text: string,
    overrides?: Partial<Config>,
  ): Promise<Envelope<{ started: boolean; total: number }>>;
  toggle_pause_download(): Promise<Envelope<{ paused: boolean }>>;
  cancel_active_job(): Promise<Envelope<{ cancelled: boolean; active_job: string | null }>>;
  discover_transcripts_from_paths(
    paths: string[],
  ): Promise<Envelope<{ count: number; transcripts: TranscriptItem[] }>>;
  start_summary_batch(
    paths: string[],
    presetId: string,
    customPromptText?: string | null,
    overwrite?: boolean,
    exportPdf?: boolean,
  ): Promise<Envelope<{ started: boolean; total: number }>>;
  export_single_pdf(mdPath: string): Promise<Envelope<{ pdf_path: string }>>;
  inspectMetaSources(itemIds: string[]): Promise<Envelope<MetaPreflightResult>>;
  startMetaSummary(
    payload: StartMetaSummaryPayload,
  ): Promise<Envelope<{ started: boolean; total: number }>>;
  export_markdown_to_html(
    mdPath: string,
    theme?: "light" | "dark",
  ): Promise<Envelope<ExportHtmlResult>>;
  export_document_bundle(mdPath: string, folder?: string): Promise<Envelope<BundleExportResult>>;
  render_mermaid_editorial_batch(
    items: MermaidEditorialBatchItem[],
    theme?: "light" | "dark",
  ): Promise<Envelope<MermaidEditorialBatch>>;
  render_flowchart(
    text: string,
    theme?: "light" | "dark",
  ): Promise<Envelope<FlowchartRender>>;
  render_mermaid_editorial(
    source: string,
    theme?: "light" | "dark",
    title?: string,
  ): Promise<Envelope<MermaidEditorialRender>>;
  export_flowchart_svg(
    mdPath: string,
    theme?: "light" | "dark",
  ): Promise<Envelope<{ paths: string[]; theme: "light" | "dark" }>>;
  export_flowchart_html(
    mdPath: string,
    theme?: "light" | "dark",
  ): Promise<Envelope<{ path: string; theme: "light" | "dark" }>>;
  list_presets(): Promise<Envelope<{ presets: Preset[] }>>;
  save_preset(
    presetId: string,
    systemPrompt: string,
    name?: string | null,
    fileTag?: string | null,
  ): Promise<Envelope<{ preset: Preset | null; presets: Preset[] }>>;
  reset_preset(presetId: string): Promise<Envelope<{ preset: Preset | null; presets: Preset[] }>>;
  reset_all_presets(): Promise<Envelope<{ presets: Preset[] }>>;
  delete_preset(preset_id: string): Promise<Envelope<PresetDeleteResult>>;
  export_presets_pack(): Promise<Envelope<PresetPackExportResult>>;
  import_presets_pack(): Promise<Envelope<PresetPackImportResult>>;
  open_user_guide(lang?: "en" | "id"): Promise<Envelope<UserGuideOpenResult>>;
  get_library(query?: string, channel?: string): Promise<Envelope<LibraryResponse>>;
  rename_library_item(
    itemId: string,
    newTitle: string,
  ): Promise<Envelope<{ item: LibraryItem }>>;
  delete_library_item(itemId: string): Promise<Envelope<DeleteLibraryItemResult>>;
  read_library_document(path: string): Promise<Envelope<DocumentResponse>>;
  get_thumbnail_data_url(path: string): Promise<Envelope<{ data_url: string | null }>>;
  test_ai_connection(
    payload: AiConnectionPayload,
  ): Promise<
    Envelope<{ ok: boolean; message: string; status_code: number | null; profile_id?: string; model?: string }>
  >;
  fetch_ai_models(
    payload: AiConnectionPayload,
  ): Promise<
    Envelope<{
      ok: boolean;
      models: string[];
      message: string;
      status_code: number | null;
      profile_id?: string;
      /** M2.2: endpoint has no /models listing — manual entry still works. */
      discovery_unsupported?: boolean;
    }>
  >;
  upsert_ai_profile(
    payload: Partial<AiProfile> & { transient_api_key?: string },
  ): Promise<Envelope<{ profile: AiProfile; profiles: AiProfile[]; config: Config }>>;
  delete_ai_profile(
    profileId: string,
  ): Promise<Envelope<{ profile_id: string; profiles: AiProfile[]; config: Config }>>;
  set_profile_api_key(
    profileId: string,
    apiKey: string,
  ): Promise<
    Envelope<{
      ok: boolean;
      profile_id: string;
      api_key_status: AiApiKeyStatus;
      api_key_hint: string;
      profile: AiProfile;
      profiles: AiProfile[];
      config: Config;
    }>
  >;
  clear_profile_api_key(
    profileId: string,
  ): Promise<
    Envelope<{
      ok: boolean;
      profile_id: string;
      api_key_status: AiApiKeyStatus;
      api_key_hint: string;
      profile: AiProfile;
      profiles: AiProfile[];
      config: Config;
    }>
  >;
  reset_corrupt_vault(): Promise<
    Envelope<{ reset: boolean; vault_status: string; vault_warning: string; config: Config }>
  >;
  set_active_ai_selection(
    profileId: string,
    model?: string,
  ): Promise<Envelope<{ config: Config; profile: AiProfile; profiles: AiProfile[] }>>;
  toggle_saved_model(
    profileId: string,
    model: string,
    label?: string,
  ): Promise<Envelope<{ saved: boolean; saved_models: AiSavedModel[]; config: Config }>>;
  update_saved_model_preset(
    savedId: string,
    updates: AiSavedModelPresetUpdates,
  ): Promise<Envelope<{ saved_model: AiSavedModel | null; saved_models: AiSavedModel[]; config: Config }>>;
  remove_recent_model(
    profileId: string,
    model: string,
  ): Promise<Envelope<{ recent_models: AiRecentModel[]; config: Config }>>;
  check_app_update(force?: boolean): Promise<Envelope<AppUpdateResult>>;
  dismiss_app_update(
    version: string,
  ): Promise<Envelope<{ dismissed_version: string; config: Config }>>;
  pick_obsidian_vault_dir(): Promise<Envelope<{ path: string | null }>>;
  export_summary_to_obsidian(mdPath: string): Promise<Envelope<ObsidianExportResult>>;
  set_notion_token(token: string): Promise<Envelope<NotionTokenResult>>;
  clear_notion_token(): Promise<Envelope<NotionTokenResult>>;
  test_notion_connection(
    payload: NotionConnectionPayload,
  ): Promise<Envelope<NotionConnectionResult>>;
  export_summary_to_notion(mdPath: string): Promise<Envelope<NotionExportResult>>;
  list_watchlist(): Promise<Envelope<WatchlistPayload>>;
  add_watch_item(payload: {
    url: string;
    label?: string;
    max_items?: number;
  }): Promise<Envelope<WatchItemPayload>>;
  update_watch_item(
    itemId: string,
    patch: Partial<Pick<WatchItem, "label" | "url" | "kind" | "max_items" | "enabled">>,
  ): Promise<Envelope<WatchItemPayload>>;
  delete_watch_item(itemId: string): Promise<Envelope<WatchlistPayload>>;
  dismiss_watch_videos(
    itemId: string,
    videoIds: string[],
  ): Promise<Envelope<WatchItemPayload>>;
  sync_watchlist(itemId?: string | null): Promise<Envelope<WatchSyncResult>>;
  update_ytdlp(): Promise<Envelope<{ started: boolean }>>;
  get_ffmpeg_status(): Promise<Envelope<FfmpegStatus>>;
  install_ffmpeg(): Promise<Envelope<{ started: boolean }>>;
  /** Phase B Slice B1 (ADR 0012): local whisper.cpp sidecar + model manager. */
  get_whisper_status(): Promise<Envelope<WhisperStatusPayload>>;
  install_whisper_binary(variant: WhisperVariant): Promise<Envelope<{ started: boolean }>>;
  install_whisper_model(modelId: string): Promise<Envelope<{ started: boolean }>>;
  delete_whisper_model(
    modelId: string,
  ): Promise<Envelope<{ deleted: boolean; model: string | null; whisper_status: WhisperStatusPayload }>>;
  cancel_whisper_download(): Promise<Envelope<{ cancelled: boolean; active_job: string | null }>>;
  /** Native OS file picker (PyWebView OPEN_DIALOG); null when cancelled. */
  pick_media_file(): Promise<Envelope<MediaFileInfo | null>>;
  start_media_job(payload: MediaJobPayload): Promise<Envelope<MediaJobResult>>;
  /** Phase C (ADR 0013): live recorder bridge surface. */
  list_audio_devices(): Promise<Envelope<AudioDevicesResponse>>;
  get_recorder_status(): Promise<Envelope<RecorderStatus>>;
  start_recording(payload: StartRecordingPayload): Promise<Envelope<RecorderStatus>>;
  pause_recording(): Promise<Envelope<RecorderStatus>>;
  resume_recording(): Promise<Envelope<RecorderStatus>>;
  stop_recording(): Promise<Envelope<RecorderStatus>>;
  start_audio_test(payload: AudioTestPayload): Promise<Envelope<RecorderStatus>>;
  stop_audio_test(): Promise<Envelope<RecorderStatus>>;
  list_recording_sessions(): Promise<Envelope<RecordingSessionsResponse>>;
  recover_recording_session(
    sessionId: string,
  ): Promise<Envelope<RecoverRecordingResult>>;
  delete_recording_session(
    sessionId: string,
  ): Promise<Envelope<DeleteRecordingResult>>;
  transcribe_recording_session(
    payload: TranscribeRecordingPayload,
  ): Promise<Envelope<TranscribeRecordingResult>>;
  shutdown_recorder(): Promise<Envelope<ShutdownRecorderResult>>;
  set_stt_api_key(provider: SttProvider, apiKey: string): Promise<Envelope<SttKeyResult>>;
  clear_stt_api_key(provider: SttProvider): Promise<Envelope<SttKeyResult>>;
  test_stt_connection(
    provider: SttProvider,
    /** Draft-selected model for the keyless local provider (pre-Save). */
    modelId?: string,
  ): Promise<Envelope<SttConnectionResult>>;
  clear_archive(): Promise<Envelope<{ archive_count: number }>>;
  open_output_folder(): Promise<Envelope<{ path: string }>>;
  open_result_folder(path?: string): Promise<Envelope<{ path: string }>>;
  open_archive_file(): Promise<Envelope<{ path: string }>>;
  open_path(path: string): Promise<Envelope<{ path: string }>>;
  reveal_in_explorer(path: string): Promise<Envelope<{ path: string }>>;
  open_external_url(url: string): Promise<Envelope<{ opened: boolean; url: string }>>;
  read_clipboard(): Promise<Envelope<{ text: string }>>;
  report_probe(payload: Record<string, unknown>): Promise<Envelope<{ received: boolean }>>;
  pick_url_txt_file(): Promise<Envelope<{ path: string | null }>>;
  pick_cookies_file(): Promise<Envelope<{ path: string | null }>>;
  pick_transcript_files(): Promise<Envelope<{ paths: string[] }>>;
  pick_transcript_folder(): Promise<Envelope<{ path: string | null }>>;
  shutdown(): Promise<Envelope<unknown>> | void;
  emit(eventType: string, payload: Record<string, unknown>): void;
  readonly mode: "real" | "mock";
};

export type ViewId = "batch" | "pipeline" | "document" | "manual" | "watchlist" | "meetings";
export type SettingsSection = "ai" | "transcription" | "presets" | "engine" | "exports";
export type MeetingsTab = "import" | "live";
