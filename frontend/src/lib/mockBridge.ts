import {
  DEFAULT_CONFIG,
  DEFAULT_WATCHLIST,
  DEMO_CHANNEL_VIDEOS,
  DEMO_PLAYLIST_VIDEOS,
  DOCUMENTS,
  LIBRARY_ITEMS,
  MOCK_AUDIO_DEVICES,
  MOCK_FFMPEG_STATUS,
  MOCK_MEDIA_FILE,
  MOCK_RECORDER_STATUS,
  MOCK_RECORDING_SESSIONS,
  MOCK_STT_KEY_STATUSES,
  MOCK_STT_READINESS,
  MOCK_TRANSCRIPTS,
  MOCK_WHISPER_STATUS,
  PRESETS,
  thumbnailDataUrl,
} from "./mockData.ts";
import { stripLeadingYamlFrontmatter } from "./metaSummaryState.ts";
import { parseTokenUsageFromMarkdown } from "./tokenUsage.ts";
import { normalizeCapabilities } from "./platformCapabilities.ts";
import type {
  AiConnectionPayload,
  AiProfile,
  AiSavedModelPresetUpdates,
  AppUpdateResult,
  AudioDevicesResponse,
  AudioTestPayload,
  Bootstrap,
  Bridge,
  BundleExportResult,
  CaptureMode,
  Config,
  DeleteRecordingResult,
  DocumentResponse,
  Envelope,
  FfmpegStatus,
  FlowchartRender,
  JobCounts,
  JobState,
  LibraryItem,
  LibraryResponse,
  LogEvent,
  MermaidEditorialBatch,
  MermaidEditorialRender,
  MediaFileInfo,
  MediaJobPayload,
  MediaJobResult,
  MetaPreflightResult,
  MetaPreflightSource,
  PlatformCapabilities,
  StartMetaSummaryPayload,
  NotionConnectionPayload,
  NotionConnectionResult,
  NotionExportResult,
  NotionTokenResult,
  ObsidianExportResult,
  Preset,
  PresetDeleteResult,
  PresetPackExportResult,
  PresetPackImportResult,
  RecoverRecordingResult,
  RecorderDeviceRef,
  RecorderLevelEvent,
  RecorderStatus,
  RecordingSessionSummary,
  RecordingSessionsResponse,
  ShutdownRecorderResult,
  StartRecordingPayload,
  SttConnectionResult,
  SttKeyResult,
  SttKeyStatuses,
  SttProvider,
  SttReadinessMap,
  TrackLevel,
  TranscriptItem,
  TranscribeRecordingPayload,
  TranscribeRecordingResult,
  TokenUsage,
  UserGuideOpenResult,
  WatchItem,
  WatchItemPayload,
  WatchlistPayload,
  WatchSyncResult,
  WhisperStatusPayload,
  WhisperVariant,
  YtEvent,
} from "./types";

const MOCK_WHISPER_VARIANT_BYTES: Record<WhisperVariant, { asset: string; bytes: number }> = {
  cpu: { asset: "whisper-bin-x64.zip", bytes: 9168428 },
  blas: { asset: "whisper-blas-bin-x64.zip", bytes: 21955392 },
  cuda12: { asset: "whisper-bin-win-cuda-12.4.0-x64.zip", bytes: 735571214 },
  cuda11: { asset: "whisper-bin-win-cuda-11.8.0-x64.zip", bytes: 766166703 },
};

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function ok<T>(data: T): Envelope<T> {
  return { ok: true, data };
}

function err<T = never>(message: string): Envelope<T> {
  return { ok: false, error: message };
}

function errWithCode(message: string, code: string): Envelope<never> {
  return { ok: false, error: message, error_code: code };
}

/** M2.3: mirror the backend saved-preset sanitizer for the mock runtime. */
function sanitizeSavedPresetUpdates(
  updates: AiSavedModelPresetUpdates,
): AiSavedModelPresetUpdates {
  const clean: AiSavedModelPresetUpdates = {};
  if ("chunk_char_limit" in updates) {
    const value = updates.chunk_char_limit;
    clean.chunk_char_limit =
      typeof value === "number" && Number.isFinite(value)
        ? Math.min(120000, Math.max(8000, Math.round(value)))
        : null;
  }
  if ("max_tokens" in updates) {
    const value = updates.max_tokens;
    clean.max_tokens =
      typeof value === "number" && Number.isFinite(value)
        ? Math.min(65536, Math.max(256, Math.round(value)))
        : null;
  }
  if ("temperature" in updates) {
    const value = updates.temperature;
    clean.temperature =
      typeof value === "number" && Number.isFinite(value)
        ? Math.min(2, Math.max(0, value))
        : null;
  }
  if ("prompt_preset_id" in updates) {
    const value = (updates.prompt_preset_id ?? "").trim().toLowerCase();
    clean.prompt_preset_id = /^[a-z0-9][a-z0-9_-]{0,63}$/.test(value) ? value : null;
  }
  return clean;
}

const MOCK_META_FILE_TAGS: Record<string, string> = {
  master_guide: "Master Guide",
  comparison_matrix: "Comparison Matrix",
  actionable_playbook: "Actionable Playbook",
  consensus_debate: "Consensus vs Debate",
  study_qa: "Study QA",
};

function mockBodyText(raw: string): string {
  const withoutFrontmatter = raw.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, "");
  return withoutFrontmatter
    .split(/\r?\n/)
    .filter((line) => !line.startsWith("# ") && !line.startsWith("!["))
    .join("\n")
    .trim();
}

const MOCK_ID_STOPWORDS = new Set([
  "dan", "yang", "adalah", "untuk", "dengan", "ini", "itu", "tidak", "dari", "pada",
  "kami", "kita", "mereka", "juga", "akan", "dapat", "cara", "bagaimana",
]);
const MOCK_EN_STOPWORDS = new Set([
  "the", "and", "is", "are", "to", "of", "for", "with", "this", "that", "you", "we", "they", "will", "can",
]);

function mockDetectedLanguage(body: string): string {
  const tokens = body.toLowerCase().match(/\w+/g) ?? [];
  const idCount = tokens.filter((token) => MOCK_ID_STOPWORDS.has(token)).length;
  const enCount = tokens.filter((token) => MOCK_EN_STOPWORDS.has(token)).length;
  return idCount > enCount && idCount >= 3 ? "id" : "en";
}

const MOCK_MUSIC_MARKERS = ["[music]", "[musik]", "[applause]", "[lyrics]", "♪", "♫"];
const MOCK_MUSIC_INDICATORS = [
  "official music video", "official audio", "lyrics", "lirik", "karaoke", "music video", "vevo", "- topic",
];

function mockIsMusic(title: string, channel: string, body: string, wordCount: number): boolean {
  const lines = body.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const lower = body.toLowerCase();
  if (lines.length) {
    const musicLines = lines.filter((line) =>
      MOCK_MUSIC_MARKERS.some((marker) => line.toLowerCase().includes(marker)),
    ).length;
    if (musicLines / lines.length >= 0.12) return true;
  }
  if (wordCount) {
    const musicWords = MOCK_MUSIC_MARKERS.reduce((sum, marker) => sum + lower.split(marker).length - 1, 0);
    if (musicWords / wordCount >= 0.12) return true;
  }
  const haystack = `${title} ${channel}`.toLowerCase();
  if (!MOCK_MUSIC_INDICATORS.some((indicator) => haystack.includes(indicator))) return false;
  if (["♪", "♫", "[music]", "[musik]"].some((marker) => lower.includes(marker))) return true;
  if (lines.length) {
    const uniqueRatio = new Set(lines.map((line) => line.toLowerCase())).size / lines.length;
    if (uniqueRatio <= 0.65 && wordCount / lines.length <= 10) return true;
  }
  return false;
}

function mockShingles(body: string): Set<string> {
  const words = body.toLowerCase().match(/\w+/g) ?? [];
  if (words.length < 3) return new Set(words.length ? [words.join(" ")] : []);
  const out = new Set<string>();
  for (let i = 0; i + 2 < words.length; i += 1) out.add(words.slice(i, i + 3).join(" "));
  return out;
}

const MOCK_FLOWCHART_THEME = {
  light: { paper: "#f5f5f5", surface: "#ffffff", ink: "#2d3142", muted: "#5b6070", accent: "#bf4520" },
  dark: { paper: "#1b1917", surface: "#22201e", ink: "#f3efea", muted: "#aba398", accent: "#d97757" },
};

function escapeXml(value: unknown): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

/** A tiny deterministic stand-in for the Python renderer, used only in mock mode. */
function mockFlowchartSvg(
  diagram: Record<string, unknown>,
  theme: "light" | "dark",
  index: number,
): { svg: string; width: number; height: number } {
  const tokens = MOCK_FLOWCHART_THEME[theme];
  const rawNodes = Array.isArray(diagram.nodes) ? (diagram.nodes as Record<string, unknown>[]) : [];
  const nodes = rawNodes.slice(0, 9);
  const rows = Math.max(nodes.length, 2);
  const width = 880;
  const rowHeight = 76;
  const header = 132;
  const height = header + rows * rowHeight + 32;
  const nodeWidth = 460;
  const nodeX = (width - nodeWidth) / 2;
  const title = String(diagram.title || `Diagram ${index + 1}`);

  const parts = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img">`,
    `<rect x="0" y="0" width="${width}" height="${height}" fill="${tokens.paper}"/>`,
    `<rect x="32" y="40" width="44" height="3" fill="${tokens.accent}"/>`,
    `<text x="32" y="${86}" font-family="Georgia, serif" font-size="24" fill="${tokens.ink}">${escapeXml(title)}</text>`,
  ];
  nodes.forEach((node, row) => {
    const y = header / 2 + 40 + row * rowHeight;
    const label = escapeXml(node.label || node.id || `Step ${row + 1}`);
    parts.push(
      `<rect x="${nodeX}" y="${y}" width="${nodeWidth}" height="48" rx="8" fill="${tokens.surface}" stroke="${tokens.accent}" stroke-width="1.25"/>`,
      `<text x="${width / 2}" y="${y + 30}" text-anchor="middle" font-family="Segoe UI, sans-serif" font-size="15" fill="${tokens.ink}">${label}</text>`,
    );
    if (row < nodes.length - 1) {
      parts.push(
        `<path d="M ${width / 2} ${y + 48} L ${width / 2} ${y + rowHeight}" stroke="${tokens.muted}" stroke-width="1.5" fill="none"/>`,
      );
    }
  });
  parts.push("</svg>");
  return { svg: parts.join(""), width, height };
}

function decodeMockPayload(text: string): Record<string, unknown>[] | null {
  const match = text.match(/```yt-flowchart-json[ \t]*\r?\n([\s\S]*?)```/);
  if (!match) return null;
  try {
    const parsed = JSON.parse(match[1]);
    const list = Array.isArray(parsed) ? parsed : parsed?.diagrams ?? [parsed];
    return list.filter((item: unknown) => Boolean(item) && typeof item === "object");
  } catch {
    return null;
  }
}

export class MockBridge implements Bridge {
  readonly mode = "mock" as const;
  /** M1.4: defaults to desktop; pass mobile caps to simulate M3 gating. */
  readonly capabilities: PlatformCapabilities;

  constructor(capabilities?: Partial<PlatformCapabilities>) {
    this.capabilities = normalizeCapabilities(capabilities);
  }

  async getPlatformCapabilities(): Promise<PlatformCapabilities> {
    return clone(this.capabilities);
  }
  private listeners = new Set<(event: YtEvent) => void>();
  private config: Config = clone(DEFAULT_CONFIG);
  private presets: Preset[] = clone(PRESETS);
  private items: LibraryItem[] = clone(LIBRARY_ITEMS);
  private watchlist: WatchItem[] = clone(DEFAULT_WATCHLIST);
  private documents: Record<string, string> = { ...DOCUMENTS };
  private archiveCount = 18;
  private metaCounter = 0;
  private activeJob: string | null = null;
  private cancelled = false;
  private paused = false;
  private ytdlpVersion = "2026.11.28";
  private ffmpegStatus: FfmpegStatus = clone(MOCK_FFMPEG_STATUS);
  private sttKeyStatuses: SttKeyStatuses = clone(MOCK_STT_KEY_STATUSES);
  private sttReadiness: SttReadinessMap = clone(MOCK_STT_READINESS);
  private whisperStatus: WhisperStatusPayload = clone(MOCK_WHISPER_STATUS);
  private jobToken = 0;
  private audioDevices: AudioDevicesResponse = clone(MOCK_AUDIO_DEVICES);
  private recordingSessions: RecordingSessionSummary[] = clone(MOCK_RECORDING_SESSIONS);
  private recorderStatus: RecorderStatus = clone(MOCK_RECORDER_STATUS);
  private recorderTimer: number | null = null;
  private recorderTickCount = 0;
  private recorderTestDuration = 10;
  private recorderTranscribingSession: string | null = null;

