import { useEffect, useState } from "react";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { FlowchartCard, isSafeSvg } from "./FlowchartCard";
import type { FlowchartDiagram as FlowchartDiagramData } from "../lib/types";

type Theme = "dark" | "light";

/** Mirrors `FLOWCHART_FENCE_TAG` in `src/flowchart_spec.py`. */
export const FLOWCHART_FENCE_TAG = "yt-flowchart-json";

export { FlowchartCard, isSafeSvg };

export function FlowchartDiagram({ payload, theme }: { payload: string; theme: Theme }) {
  const { t } = useI18n();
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
        <div className="flowchart-notice">{t("studio.diagram.previewUnavailable")}</div>
        <pre className="flowchart-fallback">{payload}</pre>
      </div>
    );
  }

  if (!diagrams) {
    return (
      <div className="flowchart-figure flowchart-loading">
        <span>{t("studio.diagram.renderingEditorial")}</span>
      </div>
    );
  }

  return (
    <div className="flowchart-figure">
      {diagrams.map((diagram, index) => (
        <FlowchartCard
          key={`${diagram.title}-${index}`}
          diagram={diagram}
          index={index}
        />
      ))}
    </div>
  );
}
