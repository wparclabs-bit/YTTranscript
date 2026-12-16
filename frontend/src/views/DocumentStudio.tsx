import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ChevronDown,
  Clipboard,
  ExternalLink,
  FileDown,
  FileText,
  FolderSearch,
  Pencil,
  RefreshCw,
  Sparkles,
  Trash2,
  Wand2,
} from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { validateRenameTitle } from "../lib/libraryState";
import { getMetaSummaryStrings, strategyLabel } from "../lib/metaSummaryI18n";
import { stripLeadingYamlFrontmatter } from "../lib/metaSummaryState";
import { isTokenUsage } from "../lib/tokenUsage";
import type { JobState, LibraryItem, Preset, TokenUsage } from "../lib/types";
import {
  Badge,
  Button,
  EmptyState,
  IconButton,
  Select,
  Toggle,
  inputClass,
} from "../components/ui";
import { MarkdownView } from "../components/MarkdownView";
import { TokenUsagePill } from "../components/TokenUsagePill";

type Theme = "dark" | "light";

type DocumentStudioProps = {
  item: LibraryItem | null;
  presets: Preset[];
  theme: Theme;
  job: JobState | null;
  onJobStarted: () => void;
  onLibraryChanged: (preferredId?: string) => void;
  onToast: (message: string) => void;
};

