# Editorial Flowchart Engine — living handoff (M1 → M3.6 → v1.4.0)

**Purpose:** let a fresh session resume this feature without re-reading the full implementation. This file is the working handoff for the diagram engine; [`docs/PROGRESS.md`](../PROGRESS.md) is the stage log, [`docs/adr/0007-editorial-flowchart-engine.md`](../adr/0007-editorial-flowchart-engine.md) and [`docs/adr/0008-editorial-diagram-suite-and-vector-pdf.md`](../adr/0008-editorial-diagram-suite-and-vector-pdf.md) are the locked decision records, and [`ROADMAP.md`](../../ROADMAP.md) is the forward plan (v1.5.0 diagram polish lives there).

**Last updated:** 2026-12-05 - **v1.4.0 shipped** (release commit `4540189`, annotated tag `v1.4.0`): 18/18 skills implemented across six families, version bumped `1.3.2 → 1.4.0`, portable ZIP `76,929,795 B` / SHA-256 `4fa7b20e…d8d6c`, clean-room frozen smoke `mode:"real", ready:true, version:"1.4.0", errors:[]`. Earlier: Phase 3 (Families 4–6, registry complete, xychart inference), Phase 2 (Families 2–3, Family-1 polish, PDF `infer=True` parity) and Phase 1 (registry, planner, dispatcher, inline vector PDF). Before that: **M1–M3.6 complete, v1.3.0 released (merge `3876f91`)**; the `v1.3.1`/`v1.3.2` patches added the working orbit ring and the live version badge.

## Branch and base

| Item | Value |
|---|---|
| Branch | `feat/editorial-flowchart-engine` (v1.3), `feat/editorial-diagram-suite-p1/p2/p3` (v1.4) — all merged and deleted |
| Branched from | `main` @ `5378669` (tag `v1.2.1`) |
| M1 commit | `7c98bcc` — schema/layout engine + ADR 0007 |
| M2 commit | `a9baf73` — preset, prompt, codec, validation/retry |
| M3 commit | `25208fa` — Studio viewer, vector PDF, SVG/HTML export |
| M3.5 commit | `f80838e` — LR readability/landscape, Fit/100%, sidecars |
| M3.6 commit | `b778019` — single-file Mermaid hybrid; reserved-ID hardening `766459a` |
| v1.3.0 | merge `3876f91`, annotated tag `v1.3.0` |
| v1.4.0 | `feat/editorial-diagram-suite-p3` merged `--no-ff` as `9ce31ef`; version bump `6cd6034`; annotated tag `v1.4.0`; checksum record `4540189` |
| Release state | `v1.4.0` released and pushed; `v1.3.2`/`v1.3.1`/`v1.3.0`/`v1.2.1`/`v1.2`/`v1.1` tags immutable |
| Push policy | local until the user approves; `main` + `v1.4.0` were pushed on approval |

## Milestones

- [x] **M1 — Schema + deterministic layout/SVG engine**
  - `src/flowchart_spec.py`, `src/flowchart_render.py`
  - `tests/test_flowchart_spec.py`, `tests/test_flowchart_geometry.py`
  - `docs/adr/0007-editorial-flowchart-engine.md`
- [x] **M2 — Preset, prompt, validation/retry pipeline, CJK guard, payload codec**
  - `src/flowchart_spec.py` (codec only), `src/prompt_manager.py`, `src/summarizer.py`, `src/config_manager.py` (`AI_PRESET_IDS`)
  - `tests/test_flowchart_summarizer.py`
  - this handoff + `docs/PROGRESS.md` + ADR contract note
- [x] **M3 — Studio/UI + vector PDF + SVG/HTML export**
  - `src/pdf_exporter.py`, `src/ui_bridge.py`, `src/exporters.py`
  - `frontend/` (`FlowchartDiagram.tsx`, `MarkdownView.tsx`, `DocumentStudio.tsx`, `mockBridge.ts`, `mockData.ts`, `types.ts`, `bridge.ts`, `index.css`)
  - `tests/test_flowchart_pdf.py`, `tests/test_flowchart_bridge_export.py`
  - this handoff + `docs/PROGRESS.md`
- [x] **M3.5 - LR readability + Obsidian auto-embedded SVGs**
  - `src/flowchart_render.py` (`auto_orient`), `src/pdf_exporter.py` (A4 landscape), `src/prompt_manager.py` (TD-first guidance, prompt v6)
  - `src/flowchart_spec.py` (`flowchart_markdown`), `src/exporters.py` (`save_flowchart_svgs`), `src/summarizer.py` (auto-save + hybrid body), `src/ui_bridge.py` (shared helper)
  - `frontend/src/components/FlowchartDiagram.tsx` (Fit/100%), `MarkdownView.tsx` (suppress sidecar chrome), `index.css`
  - tests updated/added across geometry, PDF, bridge and summarizer suites
- [x] **M3.6 - Single-file Mermaid + collapsed JSON hybrid (replaces auto sidecars)**
  - `src/flowchart_spec.py` (`diagram_to_mermaid`, `flowchart_markdown`), `src/flowchart_render.py` (effective directions + tightened `auto_orient`)
  - `src/summarizer.py` (no sidecar writes), `src/pdf_exporter.py` (strip preview markers), `frontend/` (strip preview block, mock hybrid)
  - tests: compiler shapes/escaping/focal, all three payload formats, no auto SVGs, manual export, compact 4-stage LR
- [x] **M3.6 hardening - Mermaid reserved-ID sanitizer (`766459a`)**
  - keyword/collision-safe ids across node declarations, edges and `class … focal;`; payload untouched

Test totals: 179 after M1 → 198 after M2 → 215 after M3 → 221 after M3.5 → **230 after M3.6** (9 new M3.6 tests, including reserved-ID hardening). No network calls in the suite.

## v1.3.0 release readiness