  subscribe(listener: (event: YtEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  emit(eventType: string, payload: Record<string, unknown>): void {
    const event = { type: eventType, payload };
    this.listeners.forEach((listener) => listener(event));
  }

  private log(level: string, scope: string, message: string): void {
    const payload: LogEvent = { level, scope, message, ts: Date.now() / 1000 };
    this.emit("log", payload as unknown as Record<string, unknown>);
  }

  private jobState(partial: Partial<JobState>): void {
    const counts: JobCounts = partial.counts ?? {
      success: 0,
      skipped: 0,
      failed: 0,
      cancelled: 0,
    };
    const state: JobState = {
      job: partial.job ?? null,
      status: partial.status ?? "running",
      active_index: partial.active_index ?? 0,
      total: partial.total ?? 0,
      current_title: partial.current_title ?? "",
      stage: partial.stage ?? "resolving",
      stage_label: partial.stage_label ?? "Resolving queue",
      progress: partial.progress ?? 0,
      paused: this.paused,
      counts,
      ...partial,
    };
    this.emit("job_state", state as unknown as Record<string, unknown>);
  }

  // -- Phase C mock recorder -------------------------------------------------
  private deviceRef(index: number | null | undefined, mics: boolean): RecorderDeviceRef | null {
    const pool = mics ? this.audioDevices.mics : this.audioDevices.loopbacks;
    // Auto (null/omitted) resolves to the mock default device — the loopback
    // twin of the active Windows output — not blindly to pool[0].
    const defaultIndex = mics
      ? this.audioDevices.default_mic_index
      : this.audioDevices.default_loopback_index;
    const device =
      pool.find((item) => item.index === index) ??
      (index == null
        ? (pool.find((item) => item.index === defaultIndex) ??
          pool.find((item) => item.is_default) ??
          pool[0])
        : pool[0]);
    if (!device) return null;
    return {
      index: device.index,
      name: device.name,
      sample_rate: device.sample_rate,
      channels: device.channels,
    };
  }

  private recoverableSessions(): RecordingSessionSummary[] {
    const active =
      this.recorderStatus.state === "recording" || this.recorderStatus.state === "paused"
        ? this.recorderStatus.session_id
        : null;
    return this.recordingSessions.filter(
      (session) =>
        (session.status === "recording" || session.status === "paused") &&
        session.session_id !== active,
    );
  }

  private emitRecorderState(): void {
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    const { recoverable_sessions: _recoverable, ...compact } = this.recorderStatus;
    this.emit("recorder_state", compact as unknown as Record<string, unknown>);
  }

  private mockLevel(kind: "mic" | "system"): TrackLevel {
    const phase = this.recorderStatus.active_duration_sec * 1.9 + (kind === "mic" ? 0 : 1.7);
    const base = kind === "mic" ? 0.16 : 0.22;
    const peak = Math.min(0.96, base + Math.abs(Math.sin(phase)) * 0.24);
    const rms = Math.max(0.01, peak * 0.46);
    return {
      rms: Number(rms.toFixed(4)),
      peak: Number(peak.toFixed(4)),
      dbfs: Number((20 * Math.log10(rms)).toFixed(2)),
    };
  }

  private startRecorderTicker(): void {
    if (this.recorderTimer !== null) return;
    this.recorderTimer = window.setInterval(() => this.tickRecorder(), 150);
  }

  private stopRecorderTicker(): void {
    if (this.recorderTimer === null) return;
    window.clearInterval(this.recorderTimer);
    this.recorderTimer = null;
  }

  private tickRecorder(): void {
    const status = this.recorderStatus;
    if (status.state !== "recording" && status.state !== "testing") return;
    status.active_duration_sec = Number((status.active_duration_sec + 0.15).toFixed(2));
    const hasMic = status.mode !== "system_only";
    const hasSystem = status.mode !== "mic_only";
    const mic = hasMic ? this.mockLevel("mic") : null;
    const system = hasSystem ? this.mockLevel("system") : null;
    status.levels = { mic, system };
    const event: RecorderLevelEvent = {
      state: status.state,
      session_id: status.session_id,
      active_duration_sec: status.active_duration_sec,
      mic,
      system,
      mic_silent_warning: status.mic_silent_warning,
    };
    this.emit("recorder_level", event as unknown as Record<string, unknown>);
    this.recorderTickCount += 1;
    if (this.recorderTickCount % 7 === 0) this.emitRecorderState();
    if (status.state === "testing" && status.active_duration_sec >= this.recorderTestDuration) {
      this.stopRecorderTicker();
      status.state = "idle";
      status.session_id = null;
      status.mode = null;
      status.active_duration_sec = 0;
      status.levels = { mic: null, system: null };
      status.devices = { mic: null, system: null };
      this.emitRecorderState();
    }
  }

  private sessionFromRecorderStatus(): RecordingSessionSummary {
    const status = this.recorderStatus;
    const duration = Math.max(0.15, status.active_duration_sec);
    return {
      session_id: status.session_id ?? `rec_mock_${Date.now().toString(36)}`,
      status: "completed",
      mode: status.mode,
      started_at: new Date(Date.now() - duration * 1000).toISOString(),
      ended_at: new Date().toISOString(),
      active_duration_sec: Number(duration.toFixed(1)),
      segments: Math.max(1, Math.ceil(duration / 60)),
      size_bytes: Math.round(duration * 96_000),
      has_mic_signal: status.mode !== "system_only",
      has_system_signal: status.mode !== "mic_only",
      transcribed_at: null,
      output_dir: null,
      devices: {
        mic: status.devices.mic,
        system: status.devices.system,
      },
    };
  }

  private upsertSession(session: RecordingSessionSummary): void {
    const index = this.recordingSessions.findIndex(
      (item) => item.session_id === session.session_id,
    );
    if (index >= 0) this.recordingSessions[index] = session;
    else this.recordingSessions.unshift(session);
  }

  async get_bootstrap(): Promise<Envelope<Bootstrap>> {
    await delay(80);
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    return ok({
      version: "1.14.0",
      platform_capabilities: clone(this.capabilities),
      ytdlp_version: this.ytdlpVersion,
      ffmpeg_status: clone(this.ffmpegStatus),
      stt_key_statuses: clone(this.sttKeyStatuses),
      stt_readiness: clone(this.sttReadiness),
      whisper_status: clone({ ...this.syncWhisperStatus(), hardware: undefined }),
      config: clone(this.config),
      presets: clone(this.presets),
      archive_count: this.archiveCount,
      active_job: this.activeJob,
      output_dir: "D:\\WingAI\\Projects\\YT-Transcript\\Output",
      watchlist: clone(this.watchlist),
      watchlist_new_count: this.watchlist.reduce((sum, item) => sum + item.new_videos.length, 0),
      recorder_status: clone(this.recorderStatus),
      recoverable_sessions: clone(this.recoverableSessions()),
    });
  }

  async save_settings(patch: Partial<Config>): Promise<Envelope<{ config: Config }>> {
    await delay(60);
    const merged = { ...this.config, ...patch };
    // Write-only parity: a stray token field is stripped, never stored/echoed.
    const record = merged as unknown as Record<string, unknown>;
    delete record.notion_token;
    delete record.notion_api_key;
    merged.cooldown_min_sec = Math.max(1, Number(merged.cooldown_min_sec) || 1);
    merged.cooldown_max_sec = Math.max(merged.cooldown_min_sec, Number(merged.cooldown_max_sec) || merged.cooldown_min_sec);
    merged.paragraph_pause_sec = Math.max(0, Number(merged.paragraph_pause_sec) || 0);
    merged.ai_chunk_char_limit = Math.min(
      120000,
      Math.max(8000, Number(merged.ai_chunk_char_limit) || 30000),
    );
    this.config = merged;
    return ok({ config: clone(this.config) });
  }

  async setUiLanguage(
    lang: string,
  ): Promise<Envelope<{ ui_language: "en" | "id" }> & { ui_language?: "en" | "id" }> {
    await delay(30);
    const clean = String(lang ?? "").trim().toLowerCase();
    if (clean !== "en" && clean !== "id") {
      return errWithCode("UI language must be 'en' or 'id'", "INVALID_INPUT");
    }
    this.config.ui_language = clean;
    return { ok: true, ui_language: clean, data: { ui_language: clean } };
  }

  async inspect_urls(
    text: string,
  ): Promise<Envelope<{ video_ids: string[]; container_urls: string[]; detected_count: number; cap: number }>> {
    const matches = text.match(/(?:v=|youtu\.be\/|shorts\/)([A-Za-z0-9_-]{11})/g) ?? [];
    const videoIds = Array.from(
      new Set(matches.map((match) => match.split(/[=/]/).pop() as string)),
    );
    const containers = Array.from(text.matchAll(/(?:@|channel\/|playlist\?list=)[^\s]+/g)).map(
      (match) => match[0],
    );
    return ok({
      video_ids: videoIds,
      container_urls: containers,
      detected_count: Math.min(videoIds.length + containers.length, 10),
      cap: 10,
    });
  }

  async start_download_batch(
    text: string,
    overrides?: Partial<Config>,
  ): Promise<Envelope<{ started: boolean; total: number }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    if (!text.trim()) return err("Paste at least one YouTube URL first");
    if (overrides) this.config = { ...this.config, ...overrides };
    const total = Math.max(
      1,
      Math.min(10, (text.match(/youtu\.be|watch\?|shorts\//g) ?? []).length || 1),
    );
    this.activeJob = "download";
    this.cancelled = false;
    this.paused = false;
    const token = ++this.jobToken;
    this.log("OK", "queue", `Resolved ${total} video(s); archive skip is on.`);
    void this.runDownload(token, total);
    return ok({ started: true, total });
  }

  private async runDownload(token: number, total: number): Promise<void> {
    const steps: Array<[string, string, number]> = [
      ["resolving", "Resolving queue", 0.06],
      ["downloading", "Fetching captions", 0.22],
      ["downloading", "Fetching captions", 0.42],
      ["parsing", "Building transcript", 0.58],
      ["summarizing", "AI summarize", 0.72],
      ["cooldown", "Anti-429 cooldown", 0.8],
      ["exporting_pdf", "Build PDF", 0.9],
      ["done", "Done", 1],
    ];
    for (let index = 0; index < steps.length; index += 1) {
      if (token !== this.jobToken) return;
      if (this.cancelled) {
        this.jobState({
          job: "download", status: "cancelled", stage: "cancelled",
          stage_label: "Cancelled", total,
          counts: { success: 0, skipped: 0, failed: 0, cancelled: total },
        });
        this.log("WARN", "job", "Download batch cancelled.");
        this.activeJob = null;
        return;
      }
      while (this.paused && token === this.jobToken) await delay(180);
      if (token !== this.jobToken) return;
      const [stage, label, progress] = steps[index];
      const doneCount = stage === "done" ? total : Math.min(total, Math.ceil(progress * total));
      this.jobState({
        job: "download",
        status: stage === "done" ? "done" : this.paused ? "paused" : "running",
        active_index: Math.min(total, Math.max(1, doneCount)),
        total,
        current_title: index < 4 ? "Panduan Ekspor: Incoterms & Dokumen" : "Designing Resilient Systems",
        stage,
        stage_label: label,
        progress,
        counts: { success: doneCount, skipped: 0, failed: 0, cancelled: 0 },
        ...(stage === "done"
          ? {
              result_dir: "D:\\WingAI\\Projects\\YT-Transcript\\Output\\Ekspor Indonesia",
              result_path:
                total === 1
                  ? "D:\\WingAI\\Projects\\YT-Transcript\\Output\\Ekspor Indonesia\\Transcript\\2026-12-02 - Panduan Ekspor.md"
                  : undefined,
              created_item_ids: this.items
                .filter((item) => item.source_type !== "meta_summary")
                .slice(0, total)
                .map((item) => item.id),
              // v1.13: the pipeline completion pill also needs usage here.
              token_usage: {
                provider: "openai_compatible",
                model: this.config.ai_active_model || "gpt-4o-mini",
                input_tokens: 9_800 * Math.max(1, total),
                output_tokens: 1_640 * Math.max(1, total),
                total_tokens: 11_440 * Math.max(1, total),
                calls: 1 * Math.max(1, total),
                partial: false,
              },
            }
          : {}),
      });
      if (stage === "downloading") this.log("OK", "yt-dlp", "Captions saved; native language track selected.");
      if (stage === "cooldown") this.log("WAIT", "queue", "Cooling down 62s to prevent HTTP 429.");
      if (stage === "exporting_pdf") this.log("AI", "pdf", "Compositing atomic Mermaid cards and exporting PDF.");
      await delay(650);
    }
    this.log("OK", "job", `Batch complete: ${total} video(s).`);
    this.emit("library_updated", { reason: "download" });
    this.activeJob = null;
  }

  async toggle_pause_download(): Promise<Envelope<{ paused: boolean }>> {
    this.paused = !this.paused;
    this.jobState({
      job: this.activeJob ?? "download",
      status: this.paused ? "paused" : "running",
      total: 3,
      paused: this.paused,
    });
    this.log(this.paused ? "WAIT" : "OK", "job", this.paused ? "Paused before the next video." : "Resumed.");
    return ok({ paused: this.paused });
  }

  async cancel_active_job(): Promise<Envelope<{ cancelled: boolean; active_job: string | null }>> {
    this.cancelled = true;
    this.paused = false;
    this.log("WARN", "job", "Cancellation requested; stopping after the active step.");
    return ok({ cancelled: true, active_job: this.activeJob });
  }

  async discover_transcripts_from_paths(
    paths: string[],
  ): Promise<Envelope<{ count: number; transcripts: TranscriptItem[] }>> {
    await delay(90);
    const all = [...MOCK_TRANSCRIPTS];
    const wanted = new Set(paths);
    const selected = paths.length
      ? all.filter((item) => wanted.has(item.path) || paths.some((path) => item.path.startsWith(path)))
      : all;
    const transcripts = (selected.length ? selected : all).map((item) => ({
      ...item,
      char_count: this.documents[item.path]?.length ?? item.char_count ?? 0,
    }));
    return ok({ count: transcripts.length, transcripts });
  }

  async start_summary_batch(
    paths: string[],
    presetId: string,
    customPromptText?: string | null,
    overwrite = false,
    exportPdf = true,
  ): Promise<Envelope<{ started: boolean; total: number }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    if (!paths.length) return err("Select at least one transcript first");
    this.activeJob = "summary";
    this.cancelled = false;
    this.paused = false;
    const token = ++this.jobToken;
    const total = Math.max(1, paths.length);
    const preset = this.presets.find((item) => item.id === presetId) ?? this.presets[0];
    this.log("AI", "summary", `Starting ${preset.name} for ${total} file(s)${customPromptText ? " with unsaved prompt edits" : ""}.`);
    void this.runSummary(token, total, preset, exportPdf, overwrite, paths);
    return ok({ started: true, total });
  }

  private async runSummary(
    token: number,
    total: number,
    preset: Preset,
    exportPdf: boolean,
    overwrite: boolean,
    paths: string[] = [],
  ): Promise<void> {
    const steps: Array<[string, string, number]> = [
      ["resolving", "Discover files", 0.08],
      ["summarizing", "AI summarize", 0.3],
      ["summarizing", "AI summarize", 0.58],
      ["exporting_pdf", "Export PDF", 0.82],
      ["done", "Done", 1],
    ];
    for (const [stage, label, progress] of steps) {
      if (token !== this.jobToken) return;
      if (this.cancelled) {
        this.jobState({
          job: "summary", status: "cancelled", stage: "cancelled",
          stage_label: "Cancelled", total,
          counts: { success: 0, skipped: 0, failed: 0, cancelled: total },
        });
        this.activeJob = null;
        return;
      }
      while (this.paused && token === this.jobToken) await delay(180);
      const doneCount = stage === "done" ? total : Math.min(total, Math.ceil(progress * total));
      this.jobState({
        job: "summary",
        status: stage === "done" ? "done" : "running",
        active_index: Math.min(total, Math.max(1, doneCount)),
        total,
        current_title: "Panduan Ekspor: Incoterms & Dokumen",
        stage, stage_label: label, progress,
        counts: { success: doneCount, skipped: 0, failed: 0, cancelled: 0 },
        ...(stage === "done"
          ? {
              result_dir: "D:\\WingAI\\Projects\\YT-Transcript\\Output\\Ekspor Indonesia\\Summary",
              result_path:
                total === 1
                  ? "D:\\WingAI\\Projects\\YT-Transcript\\Output\\Ekspor Indonesia\\Summary\\2026-12-02 - Panduan Ekspor.md"
                  : undefined,
              created_item_ids: (() => {
                const byPath = paths
                  .map((path) => this.items.find((item) => item.transcript_path === path)?.id)
                  .filter((id): id is string => Boolean(id));
                const fallback = this.items
                  .filter((item) => item.source_type !== "meta_summary")
                  .slice(0, total)
                  .map((item) => item.id);
                return [...new Set(byPath.length ? byPath : fallback)];
              })(),
              // v1.13: terminal frame carries the actual reported usage.
              token_usage: {
                provider: "openai_compatible",
                model: this.config.ai_active_model || "gpt-4o-mini",
                input_tokens: 12_400 * Math.max(1, total),
                output_tokens: 2_180 * Math.max(1, total),
                total_tokens: 14_580 * Math.max(1, total),
                calls: 2 * Math.max(1, total),
                partial: false,
              },
            }
          : {}),
      });
      if (stage === "summarizing") this.log("AI", "summary", `${preset.name}: chunk ${doneCount}/${total} complete.`);
      if (stage === "exporting_pdf" && exportPdf) this.log("AI", "pdf", "PDF exported with one-shot Mermaid repair enabled.");
      await delay(620);
    }
    if (overwrite) this.log("OK", "summary", "Existing summaries overwritten for this batch.");
    this.emit("library_updated", { reason: "summary" });
    this.activeJob = null;
  }

  private buildMockPreflight(
    itemIds: string[],
  ): { ok: true; result: MetaPreflightResult } | { ok: false; error: string; error_code: string } {
    const fail = (error: string, error_code: string) => ({ ok: false as const, error, error_code });
    if (itemIds.length < 2) return fail("Select at least 2 sources to synthesize.", "META_TOO_FEW_SOURCES");
    if (itemIds.length > 10) return fail("Select at most 10 sources to synthesize.", "META_TOO_MANY_SOURCES");
    if (new Set(itemIds).size !== itemIds.length) {
      return fail("Each source can only be selected once.", "META_TOO_MANY_DUPLICATES");
    }
    const sources: MetaPreflightSource[] = [];
    const bodies: string[] = [];
    for (let index = 0; index < itemIds.length; index += 1) {
      const item = this.items.find((entry) => entry.id === itemIds[index]);
      if (!item) return fail(`Source not found: ${itemIds[index]}`, "META_SOURCE_NOT_FOUND");
      if (item.source_type === "meta_summary") {
        return fail("A meta-summary cannot be used as a meta-summary source.", "META_INVALID_SOURCE_TYPE");
      }
      let body = "";
      let contentOrigin = "transcript";
      const transcriptDoc = item.transcript_path ? this.documents[item.transcript_path] : undefined;
      if (transcriptDoc) {
        body = mockBodyText(transcriptDoc);
      } else if (item.summaries[0]) {
        body = mockBodyText(this.documents[item.summaries[0].md_path] ?? "");
        contentOrigin = "summary_only";
      }
      bodies.push(body);
      const wordCount = body.split(/\s+/).filter(Boolean).length;
      const warnings: MetaPreflightSource["warnings"] = [];
      if (wordCount < 20) {
        warnings.push({ code: "empty_or_too_short", severity: "error", detail: `Word count ${wordCount} is below 20.` });
      } else if (wordCount < 50) {
        warnings.push({ code: "empty_or_too_short", severity: "warning", detail: `Word count ${wordCount} is between 20 and 49.` });
      }
      if (mockIsMusic(item.title, item.channel, body, wordCount)) {
        warnings.push({ code: "music_or_lyrics", severity: "warning", detail: "Source looks like music/lyrics." });
      }
      if (contentOrigin === "summary_only") {
        warnings.push({ code: "summary_only", severity: "info", detail: "Transcript unavailable; using summary fallback." });
      }
      sources.push({
        source_ref: `S${index + 1}`,
        ref: `S${index + 1}`,
        id: item.id,
        item_id: item.id,
        title: item.title,
        channel: item.channel,
        date: item.date,
        url: item.url,
        video_id: item.video_id,
        source_type: item.source_type ?? "youtube",
        transcript_path: item.transcript_path,
        content_origin: contentOrigin,
        word_count: wordCount,
        char_count: body.length,
        est_tokens: Math.ceil(body.length / 4),
        detected_language: mockDetectedLanguage(body),
        warnings,
        recommended_selected: true,
        duplicate_of: null,
      });
    }
    const shingles = bodies.map(mockShingles);
    for (let i = 0; i < sources.length; i += 1) {
      for (let j = i + 1; j < sources.length; j += 1) {
        const sameVideo = Boolean(sources[i].video_id) && sources[i].video_id === sources[j].video_id;
        const union = new Set([...shingles[i], ...shingles[j]]);
        const similarity = union.size
          ? [...shingles[i]].filter((gram) => shingles[j].has(gram)).length / union.size
          : 0;
        if (!sameVideo && similarity < 0.75) continue;
        for (const [left, right] of [[i, j], [j, i]] as const) {
          const otherId = sources[right].id;
          if (!sources[left].duplicate_of) sources[left].duplicate_of = otherId;
          sources[left].warnings.push({
            code: "possible_duplicate",
            severity: "warning",
            detail: `Possible duplicate of ${otherId}.`,
            duplicate_of: otherId,
          });
        }
      }
    }
    for (const source of sources) {
      source.recommended_selected = !source.warnings.some(
        (warning) =>
          (warning.code === "empty_or_too_short" && warning.severity === "error") ||
          warning.code === "music_or_lyrics",
      );
    }
    const totalChars = sources.reduce((sum, source) => sum + source.char_count, 0);
    const charLimit = this.config.ai_chunk_char_limit || 30000;
    const usable = sources.filter((source) => source.word_count >= 20);
    const idUsable = usable.filter((source) => source.detected_language === "id").length;
    return {
      ok: true,
      result: {
        sources,
        total_chars: totalChars,
        total_est_tokens: sources.reduce((sum, source) => sum + source.est_tokens, 0),
        char_limit: charLimit,
        strategy: totalChars <= charLimit ? "direct" : "map_reduce",
        flagged_count: sources.filter((source) => source.warnings.length > 0).length,
        usable_count: usable.length,
        recommended_output_language: usable.length && idUsable * 2 > usable.length ? "id" : "en",
      },
    };
  }

  async inspectMetaSources(itemIds: string[]): Promise<Envelope<MetaPreflightResult>> {
    await delay(220);
    const built = this.buildMockPreflight(itemIds ?? []);
    if (!built.ok) return errWithCode(built.error, built.error_code);
    return ok(built.result);
  }

  async startMetaSummary(
    payload: StartMetaSummaryPayload,
  ): Promise<Envelope<{ started: boolean; total: number }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    const itemIds = payload?.item_ids ?? [];
    if (itemIds.length < 2) return errWithCode("Select at least 2 sources to synthesize.", "META_TOO_FEW_SOURCES");
    if (itemIds.length > 10) return errWithCode("Select at most 10 sources to synthesize.", "META_TOO_MANY_SOURCES");
    const mode = payload?.mode ?? "master_guide";
    if (!(mode in MOCK_META_FILE_TAGS)) return errWithCode(`Unknown meta-summary mode: ${mode}`, "META_INVALID_MODE");
    const built = this.buildMockPreflight(itemIds);
    if (!built.ok) return errWithCode(built.error, built.error_code);
    if (built.result.usable_count === 0) {
      return errWithCode("None of the selected sources has usable content yet.", "META_NO_USABLE_CONTENT");
    }
    this.activeJob = "meta_summary";
    this.cancelled = false;
    this.paused = false;
    const token = ++this.jobToken;
    void this.runMetaSummary(token, payload, built.result);
    return ok({ started: true, total: itemIds.length });
  }

  private async runMetaSummary(
    token: number,
    payload: StartMetaSummaryPayload,
    preflight: MetaPreflightResult,
  ): Promise<void> {
    const total = payload.item_ids.length;
    const failCancelled = () => {
      this.jobState({
        job: "meta_summary", status: "cancelled", stage: "cancelled", stage_label: "Cancelled",
        total, counts: { success: 0, skipped: 0, failed: 0, cancelled: 1 },
      });
      this.log("WARN", "meta_summary", "Meta-summary cancelled; no file was written.");
      this.activeJob = null;
    };
    this.jobState({
      job: "meta_summary", status: "running", stage: "preparing", stage_label: "Preparing",
      total, active_index: 0, progress: 0,
      counts: { success: 0, skipped: 0, failed: 0, cancelled: 0 },
    });
    for (let index = 0; index < total; index += 1) {
      if (token !== this.jobToken) return;
      if (this.cancelled) return failCancelled();
      this.jobState({
        job: "meta_summary", status: "running", stage: "analyzing_source", stage_label: "Analyzing source",
        total, active_index: index + 1, current_title: preflight.sources[index]?.title ?? "",
        progress: 0.05 + (0.65 * index) / Math.max(1, total),
        counts: { success: 0, skipped: 0, failed: 0, cancelled: 0 },
      });
      await delay(320);
    }
    if (token !== this.jobToken) return;
    if (this.cancelled) return failCancelled();
    this.jobState({
      job: "meta_summary", status: "running", stage: "synthesizing", stage_label: "Synthesizing",
      total, active_index: total, progress: 0.75,
      counts: { success: 0, skipped: 0, failed: 0, cancelled: 0 },
    });
    await delay(420);
    if (token !== this.jobToken) return;
    if (this.cancelled) return failCancelled();

    const mode = payload.mode ?? "master_guide";
    const resolvedLang =
      payload.output_language === "id" || payload.output_language === "en"
        ? payload.output_language
        : preflight.recommended_output_language;
    const title = (payload.title ?? "").trim()
      || (payload.focus_topic ?? "").trim()
      || `Meta Summary: ${preflight.sources[0]?.title ?? "Sources"}`;
    const dateStr = new Date().toISOString().slice(0, 10);
    const safeTitle = title.replace(/[\\/:*?"<>|]/g, " ").replace(/\s+/g, " ").trim().slice(0, 80) || "Meta Summary";
    const fileTag = MOCK_META_FILE_TAGS[mode] ?? "Master Guide";
    const modeLabel = fileTag;
    const mdPath = `mock://_MetaSummaries/${dateStr} - ${safeTitle} [${fileTag}].md`;
    const usage: TokenUsage = {
      provider: "openai_compatible",
      model: this.config.ai_active_model || "gpt-4o-mini",
      input_tokens: 5_600 * total + 1_200,
      output_tokens: 980 * total + 260,
      total_tokens: 6_580 * total + 1_460,
      calls: total + 1,
      partial: false,
    };
    const quote = (value: string) => `"${value.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
    const briefs = preflight.sources.map((source) => ({
      ref: source.source_ref,
      id: source.id,
      title: source.title,
      channel: source.channel,
      date: source.date,
      source_type: source.source_type,
      url: source.url,
    }));
    const frontmatter = [
      "---",
      `title: ${quote(title)}`,
      'source_type: "meta_summary"',
      `date: ${quote(dateStr)}`,
      `mode: ${quote(mode)}`,
      `mode_label: ${quote(modeLabel)}`,
      `focus_topic: ${quote(payload.focus_topic ?? "")}`,
      `output_language: ${quote(resolvedLang)}`,
      `strategy: ${quote(preflight.strategy)}`,
      `source_count: ${briefs.length}`,
      `ai_provider: ${quote(usage.provider)}`,
      `ai_model: ${quote(usage.model)}`,
      `input_tokens: ${usage.input_tokens}`,
      `output_tokens: ${usage.output_tokens}`,
      `total_tokens: ${usage.total_tokens}`,
      `ai_calls: ${usage.calls}`,
      ...(usage.partial ? ["usage_partial: true"] : []),
      "sources:",
      ...briefs.flatMap((brief) => [
        `  - ref: ${quote(brief.ref)}`,
        `    id: ${quote(brief.id)}`,
        `    title: ${quote(brief.title)}`,
        `    channel: ${quote(brief.channel)}`,
        `    date: ${quote(brief.date)}`,
        `    source_type: ${quote(brief.source_type)}`,
        `    url: ${quote(brief.url)}`,
      ]),
      "---",
      "",
    ].join("\n");
    const heading = resolvedLang === "id" ? "Ringkasan Eksekutif" : "Executive Summary";
    const indexHeading = resolvedLang === "id" ? "Indeks Sumber" : "Source Index";
    const rows = briefs
      .map((brief) => `| ${brief.ref} | ${brief.title.replace(/\|/g, "\\|")} | ${brief.channel} | ${brief.date} | ${brief.source_type} | ${brief.url} |`)
      .join("\n");
    const citations = briefs.map((brief) => `[${brief.ref}]`).join(" ");
    this.documents[mdPath] = [
      frontmatter,
      `# ${title}`,
      "",
      `## ${heading}`,
      "",
      `Mock synthesis of ${total} source(s) ${citations}. Outliers are listed separately, never forced into the synthesis.`,
      "",
      `## ${indexHeading}`,
      "",
      "| ID | Title | Channel | Date | Type | Link |",
      "|---|---|---|---|---|---|",
      rows,
      "",
    ].join("\n");
    const nowSec = Date.now() / 1000;
    this.metaCounter += 1;
    const newId = `meta-mock-${this.metaCounter}`;
    this.items.unshift({
      id: newId,
      title,
      channel: "Meta-Summaries",
      date: dateStr,
      url: "",
      video_id: "",
      transcript_path: "",
      thumbnail_path: "",
      summaries: [
        { preset_tag: modeLabel, md_path: mdPath, pdf_path: null, mtime: nowSec },
      ],
      updated_at: nowSec,
      source_type: "meta_summary",
      meta: {
        mode,
        mode_label: modeLabel,
        focus_topic: payload.focus_topic ?? "",
        output_language: resolvedLang,
        strategy: preflight.strategy,
        source_count: briefs.length,
        sources: briefs,
      },
    });
    this.jobState({
      job: "meta_summary", status: "running", stage: "finalizing", stage_label: "Finalizing",
      total, active_index: total, current_title: title, progress: 0.9,
      counts: { success: 0, skipped: 0, failed: 0, cancelled: 0 },
    });
    await delay(220);
    if (token !== this.jobToken) return;
    if (this.cancelled) {
      this.items = this.items.filter((item) => item.id !== newId);
      delete this.documents[mdPath];
      return failCancelled();
    }
    this.jobState({
      job: "meta_summary", status: "done", stage: "done", stage_label: "Done",
      total, active_index: total, current_title: title, progress: 1,
      counts: { success: 1, skipped: 0, failed: 0, cancelled: 0 },
      result_path: mdPath, result_item_id: newId, created_item_ids: [newId],
      token_usage: usage,
    });
    this.log("OK", "meta_summary", `Meta-summary saved: ${title}`);
    this.emit("library_updated", { reason: "meta_summary" });
    this.activeJob = null;
  }

  async export_single_pdf(mdPath: string): Promise<Envelope<{ pdf_path: string }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(450);
    const pdfPath = mdPath.replace(/\.md$/, ".pdf");
    for (const item of this.items) {
      const summary = item.summaries.find((entry) => entry.md_path === mdPath);
      if (summary) {
        summary.pdf_path = pdfPath;
        item.updated_at = Date.now() / 1000;
      }
    }
    this.log("AI", "pdf", "Re-exported PDF from the Document Studio.");
    this.emit("library_updated", { reason: "pdf" });
    return ok({ pdf_path: pdfPath });
  }

  async export_markdown_to_html(
    _mdPath: string,
    theme: "light" | "dark" = "light",
  ): Promise<Envelope<{ started: boolean }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(360);
    this.log("OK", "html", `Self-contained HTML reader exported (${theme} theme).`);
    this.emit("library_updated", { reason: "html" });
    return ok({ started: true });
  }

  async export_document_bundle(
    mdPath: string,
    folder = "",
  ): Promise<Envelope<BundleExportResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(520);
    const target = folder || `${mdPath.replace(/\.md$/i, "")} Bundle`;
    this.log("OK", "bundle", `Bundle exported to ${target}.`);
    this.emit("library_updated", { reason: "bundle" });
    return ok({ started: true, folder: target });
  }

