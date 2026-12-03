# Editorial Flowchart Engine — living handoff (M1 → M2 → M3)

**Purpose:** let a fresh session resume this feature without re-reading the full implementation. This file is the working plan; `docs/PROGRESS.md` is the stage log and `docs/adr/0007-editorial-flowchart-engine.md` is the locked decision record.

**Last updated:** 2026-12-04 — M2 committed locally, awaiting review. Not pushed, not merged, no tag, `1.2.1` untouched.

## Branch and base

| Item | Value |
|---|---|
| Branch | `feat/editorial-flowchart-engine` |
| Branched from | `main` @ `5378669` (tag `v1.2.1`) |
| M1 commit | `7c98bcc` — schema/layout engine + ADR 0007 |
| M2 commit | latest local `HEAD` — run `git log -1 --oneline` |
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
- [ ] **M3 — Studio/UI + PDF + export wiring** (next; see scope below)

Test totals: 179 after M1 → **198 after M2** (19 new M2 tests). No network calls in the suite.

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

## M3 scope (next session)

Wire the M2 payload into the Studio/PDF/export path without disturbing the legacy Mermaid flow:

1. Detect `is_flowchart_payload(...)` in summary content and render via `flowchart_render` instead of Mermaid.
2. Surface diagrams in the Studio preview and exports (SVG/HTML), keeping the offline frontend invariant.
3. Keep Mermaid rendering for historical summaries that predate the flowchart preset.

### M1 probe carry-overs that must be resolved in M3

1. **Single A4 page fit.** Scale each diagram proportionally from its SVG `viewBox` to fit inside one printable A4 content box, constraining **both** width and height. The bare M1 `fitz.Story` probe spanned **4 pages** on a tall `TD` diagram; page count must be 1 per diagram.
2. **PDF size budget.** Profile and keep exported PDF size lean when embedding SVGs in `src/pdf_exporter.py`. The bare M1 probe produced **~4.2–4.4 MB** PDFs from a **9 KB** SVG; investigate image/text duplication or repeated font embedding before shipping.
3. **Export path convention.** Write diagram files through `exporters._fitted_path()` with `tag="Diagram 1"` / `"Diagram"` and `extension=".svg"` / `".html"`, producing:
   - `<stem> [Diagram 1].svg` for multi-diagram SVG output
   - `<stem> [Diagram].html` for the standalone offline wrapper

   Validate every resolved path stays inside the summary output directory before writing; nothing may be written outside the portable root.

## Verification snapshot (M2)

```powershell
py -3.12 -c "import glob, py_compile; [py_compile.compile(f, doraise=True) for f in glob.glob('src/*.py')]"
py -3.12 -m unittest discover -s tests -p "test*.py"
```

- `py_compile`: OK
- `unittest`: **198/198 PASS** (179 baseline + 19 M2)
- New tests: `tests/test_flowchart_summarizer.py` (preset/back-compat, codec round-trip, all input shapes, CJK dilution, malformed retry, double failure, map/reduce, non-flowchart regression)

## Guardrails for the next session

- Do not modify `src/flowchart_render.py`, `src/pdf_exporter.py`, `src/api.py` / `src/main.py`, `frontend/`, or `.github/workflows/release.yml` until M3 starts.
- Never recreate a Tkinter/CustomTkinter UI.
- No new packages; no network in tests; no secrets in fixtures/logs.
- Do not push, merge, tag, or bump `1.2.1`.
- Update this file, `docs/PROGRESS.md`, and ADR 0007 at each milestone.
