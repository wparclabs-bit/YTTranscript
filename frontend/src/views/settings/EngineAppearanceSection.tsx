import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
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
import type { AppUpdateResult, Config, FfmpegStatus } from "../../lib/types";
import { Badge, Button, Toggle, inputClass } from "../../components/ui";

function ffmpegBadge(status: FfmpegStatus | null) {
  if (!status) return <Badge>Checking…</Badge>;
  if (status.source === "bundled_sidecar") return <Badge tone="success">Installed</Badge>;
  if (status.source === "system_path") return <Badge tone="accent">System PATH</Badge>;
  return <Badge tone="warning">Not Installed</Badge>;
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
}: EngineAppearanceSectionProps) {
  const bridge = getBridge();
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
        message: result.error ?? "Could not check for updates",
      });
    }
  };

  const openAppRelease = async () => {
    const url = appUpdateResult?.release_url;
    if (!url) return;
    const result = await bridge.open_external_url(url);
    if (!result.ok) onToast(result.error ?? "Could not open the release page");
  };

  const updateEngine = async () => {
    setBusy("update");
    const result = await bridge.update_ytdlp();
    setBusy(null);
    setUpdateStatus(result.ok ? "Update requested — watch the live pipeline." : result.error ?? "Update failed");
  };

  return (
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
                  {updateStatus ? <div className="mt-2 text-[12px] text-muted">{updateStatus}</div> : null}
                </div>
                <div className="rounded-lg border border-subtle bg-input p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <div className="text-[12px] font-medium text-secondary">Audio Engine (ffmpeg)</div>
                        {ffmpegBadge(ffmpeg)}
                      </div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        {ffmpeg
                          ? ffmpeg.available
                            ? `ffmpeg ${ffmpeg.version || "unknown"}`
                            : "ffmpeg not found"
                          : "Checking…"}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        {ffmpeg?.available
                          ? ffmpeg.path
                          : "On-demand sidecar for meeting and local media transcription. Installs into bin/ and is never bundled in the portable ZIP."}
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
                      {ffmpeg?.available ? "Reinstall" : "Download Audio Engine"}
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
                      <div className="text-[12px] font-medium text-secondary">App Updates</div>
                      <div className="mt-0.5 font-mono text-[13px] text-ink tabular-nums">
                        YTTranscript v{appVersion || "…"}
                      </div>
                      <p className="mt-1 max-w-[430px] text-[11px] leading-relaxed text-muted">
                        Checks GitHub Releases for a newer version. Nothing is downloaded or
                        installed automatically — the release page opens in your browser.
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="shrink-0 whitespace-nowrap"
                      busy={busy === "app-update"}
                      icon={<RefreshCw className="h-3.5 w-3.5 shrink-0" />}
                      onClick={() => void checkAppUpdate()}
                    >
                      Check for Updates
                    </Button>
                  </div>
                  <div className="mt-3">
                    <Toggle
                      checked={draft.app_update_check_on_startup}
                      onChange={(value) =>
                        setDraft((current) => ({ ...current, app_update_check_on_startup: value }))
                      }
                      label="Check for updates on startup"
                      hint="Silent when offline; dismissing a version hides its banner until a newer one ships."
                    />
                  </div>
                  {appUpdateResult ? (
                    <div role="status" aria-live="polite" className="mt-3 space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {appUpdateResult.status === "update_available" ? (
                          <Badge tone="accent">Update available: v{appUpdateResult.latest_version}</Badge>
                        ) : appUpdateResult.status === "up_to_date" ? (
                          <Badge tone="success">Up to date</Badge>
                        ) : (
                          <Badge tone="warning">Check failed</Badge>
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
                          View GitHub release
                        </Button>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-2 text-[12px] text-muted">Not checked yet this session.</p>
                  )}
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
                <div className="rounded-lg border border-subtle bg-input px-3 py-2.5 text-[12px] leading-relaxed text-muted">
                  WebView2 profile and cache live in <span className="font-mono text-ink">data/webview</span> beside the executable.
                  Config, prompts, archive, output and <span className="font-mono text-ink">error.log</span> never touch
                  %APPDATA%, LocalAppData, ProgramData or the registry.
                </div>
              </div>
  );
}