  async render_mermaid_editorial_batch(
    items: { id: string; source: string }[],
    theme: "light" | "dark" = "light",
  ): Promise<Envelope<MermaidEditorialBatch>> {
    await delay(30);
    return ok({
      theme,
      results: items.map((item) => ({
        id: item.id,
        supported: false,
        skill: null,
        title: "",
        direction: null,
        svg: "",
        width: 0,
        height: 0,
      })),
    });
  }

  async render_flowchart(
    text: string,
    theme: "light" | "dark" = "light",
  ): Promise<Envelope<FlowchartRender>> {
    await delay(40);
    const tagged = /```yt-flowchart-json[ \t]*\r?\n/.test(text);
    const diagrams = decodeMockPayload(text);
    if (!diagrams) {
      return ok({ theme, diagrams: [], malformed: tagged });
    }
    return ok({
      theme,
      malformed: false,
      diagrams: diagrams.map((diagram, index) => {
        const { svg, width, height } = mockFlowchartSvg(diagram, theme, index);
        return {
          title: String(diagram.title || `Diagram ${index + 1}`),
          direction: String(diagram.direction || "TD"),
          svg,
          width,
          height,
        };
      }),
    });
  }

  async render_mermaid_editorial(
    _source: string,
    theme: "light" | "dark" = "light",
    title = "",
  ): Promise<Envelope<MermaidEditorialRender>> {
    // The mock bridge has no Python dispatcher, so `npm run dev` always shows
    // the bundled Mermaid preview. The real bridge renders Family 1 fences as
    // editorial vector SVG.
    await delay(20);
    return ok({
      supported: false,
      skill: null,
      title,
      direction: null,
      svg: "",
      width: 0,
      height: 0,
    });
  }

  async export_flowchart_svg(
    mdPath: string,
    theme: "light" | "dark" = "light",
  ): Promise<Envelope<{ paths: string[]; theme: "light" | "dark" }>> {
    await delay(120);
    const text = this.documents[mdPath];
    if (!text) return err(`Document not found: ${mdPath}`);
    const diagrams = decodeMockPayload(text) ?? [];
    const base = mdPath.replace(/\.md$/i, "");
    const paths = diagrams.map((_diagram, index) => `${base} [Diagram ${index + 1}].svg`);
    this.log("OK", "flowchart", `Exported ${paths.length} editorial SVG diagram(s).`);
    return ok({ paths, theme });
  }

  async export_flowchart_html(
    mdPath: string,
    theme: "light" | "dark" = "light",
  ): Promise<Envelope<{ path: string; theme: "light" | "dark" }>> {
    await delay(120);
    const text = this.documents[mdPath];
    if (!text) return err(`Document not found: ${mdPath}`);
    if (!decodeMockPayload(text)) return err("This document has no valid editorial flowchart payload");
    const path = `${mdPath.replace(/\.md$/i, "")} [Diagram].html`;
    this.log("OK", "flowchart", "Exported the self-contained offline HTML diagram.");
    return ok({ path, theme });
  }

  async list_presets(): Promise<Envelope<{ presets: Preset[] }>> {
    return ok({ presets: clone(this.presets) });
  }

  async save_preset(
    presetId: string,
    systemPrompt: string,
    name?: string | null,
    fileTag?: string | null,
  ): Promise<Envelope<{ preset: Preset | null; presets: Preset[] }>> {
    await delay(70);
    const preset = this.presets.find((item) => item.id === presetId);
    if (!preset) return errWithCode(`Unknown preset: ${presetId}`, "NOT_FOUND");
    preset.system_prompt = systemPrompt;
    if (name) preset.name = name;
    if (fileTag) preset.file_tag = fileTag;
    preset.customized = true;
    this.log("OK", "presets", `Saved prompt for ${preset.name}.`);
    return ok({ preset: clone(preset), presets: clone(this.presets) });
  }

  async reset_preset(presetId: string): Promise<Envelope<{ preset: Preset | null; presets: Preset[] }>> {
    await delay(70);
    const original = PRESETS.find((item) => item.id === presetId);
    if (!original) return errWithCode(`Unknown preset: ${presetId}`, "NOT_FOUND");
    this.presets = this.presets.map((item) =>
      item.id === presetId ? clone(original) : item,
    );
    this.log("WARN", "presets", `Reset ${original.name} to the built-in default.`);
    return ok({
      preset: clone(this.presets.find((item) => item.id === presetId) ?? null),
      presets: clone(this.presets),
    });
  }

  async reset_all_presets(): Promise<Envelope<{ presets: Preset[] }>> {
    await delay(70);
    this.presets = clone(PRESETS);
    this.log("WARN", "presets", "All prompts reset to built-in defaults.");
    return ok({ presets: clone(this.presets) });
  }

  async delete_preset(presetId: string): Promise<Envelope<PresetDeleteResult>> {
    await delay(70);
    if (PRESETS.some((item) => item.id === presetId)) {
      return errWithCode(
        `Built-in preset cannot be deleted: ${presetId}`,
        "PRESET_BUILTIN_READONLY",
      );
    }
    const index = this.presets.findIndex((item) => item.id === presetId);
    if (index < 0) return errWithCode(`Unknown preset: ${presetId}`, "PRESET_NOT_FOUND");
    this.presets.splice(index, 1);
    if (this.config.ai_selected_preset === presetId) {
      this.config.ai_selected_preset = "exhaustive";
    }
    this.log("OK", "presets", `Deleted custom preset ${presetId}.`);
    return ok({
      presets: clone(this.presets),
      ai_selected_preset: this.config.ai_selected_preset,
    });
  }

  async export_presets_pack(): Promise<Envelope<PresetPackExportResult>> {
    await delay(70);
    const path = "mock://yttranscript-presets.json";
    this.log("OK", "presets", `Exported ${this.presets.length} presets to ${path}.`);
    return ok({
      cancelled: false,
      path,
      count: this.presets.length,
      schema_version: 1,
    });
  }

  async import_presets_pack(): Promise<Envelope<PresetPackImportResult>> {
    await delay(90);
    const existing = this.presets.find((item) => item.id === "mock-imported");
    let imported = 0;
    let updated = 0;
    if (existing) {
      existing.name = "Imported Prompt (updated)";
      existing.system_prompt = "Updated mock instructions from the imported pack.";
      existing.customized = true;
      updated = 1;
    } else {
      this.presets.push({
        id: "mock-imported",
        name: "Imported Prompt",
        file_tag: "Imported",
        system_prompt: "Mock instructions from an imported Preset Pack.",
        customized: true,
      });
      imported = 1;
    }
    this.log("OK", "presets", `Imported Preset Pack (${imported} new, ${updated} updated).`);
    return ok({
      cancelled: false,
      imported,
      updated,
      skipped: 0,
      total: this.presets.length,
      presets: clone(this.presets),
    });
  }

  async open_user_guide(lang?: "en" | "id"): Promise<Envelope<UserGuideOpenResult>> {
    const normalized: "en" | "id" =
      String(lang ?? "").trim().toLowerCase() === "id" ? "id" : "en";
    const path = `UserGuide/YTTranscript-User-Guide-${normalized === "id" ? "ID" : "EN"}.html`;
    return ok({ path, lang: normalized });
  }

  async get_library(query = "", channel = ""): Promise<Envelope<LibraryResponse>> {
    await delay(60);
    const needle = query.trim().toLowerCase();
    const wanted = channel.trim().toLowerCase();
    const items = this.items
      .filter((item) => !wanted || item.channel.toLowerCase() === wanted)
      .filter(
        (item) =>
          !needle ||
          [item.title, item.channel, item.date, item.url].some((value) =>
            value.toLowerCase().includes(needle),
          ),
      )
      .sort((a, b) => b.updated_at - a.updated_at);
    return ok({
      items: clone(items),
      channels: Array.from(new Set(this.items.map((item) => item.channel))).sort(),
      count: items.length,
    });
  }

  async rename_library_item(
    itemId: string,
    newTitle: string,
  ): Promise<Envelope<{ item: LibraryItem }>> {
    await delay(60);
    const title = newTitle.trim();
    if (!title) return err("Title cannot be empty.");
    if (/[/\\]/.test(title) || /[\u0000-\u001f\u007f]/.test(title)) {
      return err("Title cannot contain path separators or control characters.");
    }
    const item = this.items.find((entry) => entry.id === itemId);
    if (!item) return err(`Library item not found: ${itemId}`);
    item.title = title;
    item.updated_at = Date.now() / 1000;
    this.log("OK", "library", `Renamed library item to "${title}".`);
    this.emit("library_updated", { reason: "rename" });
    return ok({ item: clone(item) });
  }

  async delete_library_item(
    itemId: string,
  ): Promise<Envelope<{ deleted: boolean; item_id: string; title: string; removed_files: number }>> {
    await delay(60);
    const index = this.items.findIndex((entry) => entry.id === itemId);
    if (index < 0) return err(`Library item not found: ${itemId}`);
    const [removed] = this.items.splice(index, 1);
    const paths = [
      removed.transcript_path,
      ...removed.summaries.flatMap((summary) => [summary.md_path, summary.pdf_path]),
    ].filter((path): path is string => Boolean(path));
    for (const path of paths) delete this.documents[path];
    this.log("WARN", "library", `Deleted library item "${removed.title}".`);
    this.emit("library_updated", { reason: "delete" });
    return ok({
      deleted: true,
      item_id: removed.id,
      title: removed.title,
      removed_files: paths.length,
    });
  }

  async read_library_document(path: string): Promise<Envelope<DocumentResponse>> {
    await delay(60);
    const text = this.documents[path];
    if (!text) return err(`Document not found: ${path}`);
    const item = this.items.find(
      (entry) => entry.transcript_path === path || entry.summaries.some((summary) => summary.md_path === path),
    );
    return ok({
      path,
      // Mirrors the v1.13 bridge: frontmatter is metadata, never Studio prose.
      text: stripLeadingYamlFrontmatter(text),
      metadata: {
        title: item?.title ?? "Document",
        channel: item?.channel ?? "",
        date: item?.date ?? "",
        url: item?.url ?? "",
        video_id: item?.video_id ?? "",
        usage: parseTokenUsageFromMarkdown(text),
      },
    });
  }

  async get_thumbnail_data_url(path: string): Promise<Envelope<{ data_url: string | null }>> {
    const item = this.items.find((entry) => entry.thumbnail_path === path);
    if (!item) return ok({ data_url: null });
    await delay(20);
    return ok({ data_url: thumbnailDataUrl(item.channel) });
  }

  private mockHint(key: string): string {
    // M1.2 parity with secret_vault.compute_key_hint (last-4 masking).
    if (!key) return "";
    if (key.length < 6) return "••••";
    if (key.length < 8) return `••••${key.slice(-2)}`;
    return `••••${key.slice(-4)}`;
  }

  private syncAiMirrors(): void {
    const active = this.config.ai_profiles.find((p) => p.id === this.config.ai_active_profile_id);
    if (active) {
      this.config.ai_api_base_url = active.base_url;
      this.config.ai_model = this.config.ai_active_model || active.default_model;
    }
  }

  private mockProfileById(profileId?: string): AiProfile | undefined {
    return (
      this.config.ai_profiles.find((p) => p.id === profileId) ??
      this.config.ai_profiles.find((p) => p.id === this.config.ai_active_profile_id) ??
      this.config.ai_profiles[0]
    );
  }

  async test_ai_connection(
    payload: AiConnectionPayload = {},
  ): Promise<
    Envelope<{ ok: boolean; message: string; status_code: number | null; profile_id?: string; model?: string }>
  > {
    if (this.activeJob) return errWithCode(`Another job is active (${this.activeJob})`, "BUSY");
    await delay(700);
    const profile = this.mockProfileById(payload.profile_id);
    const baseUrl = payload.base_url || profile?.base_url || "";
    const model = payload.model || this.config.ai_active_model || profile?.default_model || "";
    if (!model.trim()) {
      return ok({
        ok: false,
        message: "No model selected. Fetch models or enter a model ID in Settings -> AI.",
        status_code: null,
      });
    }
    if (!baseUrl.trim()) return ok({ ok: false, message: "API base URL is required.", status_code: null });
    this.log("OK", "ai", `Connection verified for ${model} at ${baseUrl}.`);
    if (profile) {
      this.config.ai_recent_models = [
        { profile_id: profile.id, model, last_used_at: new Date().toISOString() },
        ...this.config.ai_recent_models.filter(
          (entry) => !(entry.profile_id === profile.id && entry.model === model),
        ),
      ].slice(0, 20);
    }
    return ok({
      ok: true,
      message: `Connected — ${model} responded.`,
      status_code: 200,
      profile_id: profile?.id,
      model,
    });
  }

  async fetch_ai_models(
    payload: AiConnectionPayload = {},
  ): Promise<
    Envelope<{ ok: boolean; models: string[]; message: string; status_code: number | null; profile_id?: string; discovery_unsupported?: boolean }>
  > {
    if (this.activeJob) return errWithCode(`Another job is active (${this.activeJob})`, "BUSY");
    await delay(700);
    const profile = this.mockProfileById(payload.profile_id);
    const models = ["gpt-4o-mini", "gpt-4o", "o3-mini", "claude-sonnet-4", "llama-3.3-70b"];
    this.log("OK", "ai", `Fetched ${models.length} models from the provider.`);
    return ok({
      ok: true,
      models,
      message: `Found ${models.length} models.`,
      status_code: 200,
      profile_id: profile?.id,
      discovery_unsupported: false,
    });
  }

  async upsert_ai_profile(
    payload: Partial<AiProfile> & { transient_api_key?: string },
  ): Promise<Envelope<{ profile: AiProfile; profiles: AiProfile[]; config: Config }>> {
    await delay(60);
    const kind = payload.kind ?? "openai_compatible";
    const existing = payload.id
      ? this.config.ai_profiles.find((p) => p.id === payload.id)
      : undefined;
    let profile: AiProfile;
    if (existing) {
      profile = {
        ...existing,
        label: payload.label ?? existing.label,
        kind: payload.kind ?? existing.kind,
        base_url: payload.base_url ?? existing.base_url,
        default_model: payload.default_model ?? existing.default_model,
        requires_key: payload.requires_key ?? existing.requires_key,
      };
      this.config.ai_profiles = this.config.ai_profiles.map((p) => (p.id === profile.id ? profile : p));
    } else {
      const slug = (payload.label || kind).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "profile";
      let id = payload.id || slug;
      let counter = 2;
      while (this.config.ai_profiles.some((p) => p.id === id)) {
        id = `${slug}-${counter}`;
        counter += 1;
      }
      profile = {
        id,
        label: payload.label || "New Profile",
        kind,
        base_url: payload.base_url || "https://api.openai.com/v1",
        default_model: payload.default_model ?? "",
        requires_key: payload.requires_key ?? true,
        api_key_status: "missing",
        api_key_hint: "",
      };
      this.config.ai_profiles = [...this.config.ai_profiles, profile];
    }
    const stagedKey = payload.transient_api_key?.trim() ?? "";
    if (stagedKey) {
      profile.api_key_status = "configured";
      profile.api_key_hint = this.mockHint(stagedKey);
      this.config.ai_profiles = this.config.ai_profiles.map((p) =>
        p.id === profile.id ? profile : p,
      );
    }
    this.syncAiMirrors();
    return ok({ profile: clone(profile), profiles: clone(this.config.ai_profiles), config: clone(this.config) });
  }

  async delete_ai_profile(
    profileId: string,
  ): Promise<Envelope<{ profile_id: string; profiles: AiProfile[]; config: Config }>> {
    await delay(60);
    if (this.config.ai_profiles.length <= 1) {
      return errWithCode("Cannot delete the last Provider Profile", "INVALID_INPUT");
    }
    if (!this.config.ai_profiles.some((p) => p.id === profileId)) {
      return errWithCode(`Unknown Provider Profile: ${profileId}`, "NOT_FOUND");
    }
    this.config.ai_profiles = this.config.ai_profiles.filter((p) => p.id !== profileId);
    this.config.ai_saved_models = this.config.ai_saved_models.filter((m) => m.profile_id !== profileId);
    this.config.ai_recent_models = this.config.ai_recent_models.filter((m) => m.profile_id !== profileId);
    if (this.config.ai_active_profile_id === profileId) {
      const first = this.config.ai_profiles[0];
      this.config.ai_active_profile_id = first.id;
      this.config.ai_active_model = first.default_model;
    }
    this.syncAiMirrors();
    return ok({
      profile_id: profileId,
      profiles: clone(this.config.ai_profiles),
      config: clone(this.config),
    });
  }

  async set_profile_api_key(
    profileId: string,
    apiKey: string,
  ): Promise<
    Envelope<{
      ok: boolean;
      profile_id: string;
      api_key_status: "configured" | "missing" | "locked_other_pc" | "corrupt";
      api_key_hint: string;
      profile: AiProfile;
      profiles: AiProfile[];
      config: Config;
    }>
  > {
    await delay(60);
    const profile = this.config.ai_profiles.find((p) => p.id === profileId);
    if (!profile) return errWithCode(`Unknown Provider Profile: ${profileId}`, "NOT_FOUND");
    if (apiKey.trim()) {
      profile.api_key_status = "configured";
      profile.api_key_hint = this.mockHint(apiKey);
    } else {
      profile.api_key_status = "missing";
      profile.api_key_hint = "";
    }
    return ok({
      ok: true,
      profile_id: profileId,
      api_key_status: profile.api_key_status ?? "missing",
      api_key_hint: profile.api_key_hint ?? "",
      profile: clone(profile),
      profiles: clone(this.config.ai_profiles),
      config: clone(this.config),
    });
  }

  async clear_profile_api_key(profileId: string) {
    return this.set_profile_api_key(profileId, "");
  }

  async reset_corrupt_vault(): Promise<
    Envelope<{ reset: boolean; vault_status: string; vault_warning: string; config: Config }>
  > {
    await delay(60);
    const wasCorrupt = this.config.vault_status === "corrupt";
    this.config.vault_status = "ok";
    this.config.vault_warning = "";
    return ok({
      reset: wasCorrupt,
      vault_status: "ok",
      vault_warning: "",
      config: clone(this.config),
    });
  }

  async set_active_ai_selection(
    profileId: string,
    model = "",
  ): Promise<Envelope<{ config: Config; profile: AiProfile; profiles: AiProfile[] }>> {
    await delay(60);
    const profile = this.config.ai_profiles.find((p) => p.id === profileId);
    if (!profile) return errWithCode(`Unknown Provider Profile: ${profileId}`, "NOT_FOUND");
    this.config.ai_active_profile_id = profileId;
    this.config.ai_active_model = model || profile.default_model;
    this.syncAiMirrors();
    return ok({
      config: clone(this.config),
      profile: clone(profile),
      profiles: clone(this.config.ai_profiles),
    });
  }

  async toggle_saved_model(
    profileId: string,
    model: string,
    label?: string,
  ): Promise<Envelope<{ saved: boolean; saved_models: Config["ai_saved_models"]; config: Config }>> {
    await delay(40);
    const exists = this.config.ai_saved_models.some(
      (m) => m.profile_id === profileId && m.model === model,
    );
    if (exists) {
      this.config.ai_saved_models = this.config.ai_saved_models.filter(
        (m) => !(m.profile_id === profileId && m.model === model),
      );
    } else {
      const profile = this.mockProfileById(profileId);
      this.config.ai_saved_models = [
        ...this.config.ai_saved_models,
        {
          id: `${profileId}::${model}`,
          profile_id: profileId,
          model,
          label: label || `${profile?.label ?? profileId} · ${model}`,
          pinned_at: new Date().toISOString(),
        },
      ];
    }
    return ok({ saved: !exists, saved_models: clone(this.config.ai_saved_models), config: clone(this.config) });
  }

  async update_saved_model_preset(
    savedId: string,
    updates: AiSavedModelPresetUpdates,
  ): Promise<Envelope<{ saved_model: Config["ai_saved_models"][number] | null; saved_models: Config["ai_saved_models"]; config: Config }>> {
    await delay(40);
    const entry = this.config.ai_saved_models.find(
      (m) => m.id === savedId || `${m.profile_id}::${m.model}` === savedId,
    );
    if (!entry) return errWithCode(`Unknown saved model preset: ${savedId}`, "NOT_FOUND");
    const clean = sanitizeSavedPresetUpdates(updates ?? {});
    for (const field of Object.keys(clean) as Array<keyof AiSavedModelPresetUpdates>) {
      const value = clean[field];
      if (value == null) {
        delete entry[field];
      } else {
        entry[field] = value as never;
      }
    }
    return ok({
      saved_model: clone(entry),
      saved_models: clone(this.config.ai_saved_models),
      config: clone(this.config),
    });
  }

  async remove_recent_model(
    profileId: string,
    model: string,
  ): Promise<Envelope<{ recent_models: Config["ai_recent_models"]; config: Config }>> {
    await delay(40);
    this.config.ai_recent_models = this.config.ai_recent_models.filter(
      (m) => !(m.profile_id === profileId && m.model === model),
    );
    return ok({ recent_models: clone(this.config.ai_recent_models), config: clone(this.config) });
  }

  async check_app_update(force = false): Promise<Envelope<AppUpdateResult>> {
    await delay(300);
    const checked_at = new Date().toISOString();
    if (force) {
      // Manual "Check for Updates" in mock mode demos the update state; the
      // silent startup check (`force=false`) reports up-to-date so the
      // browser audit default view stays clean.
      return ok({
        status: "update_available",
        current_version: "1.14.0",
        latest_version: "1.15.0",
        release_url: "https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.15.0",
        release_notes_excerpt: "Mock release notes: next workflow milestone preview.",
        published_at: "2026-12-11T10:00:00Z",
        checked_at,
        message: "Update available: v1.15.0",
      });
    }
    return ok({
      status: "up_to_date",
      current_version: "1.14.0",
      latest_version: "1.14.0",
      release_url: "https://github.com/wparclabs-bit/YTTranscript/releases/tag/v1.14.0",
      release_notes_excerpt: "",
      published_at: "2026-12-11T10:00:00Z",
      checked_at,
      message: "You are up to date (v1.14.0).",
    });
  }

  async dismiss_app_update(
    version: string,
  ): Promise<Envelope<{ dismissed_version: string; config: Config }>> {
    await delay(60);
    const dismissed = version.trim();
    this.config = { ...this.config, app_update_dismissed_version: dismissed };
    return ok({ dismissed_version: dismissed, config: clone(this.config) });
  }

  async pick_obsidian_vault_dir(): Promise<Envelope<{ path: string | null }>> {
    await delay(80);
    return ok({ path: "C:\\Users\\demo\\ObsidianVault" });
  }

  async export_summary_to_obsidian(mdPath: string): Promise<Envelope<ObsidianExportResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(220);
    const vault = this.config.obsidian_vault_dir.trim();
    if (!vault) {
      return err("Obsidian vault folder is not configured. Pick one in Settings → Exports.");
    }
    const stem = mdPath.split(/[\\/]/).pop()?.replace(/\.md$/i, "") ?? "Summary";
    const subfolder = this.config.obsidian_subfolder.trim() || "YTTranscript";
    const path = `${vault}\\${subfolder}\\${stem}.md`;
    this.log("OK", "obsidian", `Obsidian exported: ${path}`);
    this.emit("library_updated", { reason: "obsidian" });
    return ok({ ok: true, path, message: "Obsidian export complete.", assets: [] });
  }

  private notionTokenFields(): Pick<NotionTokenResult, "notion_token_status" | "notion_token_hint"> {
    return {
      notion_token_status: this.config.notion_token_status ?? "missing",
      notion_token_hint: this.config.notion_token_status === "configured"
        ? this.config.notion_token_hint ?? ""
        : "",
    };
  }

  async set_notion_token(token: string): Promise<Envelope<NotionTokenResult>> {
    await delay(60);
    if (token.trim()) {
      // Mock parity with the DPAPI vault: only status + 4-char hint are kept.
      this.config = {
        ...this.config,
        notion_token_status: "configured",
        notion_token_hint: this.mockHint(token),
      };
    } else {
      this.config = { ...this.config, notion_token_status: "missing", notion_token_hint: "" };
    }
    const fields = this.notionTokenFields();
    return ok({ ok: true, ...fields, config: clone(this.config) });
  }

  async clear_notion_token(): Promise<Envelope<NotionTokenResult>> {
    return this.set_notion_token("");
  }

  async test_notion_connection(
    payload: NotionConnectionPayload = {},
  ): Promise<Envelope<NotionConnectionResult>> {
    if (this.activeJob) return errWithCode(`Another job is active (${this.activeJob})`, "BUSY");
    await delay(320);
    const parentId = (payload.notion_parent_id || payload.parent_id || this.config.notion_parent_id || "").trim();
    const parentType = payload.notion_parent_type || payload.parent_type || this.config.notion_parent_type || "page";
    const hasToken = Boolean(payload.transient_notion_token?.trim())
      || this.config.notion_token_status === "configured";
    if (!hasToken) {
      return ok({
        ok: false,
        message: "Notion token is missing. Add it in Settings → Exports.",
        status_code: null,
        parent_id: parentId,
        parent_type: parentType,
      });
    }
    if (!parentId) {
      return ok({
        ok: false,
        message: "Notion Parent ID is missing. Add it in Settings → Exports.",
        status_code: null,
        parent_id: parentId,
        parent_type: parentType,
      });
    }
    const label = parentType === "database" ? "Database" : "Page";
    this.log("OK", "notion", "Notion connection verified (mock).");
    return ok({
      ok: true,
      message: `Connected — token valid and ${label} parent is accessible.`,
      status_code: 200,
      parent_id: parentId,
      parent_type: parentType,
    });
  }

  async export_summary_to_notion(mdPath: string): Promise<Envelope<NotionExportResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(420);
    if (this.config.notion_token_status !== "configured") {
      return err("Notion token is missing. Add it in Settings → Exports.");
    }
    if (!this.config.notion_parent_id.trim()) {
      return err("Notion Parent ID is missing. Add it in Settings → Exports.");
    }
    const pageId = "mockpage0000000000000000000001";
    const pageUrl = `https://www.notion.so/${pageId}`;
    this.log("OK", "notion", `Notion page created: ${pageUrl}`);
    this.emit("library_updated", { reason: "notion" });
    return ok({
      ok: true,
      page_id: pageId,
      page_url: pageUrl,
      url: pageUrl,
      message: `Notion page created from ${mdPath.split(/[\\/]/).pop() ?? "summary"}.`,
      status_code: 200,
      blocks_count: 0,
    });
  }