- [x] Editorial Flowchart preset + schema/prompt pipeline (M1/M2)
- [x] Light/Dark editorial SVG viewer, theme sync, Fit/100%, Copy JSON, Export SVG/HTML (M3/M3.5)
- [x] Direct vector SVG→PDF with A4 Portrait/Landscape sizing and lean ~200 KB output (M3/M3.5)
- [x] Single-file Mermaid + collapsed JSON hybrid for zero-plugin Obsidian; no auto sidecars (M3.6)
- [x] Wide-ribbon auto-orientation and Mermaid reserved-ID hardening (M3.5/M3.6)
- [x] App version bumped to `1.3.0` (bridge, frontend package/lock, mock bridge, packager, tests)
- [x] `py_compile`, **230/230** unit tests, `npm run typecheck`, `npm run build`
- [x] Real WebView2 smoke probe: `mode=real`, `ready=true`, `presets=6`, `errors=[]`
- [ ] Manual GUI smoke test (checklist below) and merge/tag/push approval
- [ ] Rebuild `frontend/dist`, PyInstaller + portable ZIP, clean-room frozen smoke

## M1 API surface (do not re-read the full files)

### `src/flowchart_spec.py`

```python
SCHEMA_VERSION = 1
MAX_DIAGRAMS = 2
MAX_NODES = 9
MAX_FOCAL = 2
FLOWCHART_FENCE_TAG = "yt-flowchart-json"   # added in M2

class FlowchartSpecError(ValueError): ...

def parse_flowcharts(raw: Any) -> tuple[list[dict], list[str]]
def canonical_json(diagrams: Sequence[dict], *, indent: int = 2) -> str
def extract_visible_text(diagrams: Any) -> str
def topological_order(node_ids: Sequence[str], edges: Iterable[tuple[str, str]]) -> list[str]

def encode_flowchart_payload(diagrams: Sequence[dict]) -> str          # M2
def is_flowchart_payload(text: Any) -> bool                            # M2
def decode_flowchart_payload(text: Any) -> list[dict] | None           # M2
```

`parse_flowcharts` accepts a canonical array, a single diagram object, or `{"diagrams": [...]}`, optionally wrapped in prose or a Markdown fence. It repairs content deterministically (ids, kinds, styles, labels, focal clamp, oversized diagram split) and never raises except for genuinely unparseable JSON. `extract_visible_text` returns only `title`/`subtitle`/`note`, node `label`/`sublabel`, edge `label` — never structural keys.

### `src/flowchart_render.py`

```python
def default_measurer() -> TextMeasurer
def layout_diagram(diagram: Mapping[str, Any], theme: str = "light", *,
                   measurer: TextMeasurer | None = None, index: int = 0) -> DiagramLayout
def render_svg(diagram: Mapping[str, Any], theme: str = "light", *,
               measurer: TextMeasurer | None = None, index: int = 0) -> str
def render_svgs(diagrams: Sequence[Mapping[str, Any]], theme: str = "light", *,
                measurer: TextMeasurer | None = None) -> list[str]
def render_standalone_html(diagrams: Sequence[Mapping[str, Any]], theme: str = "light", *,
                           title: str | None = None,
                           measurer: TextMeasurer | None = None) -> str
```

Pure Python + PyMuPDF text measurement. No network, no Node/Deno/ffmpeg/browser. SVG is deterministic (`fc-<sha1[:8]>` ids), MuPDF-safe (explicit polygons, numeric baselines, no `<marker>`/`dominant-baseline`), self-contained (no scripts/external refs).

## M2 API surface

### Preset — `src/prompt_manager.py`

| Field | Value |
|---|---|
| Key / id | `flowchart` (`prompt_manager.FLOWCHART_PRESET_ID`) |
| Label | `Editorial Flowchart` |
| File tag | `Flowchart` |
| Order | after `sop`, before `custom` (index 4) |
| Prompt version | `BUILTIN_PROMPTS_VERSION = 5` |
| Helper | `is_flowchart_preset(preset: Any) -> bool` (accepts id or dict) |

`src/config_manager.py` now exposes six IDs:
`("exhaustive", "brief", "study", "sop", "flowchart", "custom")`.
Existing presets and their prompt text are unchanged; user-created presets and customized built-ins survive `load_presets()`.

The prompt demands **one raw Flowchart JSON v1 value** (no fence, no Mermaid, no ASCII art, no commentary), 1–2 diagrams, 4–9 nodes each, at most 2 focal nodes, 2–6-word labels, ≤10-word sublabels, ALL-CAPS edge labels ≤14 chars, semantic kinds, and real decisions/branches/loops. Every visible string must follow the two-rule output-language policy.

### Payload contract

`encode_flowchart_payload(diagrams)` emits exactly one fenced block of canonical JSON (2-space indent, `ensure_ascii=False`):

````text
```yt-flowchart-json
[
  {
    "schema": 1,
    "title": "...",
    "direction": "TD",
    "nodes": [{"id": "n1", "label": "...", "kind": "step", "focal": false}],
    "edges": [{"from": "n1", "to": "n2", "style": "solid"}]
  }
]
```
````

- Detection (`is_flowchart_payload`) requires the opening fence tag, so prose that merely mentions the tag is not a payload.
- `decode_flowchart_payload` re-runs `parse_flowcharts`, so callers always receive canonical, repaired diagrams; malformed tagged text returns `None`.
- The summary markdown body is the encoded payload; the existing metadata header and `str`-based history/clipboard paths stay compatible.

### Pipeline — `src/summarizer.py`

```python
def _validated_flowcharts(raw: str) -> tuple[list[dict] | None, str]
def _flowchart_language_drift(diagrams: list[dict]) -> bool
def _chat_flowchart_with_retry(endpoint, api_key, model, system_prompt, user_text, *,
                               language, cancel_event=None, log_cb=None) -> str
```

