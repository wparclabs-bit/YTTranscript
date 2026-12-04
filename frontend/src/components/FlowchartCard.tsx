import { useEffect, useState } from "react";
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
  const wide =
    diagram.width > 0 &&
    diagram.height > 0 &&
    diagram.width / diagram.height > 1.35;
  const [zoom, setZoom] = useState<Zoom>(wide ? "actual" : "fit");

  useEffect(() => {
    setZoom(wide ? "actual" : "fit");
  }, [wide, diagram.title]);

  return (
    <figure className="flowchart-canvas" data-zoom={zoom}>
      <div className="flowchart-toolbar">
        <span className="flowchart-toolbar-label">Diagram {index + 1}</span>
        <div className="flowchart-zoom" role="group" aria-label="Diagram zoom">
          <button
            type="button"
            aria-pressed={zoom === "fit"}
            onClick={() => setZoom("fit")}
          >
            Fit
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
      <div className="flowchart-scroll">
        <div dangerouslySetInnerHTML={{ __html: diagram.svg }} />
      </div>
    </figure>
  );
}
