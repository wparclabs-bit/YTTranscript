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
  ai_api_base_url: string;
  ai_api_key: string;
  ai_model: string;
  ai_selected_preset: string;
  ai_chunk_char_limit: number;
  ai_export_pdf: boolean;
  ai_export_html: boolean;
  ai_overwrite_existing: boolean;
};

export type Preset = {
  id: string;
  name: string;
  file_tag: string;
  system_prompt: string;
  customized?: boolean;
};

export type LibrarySummary = {
  preset_tag: string;
  md_path: string;
  pdf_path: string | null;
  mtime: number;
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
};

export type Bootstrap = {
  version: string;
  ytdlp_version: string;
  config: Config;
  presets: Preset[];
  archive_count: number;
  active_job: string | null;
  output_dir: string;
};

export type TranscriptItem = {
  path: string;
  title: string;
  channel: string;
  date: string;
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
  ytdlp_version?: string;
  message?: string;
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
};

export type LibraryResponse = {
  items: LibraryItem[];
  channels: string[];
  count: number;
};

export type DocumentResponse = {
  path: string;
  text: string;
  metadata: Record<string, string>;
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
  subscribe(listener: (event: YtEvent) => void): () => void;
  get_bootstrap(): Promise<Envelope<Bootstrap>>;
  save_settings(patch: Partial<Config>): Promise<Envelope<{ config: Config }>>;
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
  get_library(query?: string, channel?: string): Promise<Envelope<LibraryResponse>>;
  read_library_document(path: string): Promise<Envelope<DocumentResponse>>;
  get_thumbnail_data_url(path: string): Promise<Envelope<{ data_url: string | null }>>;
  test_ai_connection(
    baseUrl: string,
    apiKey: string,
    model: string,
  ): Promise<Envelope<{ ok: boolean; message: string; status_code: number | null }>>;
  fetch_ai_models(
    baseUrl: string,
    apiKey: string,
  ): Promise<Envelope<{ ok: boolean; models: string[]; message: string; status_code: number | null }>>;
  update_ytdlp(): Promise<Envelope<{ started: boolean }>>;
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

export type ViewId = "batch" | "pipeline" | "document" | "manual";
export type SettingsSection = "ai" | "transcription" | "presets" | "engine";