- **Single pass:** the flowchart preset calls `_chat_flowchart_with_retry`; other presets keep `_chat_with_language_retry`.
- **Validation:** at least one diagram with ≥2 nodes; empty fragments are dropped.
- **Retry budget:** exactly one targeted retry for either malformed output or CJK drift; second failure raises `ProviderError`, which `summarize_file` converts to `status="error"` with no file written and no tagged corrupt body.
- **CJK guard:** `_looks_cjk(extract_visible_text(diagrams))` — never the raw JSON, because English keys would dilute the ratio. Applies to English and Bahasa Indonesia targets.
- **Map/reduce:** map calls use `FLOWCHART_MAP_INSTRUCTION` (plain-text bullets: decisions, branches, loops, steps, actors, timestamps) and never the JSON schema; intermediate hierarchical reduces use `FLOWCHART_REDUCE_INSTRUCTION` (still plain text); only the final synthesis call enforces Flowchart JSON v1. JSON is never concatenated across map calls.
- **Progress/streaming:** `summarizer.py` does not stream model tokens. `progress_cb` emits only status strings (`Generating editorial flowchart...`, `Synthesizing final flowchart...`); no partial JSON is ever surfaced. The encoded payload appears only in the completed body.
- **Language policy:** unchanged two-rule policy (`Indonesian` → Bahasa Indonesia, everything else → English).

## M3 — implemented (local commit, awaiting manual smoke test)

Wire the M2 payload into the Studio/PDF/export path without disturbing the legacy Mermaid flow.

### PDF (`src/pdf_exporter.py`)

`export_markdown_to_pdf()` first checks `is_flowchart_payload(text)`. A tagged document that also decodes (`decode_flowchart_payload`) takes the dedicated flowchart path; everything else — including a tagged-but-malformed body — keeps the original Story/Mermaid path 100% unchanged.

The flowchart path is deliberately not Story-based:

1. `src/exporters.summary_metadata(text, md_path)` reads the standard header (`# Summary:`, `- **Title:**`, `- **Channel:**`, `- **Date:**`, `- **Preset:**`) with a file-name fallback, so exports rebuild the same stem as `build_summary_path`.
2. A native, font-free title block (`hebo`/`helv` base-14) is drawn at the top of the first page: accent rule, wrapped title, `Channel · Date · Preset`, hairline. No bundled font is embedded for the header.
3. Each diagram is rendered with `flowchart_render.render_svg(diagram, "light", index=...)`, converted vector-to-vector with `pymupdf.open("svg", svg_bytes).convert_to_pdf()`, and placed with `page.show_pdf_page(target_rect, svg_pdf, 0, keep_proportion=True)`.
4. `keep_proportion=True` fits the entire `viewBox` inside **both** the width and height of the printable A4 box (`54 / 52 pt` margins), so tall `TD` diagrams never split and wide `LR` diagrams never clip.
5. One diagram = one page. For two-diagram payloads the second diagram starts on a fresh page (no crushing to fit both).
6. Any non-header prose around the fence is rendered before the diagrams through Story with `fetcher=lambda _src: None`, so a flowchart export can never make a network call.
7. Save uses `deflate=True, deflate_images=True, deflate_fonts=True, garbage=4, clean=True`.

**Root cause with the ~4.2–4.4 MB M1 probe:** `pymupdf.Story` rasterizes an inline `<svg>` into one bitmap. For the 9.1 KB `TD` SVG the probe embedded an **816 × 1781 px** image; MuPDF stored its samples uncompressed (816 × 1781 × 3 ≈ **4.36 MB** of raw RGB), which is the bulk of the 4.4 MB file, and the tall replaced element flowed across **4–8 pages**. Fonts were not the culprit (the probe embedded only Nimbus Mono). Replacing the raster with the vector path removes both problems: 0 images per page, text selectable, crisp at any zoom.

**Measured output (A4, light print theme):**

| Case | Pages | PDF bytes | KB | Notes |
|---|---|---|---|---|
| English `TD`, 9 nodes | 1 | 202,438 | 197.7 | 0 raster images, 31+ vector paths |
| Bahasa Indonesia `LR` | 1 | 201,995 | 197.3 | fits within 54/52 pt margins |
| Two diagrams (`TD` + `LR`) | 2 | 208,089 | 203.2 | one diagram per page |
| Raw M1 `Story` probe | 4–8 | ~4,419,774 | ~4,316 | rasterized 816×1781 image |

PDF size regression guard: `< 500 KB`, asserted in `tests/test_flowchart_pdf.py`.

### Bridge (`src/ui_bridge.py`)

Three new public methods, all returning the standard `{"ok": ..., "data": ...}` envelope:

| Method | Result |
|---|---|
| `render_flowchart(text, theme="light")` | `{theme, malformed, diagrams: [{title, direction, svg, width, height}]}`; malformed tagged text returns `diagrams: []` + `malformed: true` (never raises). `theme` is `"light"` or `"dark"` only. |
| `export_flowchart_svg(md_path, theme="light")` | `{paths, theme}` — writes `<stem> [Diagram 1].svg`, `<stem> [Diagram 2].svg` via `exporters._fitted_path(tag="Diagram N", extension=".svg")`. |
| `export_flowchart_html(md_path, theme="light")` | `{path, theme}` — writes one self-contained `<stem> [Diagram].html` via `render_standalone_html()` and `_fitted_path(tag="Diagram", extension=".html")`. |

`read_library_document()` now also returns `flowchart: bool` and `diagram_count: int`, so history loading recognises payloads explicitly. Every export validates the source Markdown through `library_index.read_document()` (configured `Output/` root, never outside) and re-checks the resolved destination against that root before writing with `atomic_write_text`; metadata titles are sanitized by `_fitted_path`, so `..\..\evil` cannot escape the `Summary/` folder. No job lock is taken: these are local, millisecond file writes and do not touch network/subprocess work.

### Frontend (`frontend/`)

