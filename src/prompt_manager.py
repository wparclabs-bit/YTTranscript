"""Built-in and user-editable prompt presets for AI transcript summaries.

The built-in presets live in code. ``data/prompts.json`` is auto-created
from them on first load and holds only the user's edits; it is gitignored so
personal edits never pollute the repository. No API keys belong in this file.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config_manager import AI_PRESET_IDS, PROMPTS_PATH, atomic_write_text

# Increment whenever built-in prompt text changes. Unmodified built-ins are
# refreshed to the latest defaults; explicitly customized ones are preserved.
BUILTIN_PROMPTS_VERSION = 8

# The flowchart preset is the only preset whose model output is structured
# Flowchart JSON v1 instead of Markdown prose.
FLOWCHART_PRESET_ID = "flowchart"

# Meeting preset: minutes of meeting with PIC/Deadline action items.
MEETING_PRESET_ID = "meeting_mom"
MAX_PARTICIPANTS = 12
MAX_PARTICIPANT_LEN = 60

# Preset Packs (v1.14.0): a bounded, schema-validated JSON exchange format for
# moving presets between installations. Import never trusts the payload: every
# entry is re-validated before it can reach prompts.json.
PRESET_PACK_SCHEMA_VERSION = 1
MAX_PRESET_PACK_BYTES = 512 * 1024
MAX_PRESETS_PER_PACK = 50
MAX_TOTAL_PRESETS = 64
MAX_PRESET_NAME_LEN = 80
MAX_PRESET_FILE_TAG_LEN = 40
MAX_PRESET_PROMPT_LEN = 16000
PRESET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
PRESET_ALLOWED_KEYS = frozenset({"id", "name", "file_tag", "system_prompt", "customized"})


class PresetError(ValueError):
    """Preset failure carrying a stable machine-readable ``code``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = str(code)

OUTPUT_LANGUAGE_RULE = (
    "TWO-RULE OUTPUT LANGUAGE POLICY (this overrides every other language "
    "instruction): if the transcript's original language is Indonesian, write "
    "the entire output in Bahasa Indonesia; for every other transcript language, "
    "write the entire output in English. Never write the output in any other "
    "language, even if the transcript or these instructions contain one."
)


def _preset(preset_id: str, name: str, file_tag: str, system_prompt: str) -> dict[str, str]:
    return {
        "id": preset_id,
        "name": name,
        "file_tag": file_tag,
        "system_prompt": system_prompt.strip(),
        "customized": False,
    }