export function DocumentStudio({
  item,
  presets,
  theme,
  job,
  onJobStarted,
  onLibraryChanged,
  onToast,
}: DocumentStudioProps) {
  const bridge = getBridge();
  const { lang, t, formatError } = useI18n();
  const [tab, setTab] = useState<"summary" | "transcript">("summary");
  const [summaryIndex, setSummaryIndex] = useState(0);
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [usage, setUsage] = useState<TokenUsage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [resummarizeOpen, setResummarizeOpen] = useState(false);
  const [rsPreset, setRsPreset] = useState("exhaustive");
  const [rsOverwrite, setRsOverwrite] = useState(false);
  const [rsPdf, setRsPdf] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [notionPageUrl, setNotionPageUrl] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  const [deleteArm, setDeleteArm] = useState(false);
  const [provenanceOpen, setProvenanceOpen] = useState(true);

  const flowchartMatch = markdown?.match(/```yt-flowchart-json[ \t]*\r?\n([\s\S]*?)```/);
  const isFlowchart = tab === "summary" && Boolean(flowchartMatch);
  const flowchartJson = flowchartMatch?.[1]?.trim() ?? "";

  useEffect(() => {
    setTab(item?.summaries.length ? "summary" : "transcript");
    setSummaryIndex(0);
    setRenaming(false);
    setRenameDraft(item?.title ?? "");
    setRenameError(null);
    setDeleteArm(false);
    setProvenanceOpen(true);
  }, [item?.id, item?.summaries.length]);

  const selectedSummary = item?.summaries[summaryIndex] ?? null;

  useEffect(() => {
    setNotionPageUrl(null);
  }, [item?.id, selectedSummary?.md_path]);
  const docPath = useMemo(() => {
    if (!item) return null;
    if (tab === "summary" && selectedSummary) return selectedSummary.md_path;
    return item.transcript_path;
  }, [item, tab, selectedSummary]);

  useEffect(() => {
    if (!docPath) {
      setMarkdown(null);
      setUsage(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setError(null);
    setUsage(null);
    bridge
      .read_library_document(docPath)
      .then((result) => {
        if (cancelled) return;
        if (result.ok) {
          setMarkdown(result.data?.text ?? "");
          const metadataUsage = result.data?.metadata?.usage;
          setUsage(isTokenUsage(metadataUsage) ? metadataUsage : null);
        } else {
          setError(formatError(result, t("studio.couldNotRead")));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [bridge, docPath]);

  if (!item) {
    return (
      <div className="mx-auto w-full max-w-[980px] px-8 py-8">
        <EmptyState
          icon={<FileText className="h-5 w-5" />}
          title={t("studio.selectItemTitle")}
          description={t("studio.selectItemDesc")}
        />
      </div>
    );
  }

  const canSummarize = Boolean(item.transcript_path);
  const isMeta = item.source_type === "meta_summary";
  // Provenance chrome follows the interface language; the recorded output
  // language below stays a content fact and is never rewritten.
  const metaStrings = getMetaSummaryStrings(lang);
  const metaSourceCount = item.meta?.source_count ?? item.meta?.sources?.length ?? 0;
  const pdfPath = selectedSummary?.pdf_path ?? null;
  const pdfRunning = job?.job === "summary" && job.stage === "exporting_pdf";
  const htmlRunning = job?.job === "summary" && job.stage === "exporting_html";
  const bundleRunning = job?.job === "summary" && job.stage === "exporting_bundle";
  const obsidianRunning = job?.job === "summary" && job.stage === "exporting_obsidian";
  const notionRunning = job?.job === "summary" && job.stage === "exporting_notion";

  // `libraryState` reasons stay canonical English (unit-tested); localize
  // the three known messages at this presentation layer.
  const localizeRenameReason = (reason: string | null): string | null => {
    if (!reason) return null;
    if (reason === "Title cannot be empty.") return t("studio.renameEmpty");
    if (reason === "Title cannot contain / or \\ or control characters.") {
      return t("studio.renameBadChars");
    }
    if (reason.startsWith("Title is too long")) {
      return t("studio.renameTooLong", { max: 200 });
    }
    return reason;
  };

  const copyMarkdown = async () => {
    if (!markdown) return;
    const text = isFlowchart && flowchartJson ? flowchartJson : markdown;
    try {
      await navigator.clipboard.writeText(text);
      onToast(
        isFlowchart && flowchartJson
          ? t("studio.flowchartCopied")
          : t("studio.markdownCopied"),
      );
    } catch {
      onToast(t("studio.clipboardFailed"));
    }
  };

  const showInFolder = async () => {
    if (!docPath) return;
    const result = await bridge.reveal_in_explorer(docPath);
    if (!result.ok) onToast(formatError(result, t("studio.couldNotReveal")));
  };

  const startRename = () => {
    setRenameDraft(item.title);
    setRenameError(null);
    setDeleteArm(false);
    setRenaming(true);
  };

  const cancelRename = () => {
    setRenaming(false);
    setRenameDraft(item.title);
    setRenameError(null);
  };

  const saveRename = async (event?: FormEvent) => {
    event?.preventDefault();
    const validation = validateRenameTitle(renameDraft);
    if (!validation.ok) {
      setRenameError(localizeRenameReason(validation.reason));
      return;
    }
    if (validation.title === item.title) {
      cancelRename();
      return;
    }
    setBusyAction("rename");
    const result = await bridge.rename_library_item(item.id, validation.title);
    setBusyAction(null);
    if (result.ok && result.data) {
      setRenaming(false);
      setRenameError(null);
      onLibraryChanged(result.data.item.id);
      onToast(t("studio.renamedTo", { title: validation.title }));
    } else {
      setRenameError(formatError(result, t("studio.couldNotRename")));
    }
  };

  const confirmDelete = async () => {
    setBusyAction("delete");
    const result = await bridge.delete_library_item(item.id);
    setBusyAction(null);
    if (result.ok) {
      setDeleteArm(false);
      onToast(t("studio.deletedItem", { title: item.title }));
      onLibraryChanged();
    } else {
      onToast(formatError(result, t("studio.couldNotDelete")));
    }
  };

  const exportPdf = async () => {
    if (!selectedSummary) return;
    setBusyAction("pdf");
    const result = await bridge.export_single_pdf(selectedSummary.md_path);
    setBusyAction(null);
    if (result.ok) {
      onToast(t("studio.pdfStarted"));
    } else {
      onToast(formatError(result, t("studio.pdfFailed")));
    }
  };

  const exportHtml = async () => {
    if (!selectedSummary) return;
    setBusyAction("reader");
    const result = await bridge.export_markdown_to_html(selectedSummary.md_path, theme);
    setBusyAction(null);
    if (result.ok) {
      onToast(t("studio.htmlStarted"));
    } else {
      onToast(formatError(result, t("studio.htmlFailed")));
    }
  };

  const exportObsidian = async () => {
    if (!selectedSummary) return;
    setBusyAction("obsidian");
    const result = await bridge.export_summary_to_obsidian(selectedSummary.md_path);
    setBusyAction(null);
    if (result.ok) {
      onToast(
        t("studio.obsidianDone", {
          path: result.data?.path ?? t("studio.vaultFallback"),
        }),
      );
      onLibraryChanged();
    } else {
      onToast(formatError(result, t("studio.obsidianFailed")));
    }
  };

  const exportNotion = async () => {
    if (!selectedSummary) return;
    setBusyAction("notion");
    const result = await bridge.export_summary_to_notion(selectedSummary.md_path);
    setBusyAction(null);
    if (result.ok) {
      const pageUrl = result.data?.page_url || result.data?.url || "";
      if (pageUrl) setNotionPageUrl(pageUrl);
      onToast(pageUrl ? t("studio.notionCreatedUrl", { url: pageUrl }) : t("studio.notionCreated"));
      onLibraryChanged();
    } else {
      onToast(formatError(result, t("studio.notionFailed")));
    }
  };

  const exportBundle = async () => {
    if (!selectedSummary) return;
    setBusyAction("bundle");
    const result = await bridge.export_document_bundle(selectedSummary.md_path);
    setBusyAction(null);
    if (result.ok) {
      onToast(
        t("studio.bundleStarted", {
          folder: result.data?.folder ?? t("studio.summaryFolderFallback"),
        }),
      );
    } else {
      onToast(formatError(result, t("studio.bundleFailed")));
    }
  };

  const exportDiagram = async (kind: "svg" | "html") => {
    if (!selectedSummary) return;
    setBusyAction(kind);
    const result =
      kind === "svg"
        ? await bridge.export_flowchart_svg(selectedSummary.md_path, theme)
        : await bridge.export_flowchart_html(selectedSummary.md_path, theme);
    setBusyAction(null);
    if (!result.ok) {
      onToast(
        formatError(result, t("studio.couldNotExportKind", { kind: kind.toUpperCase() })),
      );
      return;
    }
    onToast(
      kind === "svg" ? t("studio.diagramSvgDone") : t("studio.diagramHtmlDone"),
    );
  };

  const runSummarize = async () => {
    if (!item.transcript_path) return;
    setBusyAction("summary");
    const result = await bridge.start_summary_batch(
      [item.transcript_path],
      rsPreset,
      null,
      rsOverwrite,
      rsPdf,
    );
    setBusyAction(null);
    if (result.ok) {
      setResummarizeOpen(false);
      onJobStarted();
    } else {
      onToast(formatError(result, t("studio.couldNotStartSummary")));
    }
  };

  const exportBusy =
    busyAction === "pdf" ||
    busyAction === "reader" ||
    busyAction === "bundle" ||
    busyAction === "obsidian" ||
    busyAction === "notion" ||
    pdfRunning ||
    htmlRunning ||
    bundleRunning ||
    obsidianRunning ||
    notionRunning;
  // M1.4: native PDF/HTML export exists only where the host reports it.
  const exportMenuAll = [
    {
      key: "pdf",
      label: t("studio.exportPdf"),
      hint: ".pdf",
      run: exportPdf,
      disabled: !selectedSummary || pdfRunning,
    },
    {
      key: "html",
      label: t("studio.exportHtml"),
      hint: ".html",
      run: exportHtml,
      disabled: !selectedSummary || htmlRunning,
    },
    {
      key: "bundle",
      label: t("studio.exportBundle"),
      hint: t("studio.bundleHint"),
      run: exportBundle,
      disabled: !selectedSummary || bundleRunning,
    },
    {
      key: "obsidian",
      label: t("studio.exportObsidian"),
      hint: t("studio.obsidianHint"),
      run: exportObsidian,
      disabled: !selectedSummary || obsidianRunning,
    },
    {
      key: "notion",
      label: t("studio.exportNotion"),
      hint: t("studio.notionHint"),
      run: exportNotion,
      disabled: !selectedSummary || notionRunning,
    },
    ...(isFlowchart
      ? [
          {
            key: "svg",
            label: t("studio.exportSvg"),
            hint: ".svg",
            run: () => exportDiagram("svg"),
            disabled: !selectedSummary || busyAction === "svg",
          },
          {
            key: "diagram-html",
            label: t("studio.diagramHtml"),
            hint: ".html",
            run: () => exportDiagram("html"),
            disabled: !selectedSummary || busyAction === "html",
          },
        ]
      : []),
  ];
  const caps = bridge.capabilities;
  const exportMenu = exportMenuAll.filter(
    (entry) =>
      (entry.key !== "pdf" || caps.can_export_pdf) &&
      (entry.key !== "html" || caps.can_export_html),
  );

  return (
    <div className="flex h-full flex-col">
      <header className="sticky top-0 z-10 border-b border-subtle bg-app/95 px-8 pb-3 pt-5 backdrop-blur">
        <div className="mx-auto w-full max-w-[900px]">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              {renaming ? (
                <form onSubmit={(event) => void saveRename(event)} className="flex flex-wrap items-center gap-2">
                  <input
                    autoFocus
                    value={renameDraft}
                    onChange={(event) => {
                      setRenameDraft(event.target.value);
                      if (renameError) setRenameError(null);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "Escape") {
                        event.preventDefault();
                        cancelRename();
                      }
                    }}
                    aria-label={t("studio.newTitle")}
                    aria-invalid={renameError ? true : undefined}
                    className={`${inputClass} max-w-[420px]`}
                    disabled={busyAction === "rename"}
                  />
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    busy={busyAction === "rename"}
                  >
                    {t("common.save")}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={cancelRename}
                    disabled={busyAction === "rename"}
                  >
                    {t("common.cancel")}
                  </Button>
                  {renameError ? (
                    <p role="alert" className="w-full text-[12px] text-danger">
                      {renameError}
                    </p>
                  ) : null}
                </form>
              ) : (
                <div className="flex items-start gap-1.5">
                  <h1 className="font-display text-[26px] font-normal leading-tight tracking-[-0.015em] text-ink">
                    {item.title}
                  </h1>
                  <IconButton label={t("studio.renameItem")} onClick={startRename} className="mt-1 shrink-0">
                    <Pencil className="h-3.5 w-3.5" />
                  </IconButton>
                </div>
              )}
              <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-muted">
                <span>{item.channel}</span>
                <span className="text-border-strong">·</span>
                <span className="font-mono tabular-nums">{item.date}</span>
                {item.url ? (
                  <>
                    <span className="text-border-strong">·</span>
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-accent-text hover:text-accent-text-hover"
                      onClick={(event) => {
                        event.preventDefault();
                        void bridge.open_external_url(item.url);
                      }}
                    >
                      {t("studio.youtube")} <ExternalLink className="h-3 w-3" />
                    </a>
                  </>
                ) : null}
                {pdfPath ? <Badge tone="warning">{t("studio.pdfReady")}</Badge> : null}
                <TokenUsagePill usage={usage} />
                {isMeta && item.meta?.mode_label ? (
                  <Badge tone="accent" className="px-1.5 py-0">
                    {item.meta.mode_label}
                  </Badge>
                ) : null}
                {isMeta && item.meta ? (
                  <span className="inline-flex items-center rounded-full border border-subtle bg-input px-2 py-0.5 font-mono text-[11px] tabular-nums text-secondary">
                    {metaSourceCount} {metaStrings.sourcesWord}
                  </span>
                ) : null}
                {notionPageUrl ? (
                  <>
                    <span className="text-border-strong">·</span>
                    <a
                      href={notionPageUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-accent-text hover:text-accent-text-hover"
                      onClick={(event) => {
                        event.preventDefault();
                        void bridge.open_external_url(notionPageUrl);
                      }}
                    >
                      {t("studio.notionPage")} <ExternalLink className="h-3 w-3" />
                    </a>
                  </>
                ) : null}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {!isMeta ? (
                <Button
                  size="sm"
                  icon={<Wand2 className="h-3.5 w-3.5" />}
                  disabled={!canSummarize}
                  onClick={() => {
                    setRsPreset(presets[0]?.id ?? "exhaustive");
                    setResummarizeOpen((open) => !open);
                  }}
                >
                  {t("studio.resummarize")}
                </Button>
              ) : null}
              <div className="relative">
                <Button
                  size="sm"
                  icon={<FileDown className="h-3.5 w-3.5" />}
                  busy={exportBusy}
                  disabled={!selectedSummary}
                  aria-expanded={exportOpen}
                  aria-haspopup="menu"
                  onClick={() => setExportOpen((open) => !open)}
                >
                  {t("studio.export")}
                </Button>
                {exportOpen ? (
                  <>
                    <div
                      className="fixed inset-0 z-10"
                      aria-hidden
                      onClick={() => setExportOpen(false)}
                    />
                    <div
                      role="menu"
                      className="absolute right-0 z-20 mt-1 w-52 overflow-hidden rounded-lg border border-subtle bg-surface py-1 shadow-lg"
                    >
                      {exportMenu.map((entry) => (
                        <button
                          key={entry.key}
                          type="button"
                          role="menuitem"
                          disabled={entry.disabled}
                          onClick={() => {
                            setExportOpen(false);
                            void entry.run();
                          }}
                          className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-[12px] text-secondary transition-colors hover:bg-hover hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          <span>{entry.label}</span>
                          <span className="font-mono text-[11px] text-muted">{entry.hint}</span>
                        </button>
                      ))}
                    </div>
                  </>
                ) : null}
              </div>
              <IconButton
                label={isFlowchart && flowchartJson ? t("studio.copyJson") : t("studio.copyMarkdown")}
                onClick={copyMarkdown}
                disabled={!markdown}
              >
                <Clipboard className="h-4 w-4" />
              </IconButton>
              <IconButton label={t("studio.showInFolder")} onClick={showInFolder} disabled={!docPath}>
                <FolderSearch className="h-4 w-4" />
              </IconButton>
              <Button
                size="sm"
                variant="danger"
                icon={<Trash2 className="h-3.5 w-3.5" />}
                disabled={deleteArm || busyAction === "delete"}
                onClick={() => {
                  setRenaming(false);
                  setDeleteArm(true);
                }}
              >
                {t("studio.delete")}
              </Button>
            </div>
          </div>

          {deleteArm ? (
            <div
              role="group"
              aria-label={t("studio.confirmDeleteLabel")}
              className="mt-3 flex flex-wrap items-center gap-2 rounded-lg border border-danger/30 bg-danger/10 px-3 py-2.5"
            >
              <p className="min-w-0 flex-1 text-[12px] leading-relaxed text-ink">
                <span className="font-medium">{t("studio.deleteQuestion")}</span>{" "}
                <span className="text-secondary">
                  {t("studio.deleteDescription", { title: item.title })}
                </span>
              </p>
              <Button
                size="sm"
                variant="danger"
                busy={busyAction === "delete"}
                onClick={() => void confirmDelete()}
              >
                {t("studio.confirmDelete")}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={busyAction === "delete"}
                onClick={() => setDeleteArm(false)}
              >
                {t("common.cancel")}
              </Button>
            </div>
          ) : null}

          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <div role="tablist" aria-label={t("studio.documentTabs")} className="inline-flex rounded-lg border border-subtle bg-input p-0.5">
              <button
                type="button"
                role="tab"
                id="doc-tab-summary"
                aria-selected={tab === "summary"}
                aria-controls="doc-panel"
                onClick={() => setTab("summary")}
                className={`rounded-md px-3 py-1 text-[12px] font-medium transition-colors duration-150 ${
                  tab === "summary" ? "bg-surface text-ink shadow-sm" : "text-secondary hover:text-ink"
                }`}
              >
                {t("studio.summaryTab")}
              </button>
              {!isMeta ? (
                <button
                  type="button"
                  role="tab"
                  id="doc-tab-transcript"
                  aria-selected={tab === "transcript"}
                  aria-controls="doc-panel"
                  onClick={() => setTab("transcript")}
                  className={`rounded-md px-3 py-1 text-[12px] font-medium transition-colors duration-150 ${
                    tab === "transcript" ? "bg-surface text-ink shadow-sm" : "text-secondary hover:text-ink"
                  }`}
                >
                  {t("studio.transcriptTab")}
                </button>
              ) : null}
            </div>
            {tab === "summary" && item.summaries.length > 1 ? (
              <div className="flex flex-wrap items-center gap-1.5">
                {item.summaries.map((summary, index) => (
                  <button
                    key={summary.md_path}
                    onClick={() => setSummaryIndex(index)}
                    className={`rounded-full border px-2.5 py-1 text-[11px] font-medium transition-colors duration-150 ${
                      index === summaryIndex
                        ? "border-accent/40 bg-accent-soft text-accent-text"
                        : "border-subtle bg-input text-secondary hover:text-ink"
                    }`}
                  >
                    {summary.preset_tag}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      </header>

      {resummarizeOpen ? (
        <div className="border-b border-subtle bg-surface/60 px-8 py-3">
          <div className="mx-auto flex w-full max-w-[900px] flex-wrap items-end gap-3">
            <label className="min-w-[190px] flex-1">
              <span className="mb-1 block text-[11px] font-medium text-secondary">{t("studio.preset")}</span>
              <Select
                aria-label={t("studio.preset")}
                value={rsPreset}
                onChange={setRsPreset}
                options={presets.map((preset) => ({ value: preset.id, label: preset.name }))}
              />
            </label>
            <div className="flex items-center gap-4 pb-1">
              <Toggle checked={rsOverwrite} onChange={setRsOverwrite} label={t("studio.overwriteExisting")} />
              <Toggle checked={rsPdf} onChange={setRsPdf} label={t("studio.exportPdf")} />
            </div>
            <Button
              variant="primary"
              size="sm"
              busy={busyAction === "summary"}
              icon={<Sparkles className="h-3.5 w-3.5" />}
              onClick={runSummarize}
            >
              {t("studio.generateSummary")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setResummarizeOpen(false)}>
              {t("common.close")}
            </Button>
          </div>
        </div>
      ) : null}

      <div
        role="tabpanel"
        id="doc-panel"
        aria-labelledby={tab === "summary" ? "doc-tab-summary" : "doc-tab-transcript"}
        className="min-h-0 flex-1 overflow-y-auto"
      >
        <div className="mx-auto w-full max-w-[740px] px-8 py-7">
          {isMeta && item.meta ? (
            <section
              aria-label={metaStrings.provenanceTitle}
              className="mb-5 overflow-hidden rounded-xl border border-subtle bg-surface"
            >
              <button
                type="button"
                aria-expanded={provenanceOpen}
                onClick={() => setProvenanceOpen((value) => !value)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors duration-150 hover:bg-hover"
              >
                <span className="text-[13px] font-semibold text-ink">
                  {metaStrings.synthesizedFrom(metaSourceCount)}
                </span>
                <ChevronDown
                  className={`h-4 w-4 shrink-0 text-muted transition-transform duration-150 ${provenanceOpen ? "rotate-180" : ""}`}
                />
              </button>
              {provenanceOpen ? (
              <div className="border-t border-subtle px-4 py-3">
              <dl className="grid gap-2 text-[12px] sm:grid-cols-2">
                <div>
                  <dt className="text-muted">{metaStrings.modeLabel}</dt>
                  <dd className="mt-0.5 font-medium text-ink">
                    {item.meta.mode_label || item.meta.mode || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">{metaStrings.strategy}</dt>
                  <dd className="mt-0.5 font-medium text-ink">
                    {item.meta.strategy ? strategyLabel(metaStrings, item.meta.strategy) : "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">{metaStrings.outputLanguage}</dt>
                  <dd className="mt-0.5 font-medium text-ink">
                    {item.meta.output_language === "id" ? "Indonesia" : "English"}
                  </dd>
                </div>
                <div>
                  <dt className="text-muted">{metaStrings.sourceCount}</dt>
                  <dd className="mt-0.5 font-mono font-medium tabular-nums text-ink">
                    {item.meta.source_count ?? item.meta.sources?.length ?? 0}
                  </dd>
                </div>
                {item.meta.focus_topic ? (
                  <div className="sm:col-span-2">
                    <dt className="text-muted">{metaStrings.focusTopic}</dt>
                    <dd className="mt-0.5 text-ink">{item.meta.focus_topic}</dd>
                  </div>
                ) : null}
              </dl>
              {item.meta.sources?.length ? (
                <ol className="mt-3 space-y-1.5 border-t border-subtle pt-3">
                  {item.meta.sources.map((source) => (
                    <li key={`${source.ref}-${source.id}`} className="flex items-start gap-2">
                      <span className="mt-0.5 shrink-0 font-mono text-[11px] font-medium tabular-nums text-accent-text">
                        [{source.ref}]
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-baseline gap-1.5">
                          <span className="truncate text-[12px] font-medium text-ink" title={source.title}>
                            {source.title}
                          </span>
                          <span className="shrink-0 text-[12px] text-muted">—</span>
                          <span className="truncate text-[12px] text-muted">{source.channel}</span>
                        </span>
                        <span className="block truncate text-[11px] text-muted">
                          <span className="font-mono tabular-nums">{source.date}</span> · {source.source_type}
                        </span>
                      </span>
                      {source.url ? (
                        <a
                          href={source.url}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(event) => {
                            event.preventDefault();
                            if (/^https?:\/\//i.test(source.url)) {
                              void bridge.open_external_url(source.url);
                            }
                          }}
                          className="inline-flex shrink-0 items-center gap-1 text-[12px] font-medium text-accent-text transition-colors hover:text-accent-text-hover"
                        >
                          {t("studio.openSource")} <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : null}
                    </li>
                  ))}
                </ol>
              ) : null}
              </div>
              ) : null}
            </section>
          ) : null}
          {tab === "summary" && item.summaries.length === 0 ? (
            <div className="rounded-xl border border-accent/30 bg-accent-soft px-5 py-4">
              <div className="flex items-start gap-3">
                <div className="mt-0.5 flex h-8 w-8 items-center justify-center rounded-full bg-accent text-on-accent">
                  <Sparkles className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <h3 className="text-[14px] font-semibold text-ink">{t("studio.noSummaryTitle")}</h3>
                  <p className="mt-1 text-[12px] leading-relaxed text-secondary">
                    {t("studio.noSummaryDesc")}
                  </p>
                  {!resummarizeOpen ? (
                    <Button
                      variant="primary"
                      size="sm"
                      className="mt-3"
                      disabled={!canSummarize}
                      onClick={() => {
                        setRsPreset(presets[0]?.id ?? "exhaustive");
                        setResummarizeOpen(true);
                      }}
                    >
                      {t("studio.generateSummary")}
                    </Button>
                  ) : null}
                </div>
              </div>
            </div>
          ) : loading ? (
            <div className="flex items-center gap-2 text-[13px] text-muted">
              <RefreshCw className="h-4 w-4 animate-spin" /> {t("studio.loadingDocument")}
            </div>
          ) : error ? (
            <div className="rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-[13px] text-danger">
              {error}
            </div>
          ) : markdown ? (
            <MarkdownView markdown={isMeta ? stripLeadingYamlFrontmatter(markdown) : markdown} theme={theme} />
          ) : (
            <EmptyState
              icon={<FileText className="h-5 w-5" />}
              title={t("studio.documentUnavailableTitle")}
              description={t("studio.documentUnavailableDesc")}
            />
          )}
        </div>
      </div>
    </div>
  );
}
