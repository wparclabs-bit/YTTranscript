import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, FolderOpen, Sparkles, X } from "lucide-react";
import { Rail } from "./components/Rail";
import { Button, IconButton, Toast } from "./components/ui";
import { TokenUsagePill } from "./components/TokenUsagePill";
import { getBridge } from "./lib/bridge";
import { getMetaDemoSourceIds } from "./lib/auditParams";
import { useI18n } from "./lib/I18nContext";
import { mergeBootstrapStatus } from "./lib/bootstrapStatus";
import { fallbackView } from "./lib/capabilities";
import { normalizeCapabilities } from "./lib/platformCapabilities";
import { resolveSelectionAfterLibraryChange } from "./lib/libraryState";
import { getMetaSummaryStrings } from "./lib/metaSummaryI18n";
import {
  META_MIN_SELECTION,
  countEligibleMetaSources,
  getBatchMetaCandidateIds,
  pruneMetaSelection,
  toggleMetaSelection,
} from "./lib/metaSummaryState";
import {
  TOAST_DURATION_MS,
  completionPrimaryAction,
  latestCompletionItem,
} from "./lib/navigationState";
import type {
  AppUpdateResult,
  Bootstrap,
  PlatformCapabilities,
  JobState,
  LibraryItem,
  LogEvent,
  MeetingsTab,
  RecorderStatus,
  SettingsSection,
  SttReadinessMap,
  ViewId,
} from "./lib/types";
import { NewBatch } from "./views/NewBatch";
import { LivePipeline } from "./views/LivePipeline";
import { DocumentStudio } from "./views/DocumentStudio";
import { ManualSummarize } from "./views/ManualSummarize";
import { Watchlist } from "./views/Watchlist";
import { SettingsModal } from "./views/SettingsModal";
import { MeetingsMedia } from "./views/MeetingsMedia";
import { MetaSummaryModal } from "./components/MetaSummaryModal";

type Theme = "dark" | "light";

const initialParams = new URLSearchParams(window.location.search);
const initialView = (initialParams.get("view") as ViewId) || "batch";
const initialTheme: Theme =
  initialParams.get("theme") === "light"
    ? "light"
    : initialParams.get("theme") === "dark"
      ? "dark"
      : (localStorage.getItem("yt-theme") as Theme) || "dark";
const initialSettings = (initialParams.get("settings") as SettingsSection | null) || null;
const initialLogs = initialParams.get("logs") === "1";

function normalizeVersion(value: string | null | undefined): string {
  return (value ?? "").trim().replace(/^v/i, "");
}

