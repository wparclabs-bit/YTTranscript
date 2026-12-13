import { useEffect, useMemo, useState } from "react";
import type { MouseEvent, ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Clock } from "lucide-react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import type { MermaidEditorialRender } from "../lib/types";
import { FLOWCHART_FENCE_TAG, FlowchartDiagram } from "./FlowchartDiagram";
import { MermaidDiagram } from "./MermaidDiagram";
import { EditorialBatchContext } from "./editorialBatch";
import type { EditorialBatchMap } from "./editorialBatch";

type Theme = "dark" | "light";
const TIME_RE = /^\d{1,2}:\d{2}(?::\d{2})?$/;
const FLOWCHART_LANG = `language-${FLOWCHART_FENCE_TAG}`;
const FLOWCHART_PREVIEW_RE =
  /<!--\s*yt-flowchart-preview:start\s*-->[\s\S]*?<!--\s*yt-flowchart-preview:end\s*-->/gi;
const FLOWCHART_SIDECAR_IMG_RE =
  /^[ \t]*!\[[^\]]*\]\((?=[^)]*(?:%5BDiagram|\[Diagram))[^)]*\)[ \t]*$/gim;
const FLOWCHART_DETAILS_RE =
  /<details>\s*<summary>Flowchart Source \(YT-Transcript\)<\/summary>|<\/details>/gi;
const MERMAID_FENCE_RE = /```mermaid[ \t]*\r?\n([\s\S]*?)```/g;

const UNSUPPORTED: MermaidEditorialRender = {
  supported: false,
  skill: null,
  title: "",
  direction: null,
  svg: "",
  width: 0,
  height: 0,
};

/**
 * Hybrid `.md` files carry a Mermaid preview for Obsidian plus a collapsed JSON
 * source. Inside the Studio the live, theme-aware diagram replaces both, so drop
 * the preview block, any legacy sidecar image links and the `<details>` wrapper
 * while keeping the JSON fence for the viewer.
 */
function stripFlowchartChrome(markdown: string): string {
  if (!markdown.includes(FLOWCHART_FENCE_TAG)) return markdown;
  return markdown
    .replace(FLOWCHART_PREVIEW_RE, "")
    .replace(FLOWCHART_SIDECAR_IMG_RE, "")
    .replace(FLOWCHART_DETAILS_RE, "")
    .replace(/\n{3,}/g, "\n\n");
}

function mermaidFences(markdown: string): string[] {
  const sources: string[] = [];
  for (const match of markdown.matchAll(MERMAID_FENCE_RE)) {
    sources.push(match[1].replace(/\n$/, ""));
  }
  return sources;
}

function openExternal(event: MouseEvent, href?: string) {
  if (!href || !/^https?:\/\//i.test(href)) return;
  event.preventDefault();
  void getBridge().open_external_url(href);
}

type MarkdownProps = {
  markdown: string;
  theme: Theme;
};

function CodeBlock({ className, children }: { className?: string; children?: ReactNode }) {
  return <code className={className}>{children}</code>;
}

export function MarkdownView({ markdown, theme }: MarkdownProps) {
  const { t } = useI18n();
  const body = useMemo(() => stripFlowchartChrome(markdown), [markdown]);
  const fences = useMemo(() => mermaidFences(body), [body]);
  // Exactly one batch request per rendered document instead of one call per
  // diagram; each MermaidDiagram then reads its own result from this map.
  const [batch, setBatch] = useState<EditorialBatchMap | null>(null);

  useEffect(() => {
    if (!fences.length) {
      setBatch(new Map());
      return;
    }
    let cancelled = false;
    setBatch(null);
    const items = fences.map((source, index) => ({ id: `mermaid-${index}`, source }));
    getBridge()
      .render_mermaid_editorial_batch(items, theme)
      .then((result) => {
        if (cancelled) return;
        const results = result.ok ? result.data?.results ?? [] : [];
        const byId = new Map(results.map((entry) => [entry.id, entry]));
        const map: EditorialBatchMap = new Map();
        items.forEach((item) => {
          map.set(item.source, byId.get(item.id) ?? UNSUPPORTED);
        });
        setBatch(map);
      })
      .catch(() => {
        if (!cancelled) setBatch(new Map());
      });
    return () => {
      cancelled = true;
    };
  }, [fences, theme]);

  return (
    <EditorialBatchContext.Provider value={batch}>
      <div className="md-body">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            img({ src, alt }) {
              if (src && /(?:%5BDiagram|\[Diagram)/i.test(src)) return null;
              return <img src={src} alt={alt ?? ""} />;
            },
            a({ href, children }) {
              const text = String(children);
              if (TIME_RE.test(text.trim())) {
                return (
                  <a
                    href={href}
                    target="_blank"
                    rel="noreferrer"
                    className="timestamp-pill"
                    title={t("studio.diagram.openMoment")}
                    onClick={(event) => openExternal(event, href)}
                  >
                    <Clock className="h-2.5 w-2.5" />
                    {text}
                  </a>
                );
              }
              return (
                <a href={href} target="_blank" rel="noreferrer" onClick={(event) => openExternal(event, href)}>
                  {children}
                </a>
              );
            },
            pre({ children }) {
              const first = Array.isArray(children) ? children[0] : children;
              const childProps = (first as { props?: { className?: string } } | undefined)?.props;
              const language = childProps?.className ?? "";
              if (
                language.includes("language-mermaid") ||
                language.includes(FLOWCHART_LANG)
              ) {
                return <>{children}</>;
              }
              return <pre>{children}</pre>;
            },
            code({ className, children }) {
              if (className?.includes(FLOWCHART_LANG)) {
                return (
                  <FlowchartDiagram
                    payload={String(children).replace(/\n$/, "")}
                    theme={theme}
                  />
                );
              }
              if (className?.includes("language-mermaid")) {
                return (
                  <MermaidDiagram
                    chart={String(children).replace(/\n$/, "")}
                    theme={theme}
                  />
                );
              }
              return <CodeBlock className={className}>{children}</CodeBlock>;
            },
          }}
        >
          {body}
        </ReactMarkdown>
      </div>
    </EditorialBatchContext.Provider>
  );
}