  private watchlistPayload(): WatchlistPayload {
    return {
      items: clone(this.watchlist),
      new_count: this.watchlist.reduce((sum, item) => sum + item.new_videos.length, 0),
    };
  }

  private mockWatchKind(url: string): "playlist" | "channel" | null {
    if (!/^https?:\/\//i.test(url)) return null;
    try {
      const host = new URL(url).hostname.toLowerCase();
      if (host !== "youtu.be" && !host.endsWith("youtube.com")) return null;
    } catch {
      return null;
    }
    if (/[?&]list=|\/playlist/.test(url)) return "playlist";
    if (/\/(channel|c|user|@)/.test(url)) return "channel";
    return null;
  }

  private mockClampMaxItems(value: unknown): number {
    const number = Number(value);
    if (!Number.isFinite(number)) return 25;
    return Math.min(100, Math.max(1, Math.round(number)));
  }

  async list_watchlist(): Promise<Envelope<WatchlistPayload>> {
    await delay(60);
    return ok(this.watchlistPayload());
  }

  async add_watch_item(payload: {
    url: string;
    label?: string;
    max_items?: number;
  }): Promise<Envelope<WatchItemPayload>> {
    await delay(80);
    const url = (payload.url ?? "").trim();
    const kind = this.mockWatchKind(url);
    if (!kind) {
      return err("URL must be a YouTube playlist or channel link (for example https://www.youtube.com/playlist?list=... or https://www.youtube.com/@channel/videos)");
    }
    if (this.watchlist.some((item) => item.url.toLowerCase() === url.toLowerCase())) {
      return err("This source is already on your watchlist");
    }
    const item: WatchItem = {
      id: `wl-${Math.random().toString(16).slice(2, 10)}`,
      label: (payload.label ?? "").trim() || url,
      url,
      kind,
      max_items: this.mockClampMaxItems(payload.max_items ?? 25),
      enabled: true,
      last_checked_at: "",
      last_new_count: 0,
      dismissed_video_ids: [],
      new_videos: [],
    };
    this.watchlist = [...this.watchlist, item];
    this.log("OK", "watchlist", `Now watching: ${item.label}`);
    this.emit("watchlist_updated", { reason: "add" });
    return ok({ item: clone(item), ...this.watchlistPayload() });
  }

  async update_watch_item(
    itemId: string,
    patch: Partial<Pick<WatchItem, "label" | "url" | "kind" | "max_items" | "enabled">>,
  ): Promise<Envelope<WatchItemPayload>> {
    await delay(60);
    const item = this.watchlist.find((entry) => entry.id === itemId);
    if (!item) return err(`Unknown watch item: ${itemId}`);
    if (patch.url !== undefined) {
      const kind = this.mockWatchKind(patch.url.trim());
      if (!kind) return err("URL must be a YouTube playlist or channel link");
      item.url = patch.url.trim();
      item.kind = kind;
    }
    if (patch.label !== undefined) item.label = patch.label.trim() || item.url;
    if (patch.max_items !== undefined) item.max_items = this.mockClampMaxItems(patch.max_items);
    if (patch.enabled !== undefined) item.enabled = Boolean(patch.enabled);
    this.emit("watchlist_updated", { reason: "update" });
    return ok({ item: clone(item), ...this.watchlistPayload() });
  }

  async delete_watch_item(itemId: string): Promise<Envelope<WatchlistPayload>> {
    await delay(60);
    if (!this.watchlist.some((item) => item.id === itemId)) {
      return err(`Unknown watch item: ${itemId}`);
    }
    this.watchlist = this.watchlist.filter((item) => item.id !== itemId);
    this.log("WARN", "watchlist", "Removed a watched source.");
    this.emit("watchlist_updated", { reason: "delete" });
    return ok(this.watchlistPayload());
  }

  async dismiss_watch_videos(
    itemId: string,
    videoIds: string[],
  ): Promise<Envelope<WatchItemPayload>> {
    await delay(60);
    const item = this.watchlist.find((entry) => entry.id === itemId);
    if (!item) return err(`Unknown watch item: ${itemId}`);
    for (const id of videoIds) {
      if (/^[A-Za-z0-9_-]{11}$/.test(id) && !item.dismissed_video_ids.includes(id)) {
        item.dismissed_video_ids.push(id);
      }
    }
    item.new_videos = item.new_videos.filter((v) => !item.dismissed_video_ids.includes(v.video_id));
    item.last_new_count = item.new_videos.length;
    this.emit("watchlist_updated", { reason: "dismiss" });
    return ok({ item: clone(item), ...this.watchlistPayload() });
  }

  async sync_watchlist(itemId: string | null = null): Promise<Envelope<WatchSyncResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(420);
    const targets = itemId
      ? this.watchlist.filter((item) => item.id === itemId)
      : this.watchlist.filter((item) => item.enabled);
    if (itemId && targets.length === 0) return err(`Unknown watch item: ${itemId}`);
    const results = targets.map((item) => {
      const canned = item.kind === "playlist" ? DEMO_PLAYLIST_VIDEOS : DEMO_CHANNEL_VIDEOS;
      const unseen = canned.filter(
        (video) =>
          !item.dismissed_video_ids.includes(video.video_id) &&
          !item.new_videos.some((existing) => existing.video_id === video.video_id),
      );
      item.new_videos = [...item.new_videos, ...unseen];
      item.last_new_count = item.new_videos.length;
      item.last_checked_at = new Date().toISOString();
      this.log("OK", "watchlist", `${item.label}: ${item.new_videos.length} new video(s).`);
      return {
        item_id: item.id,
        ok: true,
        error: "",
        new_videos: clone(item.new_videos),
        new_count: item.new_videos.length,
        halted: false,
      };
    });
    this.emit("watchlist_updated", { reason: "sync" });
    return ok({ results, halted: false, ...this.watchlistPayload() });
  }