export default function App() {
  const bridge = getBridge();
  const { lang, syncFromConfig, t, formatError } = useI18n();
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null);
  // M1.4: capabilities default to the bridge's synchronous desktop set so
  // first paint never flickers; bootstrap's Python mirror refines it.
  const [capabilities, setCapabilities] = useState<PlatformCapabilities>(
    () => bridge.capabilities,
  );
  const [library, setLibrary] = useState<LibraryItem[]>([]);
  const [channels, setChannels] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [channel, setChannel] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [view, setView] = useState<ViewId>(initialView);
  const [job, setJob] = useState<JobState | null>(null);
  const [logs, setLogs] = useState<LogEvent[]>([]);
  const [logsExpanded, setLogsExpanded] = useState(initialLogs);
  const [unread, setUnread] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [metaSelectMode, setMetaSelectMode] = useState(false);
  const [metaSelectedIds, setMetaSelectedIds] = useState<string[]>([]);
  const [metaModalOpen, setMetaModalOpen] = useState(false);
  const [metaModalItemIds, setMetaModalItemIds] = useState<string[]>([]);
  const [completionDismissed, setCompletionDismissed] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(Boolean(initialSettings));
  const [settingsSection, setSettingsSection] = useState<SettingsSection>(
    initialSettings ?? "ai",
  );
  const [urls, setUrls] = useState("");
  const [detected, setDetected] = useState(0);
  const [autoSummarize, setAutoSummarize] = useState(false);
  const [presetId, setPresetId] = useState("exhaustive");
  const [exportPdf, setExportPdf] = useState(true);
  const [thumbnails, setThumbnails] = useState<Record<string, string | null>>({});
  const [appUpdate, setAppUpdate] = useState<AppUpdateResult | null>(null);
  const [locallyDismissedUpdate, setLocallyDismissedUpdate] = useState("");
  const [watchlistNewCount, setWatchlistNewCount] = useState(0);
  const [meetingsTab, setMeetingsTab] = useState<MeetingsTab>("import");
  const [recorderStatus, setRecorderStatus] = useState<RecorderStatus | null>(null);
  const [recoverableCount, setRecoverableCount] = useState(0);

  const toastTimer = useRef<number | undefined>(undefined);
  const queryRef = useRef(query);
  const channelRef = useRef(channel);
  const logsExpandedRef = useRef(logsExpanded);
  const bootstrapped = useRef(false);
  const appUpdateChecked = useRef(false);
  const pendingThumbs = useRef<Set<string>>(new Set());
  const demoStarted = useRef(false);
  const probeSent = useRef(false);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("yt-theme", theme);
  }, [theme]);

  // Backend config is authoritative for ui_language once loaded; the
  // localStorage value is only an optimistic first-paint hint.
  const configUiLanguage = bootstrap?.config.ui_language;
  useEffect(() => {
    if (configUiLanguage) syncFromConfig(configUiLanguage);
  }, [configUiLanguage, syncFromConfig]);

  // M1.4: if capabilities make the active view unavailable, fall back to
  // New Batch instead of stranding the user on a hidden surface.
  useEffect(() => {
    const fallback = fallbackView(view, capabilities);
    if (fallback !== view) setView(fallback);
  }, [view, capabilities]);

  useEffect(() => {
    queryRef.current = query;
  }, [query]);
  useEffect(() => {
    channelRef.current = channel;
  }, [channel]);
  useEffect(() => {
    logsExpandedRef.current = logsExpanded;
    if (logsExpanded) setUnread(0);
  }, [logsExpanded]);

  const notify = useCallback((message: string) => {
    setToast(message);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), TOAST_DURATION_MS);
  }, []);

  const loadLibrary = useCallback(
    async (preferredId?: string) => {
      const result = await bridge.get_library(queryRef.current, channelRef.current);
      if (!result.ok || !result.data) return;
      setLibrary(result.data.items);
      setChannels(result.data.channels);
      setSelectedId((current) =>
        resolveSelectionAfterLibraryChange(result.data?.items ?? [], current, preferredId),
      );
    },
    [bridge],
  );

  // Keep the meta multi-selection valid across library refreshes/deletes.
  useEffect(() => {
    setMetaSelectedIds((current) => pruneMetaSelection(current, library));
  }, [library]);

  const eligibleMetaCount = countEligibleMetaSources(library);

  // A library that drops below 2 sources must leave select mode cleanly.
  useEffect(() => {
    if (metaSelectMode && eligibleMetaCount < META_MIN_SELECTION) {
      setMetaSelectMode(false);
      setMetaSelectedIds([]);
    }
  }, [eligibleMetaCount, metaSelectMode]);

  // A finished meta-summary becomes the preferred selection after refresh,
  // also when the modal was closed while the job was running.
  useEffect(() => {
    if (job?.job === "meta_summary" && job.status === "done" && job.result_item_id) {
      void loadLibrary(job.result_item_id);
    }
  }, [job, loadLibrary]);

  const openMetaSummary = (ids: string[]) => {
    const clean = pruneMetaSelection(ids, library);
    setMetaSelectedIds(clean);
    setMetaModalItemIds(clean);
    setMetaModalOpen(true);
  };

  useEffect(() => {
    let cancelled = false;
    setBootstrapError(null);
    Promise.all([bridge.get_bootstrap(), bridge.get_library()]).then(([boot, lib]) => {
      if (cancelled) return;
      if (!boot.ok || !boot.data) {
        setBootstrapError(formatError(boot, t("app.couldNotLoadWorkspaceFallback")));
        return;
      }
      if (boot.ok && boot.data) {
        setBootstrap(boot.data);
        if (boot.data.platform_capabilities) {
          setCapabilities(normalizeCapabilities(boot.data.platform_capabilities));
        }
        setRecorderStatus(boot.data.recorder_status ?? null);
        setRecoverableCount(boot.data.recoverable_sessions?.length ?? 0);
        setWatchlistNewCount(
          boot.data.watchlist_new_count ??
            (boot.data.watchlist ?? []).reduce((sum, item) => sum + item.new_videos.length, 0),
        );
        if (!bootstrapped.current) {
          setAutoSummarize(boot.data.config.ai_auto_summarize);
          setPresetId(boot.data.config.ai_selected_preset);
          setExportPdf(boot.data.config.ai_export_pdf);
          bootstrapped.current = true;
        }
        // Fire-and-forget startup update check (ADR 0010): never blocks
        // rendering, silent on offline/error results.
        if (boot.data.config.app_update_check_on_startup && !appUpdateChecked.current) {
          appUpdateChecked.current = true;
          void bridge.check_app_update(false).then((result) => {
            if (result.ok && result.data) setAppUpdate(result.data);
          });
        }
      }
      if (lib.ok && lib.data) {
        setLibrary(lib.data.items);
        setChannels(lib.data.channels);
        setSelectedId(lib.data.items[0]?.id ?? null);
      }
    }).catch((error: unknown) => {
      if (!cancelled) {
        setBootstrapError(
          error instanceof Error ? error.message : t("app.couldNotLoadWorkspaceFallback"),
        );
      }
    });
    return () => {
      cancelled = true;
    };
  }, [bridge, bootstrapAttempt]);

  useEffect(() => {
    const unsubscribe = bridge.subscribe((event) => {
      if (event.type === "job_state") {
        const state = event.payload as unknown as JobState;
        setJob(state);
        if (
          state.job === "whisper-local"
          && ["done", "error", "cancelled"].includes(state.status)
        ) {
          // Local install/download finished: refresh the shared snapshot so
          // Meetings & Media readiness is accurate without a reload.
          void bridge.get_bootstrap().then((boot) => {
            if (!boot.ok || !boot.data) return;
            const fresh = boot.data;
            setBootstrap((current) =>
              current ? mergeBootstrapStatus(current, fresh) : fresh,
            );
          });
        }
      } else if (event.type === "log") {
        const payload = event.payload as unknown as LogEvent;
        setLogs((current) => [...current, payload].slice(-600));
        if (!logsExpandedRef.current) setUnread((value) => value + 1);
      } else if (event.type === "recorder_state") {
        const payload = event.payload as unknown as RecorderStatus;
        setRecorderStatus(payload);
        if (!["recording", "paused", "testing"].includes(payload.state)) {
          // Transitions out of a live session are the only place the recovery
          // banner can change; never scan the disk on the 1 Hz heartbeat.
          void bridge.get_recorder_status().then((result) => {
            if (result.ok && result.data) {
              setRecorderStatus(result.data);
              setRecoverableCount(result.data.recoverable_sessions.length);
            }
          });
        }
      } else if (event.type === "recorder_level") {
        // Meter events stay inside LiveRecorderPanel. Routing them through App
        // state would re-render the whole workspace at ~7 Hz.
      } else if (event.type === "library_updated") {
        void loadLibrary();
      } else if (event.type === "watchlist_updated") {
        void bridge.list_watchlist().then((result) => {
          if (result.ok && result.data) setWatchlistNewCount(result.data.new_count);
        });
      }
    });
    return unsubscribe;
  }, [bridge, loadLibrary]);

  useEffect(() => {
    if (job && ["running", "paused", "cancelling"].includes(job.status)) {
      setCompletionDismissed(false);
    }
  }, [job]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      bridge.inspect_urls(urls).then((result) => {
        if (result.ok && result.data) setDetected(result.data.detected_count);
      });
    }, 160);
    return () => window.clearTimeout(timer);
  }, [bridge, urls]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadLibrary();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [loadLibrary, query, channel]);

  const requestThumbnail = useCallback(
    (path: string) => {
      if (path in thumbnails || pendingThumbs.current.has(path)) return;
      pendingThumbs.current.add(path);
      bridge.get_thumbnail_data_url(path).then((result) => {
        const dataUrl = result.ok ? result.data?.data_url ?? null : null;
        setThumbnails((current) => ({ ...current, [path]: dataUrl }));
        pendingThumbs.current.delete(path);
      });
    },
    [bridge, thumbnails],
  );

  // Dev-mock demo hooks used by the visual audit (?demo=job / ?demo=summary).
  useEffect(() => {
    if (demoStarted.current || bridge.mode !== "mock" || !bootstrap) return;
    const demo = initialParams.get("demo");
    if (!demo) return;
    if (demo === "meta") {
      const ids = getMetaDemoSourceIds(library);
      if (ids.length < META_MIN_SELECTION) return;
      demoStarted.current = true;
      setMetaSelectMode(true);
      setMetaSelectedIds(ids);
      setMetaModalItemIds(ids);
      setMetaModalOpen(true);
      return;
    }
    demoStarted.current = true;
    const sample =
      "https://www.youtube.com/watch?v=incoterms01\nhttps://youtu.be/resilient01";
    if (demo === "job" || demo === "summary") {
      void bridge.start_download_batch(sample, {
        ai_auto_summarize: true,
        ai_selected_preset: "exhaustive",
        ai_export_pdf: true,
      });
      setView("pipeline");
    } else if (demo === "logs") {
      setLogsExpanded(true);
    } else if (demo === "watchlist") {
      setView("watchlist");
    } else if (demo === "meetings") {
      setView("meetings");
    } else if (demo === "recorder") {
      setMeetingsTab("live");
      setView("meetings");
    } else if (demo === "meetingdoc") {
      setSelectedId("path-weekly-sync");
      setView("document");
    } else if (demo === "engine") {
      setSettingsSection("engine");
      setSettingsOpen(true);
    } else if (demo === "stt" || demo === "settings") {
      setSettingsSection("transcription");
      setSettingsOpen(true);
    }
  }, [bootstrap, bridge, library]);

  useEffect(() => {
    if (!bootstrap) return;
    const probe = {
      mode: bridge.mode,
      ready: Boolean(window.pywebview?.api),
      version: bootstrap.version,
      ytdlp: bootstrap.ytdlp_version,
      presets: bootstrap.presets.length,
      library: library.length,
      configKeys: Object.keys(bootstrap.config).length,
      errors: window.__ytStudioErrors ?? [],
    };
    window.__ytStudioProbe = probe;
    if (!probeSent.current) {
      probeSent.current = true;
      void bridge.report_probe(probe);
    }
  }, [bootstrap, library.length, bridge]);

  const selectedItem = library.find((item) => item.id === selectedId) ?? null;

  const completedJob =
    job && job.job !== "update" && job.status === "done" &&
    (Boolean(job.result_dir) || (job.counts?.success ?? 0) > 0)
      ? job
      : null;
  const showCompletionBanner = Boolean(
    completedJob && view !== "pipeline" && !completionDismissed,
  );
  const completedDocument = completedJob
    ? latestCompletionItem(library, completedJob)
    : null;
  const completionAction = completionPrimaryAction(Boolean(completedDocument));
  const metaStrings = getMetaSummaryStrings(lang);
  const batchMetaCandidates =
    completedJob && (completedJob.job === "download" || completedJob.job === "summary")
      ? getBatchMetaCandidateIds(completedJob, library)
      : [];

  const dismissedUpdateVersion =
    locallyDismissedUpdate || normalizeVersion(bootstrap?.config.app_update_dismissed_version);
  const showUpdatePill = Boolean(
    appUpdate?.status === "update_available" &&
      normalizeVersion(appUpdate.latest_version) &&
      normalizeVersion(appUpdate.latest_version) !== dismissedUpdateVersion,
  );

  const openAppRelease = async () => {
    const url = appUpdate?.release_url;
    if (!url) return;
    const result = await bridge.open_external_url(url);
    if (!result.ok) notify(formatError(result, t("app.couldNotOpenRelease")));
  };

  const dismissAppUpdate = async () => {
    const version = appUpdate?.latest_version ?? "";
    if (!version) return;
    setLocallyDismissedUpdate(normalizeVersion(version));
    const result = await bridge.dismiss_app_update(version);
    if (result.ok && result.data) {
      setBootstrap((current) =>
        current ? { ...current, config: result.data?.config ?? current.config } : current,
      );
    } else {
      notify(formatError(result, t("app.couldNotDismissUpdate")));
    }
  };

  const openResultFolder = async (path?: string) => {
    const result = await bridge.open_result_folder(path);
    if (!result.ok) notify(formatError(result, t("app.couldNotOpenFolder")));
  };

  const openCompletedDocument = () => {
    if (!completedDocument) return;
    setSelectedId(completedDocument.id);
    setView("document");
  };

  const startBatch = async () => {
    const result = await bridge.start_download_batch(urls, {
      ai_auto_summarize: autoSummarize,
      ai_selected_preset: presetId,
      ai_export_pdf: exportPdf,
    });
    if (result.ok) {
      setLogs([]);
      setView("pipeline");
    } else {
      notify(formatError(result, t("app.couldNotStartBatch")));
    }
  };

  const togglePause = async () => {
    await bridge.toggle_pause_download();
  };

  const cancelJob = async () => {
    await bridge.cancel_active_job();
  };

  const copyLogs = async () => {
    const text = logs
      .map((log) => `${new Date(log.ts * 1000).toISOString()} ${log.level} ${log.scope} ${log.message}`)
      .join("\n");
    try {
      await navigator.clipboard.writeText(text);
      notify(t("app.logCopied"));
    } catch {
      notify(t("app.logCopyFailed"));
    }
  };

  if (!bootstrap) {
    return (
      <div className="flex h-full items-center justify-center bg-app px-6 text-[13px] text-muted">
        {bootstrapError ? (
          <div role="alert" className="panel-enter w-full max-w-[420px] rounded-xl border border-danger/30 bg-danger/10 px-5 py-4 text-center">
            <div className="text-[13px] font-semibold text-danger">
              {t("app.couldNotLoadWorkspace")}
            </div>
            <p className="mt-1 text-[12px] leading-relaxed text-secondary">
              {bootstrapError}
            </p>
            <Button
              variant="primary"
              size="sm"
              className="mt-3"
              onClick={() => setBootstrapAttempt((value) => value + 1)}
            >
              {t("common.retry")}
            </Button>
          </div>
        ) : (
          t("app.loadingWorkspace")
        )}
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-app text-ink">
      <Rail
        capabilities={capabilities}
        bootstrap={bootstrap}
        library={library}
        channels={channels}
        selectedId={selectedId}
        view={view}
        meetingsTab={meetingsTab}
        job={job}
        query={query}
        channel={channel}
        theme={theme}
        collapsed={railCollapsed}
        thumbnails={thumbnails}
        appUpdateVersion={showUpdatePill ? appUpdate?.latest_version : null}
        watchlistNewCount={watchlistNewCount}
        recorderStatus={recorderStatus}
        recoverableCount={recoverableCount}
        onToggleCollapsed={() => setRailCollapsed((value) => !value)}
        onLiveRecorder={() => {
          setMeetingsTab("live");
          setView("meetings");
        }}
        onImportMedia={() => {
          setMeetingsTab("import");
          setView("meetings");
        }}
        onWatchlist={() => setView("watchlist")}
        onOpenAppUpdate={() => {
          setSettingsSection("engine");
          setSettingsOpen(true);
        }}
        onSelect={(item) => {
          setSelectedId(item.id);
          setView("document");
        }}
        onNewBatch={() => setView("batch")}
        onManual={() => setView("manual")}
        onOpenPipeline={() => setView("pipeline")}
        onQueryChange={setQuery}
        onChannelChange={setChannel}
        onToggleTheme={() => setTheme((current) => (current === "dark" ? "light" : "dark"))}
        onOpenOutput={() => bridge.open_output_folder()}
        onThumbnailRequest={requestThumbnail}
        onToast={notify}
        onOpenSettings={() => {
          setSettingsSection("ai");
          setSettingsOpen(true);
        }}
        metaSelectMode={metaSelectMode}
        metaSelectedIds={metaSelectedIds}
        onToggleMetaSelectMode={() => {
          if (metaSelectMode) setMetaSelectedIds([]);
          setMetaSelectMode((value) => !value);
        }}
        onToggleMetaItem={(item) =>
          setMetaSelectedIds((current) => toggleMetaSelection(current, item))
        }
        onClearMetaSelection={() => setMetaSelectedIds([])}
        onSynthesizeMeta={() => openMetaSummary(metaSelectedIds)}
        onOpenMetaSelect={() => {
          setRailCollapsed(false);
          setMetaSelectMode(true);
        }}
        onUiLanguageChanged={(nextLang) =>
          setBootstrap((current) =>
            current ? { ...current, config: { ...current.config, ui_language: nextLang } } : current,
          )
        }
      />

      <main className="min-w-0 flex-1 overflow-hidden">
        <div key={view} className="panel-enter h-full min-w-0">
        {view === "document" ? (
          <DocumentStudio
            item={selectedItem}
            presets={bootstrap.presets}
            theme={theme}
            job={job}
            onJobStarted={() => {
              setLogs([]);
              setView("pipeline");
            }}
            onLibraryChanged={loadLibrary}
            onToast={notify}
          />
        ) : (
          <div className="h-full overflow-y-auto">
            {view === "batch" ? (
              <NewBatch
                urls={urls}
                onUrlsChange={setUrls}
                detected={detected}
                config={bootstrap.config}
                presets={bootstrap.presets}
                autoSummarize={autoSummarize}
                presetId={presetId}
                exportPdf={exportPdf}
                busy={Boolean(job && ["running", "paused", "cancelling"].includes(job.status))}
                onAutoSummarize={setAutoSummarize}
                onPreset={setPresetId}
                onExportPdf={setExportPdf}
                onPaste={async () => {
                  let text = "";
                  try {
                    text = await navigator.clipboard.readText();
                  } catch {
                    const fallback = await bridge.read_clipboard();
                    if (fallback.ok && fallback.data?.text) text = fallback.data.text;
                  }
                  if (!text.trim()) {
                    notify(t("app.clipboardEmpty"));
                    return;
                  }
                  setUrls((current) => (current ? `${current}\n${text}` : text));
                }}
                onClear={() => setUrls("")}
                onStart={startBatch}
                onConfigure={() => {
                  setSettingsSection("transcription");
                  setSettingsOpen(true);
                }}
                onConfigChanged={(config) =>
                  setBootstrap((current) => (current ? { ...current, config } : current))
                }
                onOpenAiSettings={() => {
                  setSettingsSection("ai");
                  setSettingsOpen(true);
                }}
              />
            ) : null}
            {view === "pipeline" ? (
              <LivePipeline
                capabilities={capabilities}
                job={job}
                logs={logs}
                logsExpanded={logsExpanded}
                unread={unread}
                onToggleLogs={() => setLogsExpanded((value) => !value)}
                onTogglePause={togglePause}
                onCancel={cancelJob}
                onCopyLogs={copyLogs}
                onClearLogs={() => setLogs([])}
                onNewBatch={() => setView("batch")}
                onOpenResult={openResultFolder}
              />
            ) : null}
            {view === "watchlist" ? (
              <Watchlist
                config={bootstrap.config}
                jobActive={Boolean(job && ["running", "paused", "cancelling"].includes(job.status))}
                onJobStarted={() => {
                  setLogs([]);
                  setView("pipeline");
                }}
                onWatchlistChanged={setWatchlistNewCount}
                onToast={notify}
              />
            ) : null}
            {view === "meetings" ? (
              <MeetingsMedia
                bootstrap={bootstrap}
                job={job}
                tab={meetingsTab}
                onTabChange={setMeetingsTab}
                recorderStatus={recorderStatus}
                onRecorderStatus={setRecorderStatus}
                onRecoverableChange={setRecoverableCount}
                onJobStarted={() => {
                  setLogs([]);
                  setView("pipeline");
                }}
                onOpenSettings={(section) => {
                  setSettingsSection(section);
                  setSettingsOpen(true);
                }}
                onToast={notify}
              />
            ) : null}
            {view === "manual" ? (
              <ManualSummarize
                presets={bootstrap.presets}
                config={bootstrap.config}
                onConfigChanged={(config) =>
                  setBootstrap((current) => (current ? { ...current, config } : current))
                }
                onOpenAiSettings={() => {
                  setSettingsSection("ai");
                  setSettingsOpen(true);
                }}
                onPresetsChanged={(presets) => setBootstrap((current) => (current ? { ...current, presets } : current))}
                onJobStarted={() => {
                  setLogs([]);
                  setView("pipeline");
                }}
                onToast={notify}
              />
            ) : null}
          </div>
        )}
        </div>
      </main>

      <SettingsModal
        capabilities={capabilities}
        open={settingsOpen}
        section={settingsSection}
        config={bootstrap.config}
        presets={bootstrap.presets}
        archiveCount={bootstrap.archive_count}
        ytdlpVersion={bootstrap.ytdlp_version}
        appVersion={bootstrap.version}
        appUpdate={appUpdate}
        sttKeyStatuses={bootstrap.stt_key_statuses}
        onWhisperStatusChange={(whisperStatus) =>
          setBootstrap((current) =>
            current
              ? {
                  ...current,
                  whisper_status: whisperStatus,
                  stt_readiness: {
                    ...(current.stt_readiness as SttReadinessMap),
                    whisper_local: {
                      ready: whisperStatus.readiness.ready,
                      configured: true,
                      reused_from_ai: false,
                      locked: false,
                    },
                  },
                }
              : current,
          )
        }
        onAppUpdateChange={setAppUpdate}
        theme={theme}
        onSectionChange={setSettingsSection}
        onClose={() => setSettingsOpen(false)}
        onSaved={(config, readiness: SttReadinessMap | undefined) => {
          setBootstrap((current) =>
            current
              ? {
                  ...current,
                  config,
                  ...(readiness ? { stt_readiness: readiness } : {}),
                  ...(config.ai_selected_preset ? { presets: current.presets } : {}),
                }
              : current,
          );
          // Key save/clear and settings changes must refresh the shared
          // readiness/status snapshot that Meetings & Media reads. Merge only
          // those fields: replacing the whole bootstrap re-creates
          // `config` and resets the Settings modal's draft/profile selection
          // (Live QA: AI Provider 3 -> 1 snapped back to 3).
          void bridge.get_bootstrap().then((boot) => {
            if (!boot.ok || !boot.data) return;
            const fresh = boot.data;
            setBootstrap((current) =>
              current ? mergeBootstrapStatus(current, fresh) : fresh,
            );
          });
        }}
        onPresetsChanged={(presets) => setBootstrap((current) => (current ? { ...current, presets } : current))}
        onActivePresetChanged={(nextPresetId) => {
          setPresetId(nextPresetId);
          setBootstrap((current) =>
            current
              ? { ...current, config: { ...current.config, ai_selected_preset: nextPresetId } }
              : current,
          );
        }}
        onArchiveChanged={(count) =>
          setBootstrap((current) => (current ? { ...current, archive_count: count } : current))
        }
        onThemeChange={setTheme}
        onToast={notify}
      />

      <MetaSummaryModal
        open={metaModalOpen}
        itemIds={metaModalItemIds}
        library={library}
        job={job}
        onClose={() => setMetaModalOpen(false)}
        onCompleted={(itemId) => {
          setMetaModalOpen(false);
          void loadLibrary(itemId);
          setSelectedId(itemId);
          setCompletionDismissed(true);
          setView("document");
        }}
        onToast={notify}
      />

      <div className="pointer-events-none fixed bottom-4 right-4 z-[70] flex w-[min(92vw,420px)] flex-col items-stretch gap-2">
        {showUpdatePill && appUpdate ? (
          <div
            role="status"
            className="panel-enter pointer-events-auto rounded-xl border border-subtle bg-surface px-4 py-3 shadow-lg"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[13px] text-ink">
                {t("app.updateAvailable")}{" "}
                <span className="font-mono font-medium tabular-nums">
                  v{appUpdate.latest_version}
                </span>
              </span>
              <IconButton
                label={t("app.dismissUpdateNotification")}
                onClick={() => void dismissAppUpdate()}
              >
                <X className="h-3.5 w-3.5 shrink-0" />
              </IconButton>
            </div>
            <Button
              size="sm"
              variant="secondary"
              className="mt-2"
              onClick={() => void openAppRelease()}
            >
              {t("app.viewRelease")}
            </Button>
          </div>
        ) : null}

        {showCompletionBanner && completedJob ? (
          <div className="panel-enter pointer-events-auto rounded-xl border border-subtle bg-surface px-4 py-3 shadow-lg">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="text-[13px] font-semibold text-ink">
                  {completedJob.job === "meta_summary"
                    ? t("app.metaFinished")
                    : completedJob.job === "recorder"
                      ? t("app.recordingTranscribed")
                      : completedJob.job === "summary"
                        ? t("app.summaryFinished")
                        : t("app.batchFinished")}
                </div>
                <div className="mt-0.5 truncate text-[11px] text-muted">
                  {completedDocument?.title ??
                    completedJob.current_title ??
                    completedJob.result_dir ??
                    t("app.resultsReady")}
                </div>
              </div>
              <IconButton label={t("common.dismiss")} onClick={() => setCompletionDismissed(true)}>
                <X className="h-3.5 w-3.5" />
              </IconButton>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <TokenUsagePill usage={completedJob.token_usage} />
              {completedDocument ? (
                <Button
                  size="sm"
                  variant={completionAction === "document" ? "primary" : "secondary"}
                  icon={<FileText className="h-3.5 w-3.5" />}
                  onClick={openCompletedDocument}
                >
                  {t("app.openDocument")}
                </Button>
              ) : null}
              {batchMetaCandidates.length >= 2 ? (
                <button
                  type="button"
                  onClick={() => openMetaSummary(batchMetaCandidates)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border-strong bg-surface-elevated px-3 text-[12px] font-semibold text-ink transition-colors duration-150 hover:bg-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
                >
                  <Sparkles className="h-3.5 w-3.5 text-accent-text" />
                  {metaStrings.metaSummaryCount(batchMetaCandidates.length)}
                </button>
              ) : null}
              <Button
                size="sm"
                variant={completionAction === "folder" ? "primary" : "secondary"}
                icon={<FolderOpen className="h-3.5 w-3.5" />}
                onClick={() => openResultFolder(completedJob.result_dir)}
              >
                {t("app.openFolder")}
              </Button>
            </div>
          </div>
        ) : null}

        <Toast message={toast} />
      </div>
    </div>
  );
}