- `FlowchartDiagram.tsx`: calls `bridge.render_flowchart()` with the reconstructed fence, renders the returned SVGs inline. Re-runs whenever `markdown` or `theme` changes, so Light/Dark swaps the baked tokens (`#f5f5f5`↔`#1b1917`, `#bf4520`↔`#d97757`) live.
- `MarkdownView.tsx`: a `language-yt-flowchart-json` code block is replaced by `FlowchartDiagram`; Mermaid and plain code blocks are untouched. No raw HTML from the model is ever injected — only `render_svg()` output that starts with `<svg` and contains no `<script>`/`<foreignObject>`.
- Graceful fallback: an unavailable/failed render shows a muted notice plus the raw JSON payload in a scrollable `<pre>` — the viewer never crashes.
- Viewer layout: tall diagrams scale to the column width; wide `LR` diagrams keep a 900 px minimum width inside a horizontally scrollable figure.
- Document Studio: when the loaded summary is a flowchart, **Export SVG** and **Export HTML** join the existing **Export PDF**, and **Copy Markdown** becomes **Copy JSON** (copies the clean canonical JSON, toast says so). Toast copy matches existing patterns.
- `flowchart` ("Editorial Flowchart", tag `Flowchart`) is present in the preset selector/manager in order after `SOP`, before `Custom`; the mock bridge/data mirrors it and ships a Bahasa `LR` example so `npm run dev` can exercise the viewer offline.

## M3.5 — LR readability + Obsidian-ready sidecars (implemented 2026-12-04)

### A. Small horizontal diagrams

- **Auto-landscape PDF pages.** `pdf_exporter._append_diagram_page()` parses the rendered SVG root (`width/height`) and uses `842 × 595 pt` A4 landscape whenever `width / height > 1.35`; otherwise `595 × 842 pt` portrait. The same vector pipeline (`convert_to_pdf()` + `show_pdf_page(..., keep_proportion=True)`) and `deflate/deflate_images/deflate_fonts/garbage=4/clean` save are unchanged, so size stays ~200 KB.
- **TD-first prompt guidance.** `prompt_manager` now says `"TD"` is the default and `"LR"` is only for a compact 3–5 stage horizontal sequence with no wide fan-out. `BUILTIN_PROMPTS_VERSION` 5 → **6**, so unmodified `data/prompts.json` presets refresh while customized/user presets survive.
- **`auto_orient` safeguard.** `flowchart_render.layout_diagram(..., auto_orient=True)` probes an `LR` layout and re-lays it out as `TD` when more than **5 ranks**, width > **1250 px**, or width > **1050 px** with aspect ratio > **2.4** (tightened in M3.6 so a compact 3–5 stage row stays horizontal). `render_svg`/`render_svgs`/`render_standalone_html` accept the same flag. `auto_orient=False` keeps the explicit M1 LR routing invariants testable (`tests/test_flowchart_geometry.py` `_layout()` now defaults to explicit orientation).
- **Fit / 100% zoom.** Each diagram card has a compact toolbar. Wide diagrams (aspect > 1.35) default to **100%** intrinsic pixels inside a horizontally scrollable frame; tall `TD` diagrams default to **Fit** column width. The viewer no longer squeezes a 1600 px ribbon into a 900 px box.
- Measured: compact `LR` fixture = **972 × 536 px** (aspect 1.81, 4 ranks) → **A4 landscape**; 9-node `TD` → **A4 portrait**; both one page, 0 images, ~205 KB for a two-diagram PDF.

### B. Obsidian auto-embedded SVGs (zero plugins)

> **Superseded by M3.6.** The auto-saved sidecar strategy below was replaced by the single-file Mermaid + collapsed JSON hybrid; `save_flowchart_svgs()` now exists only for explicit **Export SVG** clicks. The paragraphs are kept as history.

- `summary_metadata()` (M3) + `save_flowchart_svgs()` in `src/exporters.py` are the single writer for sidecar files. `summarize_file()` and `ui_bridge.export_flowchart_svg()` both call it, so filenames are always `<stem> [Diagram 1].svg`, `[Diagram 2].svg` via `_fitted_path(tag="Diagram N", extension=".svg")`, beside the `.md`, with output-root validation and `atomic_write_text`.
- Auto-save uses the **light** editorial theme (`#f5f5f5` paper), which stays legible in both Light and Dark Obsidian themes.
- `flowchart_spec.flowchart_markdown(diagrams, image_names)` writes the hybrid body:
  ```markdown
  ![<Diagram Title>](<url-encoded filename>)

  <details>
  <summary>Flowchart Source (YT-Transcript)</summary>

  ```yt-flowchart-json
  ...
  ```

  </details>
  ```
  Filenames are `urllib.parse.quote()`-encoded (`%20`, `%5BDiagram%201%5D`). The fence remains the single source of truth.
- Detection is fence-first and now tolerates an indented fence: both the legacy bare-fence `.md` and the hybrid `.md` pass `is_flowchart_payload()`, `decode_flowchart_payload()`, PDF export and the bridge (`read_library_document` → `flowchart`/`diagram_count`, `render_flowchart`).
- **Studio de-duplication.** `MarkdownView` strips the auto sidecar `![…](…%5BDiagram…)` lines and the exact `<details><summary>Flowchart Source (YT-Transcript)</summary>` wrapper before rendering (plus an `img` guard), so only the live theme-aware viewer is shown. **Copy JSON** still extracts the clean canonical JSON from the fence.
- **PDF prose cleanup** ignores sidecar images and `<details>`/`<summary>` tags, so hybrid documents render exactly like legacy ones.
- Smoke fixture refreshed at `Output/Smoke Test/Summary/` (untracked): hybrid `.md`, two light SVGs, and a 2-page PDF (portrait `TD` + landscape compact `LR`). Re-run `C:\Users\user\AppData\Local\Temp\opencode\refresh_smoke.py`-style steps or regenerate via the preset.

## Verification snapshot (M3.5)

