# Editorial Flowchart Engine — living handoff (M1 → M2 → M3)

**Purpose:** let a fresh session resume this feature without re-reading the full implementation. This file is the working plan; `docs/PROGRESS.md` is the stage log and `docs/adr/0007-editorial-flowchart-engine.md` is the locked decision record.

**Last updated:** 2026-12-04 — **M3 committed locally, awaiting review + manual WebView2 smoke test.** Not pushed, not merged, no tag, `1.2.1` untouched.

## Branch and base

| Item | Value |
|---|---|
| Branch | `feat/editorial-flowchart-engine` |
| Branched from | `main` @ `5378669` (tag `v1.2.1`) |
| M1 commit | `7c98bcc` — schema/layout engine + ADR 0007 |
| M2 commit | `a9baf73` — preset, prompt, codec, validation/retry |
| M3 commit | latest local `HEAD` — run `git log -1 --oneline` |
| Release state | `v1.2.1` released; `v1.2`/`v1.1` tags immutable |
| Push policy | local only until the user approves |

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

Test totals: 179 after M1 → 198 after M2 → **215 after M3** (17 new M3 tests). No network calls in the suite.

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
2. Toggle Light/Dark and confirm the diagram's paper/ink/accent swap immediately with no reload or flash.
3. Click **Export PDF**: open the PDF and confirm the diagram is on **one A4 page**, crisp/vector at high zoom, text selectable, file well under 1 MB, and the header shows title/channel/date/preset.
4. Click **Export SVG** and **Export HTML**: confirm both land in `Output/<Channel>/Summary/` as `<stem> [Diagram N].svg` / `<stem> [Diagram].html`, and that the HTML opens offline with no network requests.
5. Load an older Mermaid summary from the rail and confirm it still renders and exports exactly as before (no flowchart regressions); optionally force a malformed fence and confirm the muted fallback + raw payload.

## Guardrails

- Never recreate a Tkinter/CustomTkinter UI.
- No new packages; no network in tests; no secrets in fixtures/logs.
- Do not push, merge, tag, or bump `1.2.1` without explicit approval.
- Update this file, `docs/PROGRESS.md`, and ADR 0007 at each milestone.