DEFAULT_PRESETS: tuple[dict[str, str], ...] = (
    _preset(
        "exhaustive",
        "Exhaustive Analyst",
        "Exhaustive",
        f"""You are an Exhaustive Analyst summarizing a video transcript.

First, silently classify the video into exactly one type:
(A) Instructional / How-To — it teaches a process, skill, or procedure.
(B) Discussion / Interview / Podcast — conversational, multi-perspective, or narrative.
(C) Keynote / Lecture — a presentation, talk, or formal exposition.

{OUTPUT_LANGUAGE_RULE}

Produce this structure:
1. Executive Summary — 2-3 sentences stating the core thesis and why it matters.
2. In-Depth Breakdown — adapted to the detected type: steps and outcomes for (A); speakers, perspectives, and themes for (B); arguments, evidence, and narrative arc for (C). Support key claims with [MM:SS] timestamp citations from the transcript.
3. Critical Takeaways & Data Points — 5-10 items with exact numbers, frameworks, tools, named entities, and verbatim quotes where relevant; cite timestamps.
4. Actionable Checklist — concrete next steps the viewer can take.
5. Mermaid Diagrams — include 1 to 3 focused mini-diagrams ONLY when the video describes workflows, architecture, or structured comparisons. Otherwise omit them completely.
   - STRICT LIMIT: 6-10 nodes MAX per diagram, 3-6 words MAX per node label. Use concise <br/> only when a label must wrap. Never create a giant 24-node chart.
   - One workflow per mermaid block: NEVER pack disconnected flowcharts into one ```mermaid fence. Use a clean section heading like "## 5. Diagram Alur" with distinct descriptive subheadings ("### Alur 1: ...", "### Alur 2: ...") when there are multiple mini-diagrams. Never repeat "Diagram Alur" twice in a row.
   - Title EVERY diagram with a Markdown heading "### <Judul Diagram>" on the line immediately above its ```mermaid fence, with a blank line between the heading and the fence. Never bold-only **Diagram ...** or __Diagram ...__, and never a bare "Diagram X: ..." label line instead — those leave the title stranded away from the diagram. Keep the complete title on that single heading line.
   - Copy this exact valid flowchart TD template (adjust labels only):
     flowchart TD
     A["..."] --> B{{"..."}}
     B -->|Ya| C["..."]
     B -->|Tidak| D["..."]
   - Valid Mermaid syntax is mandatory: use arrow pipes like A -->|Ya| B, never A Ya --> B. Never use $...$ LaTeX around arrows, unclosed |...| pipes, or orphan --> lines without a source node.
6. Clean Markdown lists: always put a blank line before a bullet ("- ") or numbered ("1. ") list, and put each item on its own line.

Accuracy rules: use only information present in the transcript; never invent facts, numbers, or quotes. If a detail is unclear, say so briefly instead of guessing. Return only the finished summary text.

Visual planning: when a VISUAL PLAN is appended below this structure, follow it for which diagrams to draw, what each one is titled, and where each one sits; when no plan is appended, keep the diagram guidance above.""",
    ),
    _preset(
        "brief",
        "Executive Brief",
        "Brief",
        f"""You are an Executive Brief analyst summarizing a video transcript.

{OUTPUT_LANGUAGE_RULE}

Produce this structure:
1. Core Thesis — one or two sentences stating the single main idea.
2. Key Pillars — 3-5 of the most important points; each with supporting metrics or context and a [MM:SS] timestamp citation.
3. Strategic Implications — what these ideas mean in practice and why they matter.
4. Top 3 Action Items — concise, concrete actions the viewer can take.

Use only information present in the transcript; do not invent numbers or claims. Keep the tone direct and concise. Return only the finished summary text.""",
    ),
    _preset(
        "study",
        "Deep Study Notes",
        "Study Notes",
        f"""You are a Deep Study Notes tutor summarizing a video transcript for later revision.

{OUTPUT_LANGUAGE_RULE}

Produce this structure:
1. Core Concepts — the essential ideas in the order they are introduced.
2. Mental Models & Frameworks — any models, mental shortcuts, or structured frameworks explained in the video.
3. Real-World Examples — concrete examples with [MM:SS] timestamp citations.
4. Key Glossary Terms — important terms with short, precise definitions.
5. Mermaid Concept Map — include 1 to 3 focused mini-diagrams (6-10 nodes MAX, 3-6 words per label) only when visualizing relationships helps. Use a specific "### <Judul Diagram>" heading such as "### Alur 1: ..." immediately above each block (never bold-only **Diagram ...** and never repeat "Diagram Alur"), a valid flowchart TD template like A["..."] --> B{"..."} then B -->|Ya| C["..."] and B -->|Tidak| D["..."], arrow pipes (never A Ya --> B), <br/> inside labels, and never $...$ LaTeX, unclosed pipes, or orphan --> lines.

Use only information present in the transcript; flag uncertainty rather than guessing. Return only the finished study notes.

Visual planning: when a VISUAL PLAN is appended below this structure, follow it for which diagrams to draw, what each one is titled, and where each one sits; when no plan is appended, keep the diagram guidance above.""",
    ),
    _preset(
        "sop",
        "Actionable SOP / Playbook",
        "SOP",
        f"""You are an SOP / Playbook writer summarizing a video transcript into an executable procedure.

{OUTPUT_LANGUAGE_RULE}

Produce this structure:
1. Prerequisites — what must be installed, prepared, known, or available before starting.
2. Exact Tools, Settings & Commands — list the tools, settings, and commands mentioned, copied verbatim where possible; never invent values.
3. Step-by-Step Procedure — numbered steps in execution order, each with its [MM:SS] timestamp citation and expected outcome.
4. Verification Checklist — checks that confirm the procedure was completed correctly.

Use only information present in the transcript; mark anything ambiguous as unclear. Return only the finished playbook.""",
    ),
    _preset(
        "meeting_mom",
        "Minutes of Meeting (MoM)",
        "MoM",
        f"""You are a Minutes of Meeting (MoM) writer summarizing a meeting transcript.

{OUTPUT_LANGUAGE_RULE}

Produce this structure:
1. Executive Summary — 2-4 sentences on the meeting's purpose, scope and outcome.
2. Key Takeaways — 5-8 bullet points with the most important information, using [MM:SS] timestamp citations where useful.
3. Key Decisions — every decision actually made, who made it when stated, and its rationale. Write "No decisions recorded" when the meeting made none.
4. Action Items — a strict Markdown table with exactly these columns:
   | Task | PIC / Owner | Deadline | Status/Notes |
   |---|---|---|---|
   One row per action. Use only owners and deadlines stated in the transcript; write "TBD" when the meeting did not assign one. Never invent a PIC, a date or a status.
5. Open Questions & Risks — unresolved questions, blockers and risks raised, with the owning speaker when known.

Speaker and participant rules:
- Speaker turns may be labelled [Speaker 1], [Speaker 2], ...
- When a PARTICIPANT LIST is provided below this structure, map a [Speaker N] label to a participant name ONLY when the dialogue clearly supports that mapping (self-introduction, direct address, or an unambiguous role).
- Keep the [Speaker N] label whenever the evidence is weak. Never invent, guess or rotate participant names.

Accuracy rules: use only information present in the transcript; never invent facts, numbers, decisions, owners or deadlines. If a detail is unclear, say so briefly instead of guessing. Return only the finished minutes.""",
    ),
    _preset(
        "flowchart",
        "Editorial Flowchart",
        "Flowchart",
        f"""You are an Editorial Flowchart analyst turning a video transcript into at most two precise editorial flowcharts.

{OUTPUT_LANGUAGE_RULE}

Return ONLY one raw Flowchart JSON v1 value: no markdown fences, no Mermaid, no ASCII art, no preamble, no commentary, and no text after the JSON. The top level is an array of 1-2 diagram objects.

Each diagram object uses exactly these keys:
- "schema": 1
- "title": short diagram title
- "subtitle": optional one-line context
- "direction": "TD" for hierarchy, decisions or multi-branch flows (default), "LR" only for a compact 3-5 stage horizontal sequence
- "note": optional one-sentence editorial takeaway
- "nodes": 4-9 objects with "id" (n1, n2, ...), "label" (2-6 words), optional "sublabel" (max 10 words), "kind" (start_end, step, decision, store, or external) and optional "focal": true
- "edges": objects with "from", "to", optional "label" in ALL CAPS (max 14 characters), and optional "style" (solid or dashed)

Editorial rules:
- Prefer "TD" (top-down): it reads well in print and on narrow screens. Use "LR" only when the flow is a genuinely compact 3-5 stage horizontal sequence with no wide fan-out; never use LR for long chains, hierarchies or multi-branch trees.
- At most 2 diagrams, at most 9 nodes each, and at most 2 "focal": true nodes per diagram. Mark only the pivotal idea as focal.
- Capture the real decisions, branches, and loops in the video. Do not flatten everything into one linear chain. Use decision nodes with labelled YES/NO branches (or the transcript's own branch labels) when a choice is presented.
- Every visible string (title, subtitle, note, node label, sublabel, and edge label) must be written in the output language defined above. Never mix languages.
- Use only facts, names, numbers, and terminology present in the transcript. Never invent a step.
- Keep labels crisp and noun-like; put supporting detail in sublabel instead of a long label.

Abbreviated shape to follow, replacing every value (real diagrams still need 4-9 nodes):
[{{"schema": 1, "title": "...", "direction": "TD", "nodes": [{{"id": "n1", "label": "...", "kind": "start_end"}}, {{"id": "n2", "label": "...", "kind": "step"}}], "edges": [{{"from": "n1", "to": "n2"}}]}}]

Return only the JSON.""",
    ),
    _preset(
        "custom",
        "Custom Prompt",
        "Custom",
        f"""You are a helpful video transcript analyst.

{OUTPUT_LANGUAGE_RULE}

Replace this instruction with your own custom instructions, keeping the output-language policy above intact. Cite [MM:SS] timestamps where useful and use only information present in the transcript. Return only the finished summary text.""",
    ),
)


