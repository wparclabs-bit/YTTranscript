import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Sparkles, TriangleAlert, X } from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import {
  getMetaSummaryStrings,
  metaErrorMessage,
  strategyLabel,
  warningLabel,
  META_MODE_IDS,
} from "../lib/metaSummaryI18n";
import {
  computeSelectionMetrics,
  getUnflaggedSelectionIds,
  toggleMetaSelection,
} from "../lib/metaSummaryState";
import type { JobState, LibraryItem, MetaPreflightResult } from "../lib/types";
import {
  Badge,
  Button,
  Checkbox,
  Field,
  IconButton,
  Modal,
  Select,
  inputClass,
  textareaClass,
} from "./ui";

type MetaSummaryModalProps = {
  open: boolean;
  itemIds: string[];
  library: LibraryItem[];
  job: JobState | null;
  onClose: () => void;
  onCompleted: (itemId: string) => void;
  onToast: (message: string) => void;
};

export function MetaSummaryModal({
  open,
  itemIds,
  library,
  job,
  onClose,
  onCompleted,
  onToast,
}: MetaSummaryModalProps) {
  const bridge = getBridge();
  // Interface language follows ui_language; the output-language selector
  // below stays a separate content choice and never drives the UI locale.
  const { lang, formatStage } = useI18n();
  const [selectionIds, setSelectionIds] = useState<string[]>([]);
  const [preflight, setPreflight] = useState<MetaPreflightResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [preflightError, setPreflightError] = useState<string | null>(null);
  const [mode, setMode] = useState("master_guide");
  const [focusTopic, setFocusTopic] = useState("");
  const [outputLanguage, setOutputLanguage] = useState("auto");
  const [customInstructions, setCustomInstructions] = useState("");
  const [title, setTitle] = useState("");
  const [starting, setStarting] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const handledDone = useRef<string | null>(null);

  useEffect(() => {
    if (!open) return;
    handledDone.current = null;
    setSelectionIds([...itemIds]);
    setPreflight(null);
    setPreflightError(null);
    setStartError(null);
    setStarting(false);
    setMode("master_guide");
    setFocusTopic("");
    setOutputLanguage("auto");
    setCustomInstructions("");
    setTitle("");
    setShowAdvanced(false);
    let cancelled = false;
    setLoading(true);
    bridge
      .inspectMetaSources(itemIds)
      .then((result) => {
        if (cancelled) return;
        if (result.ok && result.data) {
          setPreflight(result.data);
          setSelectionIds(
            result.data.sources
              .filter((source) => source.recommended_selected)
              .map((source) => source.id || source.item_id),
          );
        } else {
          setPreflightError(
            metaErrorMessage(
              getMetaSummaryStrings(lang),
              result.error_code,
              result.error,
            ),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // Initial inspection only for this open/request; later edits are local.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, bridge, itemIds]);

  const strings = useMemo(() => getMetaSummaryStrings(lang), [lang]);

  const metaJob = job?.job === "meta_summary" ? job : null;
  const running = Boolean(metaJob && ["running", "paused", "cancelling"].includes(metaJob.status));

  useEffect(() => {
    if (metaJob?.status !== "done" || !metaJob.result_item_id) return;
    if (handledDone.current === metaJob.result_item_id) return;
    handledDone.current = metaJob.result_item_id;
    onToast(strings.doneMessage);
    onCompleted(metaJob.result_item_id);
  }, [metaJob?.status, metaJob?.result_item_id, onCompleted, onToast, strings]);

  const metrics = useMemo(
    () => computeSelectionMetrics(preflight, selectionIds),
    [preflight, selectionIds],
  );
  const canGenerate =
    !running &&
    !starting &&
    Boolean(preflight) &&
    metrics.activeCount >= 2 &&
    metrics.activeCount <= 10;
  const anyFlagged = Boolean(
    preflight?.sources.some((source) =>
      source.warnings.some(
        (warning) => warning.code === "music_or_lyrics" || warning.severity === "error",
      ),
    ),
  );

  const handleClose = () => {
    if (running || starting) return;
    onClose();
  };

  const toggleSource = (sourceId: string) => {
    const libraryItem = library.find((item) => item.id === sourceId);
    setSelectionIds((current) =>
      libraryItem ? toggleMetaSelection(current, libraryItem) : toggleMetaSelection(current, sourceId),
    );
  };

  const start = async () => {
    if (!canGenerate) return;
    setStartError(null);
    setStarting(true);
    const result = await bridge.startMetaSummary({
      item_ids: selectionIds,
      mode,
      focus_topic: focusTopic.trim(),
      output_language: outputLanguage,
      custom_instructions: customInstructions.trim(),
      title: title.trim(),
    });
    setStarting(false);
    if (!result.ok) {
      const message = metaErrorMessage(strings, result.error_code, result.error);
      setStartError(message);
      onToast(message);
    }
  };

  const cancel = async () => {
    await bridge.cancel_active_job();
  };

  const localizedStage = metaJob?.stage ? formatStage(metaJob.stage) : "";
  const stageLabel = metaJob?.stage
    ? localizedStage !== metaJob.stage
      ? localizedStage
      : (strings.stageLabels[metaJob.stage] ?? metaJob.stage_label ?? metaJob.stage)
    : strings.generating;

  return (
    <Modal
      open={open}
      onClose={handleClose}
      labelledBy="meta-summary-title"
      panelClassName="panel-enter flex max-h-[88vh] w-full max-w-[860px] flex-col overflow-hidden rounded-xl border border-strong bg-surface shadow-2xl"
    >
      <div className="flex items-start justify-between gap-4 border-b border-subtle px-6 py-4">
        <div className="min-w-0">
          <h2
            id="meta-summary-title"
            className="font-display text-[20px] font-normal leading-tight tracking-[-0.015em] text-ink"
          >
            {strings.title}
          </h2>
          <p className="mt-1 text-[12px] leading-relaxed text-muted">{strings.subtitle}</p>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          {preflight ? (
            <span className="inline-flex items-center rounded-full border border-subtle bg-input px-3 py-1 font-mono text-[11px] tabular-nums text-secondary">
              {metrics.activeCount} {strings.sourcesWord} · ~{metrics.totalEstTokens.toLocaleString()}{" "}
              {strings.tokensWord} · {strategyLabel(strings, metrics.strategy)}
            </span>
          ) : null}
          <IconButton label={strings.close} onClick={handleClose} disabled={running || starting}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-4">
        {metaJob && running ? (
          <div className="mb-4 rounded-xl border border-subtle bg-input px-4 py-3" role="status">
            <div className="flex items-center justify-between gap-3">
              <span className="text-[13px] font-medium text-ink">{stageLabel}</span>
              <span className="font-mono text-[12px] tabular-nums text-secondary">
                {Math.round((metaJob.progress ?? 0) * 100)}%
                {metaJob.total ? ` · ${metaJob.active_index}/${metaJob.total}` : ""}
              </span>
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-hover">
              <div
                className="h-full rounded-full bg-accent transition-[width] duration-300"
                style={{ width: `${Math.round((metaJob.progress ?? 0) * 100)}%` }}
              />
            </div>
            {metaJob.current_title ? (
              <p className="mt-2 truncate text-[12px] text-muted">{metaJob.current_title}</p>
            ) : null}
          </div>
        ) : null}

        {metaJob?.status === "cancelled" ? (
          <div role="status" className="mb-4 rounded-lg border border-subtle bg-input px-4 py-3 text-[13px] text-secondary">
            {strings.cancelledMessage}
          </div>
        ) : null}
        {metaJob?.status === "error" ? (
          <div role="alert" className="mb-4 rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-[13px] text-danger">
            {metaErrorMessage(strings, metaJob.error_code, metaJob.error ?? metaJob.message)}
          </div>
        ) : null}
        {startError ? (
          <div role="alert" className="mb-4 rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-[13px] text-danger">
            {startError}
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-[13px] font-semibold text-ink">{strings.preflightTitle}</h3>
          {preflight ? (
            <span className="font-mono text-[11px] tabular-nums text-muted">
              {metrics.totalChars.toLocaleString()} / {preflight.char_limit.toLocaleString()}{" "}
              {strings.charsWord}
            </span>
          ) : null}
        </div>

        {anyFlagged ? (
          <div
            role="status"
            className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-warning/30 bg-warning/10 px-3 py-2.5"
          >
            <TriangleAlert className="h-4 w-4 shrink-0 text-warning" />
            <div className="min-w-[180px] flex-1">
              <p className="text-[13px] font-medium text-ink">{strings.flaggedCalloutTitle}</p>
              <p className="text-[12px] leading-relaxed text-muted">{strings.flaggedCalloutHint}</p>
            </div>
            <Button
              size="sm"
              variant="secondary"
              disabled={metrics.flaggedActiveCount === 0 || running}
              onClick={() => setSelectionIds(getUnflaggedSelectionIds(preflight))}
            >
              {strings.uncheckFlaggedCount(metrics.flaggedActiveCount)}
            </Button>
          </div>
        ) : null}

        {loading ? (
          <div className="mt-3 flex items-center gap-2 text-[13px] text-muted">
            <RefreshCw className="h-4 w-4 animate-spin" /> {strings.checkingSources}
          </div>
        ) : preflightError ? (
          <div role="alert" className="mt-3 rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-[13px] text-danger">
            {preflightError}
          </div>
        ) : preflight ? (
          <>
            <ul className="mt-3 space-y-2">
              {preflight.sources.map((source) => {
                const sourceId = source.id || source.item_id;
                const checked = selectionIds.includes(sourceId);
                const atCap = selectionIds.length >= 10 && !checked;
                return (
                  <li
                    key={sourceId}
                    className="flex items-start gap-3 rounded-xl border border-subtle bg-input px-3 py-2.5"
                  >
                    <Checkbox
                      checked={checked}
                      disabled={atCap || running}
                      ariaLabel={source.title}
                      onCheckedChange={() => toggleSource(sourceId)}
                      className="mt-0.5"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-baseline gap-2">
                        <span className="font-mono text-[11px] font-medium tabular-nums text-accent-text">
                          [{source.source_ref}]
                        </span>
                        <span className="min-w-0 truncate text-[13px] font-medium text-ink" title={source.title}>
                          {source.title}
                        </span>
                      </div>
                      <p className="mt-0.5 truncate text-[11px] text-muted">
                        {source.channel} · <span className="font-mono tabular-nums">{source.date}</span> ·{" "}
                        {source.source_type} ·{" "}
                        <span className="font-mono tabular-nums">{source.word_count}</span>{" "}
                        {strings.wordsWord} ·{" "}
                        <span className="font-mono tabular-nums">~{source.est_tokens}</span>{" "}
                        {strings.tokensWord} · {source.detected_language}
                      </p>
                      {source.warnings.length ? (
                        <div className="mt-1.5 flex flex-wrap gap-1">
                          {source.warnings.map((warning) => (
                            <span key={`${warning.code}:${warning.detail}`} title={warning.detail}>
                              <Badge
                                tone={
                                  warning.severity === "error"
                                    ? "danger"
                                    : warning.code === "music_or_lyrics"
                                      ? "warning"
                                      : "muted"
                                }
                                className="px-1.5 py-0"
                              >
                                {warningLabel(strings, warning.code)}
                              </Badge>
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        ) : null}

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <Field label={strings.modeLabel}>
            <Select
              aria-label={strings.modeLabel}
              value={mode}
              onChange={setMode}
              disabled={running}
              options={META_MODE_IDS.map((id) => ({ value: id, label: strings.modes[id].label }))}
            />
            <span className="mt-1.5 block text-[12px] leading-relaxed text-muted">
              {strings.modes[mode as keyof typeof strings.modes]?.description}
            </span>
          </Field>
          <Field label={strings.outputLanguage}>
            <Select
              aria-label={strings.outputLanguage}
              value={outputLanguage}
              onChange={setOutputLanguage}
              disabled={running}
              options={[
                { value: "auto", label: strings.outputLanguageAuto },
                { value: "id", label: strings.outputLanguageId },
                { value: "en", label: strings.outputLanguageEn },
              ]}
            />
          </Field>
          <Field label={strings.focusTopic} hint={strings.focusTopicHint}>
            <input
              value={focusTopic}
              onChange={(event) => setFocusTopic(event.target.value)}
              placeholder={strings.focusTopicPlaceholder}
              disabled={running}
              className={inputClass}
            />
          </Field>
        </div>

        <div className="mt-4">
          <button
            type="button"
            aria-expanded={showAdvanced}
            disabled={running}
            onClick={() => setShowAdvanced((value) => !value)}
            className="inline-flex items-center gap-1.5 text-[12px] font-medium text-secondary transition-colors duration-150 hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform duration-150 ${showAdvanced ? "rotate-180" : ""}`}
            />
            {strings.advancedOptions}
          </button>
          {showAdvanced ? (
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <Field label={strings.titleOptional}>
                <input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder={strings.modes[mode as keyof typeof strings.modes]?.label}
                  disabled={running}
                  className={inputClass}
                />
              </Field>
              <Field label={strings.customInstructions} className="sm:col-span-2">
                <textarea
                  value={customInstructions}
                  onChange={(event) => setCustomInstructions(event.target.value)}
                  placeholder={strings.customInstructionsPlaceholder}
                  disabled={running}
                  rows={3}
                  className={textareaClass}
                />
              </Field>
            </div>
          ) : null}
        </div>
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-subtle px-6 py-4">
        {running ? (
          <Button size="md" variant="secondary" icon={<X className="h-4 w-4" />} onClick={() => void cancel()}>
            {strings.cancel}
          </Button>
        ) : (
          <>
            <Button size="md" variant="ghost" onClick={handleClose} disabled={starting}>
              {strings.close}
            </Button>
            <Button
              size="md"
              variant="primary"
              icon={<Sparkles className="h-4 w-4" />}
              busy={starting}
              disabled={!canGenerate}
              onClick={() => void start()}
            >
              {strings.generate}
            </Button>
          </>
        )}
      </div>
    </Modal>
  );
}
