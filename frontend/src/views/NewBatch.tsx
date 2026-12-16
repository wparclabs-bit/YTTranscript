import { useRef } from "react";
import { ClipboardPaste, FileText, Play, Trash2, Upload } from "lucide-react";
import { useI18n } from "../lib/I18nContext";
import type { Config, Preset } from "../lib/types";
import { AiModelSwitcher } from "../components/AiModelSwitcher";
import { Badge, Button, SectionHeading, Select, Toggle } from "../components/ui";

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
  const { t } = useI18n();
  const fileRef = useRef<HTMLInputElement>(null);
  const atCap = detected >= 10;

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-6">
      <SectionHeading
        title={t("batch.title")}
        description={t("batch.description")}
        action={
          <Badge
            tone={atCap ? "warning" : "muted"}
            className="mt-1 whitespace-nowrap font-mono tabular-nums"
          >
            {t("batch.detected", { detected })}
          </Badge>
        }
      />

      <div className="rounded-xl border border-subtle bg-surface p-4">
        <textarea
          value={urls}
          onChange={(event) => onUrlsChange(event.target.value)}
          placeholder={"https://www.youtube.com/watch?v=…\nhttps://youtu.be/…\nhttps://www.youtube.com/@channel"}
          className="h-[168px] w-full resize-none rounded-lg border border-subtle bg-input px-4 py-3 font-mono text-[13px] leading-relaxed text-ink placeholder:text-muted focus:border-accent focus:outline-none"
          spellCheck={false}
        />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<ClipboardPaste className="h-3.5 w-3.5" />} onClick={onPaste}>
            {t("batch.pasteClipboard")}
          </Button>
          <Button
            size="sm"
            icon={<Upload className="h-3.5 w-3.5" />}
            onClick={() => fileRef.current?.click()}
          >
            {t("batch.loadTxt")}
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
            {t("batch.clear")}
          </Button>
          <span className="ml-auto flex items-center gap-1.5 text-[12px] text-muted">
            <FileText className="h-3.5 w-3.5" />
            {t("batch.originalCaptions")}
          </span>
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.35fr_1fr]">
        <div className="rounded-xl border border-subtle bg-surface p-5">
          <h3 className="text-[13px] font-semibold text-ink">{t("batch.pipelineTitle")}</h3>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">
            {t("batch.pipelineDesc")}
          </p>
          <div className="mt-4 space-y-4">
            <Toggle
              checked={autoSummarize}
              onChange={onAutoSummarize}
              label={t("batch.autoSummarize")}
              hint={t("batch.autoSummarizeHint")}
            />
            <label className="block">
              <span className="mb-1.5 block text-[12px] font-medium text-secondary">{t("studio.preset")}</span>
              <Select
                aria-label={t("studio.preset")}
                value={presetId}
                onChange={onPreset}
                options={presets.map((preset) => ({
                  value: preset.id,
                  label: preset.customized
                    ? t("batch.presetCustomized", { label: preset.name })
                    : preset.name,
                }))}
              />
            </label>
            <AiModelSwitcher
              config={config}
              onConfigChanged={onConfigChanged}
              onOpenSettings={onOpenAiSettings}
              onPromptPresetSelected={(id) => {
                if (presets.some((preset) => preset.id === id)) onPreset(id);
              }}
            />
            <Toggle
              checked={exportPdf}
              onChange={onExportPdf}
              label={t("batch.alsoExportPdf")}
              hint={t("batch.alsoExportPdfHint")}
            />
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-subtle bg-surface p-5">
          <div>
            <h3 className="text-[13px] font-semibold text-ink">{t("batch.guardrailsTitle")}</h3>
            <ul className="mt-3 space-y-2 text-[12px] leading-relaxed text-secondary">
              <li className="flex items-center justify-between gap-3">
                <span>{t("batch.archiveSkip")}</span>
                <Badge tone={config.use_archive ? "success" : "muted"}>
                  {config.use_archive ? t("batch.on") : t("batch.off")}
                </Badge>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>{t("batch.cooldown")}</span>
                <span className="font-mono text-[11px] text-ink tabular-nums">
                  {config.cooldown_min_sec}–{config.cooldown_max_sec}s
                </span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>{t("batch.batchCap")}</span>
                <span className="font-mono text-[11px] text-ink tabular-nums">
                  {t("batch.videosCount", { count: config.max_batch_size })}
                </span>
              </li>
              <li className="flex items-center justify-between gap-3">
                <span>{t("batch.captions")}</span>
                <span className="text-[11px] text-ink">{t("batch.nativeOnly")}</span>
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
              {busy ? t("batch.jobRunning") : t("batch.startBatch")}
            </Button>
            <button
              onClick={onConfigure}
              className="mt-2 w-full text-center text-[12px] text-muted transition-colors hover:text-accent-text"
            >
              {t("batch.configureTranscription")}
            </button>
          </div>
        </div>
      </div>

    </div>
  );
}
