import { useEffect, useState } from "react";
import { useI18n } from "../lib/I18nContext";
import type { FlowchartDiagram as FlowchartDiagramData } from "../lib/types";

type Zoom = "fit" | "actual";

/**
 * The SVG is produced only by our sanitized, deterministic Python renderer.
 * These checks are defence in depth: never inject a script-bearing payload.
 */
export function isSafeSvg(svg: unknown): svg is string {
  return (
    typeof svg === "string" &&
    svg.startsWith("<svg") &&
    !/<script[\s>]/i.test(svg) &&
    !/<foreignObject[\s>]/i.test(svg)
  );
}

function fileName(diagram: FlowchartDiagramData, index: number): string {
  const base = (diagram.title || `Diagram ${index + 1}`).trim() || `Diagram ${index + 1}`;
  return `${base.replace(/[\\/:*?"<>|]+/g, "-").replace(/\s+/g, " ").slice(0, 80)}.svg`;
}

/**
 * Shared editorial diagram frame. Used by both the dedicated
 * `yt-flowchart-json` viewer and by standard ` ```mermaid ` fences that the
 * Python dispatcher can render as editorial vector SVG.
 */
export function FlowchartCard({
  diagram,
  index,
}: {
  diagram: FlowchartDiagramData;
  index: number;
}) {
  const { t } = useI18n();
  const wide =
    diagram.width > 0 &&
    diagram.height > 0 &&
    diagram.width / diagram.height > 1.35;
  const [zoom, setZoom] = useState<Zoom>(wide ? "actual" : "fit");
  const [sourceOpen, setSourceOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setZoom(wide ? "actual" : "fit");
  }, [wide, diagram.title]);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1400);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const copySvg = async () => {
    try {
      await navigator.clipboard.writeText(diagram.svg);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  const saveSvg = () => {
    const blob = new Blob([diagram.svg], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = fileName(diagram, index);
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <figure className="flowchart-canvas" data-zoom={zoom}>
      <div className="flowchart-toolbar">
        <span className="flowchart-toolbar-label">
          {t("studio.diagram.label", { index: index + 1 })}
        </span>
        <div className="flowchart-toolbar-actions">
          <div
            className="flowchart-actions"
            role="group"
            aria-label={t("studio.diagram.actions")}
          >
            <button type="button" onClick={() => void copySvg()}>
              {copied ? t("studio.diagram.copied") : t("studio.diagram.copySvg")}
            </button>
            <button type="button" onClick={saveSvg}>
              {t("studio.diagram.saveSvg")}
            </button>
            <button
              type="button"
              aria-pressed={sourceOpen}
              onClick={() => setSourceOpen((open) => !open)}
            >
              {t("studio.diagram.viewSource")}
            </button>
          </div>
          <div
            className="flowchart-zoom"
            role="group"
            aria-label={t("studio.diagram.zoom")}
          >
            <button
              type="button"
              aria-pressed={zoom === "fit"}
              onClick={() => setZoom("fit")}
            >
              {t("studio.diagram.fit")}
            </button>
            <button
              type="button"
              aria-pressed={zoom === "actual"}
              onClick={() => setZoom("actual")}
            >
              100%
            </button>
          </div>
        </div>
      </div>
      {sourceOpen ? (
        <pre className="flowchart-source" aria-label={t("studio.diagram.svgSource")}>
          {diagram.svg}
        </pre>
      ) : null}
      <div className="flowchart-scroll">
        <div dangerouslySetInnerHTML={{ __html: diagram.svg }} />
      </div>
    </figure>
  );
}
