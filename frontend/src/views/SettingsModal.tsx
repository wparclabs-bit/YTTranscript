import { useEffect, useMemo, useState } from "react";
import {
  Bot,
  Database,
  Eye,
  EyeOff,
  MessageSquareText,
  Moon,
  RefreshCw,
  Sun,
  Wrench,
  X,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import type { Config, Preset, SettingsSection } from "../lib/types";
import { Badge, Button, IconButton, Toggle, inputClass } from "../components/ui";

type Theme = "dark" | "light";

type SettingsModalProps = {
  open: boolean;
  section: SettingsSection;
  config: Config;
  presets: Preset[];
  archiveCount: number;
  ytdlpVersion: string;
  theme: Theme;
  onSectionChange: (section: SettingsSection) => void;
  onClose: () => void;
  onSaved: (config: Config) => void;
  onPresetsChanged: (presets: Preset[]) => void;
  onArchiveChanged: (count: number) => void;
  onThemeChange: (theme: Theme) => void;
  onToast: (message: string) => void;
};

const NAV: Array<{ id: SettingsSection; label: string; icon: typeof Bot }> = [
  { id: "ai", label: "AI Provider", icon: Bot },
  { id: "transcription", label: "Transcription & Archive", icon: Database },
  { id: "presets", label: "Prompt Presets", icon: MessageSquareText },
  { id: "engine", label: "Engine & Appearance", icon: Wrench },
];

const NUMBER_KEYS = [
  "cooldown_min_sec",
  "cooldown_max_sec",
  "paragraph_pause_sec",
  "ai_chunk_char_limit",
  "max_batch_size",
] as const;

export function SettingsModal({
  open,
  section,
  config,
  presets,
  archiveCount,
  ytdlpVersion,
  theme,
  onSectionChange,
  onClose,
  onSaved,
  onPresetsChanged,
  onArchiveChanged,
  onThemeChange,
  onToast,
}: SettingsModalProps) {
  const bridge = getBridge();
  const [draft, setDraft] = useState<Config>(config);
  const [showKey, setShowKey] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [connection, setConnection] = useState<string | null>(null);
  const [models, setModels] = useState<string[]>([]);
  const [clearConfirm, setClearConfirm] = useState(false);
  const [updateStatus, setUpdateStatus] = useState<string | null>(null);
  const [presetId, setPresetId] = useState(presets[0]?.id ?? "exhaustive");
  const [promptText, setPromptText] = useState(presets[0]?.system_prompt ?? "");
  const [presetName, setPresetName] = useState(presets[0]?.name ?? "");
  const [presetTag, setPresetTag] = useState(presets[0]?.file_tag ?? "");

  useEffect(() => {
    if (!open) return;
    setDraft(config);
    setClearConfirm(false);
    setConnection(null);
    setUpdateStatus(null);
  }, [open, config]);

  const selectedPreset = useMemo(
    () => presets.find((preset) => preset.id === presetId) ?? presets[0],
    [presets, presetId],
  );

  useEffect(() => {
    if (!selectedPreset) return;
    setPromptText(selectedPreset.system_prompt);
    setPresetName(selectedPreset.name);
    setPresetTag(selectedPreset.file_tag);
  }, [selectedPreset?.id, selectedPreset?.system_prompt, selectedPreset?.name, selectedPreset?.file_tag]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const dirty = JSON.stringify(draft) !== JSON.stringify(config);
  const presetDirty =
    Boolean(selectedPreset) &&
    (promptText !== selectedPreset?.system_prompt ||
      presetName !== selectedPreset?.name ||
      presetTag !== selectedPreset?.file_tag);

  const setNumber = (key: (typeof NUMBER_KEYS)[number], value: string) => {
    const parsed = key === "paragraph_pause_sec" ? Number.parseFloat(value) : Number.parseInt(value, 10);
    setDraft((current) => ({ ...current, [key]: Number.isFinite(parsed) ? parsed : 0 }));
  };

  const saveSettings = async () => {
    setBusy("save");
    const result = await bridge.save_settings(draft);
    setBusy(null);
    if (result.ok && result.data) {
      onSaved(result.data.config);
      onToast("Settings saved");
    } else {
      onToast(result.error ?? "Could not save settings");
    }
  };

  const testConnection = async () => {
    setBusy("test");
    setConnection("Testing connection…");
    const result = await bridge.test_ai_connection(
      draft.ai_api_base_url,
      draft.ai_api_key,
      draft.ai_model,
    );
    setBusy(null);
    if (result.ok && result.data) {
      setConnection(`${result.data.ok ? "✓" : "×"} ${result.data.message}`);
    } else {
      setConnection(result.error ?? "Connection test failed");
    }
  };

  const fetchModels = async () => {
    setBusy("models");
    const result = await bridge.fetch_ai_models(draft.ai_api_base_url, draft.ai_api_key);
    setBusy(null);
    if (result.ok && result.data) {
      setModels(result.data.models);
      setConnection(`${result.data.ok ? "✓" : "×"} ${result.data.message}`);
    } else {
      setConnection(result.error ?? "Could not fetch models");
    }
  };

  const browseCookies = async () => {
    const result = await bridge.pick_cookies_file();
    if (result.ok && result.data?.path) {
      setDraft((current) => ({ ...current, cookies_path: result.data?.path ?? "" }));
    }
  };

  const clearArchive = async () => {
    if (!clearConfirm) {
      setClearConfirm(true);
      return;
    }
    setBusy("archive");
    const result = await bridge.clear_archive();
    setBusy(null);
    setClearConfirm(false);
    if (result.ok && result.data) {
      onArchiveChanged(result.data.archive_count);
      onToast("Archive cleared");
    } else {
      onToast(result.error ?? "Could not clear the archive");
    }
  };

  const savePrompt = async () => {
    setBusy("prompt");
    const result = await bridge.save_preset(presetId, promptText, presetName, presetTag);
    setBusy(null);
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onToast("Prompt saved");
    } else {
      onToast(result.error ?? "Could not save the prompt");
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
      onToast("Prompt reset to default");
    } else {
      onToast(result.error ?? "Could not reset the prompt");
    }
  };

  const resetAll = async () => {
    const result = await bridge.reset_all_presets();
    if (result.ok && result.data) {
      onPresetsChanged(result.data.presets);
      onToast("All prompts reset to defaults");
    } else {
      onToast(result.error ?? "Could not reset presets");
    }
  };

  const updateEngine = async () => {
    setBusy("update");
    const result = await bridge.update_ytdlp();
    setBusy(null);
    setUpdateStatus(result.ok ? "Update requested — watch the live pipeline." : result.error ?? "Update failed");
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-5 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="flex max-h-[86vh] w-full max-w-[820px] flex-col overflow-hidden rounded-xl border border-strong bg-surface shadow-2xl">
        <div className="flex items-center justify-between border-b border-subtle px-5 py-3.5">
          <div>
            <h2 className="font-serif text-[19px] font-semibold text-ink">Settings</h2>
            <p className="text-[11.5px] text-muted">Everything stays portable beside the executable.</p>
          </div>
          <IconButton label="Close settings" onClick={onClose}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <div className="flex min-h-0 flex-1">
          <nav className="w-[192px] shrink-0 border-r border-subtle bg-rail/60 p-2.5">
            {NAV.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => onSectionChange(id)}
                className={`mb-0.5 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium transition-colors duration-150 ${
                  section === id ? "bg-accent-soft text-accent" : "text-secondary hover:bg-hover hover:text-ink"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                {label}
              </button>
            ))}
          </nav>

          <div className="min-h-0 flex-1 overflow-y-auto p-5">
            {section === "ai" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">AI provider</h3>
                  <p className="mt-1 text-[12px] text-muted">
                    Any OpenAI-compatible endpoint. The API key is masked and never written to logs.
                  </p>
                </div>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">API Base URL</span>
                  <input
                    className={inputClass}
                    value={draft.ai_api_base_url}
                    onChange={(event) =>
                      setDraft((current) => ({ ...current, ai_api_base_url: event.target.value }))
                    }
                    placeholder="https://api.openai.com/v1"
                  />
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">API Key</span>
                  <div className="flex gap-2">
                    <input
                      className={inputClass}
                      type={showKey ? "text" : "password"}
                      value={draft.ai_api_key}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, ai_api_key: event.target.value }))
                      }
                      placeholder="sk-…"
                    />
                    <Button
                      size="sm"
                      variant="ghost"
                      icon={showKey ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
                      onClick={() => setShowKey((value) => !value)}
                    >
                      {showKey ? "Hide" : "Show"}
                    </Button>
                  </div>
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">Model</span>
                  <div className="flex gap-2">
                    <input
                      className={inputClass}
                      list="yt-model-list"
                      value={draft.ai_model}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, ai_model: event.target.value }))
                      }
                      placeholder="gpt-4o-mini"
                    />
                    <datalist id="yt-model-list">
                      {models.map((model) => (
                        <option key={model} value={model} />
                      ))}
                    </datalist>
                    <Button size="sm" busy={busy === "models"} className="whitespace-nowrap" onClick={fetchModels}>
                      Fetch Models
                    </Button>
                  </div>
                </label>
                <label className="block">
                  <span className="mb-1 flex items-baseline justify-between text-[12px] font-medium text-secondary">
                    Chunk Char Limit <span className="text-[10.5px] font-normal text-muted">8,000–120,000</span>
                  </span>
                  <input
                    className={`${inputClass} max-w-[170px] font-mono`}
                    type="number"
                    min={8000}
                    max={120000}
                    value={draft.ai_chunk_char_limit}
                    onChange={(event) => setNumber("ai_chunk_char_limit", event.target.value)}
                  />
                </label>
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" busy={busy === "test"} onClick={testConnection}>
                    Test Connection
                  </Button>
                  {connection ? <Badge tone="muted">{connection}</Badge> : null}
                </div>
                <div className="space-y-2">
                  <div className="rounded-lg border border-subtle bg-input p-3">
                    <Toggle
                      checked={draft.ai_export_pdf}
                      onChange={(value) => setDraft((current) => ({ ...current, ai_export_pdf: value }))}
                      label="Also export PDF"
                      hint="Applies to summaries produced from any view."
                    />
                  </div>
                  <div className="rounded-lg border border-subtle bg-input p-3">
                    <Toggle
                      checked={draft.ai_export_html}
                      onChange={(value) => setDraft((current) => ({ ...current, ai_export_html: value }))}
                      label="Also export HTML"
                      hint="One self-contained offline reader file next to the summary."
                    />
                  </div>
                </div>
              </div>
            ) : null}

            {section === "transcription" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Transcription & archive</h3>
                  <p className="mt-1 text-[12px] text-muted">Sequential fetching, hard cap 10, native-language captions only.</p>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Min cooldown (sec)</span>
                    <input
                      className={`${inputClass} font-mono`}
                      type="number"
                      min={1}
                      value={draft.cooldown_min_sec}
                      onChange={(event) => setNumber("cooldown_min_sec", event.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Max cooldown (sec)</span>
                    <input
                      className={`${inputClass} font-mono`}
                      type="number"
                      min={1}
                      value={draft.cooldown_max_sec}
                      onChange={(event) => setNumber("cooldown_max_sec", event.target.value)}
                    />
                  </label>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <Toggle
                    checked={draft.use_archive}
                    onChange={(value) => setDraft((current) => ({ ...current, use_archive: value }))}
                    label="Skip already downloaded videos"
                    hint={`Archived: ${archiveCount} video${archiveCount === 1 ? "" : "s"}`}
                  />
                  <div className="mt-2 flex items-center gap-2">
                    <Button size="sm" onClick={() => bridge.open_archive_file()}>
                      Open archive.txt
                    </Button>
                    <Button
                      size="sm"
                      variant={clearConfirm ? "danger" : "ghost"}
                      busy={busy === "archive"}
                      onClick={clearArchive}
                    >
                      {clearConfirm ? "Confirm clear archive" : "Clear Archive"}
                    </Button>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-subtle bg-input p-3">
                    <Toggle
                      checked={draft.strip_non_speech}
                      onChange={(value) => setDraft((current) => ({ ...current, strip_non_speech: value }))}
                      label="Strip [Music] and [Applause]"
                    />
                  </div>
                  <label className="block rounded-lg border border-subtle bg-input p-3">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Paragraph pause (sec)</span>
                    <input
                      className={`${inputClass} max-w-[120px] font-mono`}
                      type="number"
                      step="0.1"
                      min={0}
                      value={draft.paragraph_pause_sec}
                      onChange={(event) => setNumber("paragraph_pause_sec", event.target.value)}
                    />
                  </label>
                </div>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">Cookies path</span>
                  <div className="flex gap-2">
                    <input
                      className={`${inputClass} font-mono`}
                      value={draft.cookies_path}
                      onChange={(event) =>
                        setDraft((current) => ({ ...current, cookies_path: event.target.value }))
                      }
                      placeholder="Optional cookies.txt"
                    />
                    <Button size="sm" onClick={browseCookies}>
                      Browse
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setDraft((current) => ({ ...current, cookies_path: "" }))}
                    >
                      Clear
                    </Button>
                  </div>
                </label>
                <label className="block">
                  <span className="mb-1 block text-[12px] font-medium text-secondary">Output folder</span>
                  <input
                    className={`${inputClass} font-mono`}
                    value={draft.output_dir}
                    onChange={(event) =>
                      setDraft((current) => ({ ...current, output_dir: event.target.value }))
                    }
                  />
                </label>
                <div className="rounded-lg border border-subtle bg-input px-3 py-2 text-[11.5px] text-muted">
                  Batch cap is hard-limited to <span className="font-mono text-ink">10</span> new videos per run. Settings are
                  snapshotted when a batch starts.
                </div>
              </div>
            ) : null}

            {section === "presets" ? (
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-[14px] font-semibold text-ink">Prompt presets</h3>
                    <p className="mt-1 text-[12px] text-muted">Five built-ins; edits are preserved across upgrades.</p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={resetAll}>
                    Reset All
                  </Button>
                </div>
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
                      {preset.customized ? <Badge tone="warning">Custom</Badge> : null}
                    </button>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">Preset name</span>
                    <input
                      className={inputClass}
                      value={presetName}
                      onChange={(event) => setPresetName(event.target.value)}
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-[12px] font-medium text-secondary">File tag</span>
                    <input
                      className={`${inputClass} font-mono`}
                      value={presetTag}
                      onChange={(event) => setPresetTag(event.target.value)}
                    />
                  </label>
                </div>
                <textarea
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  className="h-[128px] w-full resize-none rounded-lg border border-subtle bg-input px-3 py-2 font-mono text-[11.5px] leading-relaxed text-ink focus:border-accent focus:outline-none xl:h-[220px]"
                  spellCheck={false}
                />
                <div className="flex items-center gap-2">
                  <Button size="sm" busy={busy === "prompt"} onClick={savePrompt}>
                    Save Prompt
                  </Button>
                  <Button size="sm" variant="ghost" onClick={resetPrompt}>
                    Reset Default
                  </Button>
                  <span className="ml-auto text-[11px] text-muted">
                    {presetDirty ? "Unsaved prompt edits" : "Saved"}
                  </span>
                </div>
              </div>
            ) : null}

            {section === "engine" ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">Engine & appearance</h3>
                  <p className="mt-1 text-[12px] text-muted">Portable maintenance and theme selection.</p>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">yt-dlp version</div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">{ytdlpVersion}</div>
                    </div>
                    <Button size="sm" busy={busy === "update"} icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={updateEngine}>
                      Check & Update
                    </Button>
                  </div>
                  {updateStatus ? <div className="mt-2 text-[11.5px] text-muted">{updateStatus}</div> : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="mb-2 text-[12px] font-medium text-secondary">Theme</div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => onThemeChange("dark")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "dark" ? "border-accent/40 bg-accent-soft text-accent" : "border-subtle text-secondary"
                      }`}
                    >
                      <Moon className="h-3.5 w-3.5" /> Dark
                    </button>
                    <button
                      onClick={() => onThemeChange("light")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "light" ? "border-accent/40 bg-accent-soft text-accent" : "border-subtle text-secondary"
                      }`}
                    >
                      <Sun className="h-3.5 w-3.5" /> Light
                    </button>
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-input px-3 py-2.5 text-[11.5px] leading-relaxed text-muted">
                  WebView2 profile and cache live in <span className="font-mono text-ink">data/webview</span> beside the executable.
                  Config, prompts, archive, output and <span className="font-mono text-ink">error.log</span> never touch
                  %APPDATA%, LocalAppData, ProgramData or the registry.
                </div>
              </div>
            ) : null}
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-subtle px-5 py-3">
          <span className="text-[11.5px] text-muted">{dirty ? "Unsaved changes" : "All settings saved"}</span>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={onClose}>
              Close
            </Button>
            <Button variant="primary" size="sm" busy={busy === "save"} onClick={saveSettings}>
              Save Settings
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