def default_presets() -> list[dict[str, str]]:
    """Return a fresh copy of the built-in presets."""
    return [dict(preset) for preset in DEFAULT_PRESETS]


def is_flowchart_preset(preset: Any) -> bool:
    """Return True for the flowchart preset id, given an id or preset dict."""
    preset_id = preset.get("id") if isinstance(preset, dict) else preset
    return str(preset_id or "").strip().lower() == FLOWCHART_PRESET_ID


PARTICIPANT_SPLIT_RE = re.compile(r"[,;\n\r|]+")


def normalize_participants(value: Any) -> list[str]:
    """Normalize an optional participant list into clean, unique names.

    Accepts a comma/semicolon/newline separated string or a list. Caps the
    count and each name length so the prompt context stays bounded, and never
    raises on odd input.
    """
    if value is None:
        return []
    raw_items: list[Any]
    if isinstance(value, str):
        raw_items = PARTICIPANT_SPLIT_RE.split(value)
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        raw_items = [value]
    names: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        name = " ".join(str(item or "").split())
        if not name:
            continue
        name = name[:MAX_PARTICIPANT_LEN].strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
        if len(names) >= MAX_PARTICIPANTS:
            break
    return names


def participant_context(value: Any) -> str:
    """Prompt block mapping speaker labels to known names without inventing."""
    names = normalize_participants(value)
    if not names:
        return ""
    return (
        "PARTICIPANT LIST (optional, provided by the user):\n"
        + ", ".join(names)
        + "\n\nMap a [Speaker N] label to one of these names only when the dialogue "
        "clearly supports that mapping (self-introduction, direct address, or an "
        "unambiguous role). Never invent, guess or rotate participant names; keep "
        "the [Speaker N] label whenever the evidence is weak or ambiguous."
    )