- `py_compile`: OK (`src/*.py`)
- `unittest discover`: **221/221 PASS** (215 + 6 M3.5)
- `npm run typecheck`: PASS; `npm run build`: PASS
- New/updated assertions:
  - geometry: long `LR` flips to `TD` with `auto_orient=True` and stays `LR` with `False`; compact `LR` stays `LR` with identical dimensions.
  - PDF: compact `LR` page is `842 × 595` landscape inside margins; `TD` remains `595 × 842`; hybrid `.md` exports the same diagram.
  - summarizer: auto-writes `[Diagram 1].svg` beside the `.md`, hybrid body has the encoded relative link + collapsed `<details>`, light `#f5f5f5` sidecar; non-flowchart presets write no SVGs.
  - bridge: hybrid history loads/renders and manual SVG export reuses the exact filename.
  - prompt: preset text includes the TD-first rule; `BUILTIN_PROMPTS_VERSION` refresh still preserves customized presets.
- Manual dev check (Vite + MockBridge): hybrid markdown shows one card, no sidecar `<img>`/`<details>` text, Fit ↔ 100% toggles (`scrollWidth` 880 > viewport 674 at 100%).

## M3.6 — Single-file Mermaid + collapsed JSON hybrid (implemented 2026-12-04)

**Decision:** a flowchart summary is now **one `.md` file**. Obsidian renders a deterministic Mermaid preview without any plugin; YT-Transcript keeps the canonical `yt-flowchart-json` fence inside `<details>` as the only source of truth and renders the editorial vector SVG directly for the Studio, PDF, HTML and manual SVG export. No `.svg` sidecars are written during summarization.

### Compiler (`src/flowchart_spec.py` + `src/flowchart_render.py`)

- `flowchart_spec.diagram_to_mermaid(diagram, effective_direction="TD")` is pure/deterministic: `flowchart TD|LR`, one line per node/edge, stable order.
- Shapes: `start_end` → `id(["..."])`, `decision` → `id{"..."}`, `store` → `id[("...")]`, `external` → `id[["..."]]`, `step` → `id["..."]`.
- Labels: `"`/backtick → `'`, `#`/`<`/`>` removed, newlines collapsed; optional sublabel joins with `<br/>` inside the quoted label.
- Edges: `solid` → `-->` / `-->|"LABEL"|`, `dashed` → `-.->` / `-.->|"LABEL"|`.
- Focal nodes: `classDef focal fill:#bf4520,stroke:#bf4520,color:#ffffff;` + `class <ids> focal;` (high contrast in both themes).
- IDs are sanitized to `[A-Za-z0-9_]`, prefixed with `n_` when empty/digit-leading or when they match a Mermaid keyword (`end`, `subgraph`, `graph`, `flowchart`, `class`, `classdef`, `style`, `linkstyle`, `click`, `direction`, `call`, `href`, `default`, `interpolate`, `acctitle`, `accdescr`, case-insensitive), and de-duplicated deterministically with `_2`, `_3`... Already-safe ids keep their names (a two-pass mapping means `n_end` stays `n_end` and a reserved `end` becomes `n_end_2` when both exist). The JSON payload is never rewritten.
- `flowchart_render.diagram_to_mermaid()` resolves the **effective** direction through `layout_diagram()` (so a wide `LR` ribbon compiles as `flowchart TD`), and `effective_directions()` returns the full list for the summary writer.

### Hybrid body (`flowchart_markdown`)

````markdown
<!-- yt-flowchart-preview:start -->

## <title>

*<subtitle>*

```mermaid
flowchart TD
    ...
```

> <note>

<!-- yt-flowchart-preview:end -->

<details>
<summary>Flowchart Source (YT-Transcript)</summary>

```yt-flowchart-json
[ ... ]
```

</details>
````

`is_flowchart_payload()` / `decode_flowchart_payload()` support all three generations: legacy bare fence, M3.5 image-link hybrid (fence inside `<details>`), and the M3.6 Mermaid hybrid. Detection remains fence-based; the preview is presentation only.

### No sidecars on summarize

