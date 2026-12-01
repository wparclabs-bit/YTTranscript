import { useEffect, useId, useState } from "react";
import mermaid from "mermaid";

type Theme = "dark" | "light";

const THEMES: Record<Theme, Record<string, string>> = {
  dark: {
    background: "#1b1917",
    primaryColor: "#2b2825",
    primaryTextColor: "#f3efea",
    primaryBorderColor: "#d97757",
    lineColor: "#aba398",
    secondaryColor: "#22201e",
    tertiaryColor: "#191817",
    edgeLabelBackground: "#1b1917",
    clusterBkg: "#22201e",
    clusterBorder: "#3a352f",
    nodeBorder: "#d97757",
    mainBkg: "#2b2825",
    textColor: "#f3efea",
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

export function MermaidDiagram({ chart, theme }: { chart: string; theme: Theme }) {
  const reactId = useId().replace(/[:]/g, "");
  const [svg, setSvg] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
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
  }, [chart, reactId, theme]);

  if (failed) {
    return (
      <div className="mermaid-figure">
        <div className="mb-2 text-[11px] font-medium uppercase tracking-wide text-warning">
          Diagram source (fallback)
        </div>
        <pre className="mermaid-fallback">{chart}</pre>
      </div>
    );
  }
  if (!svg) {
    return (
      <div className="mermaid-figure flex h-24 items-center justify-center text-[12px] text-muted">
        Rendering diagram…
      </div>
    );
  }
  return <div className="mermaid-figure" dangerouslySetInnerHTML={{ __html: svg }} />;
}
