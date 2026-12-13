import {
  AudioLines,
  Download,
  FileDown,
  FileText,
  FolderOpen,
  ListVideo,
  Mic,
  Moon,
  PauseCircle,
  PlayCircle,
  Plus,
  Rss,
  Search,
  Settings,
  Sun,
  Wand2,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import type {
  Bootstrap,
  JobState,
  LibraryItem,
  RecorderStatus,
  ViewId,
} from "../lib/types";
import { recorderPillInfo } from "../views/liveRecorderState";
import { Badge, IconButton } from "./ui";

type Theme = "dark" | "light";

type RailProps = {
  bootstrap: Bootstrap | null;
  library: LibraryItem[];
  channels: string[];
  selectedId: string | null;
  view: ViewId;
  job: JobState | null;
  query: string;
  channel: string;
  theme: Theme;
  thumbnails: Record<string, string | null>;
  appUpdateVersion?: string | null;
  watchlistNewCount?: number;
  recorderStatus?: RecorderStatus | null;
  recoverableCount?: number;
  onOpenRecorder?: () => void;
  onOpenAppUpdate?: () => void;
  onSelect: (item: LibraryItem) => void;
  onNewBatch: () => void;
  onManual: () => void;
  onWatchlist: () => void;
  onMeetings: () => void;
  onOpenPipeline: () => void;
  onQueryChange: (value: string) => void;
  onChannelChange: (value: string) => void;
  onToggleTheme: () => void;
  onOpenOutput: () => void;
  onOpenSettings: () => void;
  onToast: (message: string) => void;
};

function initials(channel: string): string {
  return channel
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0] ?? "")
    .join("")
    .toUpperCase();
}

function ArtifactBadges({ item }: { item: LibraryItem }) {
  const hasPdf = item.summaries.some((summary) => summary.pdf_path);
  const hasSummary = item.summaries.length > 0;
  return (
    <span className="flex items-center gap-1">
      {item.transcript_path ? <Badge className="px-1.5 py-0">TXT</Badge> : null}
      {hasSummary ? <Badge className="px-1.5 py-0" tone="accent">MD</Badge> : null}
      {hasPdf ? <Badge className="px-1.5 py-0" tone="warning">PDF</Badge> : null}
    </span>
  );
}

