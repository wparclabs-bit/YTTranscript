import {
  DEFAULT_CONFIG,
  DOCUMENTS,
  LIBRARY_ITEMS,
  MOCK_TRANSCRIPTS,
  PRESETS,
  thumbnailDataUrl,
} from "./mockData";
import type {
  Bootstrap,
  Bridge,
  BundleExportResult,
  Config,
  DocumentResponse,
  Envelope,
  FlowchartRender,
  JobCounts,
  JobState,
  LibraryItem,
  LibraryResponse,
  LogEvent,
  MermaidEditorialBatch,
  MermaidEditorialRender,
  Preset,
  TranscriptItem,
  YtEvent,
} from "./types";

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function ok<T>(data: T): Envelope<T> {
  return { ok: true, data };
}

function err<T = never>(message: string): Envelope<T> {
  return { ok: false, error: message };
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
  private listeners = new Set<(event: YtEvent) => void>();
  private config: Config = clone(DEFAULT_CONFIG);
  private presets: Preset[] = clone(PRESETS);
  private items: LibraryItem[] = clone(LIBRARY_ITEMS);
  private documents: Record<string, string> = { ...DOCUMENTS };
  private archiveCount = 18;
  private activeJob: string | null = null;
  private cancelled = false;
  private paused = false;
  private ytdlpVersion = "2026.11.28";
  private jobToken = 0;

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

  async get_bootstrap(): Promise<Envelope<Bootstrap>> {
    await delay(80);
    return ok({
      version: "1.4.0",
      ytdlp_version: this.ytdlpVersion,
      config: clone(this.config),
      presets: clone(this.presets),
      archive_count: this.archiveCount,
      active_job: this.activeJob,
      output_dir: "D:\\WingAI\\Projects\\YT-Transcript\\Output",
    });
  }

  async save_settings(patch: Partial<Config>): Promise<Envelope<{ config: Config }>> {
    await delay(60);
    const merged = { ...this.config, ...patch };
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
    const transcripts = selected.length ? selected : all;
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
    void this.runSummary(token, total, preset, exportPdf, overwrite);
    return ok({ started: true, total });
  }

  private async runSummary(
    token: number,
    total: number,
    preset: Preset,
    exportPdf: boolean,
    overwrite: boolean,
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
    if (!preset) return err(`Unknown preset: ${presetId}`);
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
    if (!original) return err(`Unknown preset: ${presetId}`);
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

  async read_library_document(path: string): Promise<Envelope<DocumentResponse>> {
    await delay(60);
    const text = this.documents[path];
    if (!text) return err(`Document not found: ${path}`);
    const item = this.items.find(
      (entry) => entry.transcript_path === path || entry.summaries.some((summary) => summary.md_path === path),
    );
    return ok({
      path,
      text,
      metadata: {
        title: item?.title ?? "Document",
        channel: item?.channel ?? "",
        date: item?.date ?? "",
        url: item?.url ?? "",
        video_id: item?.video_id ?? "",
      },
    });
  }

  async get_thumbnail_data_url(path: string): Promise<Envelope<{ data_url: string | null }>> {
    const item = this.items.find((entry) => entry.thumbnail_path === path);
    if (!item) return ok({ data_url: null });
    await delay(20);
    return ok({ data_url: thumbnailDataUrl(item.channel) });
  }

  async test_ai_connection(
    baseUrl: string,
    apiKey: string,
    model: string,
  ): Promise<Envelope<{ ok: boolean; message: string; status_code: number | null }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(700);
    if (!baseUrl.trim()) return ok({ ok: false, message: "API base URL is required.", status_code: null });
    this.log("OK", "ai", `Connection verified for ${model} at ${baseUrl}.`);
    return ok({ ok: true, message: `Connected — ${model} responded.`, status_code: 200 });
  }

  async fetch_ai_models(
    baseUrl: string,
    apiKey: string,
  ): Promise<Envelope<{ ok: boolean; models: string[]; message: string; status_code: number | null }>> {
    if (this.activeJob) return err(`Another job is active (${this.activeJob})`);
    await delay(700);
    const models = ["gpt-4o-mini", "gpt-4o", "o3-mini", "claude-sonnet-4", "llama-3.3-70b"];
    this.log("OK", "ai", `Fetched ${models.length} models from the provider.`);
    return ok({ ok: true, models, message: `Found ${models.length} models.`, status_code: 200 });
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
