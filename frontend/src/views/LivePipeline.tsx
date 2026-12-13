import {
  Check,
  ChevronDown,
  ChevronRight,
  Clipboard,
  FolderOpen,
  ListChecks,
  Pause,
  Play,
  Square,
  Trash2,
} from "lucide-react";
import type { JobState, LogEvent } from "../lib/types";
import { Badge, Button, CountChip, EmptyState, IconButton } from "../components/ui";
import { WorkingOrbitRing } from "../components/WorkingOrbitRing";

type LivePipelineProps = {
  job: JobState | null;
  logs: LogEvent[];
  logsExpanded: boolean;
  unread: number;
  onToggleLogs: () => void;
  onTogglePause: () => void;
  onCancel: () => void;
  onCopyLogs: () => void;
  onClearLogs: () => void;
  onNewBatch: () => void;
  onOpenResult: (path?: string) => void;
};

const DOWNLOAD_STAGES = [
  { key: "resolving", label: "Queue & Resolve" },
  { key: "captions", label: "Fetch Captions" },
  { key: "summarizing", label: "AI Summarize" },
  { key: "pdf", label: "Build PDF" },
];

const SUMMARY_STAGES = [
  { key: "resolving", label: "Discover Files" },
  { key: "summarizing", label: "AI Summarize" },
  { key: "pdf", label: "Export PDF" },
];

const MEDIA_STAGES = [
  { key: "extracting_audio", label: "Extract Audio" },
  { key: "transcribing", label: "Transcribe" },
  { key: "saving_transcript", label: "Save Transcript" },
  { key: "summarizing", label: "AI Summarize" },
  { key: "exporting_pdf", label: "Export" },
];

/** A live recording is already captured; there is no extraction phase. */
const RECORDER_STAGES = [
  { key: "transcribing", label: "Transcribe" },
  { key: "saving_transcript", label: "Save Transcript" },
  { key: "summarizing", label: "AI Summarize" },
  { key: "exporting_pdf", label: "Export" },
];

/**
 * Backend `stage` values (`src/ui_bridge.py`) mapped to stepper positions.
 *
 * The download and summary steppers have different lengths, so each job type
 * needs its own map: `summarizing` is step 2 of 4 for a download batch but
 * step 1 of 3 for a summary batch, and `exporting_pdf` is step 3 of 4 versus
 * step 2 of 3.
 *
 * Note: a per-video `stage: "done"` event is emitted while a download batch is
 * still running (`status: "running"`), so it must not complete the stepper -
 * only a job-level `status: "done"` does that.
 */
const DOWNLOAD_STAGE_INDEX: Record<string, number> = {
  resolving: 0,
  downloading: 1,
  parsing: 1,
  cooldown: 1,
  done: 1,
  summarizing: 2,
  exporting_pdf: 3,
  exporting_html: 3,
  exporting_bundle: 3,
  error: 0,
};

const SUMMARY_STAGE_INDEX: Record<string, number> = {
  resolving: 0,
  summarizing: 1,
  exporting_pdf: 2,
  exporting_html: 2,
  exporting_bundle: 2,
  done: 1,
  error: 0,
};

const MEDIA_STAGE_INDEX: Record<string, number> = {
  extracting_audio: 0,
  transcribing: 1,
  saving_transcript: 2,
  summarizing: 3,
  exporting_pdf: 4,
  exporting_html: 4,
  exporting_bundle: 4,
  done: 3,
  error: 0,
};

const RECORDER_STAGE_INDEX: Record<string, number> = {
  transcribing: 0,
  saving_transcript: 1,
  summarizing: 2,
  exporting_pdf: 3,
  exporting_html: 3,
  exporting_bundle: 3,
  done: 2,
  error: 0,
};

function stageIndex(
  job: JobState | null,
  map: Record<string, number>,
  stageCount: number,
): number {
  if (!job) return -1;
  // A terminal "done" job marks every step complete.
  if (job.status === "done") return stageCount;
  const index = map[job.stage];
  return index === undefined ? 0 : Math.min(index, stageCount);
}

function logTime(ts: number): string {
  const date = new Date(ts * 1000);
  return date.toLocaleTimeString([], { hour12: false });
}

function levelClass(level: string): string {
  const key = level.toUpperCase();
  if (key === "ERROR") return "text-[color:var(--log-error)]";
  if (key === "WARN" || key === "WAIT") return "text-[color:var(--log-warn)]";
  if (key === "AI") return "text-[color:var(--log-ai)]";
  if (key === "OK") return "text-[color:var(--log-ok)]";
  return "text-secondary";
}