- `summarize_file()` calls `_flowchart_mermaid_body()` and writes the hybrid `.md` directly. No `[Diagram N].svg` is created automatically.
- `exporters.save_flowchart_svgs()` + `ui_bridge.export_flowchart_svg()` remain for the explicit **Export SVG** button: same `_fitted_path(tag="Diagram N", extension=".svg")` name, beside the `.md`, `_ensure_within_root()` + atomic write, theme-aware for manual export.
- `pdf_exporter` and `render_standalone_html()` read the JSON fence and render editorial vector SVGs with zero sidecar dependencies. PDF prose cleanup strips the preview marker block, Mermaid preview, `<details>` chrome and legacy image links.
- Studio: `MarkdownView` removes the preview block, legacy sidecar `<img>` embeds and the `<details>` wrapper; only the live theme-synced `<FlowchartDiagram>` renders. Regular non-flowchart ` ```mermaid ` blocks are untouched because the cleanup only runs when the document contains `yt-flowchart-json`. **Copy JSON** still extracts the raw canonical JSON.

### Tightened auto-orient

`LR` flips to `TD` only when **ranks > 5**, **width > 1250 px**, or **width > 1050 px with aspect > 2.4**. A compact 4-node single-row flow (measured **944 × 240 px**, aspect 3.93) now stays `LR`; the long Bahasa ribbon (1696 px, 5 ranks) still flips.

### Verification (M3.6)

- `py_compile`: OK
- `unittest discover`: **230/230 PASS** (221 + 9 M3.6)
- Compact `LR` PDF: **842 × 595 landscape**, 198,659 B; `TD`: **595 × 842 portrait**, 202,442 B; two-diagram hybrid PDF: **204,751 B**, pages `595×842` + `842×595`, 0 raster images.
- Refreshed untracked fixture `Output/Smoke Test/Summary/`: single hybrid `.md` + 2-page PDF; the old `[Diagram 1/2].svg` sidecars were removed.
- Frontend: `npm run typecheck` + `npm run build` PASS; dev mock shows one live card with the preview/details stripped.

## Verification snapshot (M3)

```powershell
py -3.12 -c "import glob, py_compile; [py_compile.compile(f, doraise=True) for f in glob.glob('src/*.py')]"
py -3.12 -m unittest discover -s tests -p "test*.py"
cd frontend; npm run typecheck; npm run build
```

- `py_compile`: OK
- `unittest`: **215/215 PASS** (198 + 17 M3)
- `npm run typecheck`: PASS; `npm run build`: PASS (offline bundle, no new packages)
- New tests:
  - `tests/test_flowchart_pdf.py` (7): tall TD one page + margins, wide LR one page + margins, two diagrams → two pages, vector + `< 500 KB` size guard, light print theme, non-flowchart regression, malformed-fence fallback.
  - `tests/test_flowchart_bridge_export.py` (10): light/dark SVG tokens, malformed/plain payloads, history flags, SVG naming + explicit/default theme, long-title path budget, metadata traversal neutralised, outside-output rejection, missing payload rejection, self-contained offline HTML.

## Manual WebView2 smoke-test checklist (before merge/release)

1. `py -3.12 src/main.py`; generate a summary with **Editorial Flowchart** from a transcript (English and/or Indonesian) and confirm the inline diagram renders with the app theme.
2. Toggle Light/Dark and confirm the diagram's paper/ink/accent swap immediately with no reload or flash; use **Fit / 100%** on a wide `LR` card and confirm the 100% view scrolls horizontally at readable size.
3. Click **Export PDF**: open the PDF and confirm portrait A4 for `TD`, **landscape A4** for a compact `LR` diagram, one page per diagram, crisp/vector at high zoom, text selectable, well under 1 MB, and the header shows title/channel/date/preset.
4. Click **Export SVG** and **Export HTML**: confirm both land in `Output/<Channel>/Summary/` as `<stem> [Diagram N].svg` / `<stem> [Diagram].html`, and that the HTML opens offline with no network requests.
5. Open the saved `.md` in Obsidian (no plugins): confirm the Mermaid preview under each `## <title>` renders (with the accent focal styling), above a collapsed **Flowchart Source (YT-Transcript)** block. No `.svg` sidecar files should be created automatically.
6. Load the same hybrid `.md` back in the Studio: confirm the Mermaid preview is hidden and only the live theme-aware vector diagram appears (no duplicate preview, no `<details>` text) and **Copy JSON** copies only the canonical JSON.
7. Load an older Mermaid summary from the rail and confirm it still renders and exports exactly as before (no flowchart regressions); optionally force a malformed fence and confirm the muted fallback + raw payload.

## Phase 1 — Editorial Diagram Suite (implemented 2026-12-05, branch `feat/editorial-diagram-suite-p1`)

**Goal:** keep `.md` files 100% portable standard Mermaid, while Document Studio and the
PDF render matching diagrams as offline editorial vector SVG.

### Modules

| File | Responsibility |
|---|---|
| `src/diagram_skills.py` | 18-skill registry (`id`, `name`, `family`, `implemented`, `triggers`, `mermaid_kind`, `prompt_rules`), `planner_trigger_table()`, `prompt_rules_for()` (selective injection), `normalise_skill_id()` (aliases), `render_style_for()` |
| `src/mermaid_to_flowchart.py` | Dependency-free Mermaid flowchart parser → Flowchart-Spec dict; `strip_mermaid_decorations()`; up to 12 nodes per fence (never splits); `None` on unsupported types |
| `src/diagram_dispatcher.py` | `detect_editorial_skill(source, infer=…)`, `parse_mermaid_for_skill()`, `render_mermaid_editorial_svg()` — the single seam used by both the bridge and the PDF |
| `src/summarizer.py` | Stage-1 visual planner (`plan_diagrams`, `_planner_budget`) + Stage-2 selective injection (`_diagram_plan_block`, `_system_prompt(..., diagram_plan=…)`) |
| `src/flowchart_render.py` | Style variants (`architecture`, `swimlane`, `dp_integration`, `process`, `procedure_chart`), `GroupLayout` zones/bands, ordinals, `EdgeLayout.emphasis`, `render_layout_svg()` |
| `src/pdf_exporter.py` | `build_html_document()` + `EditorialSlot`, `_place_editorial_slots()` (redact anchor → `show_pdf_page`), `_finalise_slots()` (`subset_fonts`) |
| `src/ui_bridge.py` | `render_mermaid_editorial(source, theme, title)` → `{supported, skill, title, direction, svg, width, height}` |
| `frontend/src/components/FlowchartCard.tsx` | Shared editorial card (`isSafeSvg`, Fit/100%) used by both viewers |
| `frontend/src/components/MermaidDiagram.tsx` | Tries `render_mermaid_editorial` first; `supported:false` → bundled Mermaid (unchanged markup) |

### Decisions locked in Phase 1

1. **PDF conversion is opt-in per fence.** Only a fence carrying `%% editorial: <skill_id>`
   is converted; historical Mermaid documents keep the exact PNG path. `build_html()` remains
   the legacy entry point (`editorial_mermaid=False`) so `test_stage_c` is untouched.
   The Studio is more permissive (`detect_editorial_skill(..., infer=True)`) so old flowchart
   summaries upgrade to editorial rendering automatically, with a seamless Mermaid fallback.
2. **The planner is opt-in at the API level.** `summarize_file(..., visual_planner=None)`
   defaults to the legacy single-call pattern; `UiBridge._run_summary` and
   `orchestration.run_post_download_ai` pass `visual_planner=True`. This preserves all 230
   pre-existing tests (several assert exact LLM call counts) without weakening the feature.
