import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import {
  Bot,
  BookOpen,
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
import { useI18n } from "../../lib/I18nContext";
import { normalizeUiLanguage } from "../../lib/i18n";
import type { AppUpdateResult, Config, FfmpegStatus } from "../../lib/types";
import { Badge, Button, Select, Toggle, inputClass } from "../../components/ui";

function ffmpegBadge(
  status: FfmpegStatus | null,
  labels: { checking: string; installed: string; systemPath: string; notInstalled: string },
) {
  if (!status) return <Badge>{labels.checking}</Badge>;
  if (status.source === "bundled_sidecar") return <Badge tone="success">{labels.installed}</Badge>;
  if (status.source === "system_path") return <Badge tone="accent">{labels.systemPath}</Badge>;
  return <Badge tone="warning">{labels.notInstalled}</Badge>;
}

type EngineAppearanceSectionProps = {
  draft: Config;
  setDraft: Dispatch<SetStateAction<Config>>;
  ffmpeg: FfmpegStatus | null;
  ffmpegMessage: string;
  ffmpegBusy: boolean;
  installFfmpeg: () => void;
  ytdlpVersion: string;
  appVersion?: string;
  appUpdate?: AppUpdateResult | null;
  onAppUpdateChange?: (result: AppUpdateResult) => void;
  theme: "dark" | "light";
  onThemeChange: (theme: "dark" | "light") => void;
  onToast: (message: string) => void;
  onUiLanguageChanged?: (lang: "en" | "id") => void;
};

export function EngineAppearanceSection({
  draft,
  setDraft,
  ffmpeg,
  ffmpegMessage,
  ffmpegBusy,
  installFfmpeg,
  ytdlpVersion,
  appVersion = "",
  appUpdate = null,
  onAppUpdateChange,
  theme,
  onThemeChange,
  onToast,
  onUiLanguageChanged,
}: EngineAppearanceSectionProps) {
  const bridge = getBridge();
  const { setLang, t, formatError } = useI18n();
  // Language applies immediately (persisted via set_ui_language, like theme):
  // footer Save re-saves the same draft value, Cancel discards other draft
  // edits but never rolls the language back. The draft mirrors the persisted
  // value so a later Save can never overwrite it with a stale one.
  const changeUiLanguage = async (next: string) => {
    const normalized = normalizeUiLanguage(next);
    const previous = draft.ui_language;
    setDraft((current) => ({ ...current, ui_language: normalized }));
    try {
      const persisted = await setLang(normalized);
      onUiLanguageChanged?.(persisted);
    } catch (error) {
      setDraft((current) => ({ ...current, ui_language: previous }));
      onToast(formatError(error as { error?: string; error_code?: string }));
    }
  };
  const [updateStatus, setUpdateStatus] = useState<string | null>(null);
  const [appUpdateResult, setAppUpdateResult] = useState<AppUpdateResult | null>(appUpdate);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setAppUpdateResult(appUpdate);
  }, [appUpdate?.checked_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const checkAppUpdate = async () => {
    setBusy("app-update");
    const result = await bridge.check_app_update(true);
    setBusy(null);
    if (result.ok && result.data) {
      setAppUpdateResult(result.data);
      onAppUpdateChange?.(result.data);
    } else {
      setAppUpdateResult({
        status: "error",
        current_version: appVersion,
        latest_version: "",
        release_url: "",
        release_notes_excerpt: "",
        published_at: "",
        checked_at: new Date().toISOString(),
        message: formatError(result, t("settingsGeneral.couldNotCheckUpdates")),
      });
    }
  };

  const openAppRelease = async () => {
    const url = appUpdateResult?.release_url;
    if (!url) return;
    const result = await bridge.open_external_url(url);
    if (!result.ok) onToast(formatError(result, t("settingsGeneral.couldNotOpenRelease")));
  };

  const updateEngine = async () => {
    setBusy("update");
    const result = await bridge.update_ytdlp();
    setBusy(null);
    setUpdateStatus(
      result.ok
        ? t("settingsGeneral.updateRequested")
        : formatError(result, t("settingsGeneral.updateFailed")),
    );
  };

  const openUserGuide = async () => {
    const result = await bridge.open_user_guide(
      draft.ui_language === "id" ? "id" : "en",
    );
    if (!result.ok) {
      onToast(formatError(result, t("settingsGeneral.couldNotOpenUserGuide")));
    }
  };

  return (
              <div className="space-y-4">
                <div>
                  <h3 className="text-[14px] font-semibold text-ink">{t("settingsGeneral.title")}</h3>
                  <p className="mt-1 text-[12px] text-muted">{t("settingsGeneral.subtitle")}</p>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">
                        {t("settingsGeneral.ytdlpVersion")}
                      </div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">{ytdlpVersion}</div>
                    </div>
                    {bridge.capabilities.can_download_media ? (
                      <Button size="sm" busy={busy === "update"} icon={<RefreshCw className="h-3.5 w-3.5" />} onClick={updateEngine}>
                        {t("settingsGeneral.checkAndUpdate")}
                      </Button>
                    ) : null}
                  </div>
                  {updateStatus ? <div className="mt-2 text-[12px] text-muted">{updateStatus}</div> : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="text-[12px] font-medium text-secondary">
                          {t("settingsGeneral.audioEngine")}
                        </div>
                        {ffmpegBadge(ffmpeg, {
                          checking: t("settingsGeneral.checking"),
                          installed: t("settingsGeneral.installed"),
                          systemPath: t("settingsGeneral.systemPath"),
                          notInstalled: t("settingsGeneral.notInstalled"),
                        })}
                      </div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        {ffmpeg
                          ? ffmpeg.available
                            ? `ffmpeg ${ffmpeg.version || "unknown"}`
                            : t("settingsGeneral.ffmpegNotFound")
                          : t("settingsGeneral.checking")}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        {ffmpeg?.available ? ffmpeg.path : t("settingsGeneral.ffmpegSidecar")}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      busy={ffmpegBusy}
                      disabled={ffmpeg ? !ffmpeg.can_install : false}
                      icon={<Download className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void installFfmpeg()}
                    >
                      {ffmpeg?.available
                        ? t("settingsGeneral.reinstall")
                        : t("settingsGeneral.downloadAudioEngine")}
                    </Button>
                  </div>
                  {ffmpegMessage ? (
                    <div role="status" aria-live="polite" className="mt-2 text-[12px] text-muted">
                      {ffmpegMessage}
                    </div>
                  ) : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">
                        {t("settingsGeneral.appUpdates")}
                      </div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        YTTranscript v{appVersion || "…"}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        {t("settingsGeneral.appUpdatesHint")}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      busy={busy === "app-update"}
                      icon={<RefreshCw className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void checkAppUpdate()}
                    >
                      {t("settingsGeneral.checkForUpdates")}
                    </Button>
                  </div>
                  <div className="mt-3">
                    <Toggle
                      checked={draft.app_update_check_on_startup}
                      onChange={(value) =>
                        setDraft((current) => ({ ...current, app_update_check_on_startup: value }))
                      }
                      label={t("settingsGeneral.checkOnStartup")}
                      hint={t("settingsGeneral.checkOnStartupHint")}
                    />
                  </div>
                  {appUpdateResult ? (
                    <div role="status" aria-live="polite" className="mt-3 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {appUpdateResult.status === "update_available" ? (
                          <Badge tone="accent">
                            {t("settingsGeneral.updateAvailableBadge", {
                              version: appUpdateResult.latest_version,
                            })}
                          </Badge>
                        ) : appUpdateResult.status === "up_to_date" ? (
                          <Badge tone="success">{t("settingsGeneral.upToDate")}</Badge>
                        ) : (
                          <Badge tone="warning">{t("settingsGeneral.checkFailed")}</Badge>
                        )}
                        <span className="text-[12px] text-muted">{appUpdateResult.message}</span>
                      </div>
                      {appUpdateResult.release_notes_excerpt ? (
                        <p className="line-clamp-3 text-[12px] leading-relaxed text-secondary">
                          {appUpdateResult.release_notes_excerpt}
                        </p>
                      ) : null}
                      {appUpdateResult.status === "update_available" && appUpdateResult.release_url ? (
                        <Button size="sm" variant="ghost" className="border border-subtle" onClick={() => void openAppRelease()}>
                          {t("settingsGeneral.viewGithubRelease")}
                        </Button>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-2 text-[12px] text-muted">{t("settingsGeneral.notCheckedYet")}</p>
                  )}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="mb-2 text-[12px] font-medium text-secondary">
                    {t("settingsGeneral.uiLanguage")}
                  </div>
                  <Select
                    aria-label={t("settingsGeneral.uiLanguage")}
                    value={draft.ui_language}
                    onChange={(value) => void changeUiLanguage(value)}
                    options={[
                      { value: "en", label: t("settingsGeneral.uiLanguageEnglish") },
                      { value: "id", label: t("settingsGeneral.uiLanguageIndonesian") },
                    ]}
                  />
                  <p className="mt-2 text-[11px] leading-relaxed text-muted">
                    {t("settingsGeneral.uiLanguageHint")}
                  </p>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="mb-2 text-[12px] font-medium text-secondary">
                    {t("settingsGeneral.theme")}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => onThemeChange("dark")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "dark" ? "border-accent/40 bg-accent-soft text-accent-text" : "border-subtle text-secondary"
                      }`}
                    >
                      <Moon className="h-3.5 w-3.5" /> {t("settingsGeneral.dark")}
                    </button>
                    <button
                      onClick={() => onThemeChange("light")}
                      className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-[12px] ${
                        theme === "light" ? "border-accent/40 bg-accent-soft text-accent-text" : "border-subtle text-secondary"
                      }`}
                    >
                      <Sun className="h-3.5 w-3.5" /> {t("settingsGeneral.light")}
                    </button>
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-[12px] font-medium text-secondary">
                        {t("settingsGeneral.userGuide")}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        {t("settingsGeneral.userGuideHint")}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      icon={<BookOpen className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void openUserGuide()}
                    >
                      {t("settingsGeneral.openUserGuide")}
                    </Button>
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-input px-3 py-2.5 text-[12px] leading-relaxed text-muted">
                  {t("settingsGeneral.portableNoteStart")}{" "}
                  <span className="font-mono text-ink">data/webview</span>{" "}
                  {t("settingsGeneral.portableNoteMid")}{" "}
                  <span className="font-mono text-ink">error.log</span>{" "}
                  {t("settingsGeneral.portableNoteEnd")}
                </div>
              </div>
  );
}