export function LivePipeline({
  job,
  logs,
  logsExpanded,
  unread,
  onToggleLogs,
  onTogglePause,
  onCancel,
  onCopyLogs,
  onClearLogs,
  onNewBatch,
  onOpenResult,
}: LivePipelineProps) {
  if (!job) {
    return (
      <div className="mx-auto w-full max-w-[980px] px-8 py-8">
        <EmptyState
          icon={<ListChecks className="h-5 w-5" />}
          title="No job running"
          description="Start a transcript batch or summarize existing files and the live four-stage stepper will appear here."
          action={
            <Button variant="primary" icon={<Play className="h-3.5 w-3.5" />} onClick={onNewBatch}>
              New Batch
            </Button>
          }
        />
      </div>
    );
  }

  const isSummary = job.job === "summary";
  const isRecorder = job.job === "recorder";
  const isMedia = job.job === "media" || isRecorder;
  const isUpdate = job.job === "update";
  const stages = isRecorder
    ? RECORDER_STAGES
    : isMedia
      ? MEDIA_STAGES
      : isSummary
        ? SUMMARY_STAGES
        : DOWNLOAD_STAGES;
  const current = stageIndex(
    job,
    isRecorder
      ? RECORDER_STAGE_INDEX
      : isMedia
        ? MEDIA_STAGE_INDEX
        : isSummary
          ? SUMMARY_STAGE_INDEX
          : DOWNLOAD_STAGE_INDEX,
    stages.length,
  );
  const running = ["running", "paused", "cancelling"].includes(job.status);
  const finished = ["done", "cancelled", "error"].includes(job.status);
  // The backend emits `status: "running"` for every active phase; `paused` can
  // also arrive as a separate boolean, so both must agree before we animate.
  const working = job.status === "running" && !job.paused;
  const counts = job.counts ?? { success: 0, skipped: 0, failed: 0, cancelled: 0 };
  const canOpenResult =
    job.status === "done" && (Boolean(job.result_dir) || (counts.success ?? 0) > 0);

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Badge tone={isUpdate ? "warning" : "accent"}>
              {isUpdate
                ? "yt-dlp update"
                : isRecorder
                  ? "Live recording"
                  : isMedia
                    ? "Meeting & media"
                    : isSummary
                      ? "Summary batch"
                      : "Download batch"}
            </Badge>
            <Badge tone={job.paused ? "warning" : finished ? "success" : "muted"}>
              {job.paused ? "Paused" : job.status}
            </Badge>
          </div>
          <h2 className="mt-2 truncate font-display text-[20px] font-normal leading-tight tracking-[-0.015em] text-ink">
            {job.current_title || job.stage_label || "Preparing job"}
          </h2>
          <div className="mt-1 text-[12px] text-muted">
            {job.total ? `${job.active_index} / ${job.total} items` : job.stage_label}
            {job.job === "download" ? " · sequential · native captions" : ""}
            {isRecorder
              ? " · local recording"
              : isMedia
                ? " · speaker-labelled transcript"
                : ""}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {job.job === "download" && running ? (
            <Button
              size="sm"
              icon={job.paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
              onClick={onTogglePause}
            >
              {job.paused ? "Resume" : "Pause"}
            </Button>
          ) : null}
          {running ? (
            <Button
              size="sm"
              variant="danger"
              icon={<Square className="h-3.5 w-3.5" />}
              onClick={onCancel}
            >
              {isSummary ? "Stop" : "Cancel"}
            </Button>
          ) : null}
          {finished ? (
            isRecorder ? null : (
              <Button
                size="sm"
                variant={canOpenResult ? "secondary" : "primary"}
                icon={<Play className="h-3.5 w-3.5" />}
                onClick={onNewBatch}
              >
                New Batch
              </Button>
            )
          ) : null}
          {canOpenResult ? (
            <Button
              size="sm"
              variant="primary"
              icon={<FolderOpen className="h-3.5 w-3.5" />}
              onClick={() => onOpenResult(job.result_dir)}
            >
              Open Result Folder
            </Button>
          ) : null}
        </div>
      </div>

      {job.status === "error" ? (
        <div
          role="alert"
          className="panel-enter mt-4 rounded-xl border border-danger/30 bg-danger/10 px-4 py-3"
        >
          <div className="text-[13px] font-semibold text-danger">Job failed</div>
          <p className="mt-0.5 text-[12px] leading-relaxed text-secondary">
            {job.message || "Open the technical activity log below for the full error."}
          </p>
        </div>
      ) : null}

      <div className="mt-6 rounded-xl border border-subtle bg-surface p-5">
        <div className="flex items-center">
          {stages.map((stage, index) => {
            const complete = index < current;
            const active = !finished && index === current;
            const stepWorking = working && active;
            return (
              <div key={stage.key} className="flex flex-1 items-center last:flex-none">
                <div className="flex min-w-0 flex-col items-center gap-2">
                  <div className="relative h-8 w-8 shrink-0">
                    <WorkingOrbitRing active={stepWorking} size={32} />
                    <div
                      className={`relative z-10 flex h-full w-full items-center justify-center rounded-full border text-[12px] font-semibold transition-colors duration-150 ${
                        complete
                          ? "border-accent bg-accent text-on-accent"
                          : active
                            ? "border-accent bg-accent-soft text-accent"
                            : "border-strong bg-input text-muted"
                      }`}
                    >
                      {complete ? <Check className="h-4 w-4" /> : index + 1}
                    </div>
                  </div>
                  <span
                    className={`max-w-[120px] text-center text-[12px] leading-tight ${
                      active ? "font-semibold text-ink" : complete ? "text-secondary" : "text-muted"
                    }`}
                  >
                    {stage.label}
                  </span>
                </div>
                {index < stages.length - 1 ? (
                  <div className="mx-2 mb-5 h-px flex-1 bg-border-subtle">
                    <div
                      className="h-px bg-accent transition-[width] duration-300"
                      style={{ width: complete ? "100%" : "0%" }}
                    />
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>

        <div className="mt-5">
          <div className="flex items-center justify-between text-[12px] text-muted">
            <span className="flex items-center gap-2">
              {job.stage === "cooldown" ? (
                <Badge tone="warning">Anti-429 cooldown active</Badge>
              ) : (
                <span>{job.stage_label}</span>
              )}
            </span>
            <span className="font-mono tabular-nums">{Math.round(job.progress * 100)}%</span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-input">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${Math.round(job.progress * 100)}%` }}
            />
          </div>
        </div>

        <div className="mt-5 flex flex-wrap gap-2">
          <CountChip label="Succeeded" value={counts.success} tone="text-success" />
          <CountChip label="Skipped" value={counts.skipped} tone="text-secondary" />
          <CountChip label="Failed" value={counts.failed} tone="text-danger" />
          <CountChip label="Cancelled" value={counts.cancelled} tone="text-warning" />
        </div>
      </div>

      <div className="mt-4 overflow-hidden rounded-xl border border-subtle bg-surface">
        <div className="flex items-center justify-between gap-2 border-b border-subtle px-4 py-2.5">
          <button onClick={onToggleLogs} className="flex items-center gap-2 text-[13px] font-medium text-ink">
            {logsExpanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            Activity Log
            {!logsExpanded && unread > 0 ? <Badge tone="accent">{unread} new</Badge> : null}
            <span className="text-[11px] font-normal text-muted">({logs.length} lines)</span>
          </button>
          <div className="flex items-center gap-1">
            <IconButton label="Copy log" onClick={onCopyLogs}>
              <Clipboard className="h-3.5 w-3.5" />
            </IconButton>
            <IconButton label="Clear log" onClick={onClearLogs}>
              <Trash2 className="h-3.5 w-3.5" />
            </IconButton>
          </div>
        </div>
        {logsExpanded ? (
          <div className="max-h-[260px] overflow-y-auto px-4 py-3 font-mono text-[12px] leading-relaxed">
            {logs.length === 0 ? (
              <div className="text-muted">No activity yet.</div>
            ) : (
              logs.map((log, index) => (
                <div key={`${log.ts}-${index}`} className="flex gap-2 py-0.5">
                  <span className="shrink-0 text-muted tabular-nums">{logTime(log.ts)}</span>
                  <span className={`w-[52px] shrink-0 font-semibold ${levelClass(log.level)}`}>
                    {log.level.toUpperCase()}
                  </span>
                  <span className="w-[74px] shrink-0 truncate text-muted">{log.scope}</span>
                  <span className="min-w-0 break-words text-secondary">{log.message}</span>
                </div>
              ))
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
