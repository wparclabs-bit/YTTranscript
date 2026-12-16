import { useEffect, useRef, type ReactNode } from "react";
import {
  AudioLines,
  Download,
  FileAudio,
  FileDown,
  FileText,
  FolderOpen,
  ListVideo,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PauseCircle,
  PlayCircle,
  Radio,
  Rss,
  Search,
  Settings,
  Sparkles,
  Sun,
  Wand2,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import {
  railNavActive,
  railWidth,
  type RailNavId,
} from "../lib/navigationState";
import { visibleNavItems } from "../lib/capabilities";
import type {
  Bootstrap,
  JobState,
  LibraryItem,
  PlatformCapabilities,
  RecorderStatus,
  UiLanguage,
  ViewId,
} from "../lib/types";
import { useI18n } from "../lib/I18nContext";
import { getMetaSummaryStrings } from "../lib/metaSummaryI18n";
import {
  META_MAX_SELECTION,
  META_MIN_SELECTION,
  countEligibleMetaSources,
} from "../lib/metaSummaryState";
import { formatRecorderDuration } from "../views/liveRecorderState";
import { Badge, Checkbox, IconButton, Select } from "./ui";

type Theme = "dark" | "light";

type RailProps = {
  capabilities?: PlatformCapabilities;
  bootstrap: Bootstrap | null;
  library: LibraryItem[];
  channels: string[];
  selectedId: string | null;
  view: ViewId;
  meetingsTab: "import" | "live";
  job: JobState | null;
  query: string;
  channel: string;
  theme: Theme;
  collapsed: boolean;
  thumbnails: Record<string, string | null>;
  appUpdateVersion?: string | null;
  watchlistNewCount?: number;
  recorderStatus?: RecorderStatus | null;
  recoverableCount?: number;
  onToggleCollapsed: () => void;
  onNewBatch: () => void;
  onLiveRecorder: () => void;
  onImportMedia: () => void;
  onManual: () => void;
  onWatchlist: () => void;
  onOpenPipeline: () => void;
  onOpenAppUpdate: () => void;
  onSelect: (item: LibraryItem) => void;
  onQueryChange: (value: string) => void;
  onChannelChange: (value: string) => void;
  onToggleTheme: () => void;
  onOpenOutput: () => void;
  onOpenSettings: () => void;
  onThumbnailRequest: (path: string) => void;
  onToast: (message: string) => void;
  metaSelectMode?: boolean;
  metaSelectedIds?: string[];
  onToggleMetaSelectMode?: () => void;
  onToggleMetaItem?: (item: LibraryItem) => void;
  onClearMetaSelection?: () => void;
  onSynthesizeMeta?: () => void;
  /** Collapsed entry: expand the rail and enter Meta-Summary select mode. */
  onOpenMetaSelect?: () => void;
  onUiLanguageChanged?: (lang: UiLanguage) => void;
};

function initials(channel: string): string {
  return channel
    .split(/\s+/)
    .slice(0, 2)
    .map((word) => word[0] ?? "")
    .join("")
    .toUpperCase();
}

function ArtifactBadges({ item }: { item: LibraryItem }) {
  const { lang } = useI18n();
  const metaStrings = getMetaSummaryStrings(lang);
  const hasPdf = item.summaries.some((summary) => summary.pdf_path);
  const hasSummary = item.summaries.length > 0;
  return (
    <span className="flex items-center gap-1">
      {item.transcript_path ? <Badge className="px-1.5 py-0">TXT</Badge> : null}
      {hasSummary ? <Badge className="px-1.5 py-0" tone="accent">MD</Badge> : null}
      {hasPdf ? <Badge className="px-1.5 py-0" tone="warning">PDF</Badge> : null}
      {item.source_type === "meta_summary" ? (
        <Badge className="px-1.5 py-0" tone="accent">
          {metaStrings.metaBadge}
        </Badge>
      ) : null}
    </span>
  );
}

function recorderInline(status: RecorderStatus | null | undefined) {
  if (!status) return null;
  if (status.state === "testing") {
    return {
      label: "TEST",
      duration: formatRecorderDuration(status.active_duration_sec),
      tone: "accent" as const,
      dot: false,
    };
  }
  if (status.state !== "recording" && status.state !== "paused") return null;
  return {
    label: status.state === "paused" ? "PAUSED" : "REC",
    duration: formatRecorderDuration(status.active_duration_sec),
    tone: status.state === "paused" ? ("warning" as const) : ("danger" as const),
    dot: status.state === "recording",
  };
}

function RailNav({
  id,
  label,
  icon,
  active,
  collapsed,
  onClick,
  badge,
  status,
  recoveryCount = 0,
}: {
  id: RailNavId;
  label: string;
  icon: ReactNode;
  active: boolean;
  collapsed: boolean;
  onClick: () => void;
  badge?: number;
  status?: ReturnType<typeof recorderInline>;
  recoveryCount?: number;
}) {
  const { t } = useI18n();
  const toneClass =
    status?.tone === "warning"
      ? "text-warning"
      : status?.tone === "accent"
        ? "text-accent-text"
        : "text-danger";
  return (
    <button
      type="button"
      data-nav={id}
      title={label}
      aria-current={active ? "page" : undefined}
      onClick={onClick}
      className={`relative flex h-9 w-full items-center rounded-lg text-[13px] font-medium transition-colors duration-150 ${
        collapsed ? "justify-center px-0" : "gap-2 px-2.5"
      } ${active ? "bg-hover text-ink" : "text-secondary hover:bg-hover hover:text-ink"}`}
    >
      {active ? (
        <span
          aria-hidden
          className="absolute left-0 top-1/2 h-5 w-[2px] -translate-y-1/2 rounded-full bg-[var(--accent)]"
        />
      ) : null}
      <span className={active ? "text-accent-text" : "text-current"}>{icon}</span>
      {collapsed ? (
        status ? (
          <span
            aria-hidden
            className={`absolute right-2 top-1.5 h-1.5 w-1.5 rounded-full ${
              status.tone === "warning"
                ? "bg-warning"
                : status.tone === "accent"
                  ? "bg-[var(--accent)]"
                  : "bg-danger"
            } ${status.dot ? "recorder-pulse-dot" : ""}`}
          />
        ) : recoveryCount > 0 ? (
          <span
            aria-hidden
            className="absolute right-2 top-1.5 h-1.5 w-1.5 rounded-full bg-warning"
          />
        ) : null
      ) : (
        <span className="min-w-0 flex-1 truncate text-left">{label}</span>
      )}
      {!collapsed && badge ? (
        <span className="inline-flex min-w-[20px] items-center justify-center rounded-full bg-[var(--accent)] px-1.5 py-[1px] text-[11px] font-semibold leading-[14px] tabular-nums text-on-accent">
          {badge}
        </span>
      ) : null}
      {!collapsed && status ? (
        <span
          className={`ml-auto inline-flex min-w-[72px] items-center justify-end gap-1 font-mono text-[11px] font-semibold tabular-nums ${toneClass}`}
        >
          {status.dot ? (
            <span className="recorder-pulse-dot h-1.5 w-1.5 rounded-full bg-current" />
          ) : null}
          {status.label} {status.duration}
        </span>
      ) : null}
      {!collapsed && !status && recoveryCount > 0 ? (
        <span
          title={t(recoveryCount === 1 ? "rail.recoverySingular" : "rail.recoveryPlural", {
            count: recoveryCount,
          })}
          className="ml-auto inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-warning px-1 text-[11px] font-semibold text-on-accent"
        >
          {recoveryCount}
        </span>
      ) : null}
    </button>
  );
}

function LibraryRow({
  item,
  selected,
  thumbnail,
  onSelect,
  onRequestThumbnail,
  onQuickExport,
  metaSelectMode = false,
  metaChecked = false,
  metaDisabled = false,
  onToggleMeta,
}: {
  item: LibraryItem;
  selected: boolean;
  thumbnail: string | null;
  onSelect: () => void;
  onRequestThumbnail: (path: string) => void;
  onQuickExport: (item: LibraryItem, kind: "pdf" | "html") => void;
  metaSelectMode?: boolean;
  metaChecked?: boolean;
  metaDisabled?: boolean;
  onToggleMeta?: (item: LibraryItem) => void;
}) {
  const { lang, t } = useI18n();
  const caps = getBridge().capabilities;
  const metaStrings = getMetaSummaryStrings(lang);
  const thumbRef = useRef<HTMLDivElement>(null);
  const requested = useRef(false);
  const path = item.thumbnail_path;

  useEffect(() => {
    if (!path || thumbnail || requested.current) return;
    requested.current = true;
    const element = thumbRef.current;
    if (!element || typeof IntersectionObserver === "undefined") {
      onRequestThumbnail(path);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          onRequestThumbnail(path);
          observer.disconnect();
        }
      },
      { rootMargin: "120px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [onRequestThumbnail, path, thumbnail]);

  return (
    <li className="group relative">
      <div className="flex items-start gap-1">
        {metaSelectMode ? (
          <span
            className="mt-2 shrink-0"
            title={item.source_type === "meta_summary" ? metaStrings.metaDisabledHint : item.title}
          >
            <Checkbox
              checked={metaChecked}
              disabled={metaDisabled}
              ariaLabel={item.title}
              onCheckedChange={() => onToggleMeta?.(item)}
            />
          </span>
        ) : null}
        <button
          onClick={onSelect}
          title={item.title}
          className={`flex min-w-0 flex-1 gap-2.5 rounded-lg p-2 text-left transition-colors duration-150 ${
            selected ? "bg-accent-soft" : "hover:bg-hover"
          }`}
        >
        <div
          ref={thumbRef}
          className="relative h-[42px] w-[74px] shrink-0 overflow-hidden rounded-md border border-subtle bg-input"
        >
          {thumbnail ? (
            <img src={thumbnail} alt="" className="h-full w-full object-cover" />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-hover text-[12px] font-semibold text-secondary">
              {initials(item.channel)}
            </div>
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div
            title={item.title}
            className="line-clamp-2 text-[13px] font-medium leading-[1.35] text-ink"
          >
            {item.title}
          </div>
          <div className="mt-1 flex items-center justify-between gap-2">
            <span className="truncate text-[11px] text-muted">
              {item.channel} · {item.date}
            </span>
          </div>
          <div className="mt-1">
            <ArtifactBadges item={item} />
          </div>
        </div>
        </button>
      </div>
      <div className="pointer-events-none absolute right-2 top-2 flex gap-1 rounded-lg bg-surface/90 opacity-0 shadow-sm backdrop-blur transition-opacity duration-150 group-hover:pointer-events-auto group-hover:opacity-100 group-focus-within:pointer-events-auto group-focus-within:opacity-100">
        {caps.can_export_pdf ? (
          <button
            type="button"
            aria-label={t("rail.exportPdf")}
            title={t("rail.exportPdf")}
            disabled={!item.summaries.length}
            onClick={() => onQuickExport(item, "pdf")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-secondary transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
          >
            <FileDown className="h-3.5 w-3.5" />
          </button>
        ) : null}
        {caps.can_export_html ? (
          <button
            type="button"
            aria-label={t("rail.exportHtml")}
            title={t("rail.exportHtml")}
            disabled={!item.summaries.length}
            onClick={() => onQuickExport(item, "html")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-secondary transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
          >
            <FileText className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>
    </li>
  );
}

function LanguageSwitcher({
  collapsed,
  onToast,
  onChanged,
}: {
  collapsed: boolean;
  onToast: (message: string) => void;
  onChanged?: (lang: UiLanguage) => void;
}) {
  const { lang, setLang, t, formatError } = useI18n();
  const change = async (next: UiLanguage) => {
    if (next === lang) return;
    try {
      const persisted = await setLang(next);
      onChanged?.(persisted);
    } catch (error) {
      onToast(formatError(error as { error?: string; error_code?: string }));
    }
  };
  const options: Array<{ value: UiLanguage; short: string; labelKey: string }> = [
    { value: "en", short: "EN", labelKey: "settingsGeneral.uiLanguageEnglish" },
    { value: "id", short: "ID", labelKey: "settingsGeneral.uiLanguageIndonesian" },
  ];
  const buttonClass = (active: boolean) =>
    `inline-flex h-7 items-center justify-center rounded-lg border px-2 font-mono text-[11px] font-semibold tabular-nums transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 ${
      active
        ? "border-border-strong bg-surface-elevated text-ink"
        : "border-transparent bg-transparent text-secondary hover:bg-hover hover:text-ink"
    }`;
  if (collapsed) {
    const other = options.find((option) => option.value !== lang) ?? options[0];
    const targetLabel = t(other.labelKey);
    return (
      <button
        type="button"
        aria-label={`${t("rail.toggleLanguage")}: ${targetLabel}`}
        title={`${t("rail.toggleLanguage")}: ${targetLabel}`}
        onClick={() => void change(other.value)}
        className={buttonClass(true)}
      >
        {lang.toUpperCase()}
      </button>
    );
  }
  return (
    <div
      role="group"
      aria-label={t("rail.languageSwitcher")}
      className="flex items-center gap-1"
    >
      {options.map((option) => {
        const active = lang === option.value;
        return (
          <button
            key={option.value}
            type="button"
            aria-label={t(option.labelKey)}
            aria-pressed={active}
            onClick={() => void change(option.value)}
            className={buttonClass(active)}
          >
            {option.short}
          </button>
        );
      })}
    </div>
  );
}

export function Rail({
  capabilities: capabilitiesProp,
  bootstrap,
  library,
  channels,
  selectedId,
  view,
  meetingsTab,
  job,
  query,
  channel,
  theme,
  collapsed,
  thumbnails,
  appUpdateVersion,
  watchlistNewCount = 0,
  recorderStatus = null,
  recoverableCount = 0,
  onToggleCollapsed,
  onNewBatch,
  onLiveRecorder,
  onImportMedia,
  onManual,
  onWatchlist,
  onOpenPipeline,
  onOpenAppUpdate,
  onSelect,
  onQueryChange,
  onChannelChange,
  onToggleTheme,
  onOpenOutput,
  onOpenSettings,
  onThumbnailRequest,
  onToast,
  metaSelectMode = false,
  metaSelectedIds = [],
  onToggleMetaSelectMode,
  onToggleMetaItem,
  onClearMetaSelection,
  onSynthesizeMeta,
  onOpenMetaSelect,
  onUiLanguageChanged,
}: RailProps) {
  const { lang, t, formatStage, formatError } = useI18n();
  const caps = capabilitiesProp ?? getBridge().capabilities;
  const navVisibility = visibleNavItems(caps);
  const metaStrings = getMetaSummaryStrings(lang);
  const eligibleMetaCount = countEligibleMetaSources(library);
  const metaDisabled = eligibleMetaCount < META_MIN_SELECTION;
  const activeJob = job && ["running", "paused", "cancelling"].includes(job.status);
  const status = recorderInline(recorderStatus);

  const quickExport = async (item: LibraryItem, kind: "pdf" | "html") => {
    const summary = item.summaries[0];
    if (!summary) {
      onToast(t("rail.noSummaryToExport"));
      return;
    }
    const bridge = getBridge();
    const result =
      kind === "pdf"
        ? await bridge.export_single_pdf(summary.md_path)
        : await bridge.export_markdown_to_html(summary.md_path, theme);
    if (!result.ok) {
      onToast(
        formatError(result, t("rail.couldNotStartExport", { kind: kind.toUpperCase() })),
      );
      return;
    }
    onToast(t("rail.exportStarted", { kind: kind.toUpperCase() }));
  };

  const openUserGuide = async () => {
    const result = await getBridge().open_user_guide(lang);
    if (!result.ok) onToast(formatError(result, t("rail.couldNotOpenUserGuide")));
  };

  const nav = (
    id: RailNavId,
    label: string,
    icon: ReactNode,
    onClick: () => void,
    extra?: { badge?: number; recoveryCount?: number },
  ) => (
    <RailNav
      id={id}
      label={label}
      icon={icon}
      active={railNavActive(view, meetingsTab, id)}
      collapsed={collapsed}
      onClick={onClick}
      status={id === "live" ? status ?? undefined : undefined}
      badge={extra?.badge}
      recoveryCount={extra?.recoveryCount}
    />
  );

  return (
    <aside
      style={{ width: railWidth(collapsed) }}
      className="flex h-full min-w-0 shrink-0 flex-col overflow-hidden border-r border-subtle bg-rail transition-[width] duration-[180ms] ease-out"
    >
      <div
        className={`flex pb-3 pt-4 ${
          collapsed
            ? "flex-col items-center justify-center gap-1.5 px-2"
            : "items-center gap-2.5 px-3"
        }`}
      >
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px] bg-accent-soft text-accent-text">
          <AudioLines className="h-4 w-4" />
        </div>
        {!collapsed ? (
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-display text-[14px] font-normal tracking-[-0.015em] text-ink">
                YT Studio
              </span>
              {bootstrap?.version ? (
                <span
                  title={`YTTranscript v${bootstrap.version}`}
                  className="shrink-0 rounded-full border border-subtle bg-input px-1.5 py-[1px] font-mono text-[11px] font-medium leading-[13px] tracking-[0.01em] text-muted"
                >
                  v{bootstrap.version}
                </span>
              ) : null}
            </div>
            <div className="truncate font-mono text-[11px] text-muted">
              yt-dlp {bootstrap?.ytdlp_version ?? "…"}
            </div>
            {appUpdateVersion ? (
              <button
                type="button"
                onClick={onOpenAppUpdate}
                aria-label={t("rail.updateAvailableAria", { version: appUpdateVersion })}
                className="mt-1.5 inline-flex items-center gap-1.5 rounded-full border border-accent/40 bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent-text transition-colors duration-150 hover:border-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
              >
                <Download className="h-3.5 w-3.5 shrink-0" />
                {t("rail.updateAvailable", { version: appUpdateVersion })}
              </button>
            ) : null}
          </div>
        ) : null}
        <IconButton
          label={collapsed ? t("rail.expandRail") : t("rail.collapseRail")}
          onClick={onToggleCollapsed}
          className={collapsed ? "" : "ml-auto"}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4" />
          ) : (
            <PanelLeftClose className="h-4 w-4" />
          )}
        </IconButton>
      </div>

      <nav aria-label={t("rail.workspace")} className="space-y-1 px-2">
        {nav("batch", t("rail.navBatch"), <Download className="h-4 w-4" />, onNewBatch)}
        {navVisibility.live
          ? nav("live", t("rail.navLive"), <Radio className="h-4 w-4" />, onLiveRecorder, {
              recoveryCount: recoverableCount,
            })
          : null}
        {navVisibility.import
          ? nav("import", t("rail.navImport"), <FileAudio className="h-4 w-4" />, onImportMedia)
          : null}
        {nav("manual", t("rail.navManual"), <Wand2 className="h-4 w-4" />, onManual)}
        {navVisibility.watchlist
          ? nav("watchlist", t("rail.navWatchlist"), <Rss className="h-4 w-4" />, onWatchlist, {
              badge: watchlistNewCount > 0 ? watchlistNewCount : undefined,
            })
          : null}
      </nav>

      {!collapsed ? (
        <div className="mt-4 flex min-h-0 flex-1 flex-col">
          <div className="flex items-center justify-between gap-2 px-4 pb-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.09em] text-muted">
              {t("rail.library")}
            </span>
            <span className="flex items-center gap-1.5">
              <Badge className="px-1.5 py-0 font-mono tabular-nums">{library.length}</Badge>
              <span
                title={metaDisabled ? t("rail.metaSelectNeedsTwo") : t("rail.metaSelectAria")}
                className="inline-flex"
              >
                <button
                  type="button"
                  aria-pressed={metaSelectMode}
                  aria-label={t("rail.metaSelectAria")}
                  disabled={metaDisabled}
                  onClick={onToggleMetaSelectMode}
                  className={`inline-flex h-7 items-center rounded-lg border px-2 text-[12px] font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 disabled:cursor-not-allowed disabled:opacity-40 ${
                    metaSelectMode
                      ? "border-accent/50 bg-card text-accent-text"
                      : "border-subtle bg-transparent text-secondary hover:bg-hover hover:text-ink"
                  }`}
                >
                  {metaStrings.select}
                </button>
              </span>
            </span>
          </div>
          <div className="flex items-center gap-2 px-2 pb-2">
            <div className="relative min-w-0 flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
              <input
                value={query}
                onChange={(event) => onQueryChange(event.target.value)}
                placeholder={t("rail.searchLibrary")}
                className="h-8 w-full rounded-lg border border-subtle bg-input pl-8 pr-2.5 text-[12px] text-ink placeholder:text-muted focus:border-accent focus:outline-none"
              />
            </div>
            {channels.length > 1 ? (
              <Select
                aria-label={t("rail.filterByChannel")}
                size="compact"
                className="w-[96px] text-secondary"
                value={channel || "__all__"}
                onChange={(value) => onChannelChange(value === "__all__" ? "" : value)}
                options={[
                  { value: "__all__", label: t("rail.allChannels") },
                  ...channels.map((name) => ({ value: name, label: name })),
                ]}
              />
            ) : null}
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
            {library.length === 0 ? (
              <div className="px-3 py-8 text-center">
                <p className="text-[12px] leading-relaxed text-muted">
                  {t("rail.emptyLibrary")}
                </p>
                <button
                  type="button"
                  onClick={onNewBatch}
                  className="mt-2 text-[12px] font-medium text-accent-text transition-colors hover:text-accent-text-hover"
                >
                  {t("rail.startYouTubeBatch")}
                </button>
              </div>
            ) : (
              <ul className="space-y-1">
                {library.map((item) => (
                  <LibraryRow
                    key={item.id}
                    item={item}
                    selected={item.id === selectedId && view === "document"}
                    thumbnail={item.thumbnail_path ? thumbnails[item.thumbnail_path] : null}
                    onSelect={() => onSelect(item)}
                    onRequestThumbnail={onThumbnailRequest}
                    onQuickExport={(entry, kind) => void quickExport(entry, kind)}
                    metaSelectMode={metaSelectMode}
                    metaChecked={metaSelectedIds.includes(item.id)}
                    metaDisabled={
                      item.source_type === "meta_summary" ||
                      (!metaSelectedIds.includes(item.id) &&
                        metaSelectedIds.length >= META_MAX_SELECTION)
                    }
                    onToggleMeta={onToggleMetaItem}
                  />
                ))}
              </ul>
            )}
          </div>
          {metaSelectMode ? (
            <div className="sticky bottom-0 border-t border-subtle bg-rail px-3 py-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[12px] tabular-nums text-secondary">
                  {metaStrings.selectedCount(metaSelectedIds.length, META_MAX_SELECTION)}
                </span>
                <span className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={metaSelectedIds.length === 0}
                    onClick={onClearMetaSelection}
                    className="inline-flex h-8 items-center rounded-lg px-2.5 text-[12px] font-medium text-secondary transition-colors duration-150 hover:bg-hover hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {metaStrings.clear}
                  </button>
                  <button
                    type="button"
                    disabled={metaSelectedIds.length < 2}
                    title={
                      metaSelectedIds.length < 2
                        ? t("meta.synthesizeHint")
                        : metaStrings.synthesize
                    }
                    aria-label={metaStrings.synthesize}
                    onClick={onSynthesizeMeta}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-accent/50 bg-surface-elevated px-3 text-[12px] font-semibold text-accent-text transition-colors duration-150 hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    {metaStrings.synthesize}
                  </button>
                </span>
              </div>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="mt-2 flex flex-1 flex-col items-center gap-1 px-2">
          <span
            title={metaDisabled ? t("rail.metaSelectNeedsTwo") : t("rail.metaSelectAria")}
            className="inline-flex"
          >
            <button
              type="button"
              aria-label={t("rail.metaSelectAria")}
              disabled={metaDisabled}
              onClick={onOpenMetaSelect}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-secondary transition-colors duration-150 hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Sparkles className="h-4 w-4" />
            </button>
          </span>
          <div className="flex-1" />
        </div>
      )}

      <div className="mt-auto border-t border-subtle">
        {activeJob ? (
          <button
            type="button"
            onClick={onOpenPipeline}
            title={`${job?.paused ? t("rail.paused") : t("rail.activeJob")}: ${job?.stage ? formatStage(job.stage) : job?.stage_label ?? ""}`}
            className={`w-full text-left transition-colors duration-150 hover:bg-hover ${
              collapsed ? "flex justify-center px-0 py-2" : "px-3 py-2.5"
            }`}
          >
            {collapsed ? (
              <span className="relative inline-flex h-8 w-8 items-center justify-center rounded-lg text-accent-text">
                {job?.paused ? (
                  <PauseCircle className="h-4 w-4" />
                ) : (
                  <PlayCircle className="h-4 w-4" />
                )}
                <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
              </span>
            ) : (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-accent-text">
                    {job?.paused ? (
                      <PauseCircle className="h-3.5 w-3.5" />
                    ) : (
                      <PlayCircle className="h-3.5 w-3.5" />
                    )}
                    {job?.paused ? t("rail.paused") : t("rail.activeJob")}
                  </span>
                  <span className="font-mono text-[11px] text-secondary tabular-nums">
                    {job?.total ? `${job.active_index}/${job.total}` : ""}
                  </span>
                </div>
                <div className="mt-1 truncate text-[12px] font-medium text-ink">
                  {job?.stage ? formatStage(job.stage) : job?.stage_label}
                </div>
                <div className="mt-2 h-1 overflow-hidden rounded-full bg-black/15">
                  <div
                    className="h-full rounded-full bg-[var(--accent)] transition-[width] duration-300"
                    style={{ width: `${Math.round((job?.progress ?? 0) * 100)}%` }}
                  />
                </div>
              </>
            )}
          </button>
        ) : null}
        <div
          className={`flex items-center gap-1 py-2 ${
            collapsed ? "flex-col px-2" : "justify-between px-3"
          }`}
        >
          <IconButton
            label={theme === "dark" ? t("rail.switchToLight") : t("rail.switchToDark")}
            onClick={onToggleTheme}
          >
            {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </IconButton>
          <LanguageSwitcher collapsed={collapsed} onToast={onToast} onChanged={onUiLanguageChanged} />
          <div className={`flex items-center gap-1 ${collapsed ? "flex-col" : ""}`}>
            <IconButton label={t("rail.userGuide")} onClick={() => void openUserGuide()}>
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="h-4 w-4"
              >
                <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
                <path d="M4 20.5A2.5 2.5 0 0 1 6.5 18H20" />
                <path d="M8 7h8M8 10.5h5" />
              </svg>
            </IconButton>
            {caps.can_open_output_folder ? (
              <IconButton label={t("rail.openOutputFolder")} onClick={onOpenOutput}>
                <FolderOpen className="h-4 w-4" />
              </IconButton>
            ) : null}
            <IconButton label={t("rail.settings")} onClick={onOpenSettings}>
              <Settings className="h-4 w-4" />
            </IconButton>
          </div>
          {!collapsed ? (
            <span className="flex items-center gap-1 text-[11px] text-muted">
              <ListVideo className="h-3.5 w-3.5" />
              {library.length}
            </span>
          ) : null}
        </div>
      </div>
    </aside>
  );
}
