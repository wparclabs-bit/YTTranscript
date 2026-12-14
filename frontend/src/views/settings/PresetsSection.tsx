import { useEffect, useMemo, useState } from "react";
import {
  Bot,
  CheckCircle2,
  Cpu,
  Database,
  Download,
  KeyRound,
  MessageSquareText,
  Mic,
  Moon,
  Pin,
  Plus,
  RefreshCw,
  Share2,
  Sun,
  Trash2,
  Wrench,
  X,
} from "lucide-react";
import { getBridge } from "../../lib/bridge";
import type { Preset } from "../../lib/types";
import { Badge, Button, inputClass } from "../../components/ui";
import { useI18n } from "../../lib/I18nContext";

type PresetsSectionProps = {
  presets: Preset[];
  onPresetsChanged: (presets: Preset[]) => void;
  onActivePresetChanged: (presetId: string) => void;
  onToast: (message: string) => void;
};

const BUILTIN_PRESET_IDS = new Set([
  "exhaustive",
  "brief",
  "study",
  "sop",
  "meeting_mom",
  "flowchart",
  "custom",
]);

export function PresetsSection({
  presets,
  onPresetsChanged,
  onActivePresetChanged,
  onToast,
}: PresetsSectionProps) {
  const bridge = getBridge();
  const { t, formatError } = useI18n();
  const [presetId, setPresetId] = useState(presets[0]?.id ?? "exhaustive");
  const [promptText, setPromptText] = useState(presets[0]?.system_prompt ?? "");
  const [presetName, setPresetName] = useState(presets[0]?.name ?? "");
  const [presetTag, setPresetTag] = useState(presets[0]?.file_tag ?? "");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const selectedPreset = useMemo(
    () => presets.find((preset) => preset.id === presetId) ?? presets[0],
    [presets, presetId],
  );
  const selectedIsCustom = Boolean(selectedPreset) && !BUILTIN_PRESET_IDS.has(selectedPreset.id);

  useEffect(() => {
    if (!selectedPreset) return;
    setPromptText(selectedPreset.system_prompt);
    setPresetName(selectedPreset.name);
    setPresetTag(selectedPreset.file_tag);
    setConfirmDeleteId(null);
  }, [selectedPreset?.id, selectedPreset?.system_prompt, selectedPreset?.name, selectedPreset?.file_tag]);

  const presetDirty =
    Boolean(selectedPreset) &&
    (promptText !== selectedPreset?.system_prompt ||
      presetName !== selectedPreset?.name ||
      presetTag !== selectedPreset?.file_tag);

  const savePrompt = async () => {
    setBusy("prompt");
    const result = await bridge.save_preset(presetId, promptText, presetName, presetTag);
    setBusy(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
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
      if (restored) {
        setPromptText(restored.system_prompt);
        setPresetName(restored.name);
        setPresetTag(restored.file_tag);
      }
      onToast(t("manual.promptReset"));
    } else {
      onToast(formatError(result, t("manual.promptResetFailed")));
    }
  };

  const resetAll = async () => {
    const result = await bridge.reset_all_presets();
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onToast(t("settingsPresets.allReset"));
    } else {
      onToast(formatError(result, t("settingsPresets.couldNotResetAll")));
    }
  };

  const exportPack = async () => {
    setBusy("export");
    const result = await bridge.export_presets_pack();
    setBusy(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("settingsPresets.couldNotExport")));
      return;
    }
    if (result.data.cancelled) return;
    onToast(t("settingsPresets.exportSuccess", { count: result.data.count }));
  };

  const importPack = async () => {
    setBusy("import");
    const result = await bridge.import_presets_pack();
    setBusy(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("settingsPresets.couldNotImport")));
      return;
    }
    if (result.data.cancelled) return;
    onPresetsChanged(result.data.presets);
    onToast(
      t("settingsPresets.importSuccess", {
        imported: result.data.imported,
        updated: result.data.updated,
        skipped: result.data.skipped,
      }),
    );
  };

  const deletePreset = async () => {
    if (confirmDeleteId !== presetId) {
      setConfirmDeleteId(presetId);
      return;
    }
    setBusy("delete");
    const result = await bridge.delete_preset(presetId);
    setBusy(null);
    setConfirmDeleteId(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onActivePresetChanged(result.data.ai_selected_preset);
      onToast(t("settingsPresets.deleteSuccess"));
    } else {
      onToast(formatError(result, t("settingsPresets.couldNotDelete")));
    }
  };

  return (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-[14px] font-semibold text-ink">{t("settingsPresets.title")}</h3>
                    <p className="mt-1 text-[12px] text-muted">{t("settingsPresets.subtitle")}</p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={resetAll}>
                    {t("settingsPresets.resetAll")}
                  </Button>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="ghost"
                    busy={busy === "import"}
                    onClick={() => void importPack()}
                  >
                    {t("settingsPresets.importPack")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    busy={busy === "export"}
                    onClick={() => void exportPack()}
                  >
                    {t("settingsPresets.exportPack")}
                  </Button>
                </div>
                <p className="text-[11px] leading-relaxed text-muted">
                  {t("settingsPresets.resetAllHint")}
                </p>
                <div className="grid grid-cols-2 gap-1.5">
                  {presets.map((preset) => (
                    <button
                      key={preset.id}
                      onClick={() => setPresetId(preset.id)}
                      className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-[12px] transition-colors duration-150 ${
                        presetId === preset.id
                          ? "border-accent/40 bg-accent-soft text-ink"
                          : "border-subtle bg-input text-secondary hover:text-ink"
                      }`}
                    >
                      <span className="truncate">{preset.name}</span>
                      {!BUILTIN_PRESET_IDS.has(preset.id) ? (
                        <Badge tone="accent">{t("settingsPresets.customBadge")}</Badge>
                      ) : preset.customized ? (
                        <Badge tone="warning">{t("settingsPresets.builtinBadge")}</Badge>
                      ) : null}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-medium text-secondary">
                    {selectedIsCustom
                      ? t("settingsPresets.customBadge")
                      : t("settingsPresets.builtinBadge")}
                  </span>
                  {presetDirty ? (
                    <span className="text-[11px] text-warning">{t("settingsPresets.unsavedEdits")}</span>
                  ) : null}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">{t("settingsPresets.presetName")}</span>
                    <input
                      className={inputClass}
                      value={presetName}
                      onChange={(event) => setPresetName(event.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">{t("settingsPresets.fileTag")}</span>
                    <input
                      className={`${inputClass} font-mono`}
                      value={presetTag}
                      onChange={(event) => setPresetTag(event.target.value)}
                    />
                    <span className="mt-1 block text-[11px] text-muted">{t("settingsPresets.fileTagHint")}</span>
                  </label>
                </div>
                <textarea
                  aria-label={t("settingsPresets.systemPrompt")}
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  className="h-[128px] w-full resize-none rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[12px] leading-relaxed text-ink focus:border-accent focus:outline-none xl:h-[220px]"
                  spellCheck={false}
                />
                <div className="flex items-center gap-2">
                  <Button size="sm" busy={busy === "prompt"} onClick={() => void savePrompt()}>
                    {t("manual.savePrompt")}
                  </Button>
                  {selectedIsCustom ? (
                    <Button
                      size="sm"
                      variant="danger"
                      busy={busy === "delete"}
                      onClick={() => void deletePreset()}
                    >
                      {confirmDeleteId === presetId
                        ? t("settingsPresets.deleteConfirm")
                        : t("settingsPresets.deletePreset")}
                    </Button>
                  ) : (
                    <Button size="sm" variant="ghost" onClick={() => void resetPrompt()}>
                      {t("manual.resetDefault")}
                    </Button>
                  )}
                  <span className="ml-auto text-[11px] text-muted">
                    {presetDirty ? t("settingsPresets.unsavedEdits") : t("settingsPresets.saved")}
                  </span>
                </div>
              </div>
  );
}
