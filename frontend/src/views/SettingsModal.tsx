import { useEffect, useRef, useState } from "react";
import { Bot, Database, MessageSquareText, Share2, Wrench, X } from "lucide-react";
import { getBridge } from "../lib/bridge";
import { visibleSettingsSections } from "../lib/capabilities";
import type {
  AppUpdateResult,
  Config,
  PlatformCapabilities,
  FfmpegStatus,
  Preset,
  SettingsSection,
  SttKeyStatuses,
  SttReadinessMap,
  WhisperStatusPayload,
} from "../lib/types";
import { Button, IconButton, Modal } from "../components/ui";
import { useI18n } from "../lib/I18nContext";
import { shouldSeedSettingsDraft } from "./settingsProfileSync";
import { AiProviderSection, type AiFlush } from "./settings/AiProviderSection";
import { TranscriptionSection, type SttFlushResult } from "./settings/TranscriptionSection";
import { PresetsSection } from "./settings/PresetsSection";
import { EngineAppearanceSection } from "./settings/EngineAppearanceSection";
import { ExportsSection } from "./settings/ExportsSection";

type Theme = "dark" | "light";

type SettingsModalProps = {
  capabilities?: PlatformCapabilities;
  open: boolean;
  section: SettingsSection;
  config: Config;
  presets: Preset[];
  archiveCount: number;
  ytdlpVersion: string;
  appVersion?: string;
  appUpdate?: AppUpdateResult | null;
  sttKeyStatuses?: SttKeyStatuses;
  /** Phase B: keep the parent bootstrap (Meetings & Media) in sync live. */
  onWhisperStatusChange?: (status: WhisperStatusPayload) => void;
  onAppUpdateChange?: (result: AppUpdateResult) => void;
  theme: Theme;
  onSectionChange: (section: SettingsSection) => void;
  onClose: () => void;
  onSaved: (config: Config, readiness?: SttReadinessMap) => void;
  onPresetsChanged: (presets: Preset[]) => void;
  onActivePresetChanged: (presetId: string) => void;
  onArchiveChanged: (count: number) => void;
  onThemeChange: (theme: Theme) => void;
  onToast: (message: string) => void;
};

const NAV: Array<{ id: SettingsSection; labelKey: string; icon: typeof Bot }> = [
  { id: "ai", labelKey: "settingsModal.navAi", icon: Bot },
  { id: "transcription", labelKey: "settingsModal.navTranscription", icon: Database },
  { id: "presets", labelKey: "settingsModal.navPresets", icon: MessageSquareText },
  { id: "engine", labelKey: "settingsGeneral.title", icon: Wrench },
  { id: "exports", labelKey: "settingsModal.navExports", icon: Share2 },
];