export function Rail({
  bootstrap,
  library,
  channels,
  selectedId,
  view,
  job,
  query,
  channel,
  theme,
  thumbnails,
  appUpdateVersion,
  watchlistNewCount = 0,
  recorderStatus = null,
  recoverableCount = 0,
  onOpenRecorder,
  onOpenAppUpdate,
  onSelect,
  onNewBatch,
  onManual,
  onWatchlist,
  onMeetings,
  onOpenPipeline,
  onQueryChange,
  onChannelChange,
  onToggleTheme,
  onOpenOutput,
  onOpenSettings,
  onToast,
}: RailProps) {
  const activeJob = job && ["running", "paused", "cancelling"].includes(job.status);
  const recorderPill = recorderPillInfo(recorderStatus);

  const quickExport = async (item: LibraryItem, kind: "pdf" | "html") => {
    const summary = item.summaries[0];
    if (!summary) {
      onToast("No summary to export yet");
      return;
    }
    const bridge = getBridge();
    const result =
      kind === "pdf"
        ? await bridge.export_single_pdf(summary.md_path)
        : await bridge.export_markdown_to_html(summary.md_path, theme);
    if (!result.ok) {
      onToast(result.error ?? `Could not start the ${kind.toUpperCase()} export`);
      return;
    }
    onToast(kind === "pdf" ? "PDF export started" : "HTML export started");
  };

  return (
    <aside className="flex h-full w-[276px] shrink-0 flex-col border-r border-subtle bg-rail">
      <div className="flex items-center gap-2.5 px-5 pb-4 pt-5">
        <div className="flex h-8 w-8 items-center justify-center rounded-[9px] bg-accent-soft text-accent">
          <AudioLines className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="truncate text-[13.5px] font-semibold tracking-[-0.01em] text-ink">
              YT Studio
            </span>
            {bootstrap?.version ? (
              <span
                title={`YTTranscript v${bootstrap.version}`}
                className="shrink-0 rounded-full border border-subtle bg-input px-1.5 py-[1px] font-mono text-[9.5px] font-medium leading-[13px] tracking-[0.01em] text-muted"
              >
                v{bootstrap.version}
              </span>
            ) : null}
          </div>
          <div className="truncate font-mono text-[10.5px] text-muted">
            yt-dlp {bootstrap?.ytdlp_version ?? "…"}
          </div>
          {appUpdateVersion ? (
            <button
              type="button"
              onClick={onOpenAppUpdate}
              aria-label={`Update available: version ${appUpdateVersion}. Open App Updates in Settings.`}
              className="mt-1.5 inline-flex items-center gap-1.5 rounded-full border border-accent/40 bg-accent-soft px-2 py-0.5 text-[10.5px] font-medium text-accent transition-colors duration-150 hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            >
              <Download className="h-3.5 w-3.5 shrink-0" />
              v{appUpdateVersion} available
            </button>
          ) : null}
          {recorderPill ? (
            <button
              type="button"
              onClick={onOpenRecorder}
              aria-label={`${recorderPill.label} ${recorderPill.duration}. Open the Live Recorder.`}
              className={`mt-1.5 inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[10.5px] font-semibold tracking-[0.02em] transition-colors duration-150 ${
                recorderPill.state === "paused"
                  ? "border-warning/40 bg-warning/10 text-warning hover:border-warning"
                  : "border-danger/40 bg-danger/10 text-danger hover:border-danger"
              }`}
            >
              {recorderPill.state === "recording" ? (
                <span className="recorder-pulse-dot h-1.5 w-1.5 rounded-full" />
              ) : (
                <PauseCircle className="h-3 w-3 shrink-0" />
              )}
              <span className="font-mono tabular-nums">
                {recorderPill.label} {recorderPill.duration}
              </span>
            </button>
          ) : null}
        </div>
      </div>

      <div className="space-y-2 px-3">
        <button
          onClick={onNewBatch}
          className={`flex h-9 w-full items-center gap-2 rounded-lg px-3 text-[13px] font-semibold transition-colors duration-150 ${
            view === "batch"
              ? "bg-accent text-[#1b1310]"
              : "bg-accent text-[#1b1310] hover:bg-accent-hover"
          }`}
        >
          <Plus className="h-4 w-4" />
          New Batch
        </button>
        <button
          onClick={onManual}
          className={`flex h-9 w-full items-center gap-2 rounded-lg border px-3 text-[13px] font-medium transition-colors duration-150 ${
            view === "manual"
              ? "border-strong bg-hover text-ink"
              : "border-transparent text-secondary hover:bg-hover hover:text-ink"
          }`}
        >
          <Wand2 className="h-4 w-4" />
          Manual Summarize
        </button>
        <button
          onClick={onWatchlist}
          aria-label={
            watchlistNewCount > 0
              ? `Watchlist, ${watchlistNewCount} new video${watchlistNewCount === 1 ? "" : "s"} found`
              : "Watchlist"
          }
          className={`flex h-9 w-full items-center gap-2 rounded-lg border px-3 text-[13px] font-medium transition-colors duration-150 ${
            view === "watchlist"
              ? "border-strong bg-hover text-ink"
              : "border-transparent text-secondary hover:bg-hover hover:text-ink"
          }`}
        >
          <Rss className="h-4 w-4" />
          Watchlist
          {watchlistNewCount > 0 ? (
            <span className="ml-auto inline-flex min-w-[20px] items-center justify-center rounded-full bg-accent px-1.5 py-[1px] text-[10.5px] font-semibold leading-[14px] tabular-nums text-[#1b1310]">
              {watchlistNewCount}
            </span>
          ) : null}
        </button>
        <button
          onClick={onMeetings}
          aria-label={
            recoverableCount > 0
              ? `Meetings and local media, ${recoverableCount} interrupted recording${
                  recoverableCount === 1 ? "" : "s"
                } to recover`
              : "Meetings and local media intake"
          }
          className={`flex h-9 w-full items-center gap-2 rounded-lg border px-3 text-[13px] font-medium transition-colors duration-150 ${
            view === "meetings"
              ? "border-strong bg-hover text-ink"
              : "border-transparent text-secondary hover:bg-hover hover:text-ink"
          }`}
        >
          <Mic className="h-4 w-4" />
          Meetings &amp; Media
          {recoverableCount > 0 ? (
            <span className="ml-auto inline-flex min-w-[20px] items-center justify-center rounded-full bg-warning px-1.5 py-[1px] text-[10.5px] font-semibold leading-[14px] tabular-nums text-[#1b1310]">
              {recoverableCount}
            </span>
          ) : null}
        </button>
      </div>

      {activeJob ? (
        <button
          onClick={onOpenPipeline}
          className="mx-3 mt-3 rounded-xl border border-accent/30 bg-accent-soft px-3 py-2.5 text-left transition-colors duration-150 hover:border-accent/50"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-accent">
              {job?.paused ? <PauseCircle className="h-3.5 w-3.5" /> : <PlayCircle className="h-3.5 w-3.5" />}
              {job?.paused ? "Paused" : "Active job"}
            </span>
            <span className="font-mono text-[10.5px] text-secondary tabular-nums">
              {job?.total ? `${job.active_index}/${job.total}` : ""}
            </span>
          </div>
          <div className="mt-1 truncate text-[12px] font-medium text-ink">{job?.stage_label}</div>
          <div className="mt-2 h-1 overflow-hidden rounded-full bg-black/15">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }}
            />
          </div>
        </button>
      ) : null}

      <div className="mt-4 flex items-center gap-2 px-3 pb-2">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
          <input
            value={query}
            onChange={(event) => onQueryChange(event.target.value)}
            placeholder="Search library"
            className="h-8 w-full rounded-lg border border-subtle bg-input pl-8 pr-2.5 text-[12px] text-ink placeholder:text-muted focus:border-accent focus:outline-none"
          />
        </div>
        {channels.length > 1 ? (
          <select
            aria-label="Filter by channel"
            value={channel}
            onChange={(event) => onChannelChange(event.target.value)}
            className="h-8 max-w-[96px] rounded-lg border border-subtle bg-input px-2 text-[11.5px] text-secondary focus:border-accent focus:outline-none"
          >
            <option value="">All</option>
            {channels.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        ) : null}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {library.length === 0 ? (
          <div className="px-3 py-8 text-center text-[12px] leading-relaxed text-muted">
            No library items yet. Start a batch to build your transcript archive.
          </div>
        ) : (
          <ul className="space-y-1">
            {library.map((item) => {
              const selected = item.id === selectedId && view === "document";
              const thumbnail = item.thumbnail_path ? thumbnails[item.thumbnail_path] : null;
              return (
                <li key={item.id} className="group relative">
                  <button
                    onClick={() => onSelect(item)}
                    className={`flex w-full gap-2.5 rounded-lg p-2 text-left transition-colors duration-150 ${
                      selected ? "bg-accent-soft" : "hover:bg-hover"
                    }`}
                  >
                    <div className="relative h-[42px] w-[74px] shrink-0 overflow-hidden rounded-md border border-subtle bg-input">
                      {thumbnail ? (
                        <img src={thumbnail} alt="" className="h-full w-full object-cover" />
                      ) : (
                        <div className="flex h-full w-full items-center justify-center bg-hover text-[12px] font-semibold text-secondary">
                          {initials(item.channel)}
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="line-clamp-2 text-[12.5px] font-medium leading-[1.35] text-ink">
                        {item.title}
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2">
                        <span className="truncate text-[10.5px] text-muted">
                          {item.channel} · {item.date}
                        </span>
                      </div>
                      <div className="mt-1">
                        <ArtifactBadges item={item} />
                      </div>
                    </div>
                  </button>
                  <div className="pointer-events-none absolute right-2 top-2 flex gap-1 rounded-lg bg-surface/90 opacity-0 shadow-sm backdrop-blur transition-opacity group-hover:pointer-events-auto group-hover:opacity-100 group-focus-within:pointer-events-auto group-focus-within:opacity-100">
                    <IconButton
                      label="Export PDF"
                      className="h-6 w-6"
                      disabled={!item.summaries.length}
                      onClick={() => void quickExport(item, "pdf")}
                    >
                      <FileDown className="h-3.5 w-3.5" />
                    </IconButton>
                    <IconButton
                      label="Export HTML"
                      className="h-6 w-6"
                      disabled={!item.summaries.length}
                      onClick={() => void quickExport(item, "html")}
                    >
                      <FileText className="h-3.5 w-3.5" />
                    </IconButton>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="flex items-center justify-between gap-1 border-t border-subtle px-3 py-2.5">
        <IconButton label={theme === "dark" ? "Switch to Light" : "Switch to Dark"} onClick={onToggleTheme}>
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </IconButton>
        <div className="flex items-center gap-1">
          <IconButton label="Open Output folder" onClick={onOpenOutput}>
            <FolderOpen className="h-4 w-4" />
          </IconButton>
          <IconButton label="Settings" onClick={onOpenSettings}>
            <Settings className="h-4 w-4" />
          </IconButton>
        </div>
        <span className="flex items-center gap-1 text-[10.5px] text-muted">
          <ListVideo className="h-3.5 w-3.5" />
          {library.length}
        </span>
      </div>
    </aside>
  );
}
