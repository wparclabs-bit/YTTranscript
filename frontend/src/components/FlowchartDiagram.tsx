import { useEffect, useState } from "react";
import { getBridge } from "../lib/bridge";
import type { FlowchartDiagram as FlowchartDiagramData } from "../lib/types";

type Theme = "dark" | "light";

/** Mirrors `FLOWCHART_FENCE_TAG` in `src/flowchart_spec.py`. */
export const FLOWCHART_FENCE_TAG = "yt-flowchart-json";

/**
 * The SVG is produced only by our sanitized, deterministic Python renderer.
 * These checks are defence in depth: never inject a script-bearing payload.
 */
function isSafeSvg(svg: unknown): svg is string {
  return (
    typeof svg === "string" &&
    svg.startsWith("<svg") &&
    !/<script[\s>]/i.test(svg) &&
    !/<foreignObject[\s>]/i.test(svg)
  );
}

export function FlowchartDiagram({ payload, theme }: { payload: string; theme: Theme }) {
  const [diagrams, setDiagrams] = useState<FlowchartDiagramData[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setDiagrams(null);
    setFailed(false);
    const text = "```" + FLOWCHART_FENCE_TAG + "\n" + payload.trim() + "\n```";
    getBridge()
      .render_flowchart(text, theme)
      .then((result) => {
        if (cancelled) return;
        const rendered = result.ok ? (result.data?.diagrams ?? []) : [];
        const safe = rendered.filter((diagram) => isSafeSvg(diagram.svg));
        if (safe.length) setDiagrams(safe);
        else setFailed(true);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [payload, theme]);

  if (failed) {
    return (
      <div className="flowchart-figure">
        <div className="flowchart-notice">
          Diagram preview unavailable. Showing the source payload instead.
        </div>
        <pre className="flowchart-fallback">{payload}</pre>
      </div>
    );
  }

  if (!diagrams) {
    return (
      <div className="flowchart-figure flowchart-loading">
        <span>Rendering editorial diagram…</span>
      </div>
    );
  }

  return (
    <div className="flowchart-figure">
      {diagrams.map((diagram, index) => (
        <figure
          className={`flowchart-canvas ${
            diagram.width > diagram.height ? "flowchart-canvas-wide" : "flowchart-canvas-tall"
          }`}
          key={`${diagram.title}-${index}`}
        >
          <div dangerouslySetInnerHTML={{ __html: diagram.svg }} />
        </figure>
      ))}
    </div>
  );
}