export function SettingsModal({
  capabilities,
  open,
  section,
  config,
  presets,
  archiveCount,
  ytdlpVersion,
  appVersion = "",
  appUpdate = null,
  sttKeyStatuses,
  onWhisperStatusChange,
  onAppUpdateChange,
  theme,
  onSectionChange,
  onClose,
  onSaved,
  onPresetsChanged,
  onActivePresetChanged,
  onArchiveChanged,
  onThemeChange,
  onToast,
}: SettingsModalProps) {
  const bridge = getBridge();
  const { t, formatError } = useI18n();
  const [draft, setDraft] = useState<Config>(config);
  const [ffmpeg, setFfmpeg] = useState<FfmpegStatus | null>(null);
  const [ffmpegMessage, setFfmpegMessage] = useState("");
  const [ffmpegBusy, setFfmpegBusy] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [aiDirty, setAiDirty] = useState(false);
  const [sttDirty, setSttDirty] = useState(false);
  const aiFlushRef = useRef<AiFlush | null>(null);
  const sttFlushRef = useRef<(() => Promise<SttFlushResult>) | null>(null);
  // Seed the local draft only on the closed -> open transition. Config
  // refreshes while the modal is open (save response, STT status poll) must
  // never reset the draft the user is editing.
  const wasOpenRef = useRef(false);

  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      return;
    }
    if (!shouldSeedSettingsDraft(open, wasOpenRef.current)) return;
    wasOpenRef.current = true;
    setDraft(config);
    setAiDirty(false);
    setSttDirty(false);
  }, [open, config]);

  // Audio engine status is shared: the Engine section installs it and the
  // Transcription section's readiness list consumes its availability.
  useEffect(() => {
    if (!open) return;
    setFfmpegMessage("");
    void bridge.get_ffmpeg_status().then((result) => {
      if (result.ok && result.data) setFfmpeg(result.data);
    });
    return bridge.subscribe((event) => {
      const payload = event.payload as Record<string, unknown>;
      if (event.type === "log" && payload.scope === "audio-engine") {
        setFfmpegMessage(String(payload.message ?? ""));
      } else if (event.type === "job_state" && payload.job === "audio-engine") {
        if (payload.status === "done" || payload.status === "error") {
          setFfmpegBusy(false);
          void bridge.get_ffmpeg_status().then((result) => {
            if (result.ok && result.data) setFfmpeg(result.data);
          });
        }
      }
    });
  }, [open, bridge]);

  const installFfmpeg = () => {
    setFfmpegBusy(true);
    setFfmpegMessage(t("settingsGeneral.downloadingAudioEngine"));
    void bridge.install_ffmpeg().then((result) => {
      if (!result.ok) {
        setFfmpegBusy(false);
        setFfmpegMessage(formatError(result, t("settingsGeneral.couldNotStartAudioEngine")));
      }
    });
  };

  const dirty = JSON.stringify(draft) !== JSON.stringify(config);
  const hasUnsaved = dirty || aiDirty || sttDirty;

  const applyConfig = (next: Config) => {
    onSaved(next);
    setDraft(next);
  };

  const saveSettings = async () => {
    setBusy("save");
    let workingDraft = draft;
    // AI section flush: staged profile edits + staged key first, so the
    // footer Save never drops them.
    const aiFlush = aiFlushRef.current;
    if (aiFlush) {
      const next = await aiFlush(workingDraft);
      if (!next) {
        setBusy(null);
        return;
      }
      workingDraft = next;
    }
    // Transcription flush: a staged STT key must never be silently dropped.
    let readiness: SttReadinessMap | undefined;
    let keySaved = false;
    const sttFlush = sttFlushRef.current;
    if (sttFlush) {
      const flushed = await sttFlush();
      if (flushed && "error" in flushed) {
        setBusy(null);
        return;
      }
      if (flushed) {
        readiness = flushed.readiness;
        keySaved = flushed.keySaved;
      }
    }
    const result = await bridge.save_settings(workingDraft);
    setBusy(null);
    if (result.ok && result.data) {
      const boot = await bridge.get_bootstrap();
      if (boot.ok && boot.data) {
        readiness = boot.data.stt_readiness ?? readiness;
      }
      // Reflect any backend normalization without resetting in-flight edits
      // (the open-gated seed effect above only fires on reopen).
      setDraft(result.data.config);
      onSaved(result.data.config, readiness);
      onToast(keySaved ? t("settingsModal.savedWithSttKey") : t("settingsModal.saved"));
    } else {
      onToast(formatError(result, t("settingsModal.couldNotSave")));
    }
  };

  return (
    <Modal open={open} onClose={onClose} labelledBy="settings-title">
      <div className="flex items-center justify-between border-b border-subtle px-5 py-3.5">
        <div>
          <h2 id="settings-title" className="font-display text-[20px] font-normal tracking-[-0.015em] text-ink">{t("settingsModal.title")}</h2>
          <p className="text-[12px] text-muted">{t("settingsModal.subtitle")}</p>
        </div>
        <IconButton label={t("settingsModal.closeSettings")} onClick={onClose}>
          <X className="h-4 w-4" />
        </IconButton>
      </div>

      <div className="flex min-h-0 flex-1">
        <nav aria-label={t("settingsModal.navSections")} className="w-[192px] shrink-0 border-r border-subtle bg-rail/60 p-2.5">
          {NAV.filter(
            ({ id }) =>
              id !== "transcription" ||
              !capabilities ||
              visibleSettingsSections(capabilities).transcription,
          ).map(({ id, labelKey, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-current={section === id ? "page" : undefined}
              onClick={() => onSectionChange(id)}
              className={`mb-0.5 flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[12px] font-medium transition-colors duration-150 ${
                section === id ? "bg-accent-soft text-accent-text" : "text-secondary hover:bg-hover hover:text-ink"
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              {t(labelKey)}
            </button>
          ))}
        </nav>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          <div className={section === "ai" ? "" : "hidden"}>
            <AiProviderSection
              capabilities={capabilities}
              presets={presets}
              config={config}
              draft={draft}
              setDraft={setDraft}
              onSaved={onSaved}
              onToast={onToast}
              flushRef={aiFlushRef}
              onDirtyChange={setAiDirty}
            />
          </div>
          <div className={section === "transcription" ? "" : "hidden"}>
            <TranscriptionSection
              capabilities={capabilities}
              config={config}
              draft={draft}
              setDraft={setDraft}
              ffmpegAvailable={Boolean(ffmpeg?.available)}
              ffmpeg={ffmpeg}
              ffmpegBusy={ffmpegBusy}
              installFfmpeg={installFfmpeg}
              archiveCount={archiveCount}
              onArchiveChanged={onArchiveChanged}
              sttKeyStatuses={sttKeyStatuses}
              onWhisperStatusChange={onWhisperStatusChange}
              onSaved={onSaved}
              onToast={onToast}
              sttFlushRef={sttFlushRef}
              onDirtyChange={setSttDirty}
            />
          </div>
          <div className={section === "presets" ? "" : "hidden"}>
            <PresetsSection
              presets={presets}
              onPresetsChanged={onPresetsChanged}
              onActivePresetChanged={onActivePresetChanged}
              onToast={onToast}
            />
          </div>
          <div className={section === "engine" ? "" : "hidden"}>
            <EngineAppearanceSection
              draft={draft}
              setDraft={setDraft}
              ffmpeg={ffmpeg}
              ffmpegMessage={ffmpegMessage}
              ffmpegBusy={ffmpegBusy}
              installFfmpeg={installFfmpeg}
              ytdlpVersion={ytdlpVersion}
              appVersion={appVersion}
              appUpdate={appUpdate}
              onAppUpdateChange={onAppUpdateChange}
              theme={theme}
              onThemeChange={onThemeChange}
              onToast={onToast}
              onUiLanguageChanged={(nextLang) => {
                // Functional updates only: keep every other in-flight draft
                // edit, and mirror the already-persisted language into App
                // config so reopening seeds the draft with the latest value
                // (never a stale ui_language that Save could write back).
                setDraft((current) => ({ ...current, ui_language: nextLang }));
                onSaved({ ...config, ui_language: nextLang });
              }}
            />
          </div>
          <div className={section === "exports" ? "" : "hidden"}>
            <ExportsSection
              draft={draft}
              setDraft={setDraft}
              applyConfig={applyConfig}
              onToast={onToast}
            />
          </div>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 border-t border-subtle px-5 py-3">
        <span className="text-[12px] text-muted">{hasUnsaved ? t("settingsModal.unsaved") : t("settingsModal.allSaved")}</span>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="ghost" onClick={onClose}>
            {t("common.close")}
          </Button>
          <Button
            variant={section === "ai" ? "secondary" : "primary"}
            size="sm"
            busy={busy === "save"}
            onClick={() => void saveSettings()}
          >
            {t("settingsModal.saveSettings")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
