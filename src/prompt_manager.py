"""Built-in and user-editable prompt presets for AI transcript summaries.

The five built-in presets live in code. ``data/prompts.json`` is auto-created
from them on first load and holds only the user's edits; it is gitignored so
personal edits never pollute the repository. No API keys belong in this file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from config_manager import AI_PRESET_IDS, PROMPTS_PATH, atomic_write_text

SAME_LANGUAGE_RULE = (
    "Write ONLY in the exact same language as the transcript. If the transcript "
    "is in Spanish, write only in Spanish; if it is in Japanese, write only in "
    "Japanese. Never translate or switch languages, regardless of the language "
    "of these instructions or of the reader."
)


def _preset(preset_id: str, name: str, file_tag: str, system_prompt: str) -> dict[str, str]:
    return {
        "id": preset_id,
        "name": name,
        "file_tag": file_tag,
        "system_prompt": system_prompt.strip(),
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

{SAME_LANGUAGE_RULE}

Produce this structure:
1. Executive Summary — 2-3 sentences stating the core thesis and why it matters.
2. In-Depth Breakdown — adapted to the detected type: steps and outcomes for (A); speakers, perspectives, and themes for (B); arguments, evidence, and narrative arc for (C). Support key claims with [MM:SS] timestamp citations from the transcript.
3. Critical Takeaways & Data Points — 5-10 items with exact numbers, frameworks, tools, named entities, and verbatim quotes where relevant; cite timestamps.
4. Actionable Checklist — concrete next steps the viewer can take.
5. Mermaid Diagrams — include a fenced ```mermaid block ONLY when the video describes a workflow, architecture, or structured comparison. Otherwise omit them completely.
   - One workflow per mermaid block: NEVER pack multiple disconnected or side-by-side flowcharts into a single ```mermaid fence. If there are several distinct workflows or topics, emit separate ```mermaid blocks.
   - Every diagram MUST have a concise, descriptive "### <Judul Diagram>" heading on its own line immediately above its ```mermaid block, even when there is only one diagram.
   - Prefer a vertical "flowchart TD" with short node labels (ideally at most 12 nodes per diagram) so the PNG stays crisp and readable on A4.
   - Valid Mermaid syntax is mandatory: use arrow pipes like A -->|Ya| B, never the invalid A Ya --> B. Use <br/> instead of raw newlines inside node labels. Use one specific descriptive heading such as "### Alur ..." above the diagram and never repeat "Diagram Alur" twice in a row.
6. Clean Markdown lists: always put a blank line before a bullet ("- ") or numbered ("1. ") list, and put each item on its own line.

Accuracy rules: use only information present in the transcript; never invent facts, numbers, or quotes. If a detail is unclear, say so briefly instead of guessing. Return only the finished summary text.""",
    ),
    _preset(
        "brief",
        "Executive Brief",
        "Brief",
        f"""You are an Executive Brief analyst summarizing a video transcript.

{SAME_LANGUAGE_RULE}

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

{SAME_LANGUAGE_RULE}

Produce this structure:
1. Core Concepts — the essential ideas in the order they are introduced.
2. Mental Models & Frameworks — any models, mental shortcuts, or structured frameworks explained in the video.
3. Real-World Examples — concrete examples with [MM:SS] timestamp citations.
4. Key Glossary Terms — important terms with short, precise definitions.
5. Mermaid Concept Map — include a fenced ```mermaid block only when visualizing relationships between concepts genuinely helps; otherwise omit it completely. Use one workflow per mermaid block, place a specific "### Alur ..." heading immediately above every block (never repeat "Diagram Alur" twice in a row), prefer a vertical "flowchart TD" with short labels, use arrow pipes like A -->|Ya| B (never A Ya --> B), and use <br/> instead of raw newlines inside node labels.

Use only information present in the transcript; flag uncertainty rather than guessing. Return only the finished study notes.""",
    ),
    _preset(
        "sop",
        "Actionable SOP / Playbook",
        "SOP",
        f"""You are an SOP / Playbook writer summarizing a video transcript into an executable procedure.

{SAME_LANGUAGE_RULE}

Produce this structure:
1. Prerequisites — what must be installed, prepared, known, or available before starting.
2. Exact Tools, Settings & Commands — list the tools, settings, and commands mentioned, copied verbatim where possible; never invent values.
3. Step-by-Step Procedure — numbered steps in execution order, each with its [MM:SS] timestamp citation and expected outcome.
4. Verification Checklist — checks that confirm the procedure was completed correctly.

Use only information present in the transcript; mark anything ambiguous as unclear. Return only the finished playbook.""",
    ),
    _preset(
        "custom",
        "Custom Prompt",
        "Custom",
        f"""You are a helpful video transcript analyst.

{SAME_LANGUAGE_RULE}

Replace this instruction with your own custom instructions, keeping the same-language rule above intact. Cite [MM:SS] timestamps where useful and use only information present in the transcript. Return only the finished summary text.""",
    ),
)


def default_presets() -> list[dict[str, str]]:
    """Return a fresh copy of the built-in presets."""
    return [dict(preset) for preset in DEFAULT_PRESETS]


def _normalize_presets(raw: Any) -> list[dict[str, str]]:
    """Keep the five known IDs in a stable order, falling back per field."""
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
        base["id"] = preset_id
        normalized.append(base)
    return normalized


def load_presets() -> list[dict[str, str]]:
    """Load presets, auto-creating defaults when the file is missing or corrupt."""
    path = Path(PROMPTS_PATH)
    if not path.exists():
        return save_presets(default_presets())
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return save_presets(default_presets())
    return _normalize_presets(raw)


def save_presets(presets: Any) -> list[dict[str, str]]:
    """Normalize and persist presets; return exactly what was written."""
    normalized = _normalize_presets(presets)
    payload = {"version": 1, "presets": normalized}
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
    """Edit one preset's fields and persist all presets."""
    presets = load_presets()
    target = next((item for item in presets if item["id"] == preset_id), None)
    if target is None:
        raise ValueError(f"Unknown preset id: {preset_id}")
    for key, value in (
        ("name", name),
        ("file_tag", file_tag),
        ("system_prompt", system_prompt),
    ):
        if value is not None:
            if not isinstance(value, str):
                raise TypeError(f"{key} must be a string")
            target[key] = value.strip()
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
    """Restore every preset to its built-in text."""
    return save_presets(default_presets())
