import { useContext, useEffect, useId, useState } from "react";
import mermaid from "mermaid";
import { getBridge } from "../lib/bridge";
import { useI18n } from "../lib/I18nContext";
import { FlowchartCard, isSafeSvg } from "./FlowchartCard";
import { EditorialBatchContext } from "./editorialBatch";
import type { FlowchartDiagram as FlowchartDiagramData } from "../lib/types";

type Theme = "dark" | "light";

const THEMES: Record<Theme, Record<string, string>> = {
  // Radix Mauve Dark + Tomato (mirrors the dark CSS tokens in index.css).
  dark: {
    background: "#1a191b",
    primaryColor: "#2b292d",
    primaryTextColor: "#eeeef0",
    primaryBorderColor: "#e54d2e",
    lineColor: "#b5b2bc",
    secondaryColor: "#232225",
    tertiaryColor: "#121113",
    edgeLabelBackground: "#1a191b",
    clusterBkg: "#232225",
    clusterBorder: "#3c393f",
    nodeBorder: "#e54d2e",
    mainBkg: "#2b292d",
    textColor: "#eeeef0",
  },
  light: {
    background: "#f7f5ee",
    primaryColor: "#ffffff",
    primaryTextColor: "#1f1d1a",
    primaryBorderColor: "#c6613f",
    lineColor: "#645e55",
    secondaryColor: "#faf9f5",
    tertiaryColor: "#f3f1ea",
    edgeLabelBackground: "#faf9f5",
    clusterBkg: "#ffffff",
    clusterBorder: "#d9d3c7",
    nodeBorder: "#c6613f",
    mainBkg: "#ffffff",
    textColor: "#1f1d1a",
  },
};

let renderCounter = 0;

type EditorialState = "checking" | "supported" | "unsupported";

export function MermaidDiagram({ chart, theme }: { chart: string; theme: Theme }) {
  const { t } = useI18n();
  const reactId = useId().replace(/[:]/g, "");
  const batch = useContext(EditorialBatchContext);
  const [svg, setSvg] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [editorial, setEditorial] = useState<FlowchartDiagramData | null>(null);
  const [skill, setSkill] = useState("");
  const [state, setState] = useState<EditorialState>("checking");

  // Ask the offline Python dispatcher first: Family 1 Mermaid renders as an
  // editorial vector SVG in the same card as the dedicated flowchart viewer.
  // Inside MarkdownView the whole document is already resolved by ONE batch
  // request, so a diagram never issues its own call there.
  useEffect(() => {
    if (batch !== undefined) {
      const data = batch?.get(chart) ?? null;
      if (data?.supported && isSafeSvg(data.svg)) {
        setEditorial({
          title: data.title,
          direction: data.direction ?? undefined,
          svg: data.svg,
          width: data.width,
          height: data.height,
        });
        setSkill(data.skill ?? "");
        setState("supported");
      } else {
        setState(batch ? "unsupported" : "checking");
      }
      return;
    }
    let cancelled = false;
    setState("checking");
    getBridge()
      .render_mermaid_editorial(chart, theme)
      .then((result) => {
        if (cancelled) return;
        const data = result.ok ? result.data : null;
        if (data?.supported && isSafeSvg(data.svg)) {
          setEditorial({
            title: data.title,
            direction: data.direction ?? undefined,
            svg: data.svg,
            width: data.width,
            height: data.height,
          });
          setSkill(data.skill ?? "");
          setState("supported");
        } else {
          setState("unsupported");
        }
      })
      .catch(() => {
        if (!cancelled) setState("unsupported");
      });
    return () => {
      cancelled = true;
    };
  }, [batch, chart, theme]);

  // Bundled Mermaid is only used when the dispatcher cannot draw this fence.
  useEffect(() => {
    if (state !== "unsupported") return;
    let cancelled = false;
    setSvg(null);
    setFailed(false);
    renderCounter += 1;
    const id = `mermaid-${reactId}-${renderCounter}`;
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: "base",
      fontFamily: "Host Grotesk, Carlito, Segoe UI, sans-serif",
      themeVariables: THEMES[theme],
      flowchart: { curve: "basis", htmlLabels: true, nodeSpacing: 30, rankSpacing: 34 },
    });
    mermaid
      .render(id, chart)
      .then((result) => {
        if (!cancelled) setSvg(result.svg);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      document.getElementById(id)?.remove();
    };
  }, [chart, reactId, state, theme]);

  if (state === "supported" && editorial) {
    return (
      <div className="flowchart-figure" data-skill={skill || undefined}>
        <FlowchartCard diagram={editorial} index={0} />
      </div>
    );
  }

  if (failed) {
    return (
      <div className="mermaid-figure">
        <div className="mb-2 text-[11px] font-medium uppercase tracking-wide text-warning">
          {t("studio.diagram.fallbackSource")}
        </div>
        <pre className="mermaid-fallback">{chart}</pre>
      </div>
    );
  }

  if (!svg) {
    return (
      <div className="mermaid-figure flex h-24 items-center justify-center text-[12px] text-muted">
        {t("studio.diagram.rendering")}
      </div>
    );
  }

  return <div className="mermaid-figure" dangerouslySetInnerHTML={{ __html: svg }} />;
}