3. **Story cannot embed vector SVG.** `pymupdf.Story` rasterizes inline `<svg>` and
   `<img src="*.svg">` (`page.get_images() == 1`). Phase 1 therefore reserves the block in the
   prose flow and overlays real vector: a **single-cell `<table>`** slot (a fixed-height
   `<div>` made Story silently drop the prose that followed it) + `search_for(anchor)` →
   `add_redact_annot` → `apply_redactions(images=NONE, graphics=NONE, text=REMOVE)` →
   `show_pdf_page(rect, diagram_pdf, 0, keep_proportion=True)`.
4. **PDF size.** Each vector diagram embeds a font subset; `Document.subset_fonts()` before the
   final save cuts a 3-diagram document from ~784 KB to ~89 KB.
5. **Slot height** = `min(max(WHERE.width × h/w, 120), 0.55 × WHERE.height)` so tall TD
   diagrams still share a page with prose; wide strips stay compact via style-specific
   `RANK_GAPS` (process 56, dp_integration 72, swimlane 88).
6. **Titles.** Editorial cards never consume the section heading (so document numbering
   survives); the card title is the heading without its ordinal, falling back to the nearest
   `##`/`###` heading when the fence has no title of its own.

### Verification

- `py_compile`: OK · `unittest discover`: **276/276** (230 existing + 46 new in
  `tests/test_diagram_suite_p1.py`) · `npm run typecheck` + `npm run build`: PASS
- Real WebView2 smoke: `mode:"real", ready:true, version:"1.3.2", presets:6, errors:[]`
- Exhaustive-style fixture (3 directive fences): **2 pages, ~89 KB, 0 raster images,
  0 `fetch_mermaid_png` calls**, every prose paragraph preserved
- MuPDF vector probe: SVG → `convert_to_pdf` → `get_images() == 0`, text selectable

### Known gaps for Phase 2

- True swimlane routing (steps crossing lanes left→right per actor) — Phase 1 draws labelled
  bands, not cross-lane BFS routing.
- Overlapping `subgraph` zones (two containers can intersect when their members straddle the
  centre column); needs zone packing or merged containers.
- Stale MuPDF artifact: an almost-white `#faf7f2` fill can appear behind the first heading
  after a page break (present in story-only output, i.e. pre-existing, not slot-related).
- MuPDF maps Carlito/HostGrotesk `tf`/`ti`/`fi` ligatures to non-obvious code points in
  `get_text()` (cosmetic extraction quirk; tests use ligature-safe phrases).
- Families 2–6 still fall back to Mermaid for PDF and Studio.
- Very wide LR strips (≥1100 px) scale to ~0.45 in print; a future pass could wrap long strips
  into two rows instead of shrinking.

## Phase 2 — Families 2 & 3, shared primitives, Family 1 polish (implemented 2026-12-05)

**12 of 18 skills are live.** Families 1–3 render offline vector SVG; Families 4–6
(`sequence`, `state_machine`, `er_schema`, `xy_chart`, `line_chart`, `quadrant`)
still fall back to Mermaid and are Phase 3.

### Modules

| File | Responsibility |
|---|---|
| `src/editorial_svg.py` | Single visual system: `ThemeTokens` (`LIGHT`/`DARK`, + `tint`/`band`), `TextMeasurer`, `svg_escape`, `svg_open`, `svg_header` (eyebrow + title), `draw_arrowhead`, `draw_rounded_ortho_path`, `draw_label_pill`, `draw_text_lines`, `polyline_midpoint`, `snap`/`snap_up`/`fmt`. `flowchart_render` re-exports every name it used to define, so all existing imports/tests are unchanged. |
| `src/diagram_family_flow.py` | `layout_grouped` (zone packing), `layout_swimlane` (lane bands), `layout_strip` (numbered/wrapped strip) |
| `src/diagram_family_hierarchy.py` | `tree`, `concept_map` (mindmap or flowchart), `fishbone` (subgraph or `ishikawa`), `treemap` (squarified) |
| `src/diagram_family_structural.py` | `layer_stack` (grouped tiers or linear), `flywheel` (elliptical cycle) |

### Family 1 decisions

1. **Zone packing.** Nodes are partitioned by `subgraph` first, each zone laid out
   internally (column for `LR` packing, row for `TB`), then containers are packed
   with a 24px gutter. Cross-zone edges route through the gutter between
   containers, so containers can never overlap (`Rect.overlaps` is asserted in
   `tests/test_diagram_suite_p2.py`). `dp_integration` always packs left-to-right;
   `architecture` packs LR unless the header says `TD` (then rows).
2. **Swimlanes.** One band per actor with a 132px left header column and a
   divider. Node X is the global topological rank; Y is locked inside the band
   (stacking within a lane when two nodes share a rank). Bands adapt: if the
   natural width exceeds 780px, node cards are re-measured down to a compact
   width (>=96px) and the column gap tightens to 28px.
3. **Serpentine strip.** A single-row `process`/linear `dp_integration` strip that
   would exceed 780px with >=5 nodes wraps into two balanced rows with a return
   bus through the inter-row gutter. A 7-stage strip renders 756x296.
4. **No stranded headings.** The section heading is moved *inside* the same
   single-row table cell as the diagram slot (cell height = slot + 30pt when a
   heading is present). A two-row table split across pages in testing; one atomic
   row never does.

### Studio/PDF parity

