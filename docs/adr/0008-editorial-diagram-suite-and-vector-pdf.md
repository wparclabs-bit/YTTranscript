# Editorial diagram suite: 18 skills, portable Mermaid, and vector-native PDF

Status: accepted - **2026-12-05** (released in `v1.4.0`, release commit `4540189`, tag `v1.4.0`).
Extends and supersedes [`0007-editorial-flowchart-engine.md`](0007-editorial-flowchart-engine.md)
for suite-level scope; 0007 remains normative for the dedicated Flowchart JSON v1 preset.

## Context

v1.3 shipped one structured preset (`yt-flowchart-json`) that rendered a small, validated JSON
schema as deterministic vector SVG. Every other preset still emitted free-form Mermaid, which meant
the PDF had to fetch a PNG from `mermaid.ink` (falling back to `kroki.io`) and rasterize it, and the
Studio preview depended on the bundled Mermaid JS. Three problems followed from that split:

1. **Two visual languages.** Structured presets looked editorial and portable presets did not.
2. **Network and rasterization in the export path.** A missing connection degraded a PDF, and the
   legacy Story route embedded one bitmap per diagram (the v1.3 M1 probe reached ~4.4 MB and split a
   tall diagram across 4–8 pages).
3. **No predictable geometry.** Mermaid chooses its own layout, so labels could clip and edges could
   cross nodes; we could not assert print invariants.

At the same time the v1.3 JSON-schema route could not cover the diagram types a transcript actually
needs (org charts, mind maps, cause-and-effect, sequence, lifecycle, schema and charts). Teaching the
model one giant schema would have made prompts brittle and the repair code unmaintainable.

## Decision

**Keep the `.md` portable; render editorially at render time.** A summary keeps standard Mermaid in
the saved file, with a single comment on line 1 naming the skill:

````markdown
```mermaid
%% editorial: architecture
flowchart TD
  subgraph edge [Client Edge]
    A["Browser"] --> B["CDN"]
  end
```
````

Obsidian and GitHub ignore the comment; YT-Transcript reads it and draws the matching editorial SVG.
Detection is directive-first, then header inference (`flowchart`/`graph`, `sequenceDiagram`,
`stateDiagram*`, `erDiagram`, `quadrantChart`, `xychart-beta`, `mindmap`, `treemap-beta`,
`ishikawa`), so a document saved before v1.4.0 upgrades on load without being rewritten.

**One registry, one seam, six families.** `src/diagram_skills.py` holds the 18-skill registry
(`id`, `name`, `family`, `implemented`, `triggers`, `mermaid_kind`, `prompt_rules`).
`src/diagram_dispatcher.py` is the only render seam (`detect_editorial_skill`,
`can_render_editorial`, `parse_mermaid_for_skill`, `render_mermaid_editorial_svg`) and both
`src/ui_bridge.py` and `src/pdf_exporter.py` call it, so Studio and PDF cannot disagree.

| Family | Skills | Renderer |
|---|---|---|
| 1 Flow | `flowchart`, `architecture`, `swimlane`, `dp_integration`, `process`, `procedure_chart` | `mermaid_to_flowchart` → `flowchart_render` |
| 2 Hierarchy & Radial | `tree`, `concept_map`, `fishbone`, `treemap` | `diagram_family_hierarchy` |
| 3 Structural & Cyclic | `layer_stack`, `flywheel` | `diagram_family_structural` |
| 4 Interaction & Lifecycle | `sequence`, `state_machine` | `diagram_family_interaction` |
| 5 Relational Schema | `er_schema` | `diagram_family_schema` |
| 6 Quantitative | `xy_chart`, `line_chart`, `quadrant` | `diagram_family_quant` |

All six families share `src/editorial_svg.py`: `ThemeTokens` (`LIGHT`/`DARK`), `TextMeasurer`
(bundled Carlito via PyMuPDF, 1.08 safety factor), `svg_open`/`svg_header`, `draw_arrowhead`
(explicit `<polygon>`), `draw_rounded_ortho_path`, `draw_label_pill`, `draw_text_lines` (numeric
baselines), `draw_rect`. No family may emit `<script>`, `<foreignObject>`, `<marker>` or
`dominant-baseline`, and each diagram carries at most two accent elements.

