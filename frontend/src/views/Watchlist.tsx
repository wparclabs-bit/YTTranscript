import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CheckCheck,
  Eye,
  ListVideo,
  Plus,
  RefreshCw,
  Rss,
  Trash2,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { watchlistPrimaryAction } from "../lib/navigationState";
import type { Config, WatchItem, WatchVideo } from "../lib/types";
import { Badge, Button, Checkbox, EmptyState, Field, SectionHeading, Toggle, inputClass } from "../components/ui";

type WatchlistProps = {
  config: Config;
  jobActive: boolean;
  onJobStarted: () => void;
  onWatchlistChanged: (newCount: number) => void;
  onToast: (message: string) => void;
};

function formatDuration(durationSec: number | null): string {
  if (durationSec === null || durationSec === undefined) return "—";
  const total = Math.max(0, Math.round(durationSec));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (value: number) => String(value).padStart(2, "0");
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${minutes}:${pad(seconds)}`;
}

function formatChecked(iso: string): string {
  if (!iso) return "Never checked";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

function detectKindHint(url: string): string {
  const trimmed = url.trim();
  if (!trimmed) return "";
  if (/youtube\.com/i.test(trimmed) && /[?&]list=|\/playlist/.test(trimmed)) return "Playlist detected";
  if (/youtube\.com/i.test(trimmed) && /\/(channel|c|user|@)/.test(trimmed)) return "Channel detected";
  return "Paste a youtube.com playlist or channel URL";
}

type SelectedEntry = { item: WatchItem; video: WatchVideo };

function selectionKey(itemId: string, videoId: string): string {
  return `${itemId}|${videoId}`;
}

export function Watchlist({ config, jobActive, onJobStarted, onWatchlistChanged, onToast }: WatchlistProps) {
  const bridge = getBridge();
  const { t, formatError } = useI18n();
  const localizeKindHint = (hint: string): string => {
    if (!hint) return "";
    if (hint === "Playlist detected") return t("watchlist.playlistDetected");
    if (hint === "Channel detected") return t("watchlist.channelDetected");
    return t("watchlist.urlHint");
  };
  const [items, setItems] = useState<WatchItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [label, setLabel] = useState("");
  const [maxItems, setMaxItems] = useState("25");
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmRemoveId, setConfirmRemoveId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [reloadToken, setReloadToken] = useState(0);

  const maxBatch = Math.max(1, Math.min(10, Number(config.max_batch_size) || 10));

  const applyPayload = useCallback(
    (nextItems: WatchItem[], newCount: number) => {
      setItems(nextItems);
      onWatchlistChanged(newCount);
      setSelected((current) => {
        const available = new Set(
          nextItems.flatMap((item) => item.new_videos.map((video) => selectionKey(item.id, video.video_id))),
        );
        return new Set([...current].filter((key) => available.has(key)));
      });
    },
    [onWatchlistChanged],
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    bridge.list_watchlist().then((result) => {
      if (cancelled) return;
      setLoading(false);
      if (result.ok && result.data) {
        applyPayload(result.data.items, result.data.new_count);
      } else {
        setLoadError(formatError(result, t("watchlist.loadFailedFallback")));
      }
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bridge, reloadToken]);

  const allNew = useMemo<SelectedEntry[]>(
    () => items.flatMap((item) => item.new_videos.map((video) => ({ item, video }))),
    [items],
  );
  const primaryAction = watchlistPrimaryAction(allNew.length);
  const selectedEntries = useMemo(
    () => allNew.filter((entry) => selected.has(selectionKey(entry.item.id, entry.video.video_id))),
    [allNew, selected],
  );
  const atCap = selectedEntries.length >= maxBatch;
  const kindHint = localizeKindHint(detectKindHint(url));

  const toggleSelection = (entry: SelectedEntry) => {
    const key = selectionKey(entry.item.id, entry.video.video_id);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(key)) {
        next.delete(key);
      } else if (next.size < maxBatch) {
        next.add(key);
      }
      return next;
    });
  };

  const addItem = async () => {
    const trimmed = url.trim();
    if (!trimmed) {
      onToast(t("watchlist.pasteFirst"));
      return;
    }
    setBusy("add");
    const result = await bridge.add_watch_item({
      url: trimmed,
      label: label.trim() || undefined,
      max_items: Math.min(100, Math.max(1, Number(maxItems) || 25)),
    });
    setBusy(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("watchlist.addFailed")));
      return;
    }
    applyPayload(result.data.items, result.data.new_count);
    setUrl("");
    setLabel("");
    setMaxItems("25");
    onToast(t("watchlist.addedOk"));
  };

  const toggleEnabled = async (item: WatchItem, enabled: boolean) => {
    const result = await bridge.update_watch_item(item.id, { enabled });
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("watchlist.updateFailed")));
      return;
    }
    applyPayload(result.data.items, result.data.new_count);
  };

  const removeItem = async (item: WatchItem) => {
    if (confirmRemoveId !== item.id) {
      setConfirmRemoveId(item.id);
      return;
    }
    setBusy(`remove:${item.id}`);
    const result = await bridge.delete_watch_item(item.id);
    setBusy(null);
    setConfirmRemoveId(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("watchlist.removeFailed")));
      return;
    }
    applyPayload(result.data.items, result.data.new_count);
    onToast(t("watchlist.removedOk"));
  };

  const checkOne = async (item: WatchItem) => {
    setBusy(`check:${item.id}`);
    const result = await bridge.sync_watchlist(item.id);
    setBusy(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("watchlist.checkFailed")));
      return;
    }
    applyPayload(result.data.items, result.data.new_count);
    const check = result.data.results[0];
    if (check && !check.ok) onToast(`${item.label}: ${check.error}`);
    else
      onToast(
        t("watchlist.checkOneResult", { label: item.label, count: check?.new_count ?? 0 }),
      );
  };

  const checkAll = async () => {
    setBusy("check-all");
    const result = await bridge.sync_watchlist();
    setBusy(null);
    if (!result.ok || !result.data) {
      onToast(formatError(result, t("watchlist.checkAllFailed")));
      return;
    }
    applyPayload(result.data.items, result.data.new_count);
    if (result.data.halted) {
      onToast(t("watchlist.halted429"));
      return;
    }
    const failures = result.data.results.filter((entry) => !entry.ok).length;
    const suffix = failures
      ? t("watchlist.checkedSuffixFailures", { count: failures })
      : "";
    onToast(
      t("watchlist.checkedAll", {
        sources: result.data.results.length,
        new: result.data.new_count,
        suffix,
      }),
    );
  };

  const groupSelected = (): Map<string, { item: WatchItem; videos: WatchVideo[] }> => {
    const grouped = new Map<string, { item: WatchItem; videos: WatchVideo[] }>();
    for (const entry of selectedEntries) {
      const group = grouped.get(entry.item.id) ?? { item: entry.item, videos: [] };
      group.videos.push(entry.video);
      grouped.set(entry.item.id, group);
    }
    return grouped;
  };

  const markSeen = async () => {
    if (!selectedEntries.length) return;
    setBusy("dismiss");
    let latestItems: WatchItem[] | null = null;
    let latestCount = 0;
    for (const { item, videos } of groupSelected().values()) {
      const result = await bridge.dismiss_watch_videos(
        item.id,
        videos.map((video) => video.video_id),
      );
      if (!result.ok || !result.data) {
        setBusy(null);
        onToast(formatError(result, t("watchlist.markSeenFailed")));
        return;
      }
      latestItems = result.data.items;
      latestCount = result.data.new_count;
    }
    setBusy(null);
    if (latestItems) applyPayload(latestItems, latestCount);
    setSelected(new Set());
    onToast(t("watchlist.markedSeenOk"));
  };

  const downloadSelected = async () => {
    if (!selectedEntries.length || jobActive) return;
    setBusy("download");
    const urlsText = selectedEntries.map((entry) => entry.video.url).join("\n");
    const result = await bridge.start_download_batch(urlsText, {
      ai_auto_summarize: config.ai_auto_summarize,
      ai_selected_preset: config.ai_selected_preset,
      ai_export_pdf: config.ai_export_pdf,
    });
    if (!result.ok) {
      setBusy(null);
      onToast(formatError(result, t("watchlist.downloadFailed")));
      return;
    }
    // Queued videos leave the New list; downloaded ones are also in the
    // archive, so they can never resurface as new on the next check.
    let latestItems: WatchItem[] | null = null;
    let latestCount = 0;
    for (const { item, videos } of groupSelected().values()) {
      const dismissed = await bridge.dismiss_watch_videos(
        item.id,
        videos.map((video) => video.video_id),
      );
      if (dismissed.ok && dismissed.data) {
        latestItems = dismissed.data.items;
        latestCount = dismissed.data.new_count;
      }
    }
    setBusy(null);
    if (latestItems) applyPayload(latestItems, latestCount);
    setSelected(new Set());
    onToast(t("watchlist.downloadStarted", { count: selectedEntries.length }));
    onJobStarted();
  };

  return (
    <div className="mx-auto w-full max-w-[980px] px-8 py-8">
      <SectionHeading
        title={t("watchlist.title")}
        description={t("watchlist.description")}
        action={
          <Button
            variant={primaryAction === "check" ? "primary" : "secondary"}
            icon={<RefreshCw className="h-4 w-4" />}
            busy={busy === "check-all"}
            disabled={loading || jobActive || items.filter((item) => item.enabled).length === 0}
            onClick={() => void checkAll()}
          >
            {t("watchlist.checkAll")}
          </Button>
        }
      />

      {loadError ? (
        <div
          role="alert"
          className="panel-enter mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-danger/30 bg-danger/10 px-4 py-3"
        >
          <div className="min-w-0">
            <div className="text-[13px] font-semibold text-danger">
              {t("watchlist.loadFailedTitle")}
            </div>
            <p className="mt-0.5 text-[12px] text-secondary">{loadError}</p>
          </div>
          <Button size="sm" variant="secondary" onClick={() => setReloadToken((value) => value + 1)}>
            {t("common.retry")}
          </Button>
        </div>
      ) : null}

      <div className="rounded-xl border border-subtle bg-surface p-4">
        <div className="mb-3 flex items-center gap-2">
          <Rss className="h-4 w-4 text-accent-text" />
          <h3 className="text-[13px] font-semibold text-ink">{t("watchlist.addSourceTitle")}</h3>
        </div>
        <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_220px_110px_auto]">
          <Field label={t("watchlist.urlLabel")} hint={kindHint || undefined} className="min-w-0">
            <input
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="https://www.youtube.com/playlist?list=… or https://www.youtube.com/@channel/videos"
              className={inputClass}
            />
          </Field>
          <Field label={t("watchlist.labelOptional")} className="min-w-0">
            <input
              value={label}
              onChange={(event) => setLabel(event.target.value)}
              placeholder={t("watchlist.labelPlaceholder")}
              className={inputClass}
            />
          </Field>
          <Field label={t("watchlist.maxItems")} hint="1–100" className="min-w-0">
            <input
              type="number"
              min={1}
              max={100}
              value={maxItems}
              onChange={(event) => setMaxItems(event.target.value)}
              className={inputClass}
            />
          </Field>
          <div className="flex items-end">
            <Button
              variant="secondary"
              icon={<Plus className="h-4 w-4" />}
              busy={busy === "add"}
              disabled={!url.trim()}
              onClick={() => void addItem()}
            >
              {t("watchlist.add")}
            </Button>
          </div>
        </div>
        <p className="mt-2 text-[12px] leading-relaxed text-muted">{t("watchlist.cookiesNote")}</p>
      </div>

      <div className="mt-6">
        <h3 className="mb-3 text-[13px] font-semibold text-ink">{t("watchlist.watchedSources")}</h3>
        {loadError ? null : loading ? (
          <p className="text-[13px] text-muted">{t("watchlist.loading")}</p>
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Eye className="h-5 w-5" />}
            title={t("watchlist.emptyTitle")}
            description={t("watchlist.emptyDesc")}
          />
        ) : (
          <ul className="space-y-3">
            {items.map((item) => (
              <li key={item.id} className="rounded-xl border border-subtle bg-surface p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-[14px] font-semibold text-ink">{item.label}</span>
                      <Badge tone={item.kind === "playlist" ? "accent" : "muted"}>
                        {item.kind === "playlist"
                          ? t("watchlist.kindPlaylist")
                          : t("watchlist.kindChannel")}
                      </Badge>
                      {item.new_videos.length > 0 ? (
                        <Badge tone="warning">
                          {t("watchlist.newBadge", { count: item.new_videos.length })}
                        </Badge>
                      ) : null}
                    </div>
                    <div className="mt-1 truncate font-mono text-[11px] text-muted" title={item.url}>
                      {item.url}
                    </div>
                    <div className="mt-1 text-[12px] text-muted">
                      {t("watchlist.lastChecked", {
                        when: item.last_checked_at
                          ? formatChecked(item.last_checked_at)
                          : t("watchlist.neverChecked"),
                        max: item.max_items,
                      })}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      icon={<RefreshCw className="h-3.5 w-3.5" />}
                      busy={busy === `check:${item.id}`}
                      disabled={jobActive}
                      onClick={() => void checkOne(item)}
                    >
                      {t("watchlist.check")}
                    </Button>
                    <Button
                      size="sm"
                      variant={confirmRemoveId === item.id ? "danger" : "ghost"}
                      icon={<Trash2 className="h-3.5 w-3.5" />}
                      busy={busy === `remove:${item.id}`}
                      onClick={() => void removeItem(item)}
                    >
                      {confirmRemoveId === item.id
                        ? t("watchlist.confirmRemove")
                        : t("watchlist.remove")}
                    </Button>
                  </div>
                </div>
                <div className="mt-3 border-t border-subtle pt-3">
                  <Toggle
                    checked={item.enabled}
                    onChange={(enabled) => void toggleEnabled(item, enabled)}
                    label={item.enabled ? t("watchlist.enabledOn") : t("watchlist.enabledOff")}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>

      {loadError ? null : (
      <div className="mt-8">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="flex items-center gap-2 text-[13px] font-semibold text-ink">
            <ListVideo className="h-4 w-4 text-accent-text" />
            {t("watchlist.newVideos")}
            {allNew.length > 0 ? <Badge tone="warning">{allNew.length}</Badge> : null}
          </h3>
          <span className="text-[12px] tabular-nums text-muted" role="status">
            {t("watchlist.selectedStatus", { count: selectedEntries.length, max: maxBatch })}
          </span>
        </div>

        {allNew.length === 0 ? (
          <p className="rounded-xl border border-dashed border-subtle px-4 py-6 text-center text-[13px] text-muted">
            {t("watchlist.noUnseen")}
          </p>
        ) : (
          <>
            <ul className="divide-y divide-subtle rounded-xl border border-subtle bg-surface">
              {allNew.map((entry) => {
                const key = selectionKey(entry.item.id, entry.video.video_id);
                const checked = selected.has(key);
                return (
                  <li key={key} className="flex items-start gap-3 px-4 py-3">
                    <Checkbox
                      ariaLabel={t("watchlist.selectVideoAria", { title: entry.video.title })}
                      checked={checked}
                      disabled={!checked && atCap}
                      onCheckedChange={() => toggleSelection(entry)}
                      className="mt-1"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="text-[13px] font-medium leading-snug text-ink">{entry.video.title}</div>
                      <div className="mt-0.5 text-[12px] text-muted">
                        {entry.video.channel || entry.item.label}
                        {entry.video.duration_sec !== null ? ` · ${formatDuration(entry.video.duration_sec)}` : ""}
                        {entry.video.upload_date ? ` · ${entry.video.upload_date}` : ""}
                        {t("watchlist.fromSource", { label: entry.item.label })}
                      </div>
                    </div>
                    <Badge tone={entry.item.kind === "playlist" ? "accent" : "muted"}>
                      {entry.item.kind === "playlist"
                        ? t("watchlist.kindPlaylist")
                        : t("watchlist.kindChannel")}
                    </Badge>
                  </li>
                );
              })}
            </ul>
            <p className="mt-2 text-[12px] text-muted">{t("watchlist.unselectedNote")}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                icon={<CheckCheck className="h-4 w-4" />}
                busy={busy === "dismiss"}
                disabled={selectedEntries.length === 0}
                onClick={() => void markSeen()}
              >
                {t("watchlist.markSeen")}
              </Button>
              <Button
                size="sm"
                variant="primary"
                icon={<ListVideo className="h-4 w-4" />}
                busy={busy === "download"}
                disabled={selectedEntries.length === 0 || jobActive}
                onClick={() => void downloadSelected()}
              >
                {t("watchlist.downloadSelected")}
              </Button>
              {jobActive ? (
                <span className="text-[12px] text-muted">{t("watchlist.finishActiveJob")}</span>
              ) : null}
            </div>
          </>
        )}
      </div>
      )}
    </div>
  );
}
