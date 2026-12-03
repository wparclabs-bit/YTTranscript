import type { MouseEvent, ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Clock } from "lucide-react";
import { getBridge } from "../lib/bridge";
import { FLOWCHART_FENCE_TAG, FlowchartDiagram } from "./FlowchartDiagram";
import { MermaidDiagram } from "./MermaidDiagram";

type Theme = "dark" | "light";
const TIME_RE = /^\d{1,2}:\d{2}(?::\d{2})?$/;
const FLOWCHART_LANG = `language-${FLOWCHART_FENCE_TAG}`;
const FLOWCHART_PREVIEW_RE =
  /<!--\s*yt-flowchart-preview:start\s*-->[\s\S]*?<!--\s*yt-flowchart-preview:end\s*-->/gi;
const FLOWCHART_SIDECAR_IMG_RE =
  /^[ \t]*!\[[^\]]*\]\((?=[^)]*(?:%5BDiagram|\[Diagram))[^)]*\)[ \t]*$/gim;
const FLOWCHART_DETAILS_RE =
  /<details>\s*<summary>Flowchart Source \(YT-Transcript\)<\/summary>|<\/details>/gi;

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
  return (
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
                  title="Open this moment on YouTube"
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
        {stripFlowchartChrome(markdown)}
      </ReactMarkdown>
    </div>
  );
}