**Prompt selection is two-stage.** For `exhaustive` and `study`, `summarizer.plan_diagrams()` runs a
compact planner call over the transcript (or map-reduce notes) with a length budget — short → 0–1,
medium → 1–3, long → 2–4 diagrams — and returns a JSON plan. Only the chosen skills' `prompt_rules`
are injected into the final synthesis prompt; map/reduce stages stay plain text. A planner failure
falls back to a single `flowchart` diagram and never fails the summary. The planner is opt-in at the
API level (`visual_planner=True` from the bridge and download pipeline), which keeps every direct
library caller on its previous call pattern.

**PDF export is vector-native because `pymupdf.Story` is not.** Story rasterizes an inline `<svg>`
(and `<img src="*.svg">`) into a bitmap — verified by probe: `page.get_images()` reports one image
and `get_drawings()` is zero. The suite therefore never hands a diagram to Story. Instead:

1. `pdf_exporter.build_html_document()` replaces each editorial fence with a **reserved single-cell
   table slot** containing a 6 pt white anchor, and moves the section heading into the same row.
   (A fixed-height `<div>` looked simpler but made Story drop the prose that followed it; a
   single-row table is atomic and paginates correctly.)
2. Story renders the surrounding prose and paginates normally.
3. `_place_editorial_slots()` locates each anchor, redacts the invisible marker
   (`apply_redactions(images=NONE, graphics=NONE, text=REMOVE)`), and overlays the SVG-derived PDF
   with `page.show_pdf_page(rect, diagram_pdf, 0, keep_proportion=True)`.
4. `_finalise_slots()` runs `Document.subset_fonts()` before the compact save — a three-diagram
   document lands near 100 KB instead of ~780 KB.

The heading and diagram sharing one row is what prevents the orphan case where a heading is stranded
at the bottom of a page while its diagram moves to the next one. Legacy Mermaid
(`mermaid.ink` → `kroki.io` → styled code fallback) is now reached only for unsupported types
(`gantt`, `gitGraph`, `journey`, `pie`, `classDiagram`) or an unparseable block.

**Backward compatibility is a hard constraint.** The dedicated `Editorial Flowchart` preset keeps
`MAX_NODES = 9`, `MAX_DIAGRAMS = 2`, the canonical `yt-flowchart-json` codec and the zero-plugin
Obsidian hybrid `.md`. `build_html()` remains the strict opt-in entry point
(`editorial_mermaid=False`), and `export_markdown_to_pdf(..., editorial_mermaid=False)` pins the
legacy PNG pipeline for tests.

## Consequences

- **Positive.** One visual language across Studio and PDF; 18 diagram types with no new runtime
  dependency; deterministic, byte-stable SVG with assertable geometry; 0 raster images and selectable
  text in the PDF; ~100–115 KB multi-diagram summaries; older `.md` files upgrade automatically;
  portable Markdown stays Obsidian/GitHub-friendly.
- **Cost.** The parser and layout engine are ours to maintain and test (348 unit tests, including a
  18-skill gallery and MuPDF probes). Mermaid syntax coverage is intentionally partial: unsupported
  constructs fall back rather than being half-rendered.
- **Known limits carried into v1.5.0.** Dense quadrant clusters can drop a point label when no
  placement candidate fits; long state-machine return edges can cross a rank; dark-theme gridlines
  are low contrast; 6+ participant sequences and wide grouped pipelines can get small in print; a
  long ER relationship verb can crowd the gutter. These are tracked as Phase 3 of
  [`../../ROADMAP.md`](../../ROADMAP.md).

## Planned extension — v1.5.0 HTML export

`src/html_exporter.py` will reuse `diagram_dispatcher.render_mermaid_editorial_svg` unchanged and
emit **one self-contained `.html`** per summary: inline CSS, minimal inline vanilla JS, inline vector
`<svg>` diagrams, `:root` + `[data-theme="dark"]` tokens with `prefers-color-scheme` and
`localStorage`, a print stylesheet that forces the light palette, a collapsible TOC and copy buttons.
No new rendering path, no CDN, no external asset: the same seam that feeds Studio and PDF feeds the
HTML export, which keeps a third format automatically in parity.