`export_markdown_to_pdf(..., editorial_mermaid=True)` (the default) now uses
`detect_editorial_skill(..., infer=True)`, matching the Studio: an unlabeled
```` ```mermaid flowchart TD ```` saved months ago renders as an editorial vector
SVG. `build_html()` remains the legacy entry point (`editorial_mermaid=False`) and
`can_render_editorial()` gates on *implemented* skills only, so `sequence`/`gantt`
keep the PNG path. `tests/test_stage_c.py` pins `editorial_mermaid=False` where it
asserts the legacy pipeline; `test_diagram_suite_p1` now proves the unsupported
fallback with a `sequenceDiagram` fixture.

### Verification

- `py_compile`: OK · `unittest discover`: **309/309** (276 + 33 new)
- `npm run typecheck` + `npm run build`: PASS · WebView2 smoke: `mode:"real", ready:true, errors:[]`
- 7-skill Exhaustive fixture: **5 pages, 107,666 B, 0 raster images, 0
  `fetch_mermaid_png` calls**, every prose paragraph preserved, headings never
  stranded
- Every Family 2/3 render (light + dark): valid XML, no `<script>`/`<foreignObject>`/
  `<marker>`/`dominant-baseline`, width <= 840, MuPDF `get_images() == 0`,
  `get_drawings() > 0`, selectable text

### Notes for Phase 3

- `concept_map` uses a fixed 800px two-wing canvas; very wide leaf labels are
  truncated rather than wrapped a second time.
- Treemap percentages use the document total (not the group total) by design;
  tiny slivers go to a one-line legend instead of shrinking text below 8.5px.
- `fishbone` supports up to 8 categories and 3 visible causes per rib; extra
  causes are dropped (the prompt rules ask for 1–3).
- `flywheel` requires a real cycle; a linear chain returns `None` so the caller
  falls back (a `state_machine`-style chain is Phase 3 work).
- Family 4–6 need new parsers: `sequenceDiagram`, `stateDiagram-v2`, `erDiagram`,
  `xychart-beta` (line/scatter) and `quadrantChart` are not covered by
  `mermaid_to_flowchart`.

## Phase 3 — Families 4–6, 18/18 live (implemented 2026-12-05)

**All 18 skills now have an offline editorial renderer.** The `.md` still carries
portable Mermaid; `diagram_dispatcher` routes by family, so Studio and PDF stay in
lockstep and the Phase-1/2 slot mechanics in `pdf_exporter.py` are untouched.

### Modules

| File | Skills | Notes |
|---|---|---|
| `src/diagram_family_interaction.py` | `sequence`, `state_machine` | Participants/actors, solid + dashed messages, self messages, notes, `loop`/`alt`/`else` frames, `autonumber`; lifecycle states with `[*]` dot / bullseye, aliases, descriptions, self-loops and offset bidirectional connectors |
| `src/diagram_family_schema.py` | `er_schema` | Entity cards with PK/FK/UK tags, `+N more` cap, deterministic grid with a 64px gutter, explicit crow's-foot glyphs from `<line>`/`<circle>` |
| `src/diagram_family_quant.py` | `xy_chart`, `line_chart`, `quadrant` | Shared `xychart-beta` parser, 1-2-5 nice ticks, peak-accented bars, 1-4 trend series with endpoint labels, quadrant matrix with 2D label nudging |

### Decisions

1. **State machines auto-wrap.** A long left-to-right lifecycle is auto-switched to
   top-to-bottom when the LR width would exceed 820px (the same "wrap cleanly"
   guarantee as the process strip). A short 3-state `direction LR` fixture stays LR.
2. **Bidirectional edges are 32px apart.** Parallel connectors are offset along the
   perpendicular axis by ±16px, which also separates the trigger pills (asserted
   >= 12px in tests).
3. **Quadrant shades Q1 only**, with a pre-blended flat hex (no alpha, which MuPDF
   handles inconsistently), and one accent: the `:::focal` point, else the top-right
   leader.
4. **Real chart grammar.** `xychart-beta` gets hairline gridlines, monospace ticks, a
   horizontal axis title above the plot (no clipping), wrapped category labels, and
   `line`-only blocks infer `line_chart` while anything with `bar` stays `xy_chart`.
5. **ER crow's feet are vectors.** `||` bar, `o` paper-filled circle, `}|` three-prong
   fan — all `<line>`/`<circle>`, never `<marker>`.

### Verification

- `py_compile`: OK · `unittest discover`: **348/348** (309 + 39 new)
- `npm run typecheck` + `npm run build`: PASS · WebView2 smoke: `mode:"real", ready:true, errors:[]`
- 6-skill Exhaustive fixture (sequence, state, ER, bar, line, quadrant):
  **5 pages, 112,512 B, 0 raster images, 0 `fetch_mermaid_png` calls**
- 18-skill gallery × Light/Dark: valid XML, no `<script>`/`<foreignObject>`/`<marker>`/
  `dominant-baseline`, width <= 840, MuPDF `get_images() == 0`, `get_drawings() > 0`,
  selectable text; `UiBridge.render_mermaid_editorial` reports `supported: true` for
  all 18 and `false` for `gantt`

### Remaining polish to watch on a real video

- `sequence` is the densest diagram: a 7-participant / 12-message flow renders at
  800×~700 and lands around 0.6× in print. Short transcripts are fine; very chatty
  ones may want a two-column participant split.
- ER relationship verbs are uppercased pills; if a transcript uses long verbs the pill
  can crowd the gutter (the 64px gutter keeps it legible today).
- `state_machine` uses BFS ranks; a graph with long back-edges can push the return
  connector across a rank. The offset handling covers the common pairs.
- Quadrant labels are dropped rather than overlapped if no candidate fits inside the
  plot — acceptable, but a leader line would be better for dense clusters.

## Guardrails

- Never recreate a Tkinter/CustomTkinter UI.
- No new packages; no network in tests; no secrets in fixtures/logs.
- `v1.4.0`, `v1.3.2`, `v1.3.1` and `v1.3.0` are released; never move or rebuild their tags or ZIPs.
- Update this file, `docs/PROGRESS.md`, and ADR 0007/0008 at each milestone.
- v1.4.0 is feature-complete. The remaining visual debt (quadrant label leaders, state-machine outer gutters, dark gridline contrast, wide-diagram density, ER verb wrapping) is tracked in [`ROADMAP.md`](../../ROADMAP.md) Phase 3 — do not start it here without moving the work into that milestone.