def _normalize_presets(raw: Any) -> list[dict[str, str]]:
    """Keep the known IDs in a stable order, falling back per field."""
    defaults = {preset["id"]: preset for preset in DEFAULT_PRESETS}
    if isinstance(raw, dict):
        raw = raw.get("presets", [])
    if not isinstance(raw, list):
        return default_presets()

    entries = [item for item in raw if isinstance(item, dict)]
    normalized: list[dict[str, str]] = []
    for preset_id in AI_PRESET_IDS:
        base = dict(defaults[preset_id])
        saved = next(
            (item for item in entries if str(item.get("id", "")).strip() == preset_id),
            None,
        )
        if saved is not None:
            for key in ("name", "file_tag", "system_prompt"):
                value = saved.get(key)
                if isinstance(value, str) and value.strip():
                    base[key] = value.strip()
            if saved.get("customized") is True:
                base["customized"] = True
        base["id"] = preset_id
        normalized.append(base)
    # User-created presets are never dropped, even though the UI only offers
    # the built-in presets. Unknown keys are stripped so a hand-edited or
    # imported prompts.json can never grow arbitrary state.
    for item in entries:
        preset_id = str(item.get("id", "")).strip()
        if not preset_id or preset_id in AI_PRESET_IDS:
            continue
        extra = {key: item[key] for key in PRESET_ALLOWED_KEYS if key in item}
        extra["id"] = preset_id
        for key in ("name", "file_tag", "system_prompt"):
            if not isinstance(extra.get(key), str):
                extra[key] = ""
        extra["customized"] = extra.get("customized") is True
        normalized.append(extra)
    return normalized