  async update_ytdlp(): Promise<Envelope<{ started: boolean }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    this.activeJob = "update";
    const token = ++this.jobToken;
    void (async () => {
      this.jobState({
        job: "update", status: "running", total: 1, active_index: 1,
        stage: "downloading", stage_label: "Checking & updating yt-dlp",
      });
      this.log("INFO", "update", "Fetching latest yt-dlp release and SHA-256 checksums.");
      await delay(800);
      if (token !== this.jobToken) return;
      this.ytdlpVersion = "2026.12.01";
      this.jobState({
        job: "update", status: "done", total: 1, active_index: 1,
        stage: "done", stage_label: "Done", progress: 1,
        ytdlp_version: this.ytdlpVersion,
        counts: { success: 1, skipped: 0, failed: 0, cancelled: 0 },
      });
      this.log("OK", "update", `yt-dlp updated to ${this.ytdlpVersion}.`);
      this.activeJob = null;
    })();
    return ok({ started: true });
  }

  async get_ffmpeg_status(): Promise<Envelope<FfmpegStatus>> {
    await delay(80);
    return ok(clone(this.ffmpegStatus));
  }

  async install_ffmpeg(): Promise<Envelope<{ started: boolean }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    this.activeJob = "audio-engine";
    const token = ++this.jobToken;
    void (async () => {
      this.jobState({
        job: "audio-engine", status: "running", total: 1, active_index: 0,
        stage: "installing_ffmpeg", stage_label: "Installing audio engine", progress: 0.1,
      });
      this.log("INFO", "audio-engine", "Downloading audio engine (ffmpeg)…");
      await delay(600);
      if (token !== this.jobToken) return;
      this.jobState({
        job: "audio-engine", status: "running", total: 1, active_index: 0,
        stage: "installing_ffmpeg", stage_label: "Installing audio engine", progress: 0.6,
      });
      this.log("INFO", "audio-engine", "Verifying audio engine archive…");
      await delay(700);
      if (token !== this.jobToken) return;
      this.ffmpegStatus = {
        available: true,
        source: "bundled_sidecar",
        path: "bin/ffmpeg.exe",
        version: "7.1-full_build",
        can_install: true,
      };
      this.log("OK", "audio-engine", `Audio engine installed (ffmpeg ${this.ffmpegStatus.version}).`);
      this.jobState({
        job: "audio-engine", status: "done", total: 1, active_index: 1,
        stage: "done", stage_label: "Done", progress: 1,
      });
      this.activeJob = null;
    })();
    return ok({ started: true });
  }

  /** Recompute whisper readiness from mock binary/model/ffmpeg state. */
  private syncWhisperStatus(): WhisperStatusPayload {
    const configuredModel = String(this.config.stt_model || "").trim().toLowerCase();
    const activeModel = this.whisperStatus.models.some((model) => model.file === configuredModel)
      ? configuredModel
      : "ggml-small.bin";
    const modelDownloaded = this.whisperStatus.models.some(
      (model) => model.file === activeModel && model.downloaded,
    );
    const binaryReady = this.whisperStatus.binary.available;
    const ffmpegReady = this.ffmpegStatus.available;
    this.whisperStatus = {
      ...this.whisperStatus,
      active_model: activeModel,
      active_variant: this.config.stt_whisper_variant || this.whisperStatus.binary.variant || "cpu",
      readiness: {
        ready: binaryReady && modelDownloaded && ffmpegReady,
        binary: binaryReady,
        model: modelDownloaded,
        ffmpeg: ffmpegReady,
      },
    };
    this.sttReadiness = {
      ...this.sttReadiness,
      whisper_local: {
        ready: this.whisperStatus.readiness.ready,
        configured: true,
        reused_from_ai: false,
        locked: false,
      },
    };
    return this.whisperStatus;
  }

  async get_whisper_status(): Promise<Envelope<WhisperStatusPayload>> {
    await delay(120);
    return ok(clone(this.syncWhisperStatus()));
  }

  async install_whisper_binary(variant: WhisperVariant): Promise<Envelope<{ started: boolean }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    const info = MOCK_WHISPER_VARIANT_BYTES[variant] ?? MOCK_WHISPER_VARIANT_BYTES.cpu;
    const chosen = MOCK_WHISPER_VARIANT_BYTES[variant] ? variant : "cpu";
    this.activeJob = "whisper-local";
    this.cancelled = false;
    const token = ++this.jobToken;
    void (async () => {
      this.jobState({
        job: "whisper-local", status: "running", total: 1, active_index: 0,
        stage: "installing_whisper", stage_label: "Installing local whisper engine", progress: 0.15,
      });
      this.log("INFO", "whisper-local", `Downloading whisper.cpp engine (${chosen})… 42%`);
      await delay(650);
      if (token !== this.jobToken) return;
      this.log("INFO", "whisper-local", "Verifying whisper engine archive…");
      this.jobState({
        job: "whisper-local", status: "running", total: 1, active_index: 0,
        stage: "installing_whisper", stage_label: "Installing local whisper engine", progress: 0.7,
      });
      await delay(500);
      if (token !== this.jobToken) return;
      this.whisperStatus = {
        ...this.whisperStatus,
        binary: {
          available: true,
          variant: chosen,
          path: "bin/whisper/whisper-cli.exe",
          version: "b5907",
          manifest: {
            tag: "b5907",
            variant: chosen,
            asset: info.asset,
            sha256: "",
            bytes: info.bytes,
            installed_at: new Date().toISOString(),
          },
        },
      };
      this.syncWhisperStatus();
      this.log("OK", "whisper-local", `Local whisper engine installed (${chosen}).`);
      this.jobState({
        job: "whisper-local", status: "done", total: 1, active_index: 1,
        stage: "done", stage_label: "Done", progress: 1,
        message: `Local whisper engine installed (${chosen}).`,
        whisper_status: clone({ ...this.whisperStatus, hardware: undefined }),
      });
      this.activeJob = null;
    })();
    return ok({ started: true });
  }

  async install_whisper_model(modelId: string): Promise<Envelope<{ started: boolean }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    const model = this.whisperStatus.models.find(
      (candidate) => candidate.id === modelId || candidate.file === modelId,
    );
    if (!model) return errWithCode(`Unknown whisper model: ${modelId}`, "NOT_FOUND");
    this.activeJob = "whisper-local";
    this.cancelled = false;
    const token = ++this.jobToken;
    void (async () => {
      this.jobState({
        job: "whisper-local", status: "running", total: 1, active_index: 0,
        stage: "downloading_whisper_model", stage_label: "Downloading whisper model", progress: 0.2,
      });
      this.log("INFO", "whisper-local", `Downloading whisper model ${model.file}… 55%`);
      await delay(700);
      if (token !== this.jobToken) return;
      this.whisperStatus = {
        ...this.whisperStatus,
        models: this.whisperStatus.models.map((candidate) => (
          candidate.id === model.id
            ? { ...candidate, downloaded: true, size_bytes: candidate.size }
            : candidate
        )),
      };
      this.syncWhisperStatus();
      this.log("OK", "whisper-local", `Whisper model installed (${model.file}).`);
      this.jobState({
        job: "whisper-local", status: "done", total: 1, active_index: 1,
        stage: "done", stage_label: "Done", progress: 1,
        message: `Whisper model installed (${model.file}).`,
        whisper_status: clone({ ...this.whisperStatus, hardware: undefined }),
      });
      this.activeJob = null;
    })();
    return ok({ started: true });
  }

  async delete_whisper_model(
    modelId: string,
  ): Promise<Envelope<{ deleted: boolean; model: string | null; whisper_status: WhisperStatusPayload }>> {
    await delay(160);
    const model = this.whisperStatus.models.find(
      (candidate) => candidate.id === modelId || candidate.file === modelId,
    );
    if (!model) return errWithCode(`Unknown whisper model: ${modelId}`, "NOT_FOUND");
    if (!model.downloaded) {
      return ok({
        deleted: false,
        model: model.file,
        whisper_status: clone({ ...this.syncWhisperStatus(), hardware: undefined }),
      });
    }
    this.whisperStatus = {
      ...this.whisperStatus,
      models: this.whisperStatus.models.map((candidate) => (
        candidate.id === model.id
          ? { ...candidate, downloaded: false, size_bytes: 0 }
          : candidate
      )),
    };
    this.syncWhisperStatus();
    this.log("WARN", "whisper-local", `Whisper model deleted (${model.file}).`);
    return ok({
      deleted: true,
      model: model.file,
      whisper_status: clone({ ...this.whisperStatus, hardware: undefined }),
    });
  }

  async cancel_whisper_download(): Promise<Envelope<{ cancelled: boolean; active_job: string | null }>> {
    await delay(30);
    this.cancelled = true;
    this.jobToken += 1;
    this.activeJob = null;
    this.jobState({
      job: "whisper-local", status: "cancelled", total: 1, active_index: 0,
      stage: "cancelled", stage_label: "Cancelled", progress: 0,
      message: "Whisper download cancelled.",
    });
    this.log("WARN", "whisper-local", "Cancellation requested");
    return ok({ cancelled: true, active_job: null });
  }

  async pick_media_file(): Promise<Envelope<MediaFileInfo | null>> {
    await delay(140);
    return ok(clone(MOCK_MEDIA_FILE));
  }

  async start_media_job(payload: MediaJobPayload): Promise<Envelope<MediaJobResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    if (!payload?.file_path) return err("Choose an audio or video file first");
    const mode = payload.mode === "local_media" ? "local_media" : "meeting";
    const title = (payload.title || "Weekly Sync Ops Review").trim();
    const root = "D:\\WingAI\\Projects\\YT-Transcript\\Output";
    const documentDir =
      mode === "meeting"
        ? `${root}\\_Meetings\\2026-12-12_${title}`
        : `${root}\\_LocalMedia\\${title}`;
    this.activeJob = "media";
    this.cancelled = false;
    this.paused = false;
    const token = ++this.jobToken;
    this.log(
      "STT",
      "media",
      `${mode === "meeting" ? "Meeting" : "Local media"} intake: ${title} (${payload.auto_summarize === false ? "transcribe only" : "transcribe + summarize"}).`,
    );
    void this.runMedia(token, title, documentDir, mode);
    return ok({ started: true, title, mode, document_dir: documentDir });
  }

  private async runMedia(
    token: number,
    title: string,
    documentDir: string,
    mode: "meeting" | "local_media",
  ): Promise<void> {
    const steps: Array<[string, string, number, string]> = [
      ["extracting_audio", "Extracting audio", 0.12, "Normalizing to mono 16 kHz voice audio."],
      ["transcribing", "Transcribing audio", 0.34, "Transcribing chunk 1/2 with Gemini…"],
      ["transcribing", "Transcribing audio", 0.52, "Transcribing chunk 2/2 with Gemini…"],
      ["saving_transcript", "Saving transcript", 0.64, "Transcript saved with metadata header."],
      ["summarizing", "Summarizing", 0.82, "Minutes of Meeting (MoM) summary written."],
      ["exporting_pdf", "Exporting", 0.94, "Building the PDF export."],
      ["done", "Done", 1, "Library updated."],
    ];
    for (const [stage, label, progress, message] of steps) {
      if (token !== this.jobToken) return;
      if (this.cancelled) {
        this.jobState({
          job: "media", status: "cancelled", stage: "cancelled", stage_label: "Cancelled",
          total: 1, current_title: title,
          counts: { success: 0, skipped: 0, failed: 0, cancelled: 1 },
        });
        this.log("WARN", "media", "Media job cancelled.");
        this.activeJob = null;
        return;
      }
      this.jobState({
        job: "media",
        status: stage === "done" ? "done" : "running",
        total: 1,
        active_index: stage === "done" ? 1 : 0,
        current_title: title,
        stage,
        stage_label: label,
        progress,
        counts: { success: stage === "done" ? 1 : 0, skipped: 0, failed: 0, cancelled: 0 },
        ...(stage === "done"
          ? {
              result_dir: documentDir,
              result_path: `${documentDir}\\Transcript\\${title}.md`,
            }
          : {}),
      });
      this.log(stage === "done" ? "OK" : stage === "exporting_pdf" ? "AI" : "STT", "media", message);
      await delay(620);
    }
    this.log(
      "OK",
      "media",
      `${mode === "meeting" ? "Meeting" : "Local media"} complete: ${title}.`,
    );
    this.emit("library_updated", { reason: "media" });
    this.activeJob = null;
  }

  // -- Phase C live recorder (mock parity with src/ui_bridge.py) -------------
  async list_audio_devices(): Promise<Envelope<AudioDevicesResponse>> {
    await delay(60);
    return ok(clone(this.audioDevices));
  }

  async get_recorder_status(): Promise<Envelope<RecorderStatus>> {
    await delay(30);
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    return ok(clone(this.recorderStatus));
  }

  async start_recording(
    payload: StartRecordingPayload,
  ): Promise<Envelope<RecorderStatus>> {
    if (["recording", "paused", "testing"].includes(this.recorderStatus.state)) {
      return err("A recording is already active");
    }
    if (this.activeJob === "media" || this.activeJob === "recorder") {
      return err(
        "A transcription job is running. Wait for it to finish before recording.",
      );
    }
    const mode: CaptureMode =
      payload?.mode === "mic_only" || payload?.mode === "system_only"
        ? payload.mode
        : "dual";
    const mic = mode === "system_only"
      ? null
      : this.deviceRef(payload?.mic_device_index, true);
    const system = mode === "mic_only"
      ? null
      : this.deviceRef(payload?.loopback_device_index, false);
    if (mode !== "system_only" && !mic) return err("No microphone was found");
    if (mode !== "mic_only" && !system) {
      return err("No system audio loopback was found");
    }
    this.recorderStatus = {
      ...clone(MOCK_RECORDER_STATUS),
      state: "recording",
      session_id: `rec_mock_${Date.now().toString(36)}`,
      mode,
      active_duration_sec: 0,
      devices: { mic, system },
      worker_alive: true,
      manifest_status: "recording",
      recoverable_sessions: this.recoverableSessions(),
    };
    this.recorderTickCount = 0;
    this.log("OK", "recorder", "Recording started");
    this.startRecorderTicker();
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async pause_recording(): Promise<Envelope<RecorderStatus>> {
    if (this.recorderStatus.state !== "recording") {
      return err("No active recording to pause");
    }
    this.recorderStatus.state = "paused";
    this.recorderStatus.levels = { mic: null, system: null };
    this.log("OK", "recorder", "Recording paused");
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async resume_recording(): Promise<Envelope<RecorderStatus>> {
    if (this.recorderStatus.state !== "paused") {
      return err("No paused recording to resume");
    }
    this.recorderStatus.state = "recording";
    this.log("OK", "recorder", "Recording resumed");
    this.startRecorderTicker();
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async stop_recording(): Promise<Envelope<RecorderStatus>> {
    if (!["recording", "paused"].includes(this.recorderStatus.state)) {
      return err("No active recording to stop");
    }
    this.stopRecorderTicker();
    this.recorderStatus.state = "stopped";
    this.recorderStatus.manifest_status = "completed";
    this.recorderStatus.levels = { mic: null, system: null };
    this.recorderStatus.segments = Math.max(
      1,
      Math.ceil(this.recorderStatus.active_duration_sec / 60),
    );
    this.upsertSession(this.sessionFromRecorderStatus());
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    this.log(
      "OK",
      "recorder",
      `Recording stopped (${Math.round(this.recorderStatus.active_duration_sec)}s); ` +
        "transcription was not started automatically.",
    );
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async start_audio_test(
    payload: AudioTestPayload,
  ): Promise<Envelope<RecorderStatus>> {
    if (["recording", "paused", "testing"].includes(this.recorderStatus.state)) {
      return err("Finish the current recording or audio test first");
    }
    const mode: CaptureMode =
      payload?.mode === "mic_only" || payload?.mode === "system_only"
        ? payload.mode
        : "dual";
    const mic = mode === "system_only"
      ? null
      : this.deviceRef(payload?.mic_device_index, true);
    const system = mode === "mic_only"
      ? null
      : this.deviceRef(payload?.loopback_device_index, false);
    if (mode !== "system_only" && !mic) return err("No microphone was found");
    if (mode !== "mic_only" && !system) {
      return err("No system audio loopback was found");
    }
    this.recorderTestDuration = Math.max(
      1,
      Math.min(30, Number(payload?.duration_sec) || 10),
    );
    this.recorderStatus = {
      ...clone(MOCK_RECORDER_STATUS),
      state: "testing",
      mode,
      active_duration_sec: 0,
      devices: { mic, system },
      worker_alive: true,
      recoverable_sessions: this.recoverableSessions(),
    };
    this.recorderTickCount = 0;
    this.log("INFO", "recorder", `Audio test started (${this.recorderTestDuration}s).`);
    this.startRecorderTicker();
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async stop_audio_test(): Promise<Envelope<RecorderStatus>> {
    if (this.recorderStatus.state !== "testing") {
      return err("No audio test is running");
    }
    this.stopRecorderTicker();
    this.recorderStatus = {
      ...this.recorderStatus,
      state: "idle",
      session_id: null,
      mode: null,
      active_duration_sec: 0,
      levels: { mic: null, system: null },
      devices: { mic: null, system: null },
      manifest_status: null,
    };
    this.emitRecorderState();
    return ok(clone(this.recorderStatus));
  }

  async list_recording_sessions(): Promise<Envelope<RecordingSessionsResponse>> {
    await delay(40);
    return ok({ sessions: clone(this.recordingSessions) });
  }

  async recover_recording_session(
    sessionId: string,
  ): Promise<Envelope<RecoverRecordingResult>> {
    const id = String(sessionId ?? "").trim();
    if (!id) return err("session_id is required");
    if (
      this.recorderStatus.session_id === id &&
      ["recording", "paused"].includes(this.recorderStatus.state)
    ) {
      return err("Stop the active recording before recovering it.");
    }
    if (this.recorderTranscribingSession === id) {
      return err(
        "This recording is being transcribed; wait for the job to finish before recovering it.",
      );
    }
    const session = this.recordingSessions.find((item) => item.session_id === id);
    if (!session) return err(`Recording session not found: ${id}`);
    if (session.status !== "recording" && session.status !== "paused") {
      return err(`Recording session ${id} is not a recoverable crash session.`);
    }
    session.status = "recovered";
    session.ended_at = new Date().toISOString();
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    this.log("OK", "recorder", `Recovered recording session ${id}`);
    return ok({
      session: clone(session),
      recoverable_sessions: clone(this.recoverableSessions()),
    });
  }

  async delete_recording_session(
    sessionId: string,
  ): Promise<Envelope<DeleteRecordingResult>> {
    const id = String(sessionId ?? "").trim();
    if (!id) return err("session_id is required");
    if (
      this.recorderStatus.session_id === id &&
      ["recording", "paused"].includes(this.recorderStatus.state)
    ) {
      return err("Stop the active recording before deleting it.");
    }
    if (this.recorderTranscribingSession === id) {
      return err(
        "This recording is being transcribed; wait for the job to finish before deleting it.",
      );
    }
    const index = this.recordingSessions.findIndex((item) => item.session_id === id);
    if (index < 0) return err(`Recording session not found: ${id}`);
    this.recordingSessions.splice(index, 1);
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    this.log("OK", "recorder", `Deleted recording session ${id}`);
    return ok({ deleted: true, session_id: id });
  }

  async transcribe_recording_session(
    payload: TranscribeRecordingPayload,
  ): Promise<Envelope<TranscribeRecordingResult>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    const session = this.recordingSessions.find(
      (item) => item.session_id === payload?.session_id,
    );
    if (!session) return err(`Recording session not found: ${payload?.session_id}`);
    if (session.status === "recording" || session.status === "paused") {
      return err("Stop the recording before transcribing it.");
    }
    const title = (payload.title || `Live Meeting ${session.session_id}`).trim();
    const day = (session.started_at ?? "2026-12-12").slice(0, 10);
    const outputDir =
      `D:\\WingAI\\Projects\\YT-Transcript\\Output\\_Meetings\\${day}_${title}`;
    const autoSummarize = payload.auto_summarize !== false;
    const deleteAfter = payload.delete_recording_after === true;
    const presetId = payload.preset_id || "meeting_mom";
    this.activeJob = "media";
    this.cancelled = false;
    this.paused = false;
    this.recorderTranscribingSession = session.session_id;
    const token = ++this.jobToken;
    this.log(
      "STT",
      "recorder",
      `Live recording transcription: ${title} (${
        autoSummarize ? "transcribe + summarize" : "transcribe only"
      }).`,
    );
    void this.runRecorderTranscription(
      token, session, title, outputDir, autoSummarize, deleteAfter);
    return ok({
      started: true,
      session_id: session.session_id,
      title,
      preset_id: presetId,
      auto_summarize: autoSummarize,
      delete_recording_after: deleteAfter,
    });
  }

  private finishRecorderTranscription(): void {
    this.recorderTranscribingSession = null;
    this.activeJob = null;
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
  }

  private async runRecorderTranscription(
    token: number,
    session: RecordingSessionSummary,
    title: string,
    outputDir: string,
    autoSummarize: boolean,
    deleteAfter: boolean,
  ): Promise<void> {
    const steps: Array<[string, string, number, string, string]> = [
      ["transcribing", "Transcribing audio", 0.3, "Transcribing the microphone and system tracks…", "STT"],
      ["saving_transcript", "Saving transcript", 0.56, "Transcript saved with You / Remote labels.", "INFO"],
      ...(autoSummarize
        ? ([
            ["summarizing", "Summarizing", 0.78, "Minutes of Meeting (MoM) summary written.", "AI"],
            ["exporting_pdf", "Exporting", 0.92, "Building the PDF export.", "AI"],
          ] as Array<[string, string, number, string, string]>)
        : []),
      ["done", "Done", 1, "Library updated.", "OK"],
    ];
    for (const [stage, label, progress, message, level] of steps) {
      if (token !== this.jobToken) return;
      if (this.cancelled) {
        this.jobState({
          job: "recorder",
          status: "cancelled",
          stage: "cancelled",
          stage_label: "Cancelled",
          total: 1,
          current_title: title,
          counts: { success: 0, skipped: 0, failed: 0, cancelled: 1 },
        });
        this.log("WARN", "recorder", "Recording transcription cancelled; audio kept.");
        this.finishRecorderTranscription();
        return;
      }
      this.jobState({
        job: "recorder",
        status: stage === "done" ? "done" : "running",
        total: 1,
        active_index: stage === "done" ? 1 : 0,
        current_title: title,
        stage,
        stage_label: label,
        progress,
        counts: {
          success: stage === "done" ? 1 : 0,
          skipped: 0,
          failed: 0,
          cancelled: 0,
        },
        ...(stage === "done"
          ? {
              result_dir: outputDir,
              result_path: `${outputDir}\\Transcript\\${title}.md`,
            }
          : {}),
      });
      this.log(level, "recorder", message);
      await delay(650);
    }
    session.transcribed_at = new Date().toISOString();
    session.output_dir = outputDir;
    if (deleteAfter) {
      this.recordingSessions = this.recordingSessions.filter(
        (item) => item.session_id !== session.session_id,
      );
    }
    this.emit("library_updated", { reason: "recorder" });
    this.log("OK", "recorder", `Live recording complete: ${title}.`);
    this.finishRecorderTranscription();
  }

  async shutdown_recorder(): Promise<Envelope<ShutdownRecorderResult>> {
    this.stopRecorderTicker();
    if (["recording", "paused"].includes(this.recorderStatus.state)) {
      this.recorderStatus.state = "stopped";
      this.recorderStatus.manifest_status = "completed";
      this.recorderStatus.levels = { mic: null, system: null };
      this.upsertSession(this.sessionFromRecorderStatus());
    } else if (this.recorderStatus.state === "testing") {
      this.recorderStatus = {
        ...this.recorderStatus,
        state: "idle",
        session_id: null,
        mode: null,
        active_duration_sec: 0,
        levels: { mic: null, system: null },
        devices: { mic: null, system: null },
      };
    }
    this.recorderStatus.recoverable_sessions = this.recoverableSessions();
    return ok({ stopped: true, status: clone(this.recorderStatus) });
  }

  async set_stt_api_key(provider: SttProvider, apiKey: string): Promise<Envelope<SttKeyResult>> {
    await delay(80);
    if (provider === "whisper_local") {
      // Keyless provider: the vault is never touched (mirrors the real bridge).
      return ok({
        provider,
        stt_key_statuses: clone(this.sttKeyStatuses),
        stt_readiness: clone(this.sttReadiness),
        config: clone(this.config),
      });
    }
    const configured = Boolean(apiKey.trim());
    const trimmedKey = apiKey.trim();
    const hint = configured
      ? trimmedKey.length < 8
        ? `••••${trimmedKey.slice(-2)}`
        : `••••${trimmedKey.slice(-4)}`
      : "";
    this.sttKeyStatuses = {
      ...this.sttKeyStatuses,
      [provider]: {
        status: configured ? "configured" : "missing",
        hint,
        reused_from_ai: false,
      },
    };
    // Demo parity: clearing Gemini falls back to the seeded AI-profile reuse.
    const reuseGemini = !configured && provider === "gemini";
    this.sttReadiness = {
      ...this.sttReadiness,
      [provider]: {
        ready: configured || reuseGemini,
        configured,
        reused_from_ai: reuseGemini,
        locked: false,
      },
    };
    return ok({
      provider,
      stt_key_statuses: clone(this.sttKeyStatuses),
      stt_readiness: clone(this.sttReadiness),
      config: clone(this.config),
    });
  }

  async clear_stt_api_key(provider: SttProvider): Promise<Envelope<SttKeyResult>> {
    return this.set_stt_api_key(provider, "");
  }

  async test_stt_connection(
    provider: SttProvider,
    modelId?: string,
  ): Promise<Envelope<SttConnectionResult>> {
    await delay(450);
    if (provider === "whisper_local") {
      const status = this.syncWhisperStatus();
      // A draft-selected model (pre-Save) wins over the saved active model.
      const target = modelId
        ? status.models.find((model) => model.id === modelId || model.file === modelId)
        : status.models.find((model) => model.file === status.active_model);
      const ready = Boolean(
        status.readiness.binary && target?.downloaded && this.ffmpegStatus.available,
      );
      const message = ready
        ? `Local whisper.cpp engine is ready (${target?.file ?? status.active_model}).`
        : !status.readiness.binary
          ? "Local whisper.cpp engine is not installed. Install it in Settings → Transcription & Archive."
          : !target?.downloaded
            ? `Whisper model ${target?.file ?? modelId ?? status.active_model} is not installed. Download it in Settings.`
            : "Install the FFmpeg sidecar in Settings → Engine.";
      return ok({
        ok: ready,
        message,
        status_code: ready ? 200 : null,
        provider,
        api_key_status: "configured",
        reused_from_ai: false,
      });
    }
    const info = this.sttKeyStatuses[provider];
    const ready = info.status === "configured" || info.status === "reusing_ai_profile";
    if (!ready) {
      // Real-bridge parity: missing/locked cloud keys are error envelopes.
      if (info.status === "locked_other_pc") {
        return errWithCode(
          `The ${provider} key is locked to another Windows PC/user. Re-enter it in Settings -> Transcription.`,
          "VAULT_LOCKED",
        );
      }
      return errWithCode(
        `Missing ${provider} API key. Add it in Settings -> Transcription.`,
        "PROVIDER_NOT_CONFIGURED",
      );
    }
    return ok({
      ok: true,
      message: `${provider} credentials are valid.`,
      status_code: 200,
      provider,
      api_key_status: info.status,
      reused_from_ai: info.reused_from_ai,
    });
  }

  async clear_archive(): Promise<Envelope<{ archive_count: number }>> {
    await delay(80);
    this.archiveCount = 0;
    this.log("WARN", "archive", "Archive cleared. Future batches will re-download IDs.");
    return ok({ archive_count: 0 });
  }

  async open_output_folder(): Promise<Envelope<{ path: string }>> {
    return ok({ path: "Output" });
  }

  async open_result_folder(path?: string): Promise<Envelope<{ path: string }>> {
    await delay(60);
    return ok({ path: path || "D:\\WingAI\\Projects\\YT-Transcript\\Output" });
  }

  async open_archive_file(): Promise<Envelope<{ path: string }>> {
    return ok({ path: "data/archive.txt" });
  }

  async open_path(path: string): Promise<Envelope<{ path: string }>> {
    return ok({ path });
  }

  async reveal_in_explorer(path: string): Promise<Envelope<{ path: string }>> {
    return ok({ path });
  }

  async open_external_url(url: string): Promise<Envelope<{ opened: boolean; url: string }>> {
    if (!/^https?:\/\//i.test(url)) return err(`Refusing non-http(s) URL: ${url}`);
    if (/\s/.test(url)) return err(`Refusing unsafe URL: ${url}`);
    try {
      const parsed = new URL(url);
      if (parsed.username || parsed.password) {
        return err(`Refusing URL with embedded credentials: ${url}`);
      }
    } catch {
      return err(`Refusing unsafe URL: ${url}`);
    }
    window.open(url, "_blank", "noopener,noreferrer");
    return ok({ opened: true, url });
  }

  async read_clipboard(): Promise<Envelope<{ text: string }>> {
    return ok({ text: "https://www.youtube.com/watch?v=permit01" });
  }

  async report_probe(_payload: Record<string, unknown>): Promise<Envelope<{ received: boolean }>> {
    return ok({ received: true });
  }

  async pick_url_txt_file(): Promise<Envelope<{ path: string | null }>> {
    return ok({ path: "mock://urls.txt" });
  }

  async pick_cookies_file(): Promise<Envelope<{ path: string | null }>> {
    return ok({ path: "C:\\Users\\demo\\cookies.txt" });
  }

  async pick_transcript_files(): Promise<Envelope<{ paths: string[] }>> {
    return ok({
      paths: [
        "mock://Ekspor Indonesia/Transcript/2026-11-28 - Panduan Ekspor.md",
        "mock://Tech Talks/Transcript/2026-11-20 - Designing Resilient Systems.md",
      ],
    });
  }

  async pick_transcript_folder(): Promise<Envelope<{ path: string | null }>> {
    return ok({ path: "mock://Ekspor Indonesia" });
  }

  shutdown(): void {
    this.cancelled = true;
    this.activeJob = null;
  }
}
