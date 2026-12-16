import { useEffect, useState } from "react";
import { FilePlus2, FolderOpen, Sparkles, Trash2, X } from "lucide-react";
import { getBridge } from "../lib/bridge";
import {
  estimateContextBudget,
  formatContextWindow,
  resolveEffectiveChunkLimit,
} from "../lib/contextBudget";
import { useI18n } from "../lib/I18nContext";
import type { Config, Preset, TranscriptItem } from "../lib/types";
import { AiModelSwitcher } from "../components/AiModelSwitcher";
import { Badge, Button, SectionHeading, Select, Toggle } from "../components/ui";

type ManualSummarizeProps = {
  presets: Preset[];
  config: Config;
  onConfigChanged: (config: Config) => void;
  onOpenAiSettings: () => void;
  onPresetsChanged: (presets: Preset[]) => void;
  onJobStarted: () => void;
  onToast: (message: string) => void;
};

export function ManualSummarize({
  presets,
  config,
  onConfigChanged,
  onOpenAiSettings,
  onPresetsChanged,
  onJobStarted,
  onToast,
}: ManualSummarizeProps) {
  const bridge = getBridge();
  const { t, formatError } = useI18n();
  const [paths, setPaths] = useState<string[]>([]);
  const [transcripts, setTranscripts] = useState<TranscriptItem[]>([]);
  const [presetId, setPresetId] = useState(presets[0]?.id ?? "exhaustive");
  const [promptText, setPromptText] = useState(presets[0]?.system_prompt ?? "");
  const [dirty, setDirty] = useState(false);
  const [overwrite, setOverwrite] = useState(false);
  const [exportPdf, setExportPdf] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);

  const preset = presets.find((item) => item.id === presetId) ?? presets[0];

  // M2.3 pre-flight: pure estimate from the discovered transcript sizes and
  // the active saved model's tuning — advisory only, never blocks Generate.
  const activeProfile =
    config.ai_profiles.find((profile) => profile.id === config.ai_active_profile_id) ??
    config.ai_profiles[0];
  const activeModel = (config.ai_active_model || activeProfile?.default_model || "").trim();
  const activeSaved = (config.ai_saved_models ?? []).find(
    (saved) => saved.profile_id === activeProfile?.id && saved.model === activeModel,
  );
  const totalChars = transcripts.reduce((sum, item) => sum + (item.char_count ?? 0), 0);
  const contextBudget =
    totalChars > 0 && activeModel
      ? estimateContextBudget(
          totalChars,
          activeModel,
          activeProfile?.kind,
          resolveEffectiveChunkLimit(
            activeModel,
            activeProfile?.kind,
            config.ai_chunk_char_limit,
            activeSaved?.chunk_char_limit ?? null,
          ),
        )
      : null;

  useEffect(() => {
    if (!preset) return;
    setPromptText(preset.system_prompt);
    setDirty(false);
  }, [presetId, preset?.system_prompt]);

  useEffect(() => {
    let cancelled = false;
    bridge.discover_transcripts_from_paths(paths).then((result) => {
      if (cancelled) return;
      if (result.ok && result.data) setTranscripts(result.data.transcripts);
    });
    return () => {
      cancelled = true;
    };
  }, [bridge, paths]);

  const addPaths = (incoming: string[]) => {
    setPaths((current) => Array.from(new Set([...current, ...incoming])));
  };

  const pickFiles = async () => {
    const result = await bridge.pick_transcript_files();
    if (result.ok && result.data?.paths) addPaths(result.data.paths);
  };

  const pickFolder = async () => {
    const result = await bridge.pick_transcript_folder();
    if (result.ok && result.data?.path) addPaths([result.data.path]);
  };

  const removePath = (path: string) => {
    setPaths((current) => current.filter((item) => item !== path));
  };

  const savePrompt = async () => {
    if (!preset) return;
    setBusy("save");
    const result = await bridge.save_preset(presetId, promptText, preset.name, preset.file_tag);
    setBusy(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      setDirty(false);
      onToast(t("manual.promptSaved"));
    } else {
      onToast(formatError(result, t("manual.promptSaveFailed")));
    }
  };

  const resetPrompt = async () => {
    const result = await bridge.reset_preset(presetId);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      const restored = result.data.preset;
      if (restored) setPromptText(restored.system_prompt);
      setDirty(false);
      onToast(t("manual.promptReset"));
    } else {
      onToast(formatError(result, t("manual.promptResetFailed")));
    }
  };

  const generate = async () => {
    const selected = transcripts.length ? transcripts.map((item) => item.path) : paths;
    if (!selected.length) {
      onToast(t("manual.selectFirst"));
      return;
    }
    setBusy("run");
    const result = await bridge.start_summary_batch(
      selected,
      presetId,
      dirty ? promptText : null,
      overwrite,
      exportPdf,
    );
    setBusy(null);
    if (result.ok) onJobStarted();
    else onToast(formatError(result, t("manual.summaryBatchFailed")));
  };

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-8">
      <SectionHeading
        title={t("manual.title")}
        description={t("manual.description")}
        action={
          <Badge tone="accent" className="whitespace-nowrap">
            {t("manual.selectedCount", { count: transcripts.length })}
          </Badge>
        }
      />

      <div className="rounded-xl border border-subtle bg-surface p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" icon={<FilePlus2 className="h-3.5 w-3.5" />} onClick={pickFiles}>
            {t("manual.selectFiles")}
          </Button>
          <Button size="sm" icon={<FolderOpen className="h-3.5 w-3.5" />} onClick={pickFolder}>
            {t("manual.selectFolder")}
          </Button>
          {paths.length ? (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 className="h-3.5 w-3.5" />}
              onClick={() => setPaths([])}
            >
              {t("manual.clearSelection")}
            </Button>
          ) : null}
        </div>
        <div className="mt-3 max-h-[226px] space-y-1 overflow-y-auto rounded-lg border border-subtle bg-input p-2">
          {transcripts.length === 0 ? (
            <div className="px-2 py-6 text-center text-[12px] text-muted">
              {t("manual.noTranscripts")}
            </div>
          ) : (
            transcripts.map((item) => (
              <div
                key={item.path}
                className="flex items-center gap-2 rounded-md px-2 py-1.5 text-[12px] hover:bg-hover"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-ink">{item.title}</span>
                  <span className="block truncate text-[11px] text-muted">
                    {item.channel} · {item.date} · {item.path}
                  </span>
                </span>
                <button
                  aria-label={t("manual.remove")}
                  onClick={() => removePath(item.path)}
                  className="rounded p-1 text-muted hover:bg-hover hover:text-danger"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <div className="rounded-xl border border-subtle bg-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[13px] font-semibold text-ink">{t("manual.systemPrompt")}</h3>
            <div className="flex items-center gap-2">
              {preset?.customized || dirty ? (
                <Badge tone="warning">{t("manual.customizedBadge")}</Badge>
              ) : (
                <Badge>{t("manual.builtinBadge")}</Badge>
              )}
              <div className="w-[190px]">
                <Select
                  aria-label={t("manual.presetAria")}
                  value={presetId}
                  onChange={setPresetId}
                  options={presets.map((item) => ({ value: item.id, label: item.name }))}
                />
              </div>
            </div>
          </div>
          <textarea
            value={promptText}
            onChange={(event) => {
              setPromptText(event.target.value);
              setDirty(true);
            }}
            className="mt-3 h-[210px] w-full resize-none rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[12px] leading-relaxed text-ink focus:border-accent focus:outline-none"
            spellCheck={false}
          />
          <div className="mt-2 flex items-center gap-2">
            <Button size="sm" busy={busy === "save"} onClick={savePrompt}>
              {t("manual.savePrompt")}
            </Button>
            <Button size="sm" variant="ghost" onClick={resetPrompt}>
              {t("manual.resetDefault")}
            </Button>
            <span className="ml-auto text-[11px] text-muted">
              {dirty ? t("manual.unsavedHint") : t("manual.matchesSaved")}
            </span>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-xl border border-subtle bg-surface p-4">
          <div>
            <h3 className="text-[13px] font-semibold text-ink">{t("manual.optionsTitle")}</h3>
            <div className="mt-3 space-y-3">
              <AiModelSwitcher
                config={config}
                onConfigChanged={onConfigChanged}
                onOpenSettings={onOpenAiSettings}
                onToast={onToast}
                onPromptPresetSelected={(id) => {
                  if (presets.some((item) => item.id === id)) setPresetId(id);
                }}
              />
              <Toggle
                checked={overwrite}
                onChange={setOverwrite}
                label={t("manual.overwrite")}
                hint={t("manual.overwriteHint")}
              />
              <Toggle
                checked={exportPdf}
                onChange={setExportPdf}
                label={t("batch.alsoExportPdf")}
                hint={t("batch.alsoExportPdfHint")}
              />
            </div>
            {contextBudget && contextBudget.severity !== "ok" ? (
              <div
                role="status"
                className="mt-3 rounded-lg border border-subtle bg-input px-3 py-2 text-[12px] leading-relaxed text-muted"
              >
                {t(contextBudget.severity === "tight" ? "manual.contextTight" : "manual.contextChunked", {
                  chunks: contextBudget.estimated_chunks,
                  limit: contextBudget.effective_chunk_limit,
                  context: formatContextWindow(contextBudget.context_window_tokens),
                })}
              </div>
            ) : null}
            <div className="mt-4 rounded-lg border border-subtle bg-input px-3 py-2 text-[12px] leading-relaxed text-muted">
              {t("manual.languageNote")}
            </div>
          </div>
          <Button
            variant="primary"
            size="lg"
            className="mt-4 w-full"
            icon={<Sparkles className="h-4 w-4" />}
            busy={busy === "run"}
            onClick={generate}
          >
            {t("manual.generateSummary")}
          </Button>
        </div>
      </div>
    </div>
  );
}
