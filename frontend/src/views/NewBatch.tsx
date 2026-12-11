import { useRef } from "react";
import { ClipboardPaste, FileText, Play, Trash2, Upload } from "lucide-react";
import type { Config, Preset } from "../lib/types";
import { AiModelSwitcher } from "../components/AiModelSwitcher";
import { Badge, Button, SectionHeading, Toggle } from "../components/ui";

type NewBatchProps = {
  urls: string;
  onUrlsChange: (value: string) => void;
  detected: number;
  config: Config;
  presets: Preset[];
  autoSummarize: boolean;
  presetId: string;
  exportPdf: boolean;
  busy: boolean;
  onAutoSummarize: (value: boolean) => void;
  onPreset: (value: string) => void;
  onExportPdf: (value: boolean) => void;
  onPaste: () => void;
  onClear: () => void;
  onStart: () => void;
  onConfigure: () => void;
  onConfigChanged: (config: Config) => void;
  onOpenAiSettings: () => void;
};

export function NewBatch({
  urls,
  onUrlsChange,
  detected,
  config,
  presets,
  autoSummarize,
  presetId,
  exportPdf,
  busy,
  onAutoSummarize,
  onPreset,
  onExportPdf,
  onPaste,
  onClear,
  onStart,
  onConfigure,
  onConfigChanged,
  onOpenAiSettings,
}: NewBatchProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const atCap = detected >= 10;

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-6">
      <SectionHeading
        title="New Transcript Batch"
        description="Paste video URLs, Shorts, playlists or channel links. Videos are processed sequentially with native-language captions and a randomized cooldown."
        action={
          <Badge
            tone={atCap ? "warning" : "muted"}
            className="mt-1 whitespace-nowrap font-mono tabular-nums"
          >
            Detected: {detected} / 10 max
          </Badge>
        }
      />

      <div className="rounded-xl border border-subtle bg-surface p-4">
        <textarea
          value={urls}
          onChange={(event) => onUrlsChange(event.target.value)}
          placeholder={"https://www.youtube.com/watch?v=…\nhttps://youtu.be/…\nhttps://www.youtube.com/@channel"}
          className="h-[168px] w-full resize-none rounded-lg border border-subtle bg-input px-4 py-3 font-mono text-[12.5px] leading-relaxed text-ink placeholder:text-muted focus:border-accent focus:outline-none"
          spellCheck={false}
        />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<ClipboardPaste className="h-3.5 w-3.5" />} onClick={onPaste}>
            Paste Clipboard
          </Button>
          <Button
            size="sm"
            icon={<Upload className="h-3.5 w-3.5" />}
            onClick={() => fileRef.current?.click()}
          >
            Load .txt
          </Button>
          <input
            ref={fileRef}
            type="file"
            accept=".txt,text/plain"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              file.text().then((text) => onUrlsChange(urls ? `${urls}\n${text}` : text));
              event.target.value = "";
            }}
          />
          <Button
            size="sm"
            variant="ghost"
            icon={<Trash2 className="h-3.5 w-3.5" />}
            onClick={onClear}
          >
            Clear
          </Button>
          <span className="ml-auto flex items-center gap-1.5 text-[11.5px] text-muted">
            <FileText className="h-3.5 w-3.5" />
            Original-language captions only
          </span>
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.35fr_1fr]">
        <div className="rounded-xl border border-subtle bg-surface p-5">
          <h3 className="text-[13px] font-semibold text-ink">Pipeline options</h3>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">
            Auto-summarize runs inside the existing anti-429 cooldown window, so it adds no extra waiting time.
          </p>
          <div className="mt-4 space-y-4">
            <Toggle
              checked={autoSummarize}
              onChange={onAutoSummarize}
              label="Auto-Summarize after download"
              hint="Runs the selected preset during the cooldown between videos."
            />
            <label className="block">
              <span className="mb-1.5 block text-[12px] font-medium text-secondary">Preset</span>
              <select
                value={presetId}
                onChange={(event) => onPreset(event.target.value)}
                className="h-9 w-full rounded-lg border border-subtle bg-input px-3 text-[13px] text-ink focus:border-accent focus:outline-none"
              >
                {presets.map((preset) => (
                  <option key={preset.id} value={preset.id}>
                    {preset.name}
                    {preset.customized ? " (customized)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <AiModelSwitcher
              config={config}
              onConfigChanged={onConfigChanged}
              onOpenSettings={onOpenAiSettings}
            />
            <Toggle
              checked={exportPdf}
              onChange={onExportPdf}
              label="Also export PDF"
              hint="Pure-Python PyMuPDF export with PNG Mermaid cards."
            />
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-subtle bg-surface p-5">
          <div>
            <h3 className="text-[13px] font-semibold text-ink">Batch guardrails</h3>
            <ul className="mt-3 space-y-2 text-[12px] leading-relaxed text-secondary">
              <li className="flex items-center justify-between gap-3">
                <span>Archive skip</span>
                <Badge tone={config.use_archive ? "success" : "muted"}>
                  {config.use_archive ? "On" : "Off"}
                </Badge>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>Cooldown</span>
                <span className="font-mono text-[11px] text-ink tabular-nums">
                  {config.cooldown_min_sec}–{config.cooldown_max_sec}s
                </span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>Batch cap</span>
                <span className="font-mono text-[11px] text-ink tabular-nums">{config.max_batch_size} videos</span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>Captions</span>
                <span className="text-[11px] text-ink">Native only</span>
              </li>
            </ul>
          </div>
          <div className="mt-5">
            <Button
              variant="primary"
              size="lg"
              className="w-full"
              icon={<Play className="h-4 w-4" />}
              disabled={busy || !urls.trim()}
              onClick={onStart}
            >
              {busy ? "A job is running…" : "Start Batch"}
            </Button>
            <button
              onClick={onConfigure}
              className="mt-2 w-full text-center text-[11.5px] text-muted transition-colors hover:text-accent"
            >
              Configure transcription guardrails
            </button>
          </div>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2 rounded-lg border border-subtle bg-surface/50 px-4 py-2.5 text-[11.5px] text-muted">
        <span>Archive skip: {config.use_archive ? "On" : "Off"}</span>
        <span className="text-border-strong">·</span>
        <span>
          Cooldown: {config.cooldown_min_sec}–{config.cooldown_max_sec}s
        </span>
        <span className="text-border-strong">·</span>
        <span>Native captions only</span>
        <span className="text-border-strong">·</span>
        <span>Max {config.max_batch_size} new per run</span>
        <button onClick={onConfigure} className="ml-auto font-medium text-accent hover:text-accent-hover">
          Configure
        </button>
      </div>
    </div>
  );
}