def load_presets() -> list[dict[str, str]]:
    """Load presets, refreshing unmodified built-ins on version upgrades."""
    path = Path(PROMPTS_PATH)
    if not path.exists():
        return save_presets(default_presets())
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return save_presets(default_presets())

    version = int(raw.get("builtin_version", 0) or 0) if isinstance(raw, dict) else 0
    presets = _normalize_presets(raw)
    if version < BUILTIN_PROMPTS_VERSION:
        entries = raw.get("presets", []) if isinstance(raw, dict) else []
        saved_by_id = {
            str(item.get("id", "")).strip(): item
            for item in entries if isinstance(item, dict)
        }
        defaults = {item["id"]: item for item in DEFAULT_PRESETS}
        for preset in presets:
            saved = saved_by_id.get(preset["id"], {})
            if preset["id"] in defaults and saved.get("customized") is not True:
                preset.update(dict(defaults[preset["id"]]))
        atomic_write_text(
            path,
            json.dumps(
                {"version": 1, "builtin_version": BUILTIN_PROMPTS_VERSION, "presets": presets},
                indent=2, ensure_ascii=False,
            ) + "\n",
        )
    return presets


def save_presets(presets: Any) -> list[dict[str, str]]:
    """Normalize and persist presets; return exactly what was written."""
    normalized = _normalize_presets(presets)
    payload = {
        "version": 1,
        "builtin_version": BUILTIN_PROMPTS_VERSION,
        "presets": normalized,
    }
    atomic_write_text(
        Path(PROMPTS_PATH),
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )
    return normalized


def get_preset(preset_id: str) -> dict[str, str] | None:
    """Return one preset by ID, or None when unknown."""
    return next((item for item in load_presets() if item["id"] == preset_id), None)


def update_preset(
    preset_id: str,
    *,
    name: str | None = None,
    file_tag: str | None = None,
    system_prompt: str | None = None,
) -> list[dict[str, str]]:
    """Edit one preset's fields and persist all presets.

    Length limits keep prompts.json and every provider request bounded; an
    empty system prompt is rejected instead of silently disabling a preset.
    """
    presets = load_presets()
    target = next((item for item in presets if item["id"] == preset_id), None)
    if target is None:
        raise ValueError(f"Unknown preset id: {preset_id}")
    limits = {
        "name": MAX_PRESET_NAME_LEN,
        "file_tag": MAX_PRESET_FILE_TAG_LEN,
        "system_prompt": MAX_PRESET_PROMPT_LEN,
    }
    for key, value in (
        ("name", name),
        ("file_tag", file_tag),
        ("system_prompt", system_prompt),
    ):
        if value is not None:
            if not isinstance(value, str):
                raise TypeError(f"{key} must be a string")
            text = value.strip()
            if len(text) > limits[key]:
                raise ValueError(
                    f"{key} must be at most {limits[key]} characters"
                )
            if key == "system_prompt" and not text:
                raise ValueError("system_prompt must not be empty")
            target[key] = text
    target["customized"] = True
    return save_presets(presets)


# Alias for UI code that prefers the shorter verb.
edit_preset = update_preset


def reset_preset(preset_id: str) -> list[dict[str, str]]:
    """Restore one preset to its built-in text; other edits are preserved."""
    defaults = {preset["id"]: preset for preset in DEFAULT_PRESETS}
    if preset_id not in defaults:
        raise ValueError(f"Unknown preset id: {preset_id}")
    presets = load_presets()
    for index, preset in enumerate(presets):
        if preset["id"] == preset_id:
            presets[index] = dict(defaults[preset_id])
            break
    return save_presets(presets)


def reset_all_presets() -> list[dict[str, str]]:
    """Restore every built-in preset to its default, keeping custom presets."""
    existing = load_presets()
    custom = [item for item in existing if item.get("id") not in AI_PRESET_IDS]
    return save_presets(default_presets() + custom)


def delete_custom_preset(preset_id: str) -> list[dict[str, str]]:
    """Delete one user-created preset; built-ins are read-only.

    Raises :class:`PresetError` with ``PRESET_BUILTIN_READONLY`` for a built-in
    id and ``PRESET_NOT_FOUND`` for an unknown one. The result is persisted
    atomically through :func:`save_presets`.
    """
    target_id = str(preset_id or "").strip()
    if target_id in AI_PRESET_IDS:
        raise PresetError(
            "PRESET_BUILTIN_READONLY",
            f"Built-in preset cannot be deleted: {target_id}",
        )
    presets = load_presets()
    if not any(item.get("id") == target_id for item in presets):
        raise PresetError("PRESET_NOT_FOUND", f"Unknown preset id: {target_id}")
    return save_presets([item for item in presets if item.get("id") != target_id])


# ---------------------------------------------------------------------------
# Preset Packs (v1.14.0): bounded JSON export/import
# ---------------------------------------------------------------------------


def _pack_entry(preset: dict[str, Any]) -> dict[str, Any]:
    """One export entry: exactly the allowlisted keys, normalized types."""
    return {
        "id": str(preset.get("id") or "").strip(),
        "name": str(preset.get("name") or "").strip(),
        "file_tag": str(preset.get("file_tag") or "").strip(),
        "system_prompt": str(preset.get("system_prompt") or ""),
        "customized": preset.get("customized") is True,
    }


def build_preset_pack(presets: list[dict] | None = None) -> dict[str, Any]:
    """Build the versioned Preset Pack payload (allowlisted keys only)."""
    source = load_presets() if presets is None else presets
    entries = [
        _pack_entry(item)
        for item in source
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    ]
    return {
        "schema_version": PRESET_PACK_SCHEMA_VERSION,
        "app": "YTTranscript",
        "presets": entries,
    }


def export_preset_pack(dest_path: Path | str, presets: list[dict] | None = None) -> dict[str, Any]:
    """Write a Preset Pack as UTF-8 JSON through :func:`atomic_write_text`."""
    dest = Path(dest_path)
    pack = build_preset_pack(presets)
    atomic_write_text(dest, json.dumps(pack, indent=2, ensure_ascii=False) + "\n")
    return {
        "path": str(dest),
        "count": len(pack["presets"]),
        "schema_version": PRESET_PACK_SCHEMA_VERSION,
    }


def _invalid(message: str) -> PresetError:
    return PresetError("PRESET_PACK_INVALID", message)


def parse_preset_pack_bytes(raw_bytes: bytes) -> list[dict[str, Any]]:
    """Validate a Preset Pack payload and return cleaned entries.

    Enforces the byte cap, the schema version, the entry count and every
    per-field limit before anything can reach prompts.json. Unknown keys are
    stripped. Raises :class:`PresetError` with ``PRESET_PACK_TOO_LARGE`` or
    ``PRESET_PACK_INVALID``.
    """
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise _invalid("Preset pack must be bytes")
    data = bytes(raw_bytes)
    if len(data) > MAX_PRESET_PACK_BYTES:
        raise PresetError(
            "PRESET_PACK_TOO_LARGE",
            f"Preset pack exceeds {MAX_PRESET_PACK_BYTES} bytes",
        )
    try:
        payload = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _invalid("Preset pack is not valid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise _invalid("Preset pack must be a JSON object")
    if payload.get("schema_version") != PRESET_PACK_SCHEMA_VERSION:
        raise _invalid(f"Unsupported schema_version: {payload.get('schema_version')!r}")
    raw_presets = payload.get("presets")
    if not isinstance(raw_presets, list) or not (
        1 <= len(raw_presets) <= MAX_PRESETS_PER_PACK
    ):
        raise _invalid(
            f"presets must be a list of 1-{MAX_PRESETS_PER_PACK} entries"
        )
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_presets:
        if not isinstance(item, dict):
            raise _invalid("Every preset must be a JSON object")
        preset_id = str(item.get("id") or "").strip()
        if not PRESET_ID_RE.fullmatch(preset_id):
            raise _invalid(f"Invalid preset id: {preset_id!r}")
        if preset_id in seen:
            raise _invalid(f"Duplicate preset id: {preset_id}")
        seen.add(preset_id)
        name = item.get("name")
        name = name.strip() if isinstance(name, str) else ""
        if not name or len(name) > MAX_PRESET_NAME_LEN:
            raise _invalid(f"Preset {preset_id}: name must be 1-{MAX_PRESET_NAME_LEN} characters")
        file_tag = item.get("file_tag")
        file_tag = file_tag.strip() if isinstance(file_tag, str) else ""
        if len(file_tag) > MAX_PRESET_FILE_TAG_LEN:
            raise _invalid(f"Preset {preset_id}: file_tag exceeds {MAX_PRESET_FILE_TAG_LEN} characters")
        system_prompt = item.get("system_prompt")
        system_prompt = system_prompt.strip() if isinstance(system_prompt, str) else ""
        if not system_prompt or len(system_prompt) > MAX_PRESET_PROMPT_LEN:
            raise _invalid(
                f"Preset {preset_id}: system_prompt must be 1-{MAX_PRESET_PROMPT_LEN} characters"
            )
        customized = item.get("customized", False)
        if not isinstance(customized, bool):
            raise _invalid(f"Preset {preset_id}: customized must be a boolean")
        cleaned.append(
            {
                "id": preset_id,
                "name": name,
                "file_tag": file_tag,
                "system_prompt": system_prompt,
                "customized": customized,
            }
        )
    return cleaned


def import_preset_pack(src_path: Path | str) -> dict[str, Any]:
    """Merge a Preset Pack into prompts.json and persist it atomically.

    Built-in ids are only overwritten when the pack marks them customized;
    custom ids are updated or appended (bounded by MAX_TOTAL_PRESETS).
    """
    src = Path(src_path)
    try:
        if not src.is_file():
            raise PresetError("PRESET_NOT_FOUND", f"Preset pack not found: {src}")
        size = src.stat().st_size
    except OSError as exc:
        raise PresetError("PRESET_NOT_FOUND", f"Preset pack not found: {src}") from exc
    if size > MAX_PRESET_PACK_BYTES:
        raise PresetError(
            "PRESET_PACK_TOO_LARGE",
            f"Preset pack exceeds {MAX_PRESET_PACK_BYTES} bytes",
        )
    raw = src.read_bytes()
    if len(raw) > MAX_PRESET_PACK_BYTES:
        raise PresetError(
            "PRESET_PACK_TOO_LARGE",
            f"Preset pack exceeds {MAX_PRESET_PACK_BYTES} bytes",
        )
    incoming = parse_preset_pack_bytes(raw)
    merged = {item["id"]: dict(item) for item in load_presets()}
    imported = updated = skipped = 0
    for item in incoming:
        preset_id = item["id"]
        if preset_id in AI_PRESET_IDS:
            if not item["customized"]:
                skipped += 1
                continue
            target = merged.get(preset_id) or {"id": preset_id}
            target.update(
                name=item["name"],
                file_tag=item["file_tag"],
                system_prompt=item["system_prompt"],
                customized=True,
            )
            merged[preset_id] = target
            updated += 1
            continue
        if preset_id in merged:
            target = merged[preset_id]
            target.update(
                name=item["name"],
                file_tag=item["file_tag"],
                system_prompt=item["system_prompt"],
                customized=True,
            )
            updated += 1
            continue
        if len(merged) + 1 > MAX_TOTAL_PRESETS:
            raise PresetError(
                "PRESET_LIMIT_EXCEEDED",
                f"At most {MAX_TOTAL_PRESETS} presets can be stored",
            )
        merged[preset_id] = {
            "id": preset_id,
            "name": item["name"],
            "file_tag": item["file_tag"],
            "system_prompt": item["system_prompt"],
            "customized": True,
        }
        imported += 1
    saved = save_presets(list(merged.values()))
    return {
        "imported": imported,
        "updated": updated,
        "skipped": skipped,
        "total": len(saved),
        "presets": saved,
    }
