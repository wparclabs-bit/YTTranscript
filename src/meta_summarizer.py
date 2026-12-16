"""v1.11 Wave 1 — multi-source meta-summary engine (backend core only).

Reuses the existing transcript parser / chunker / language helpers and the
provider seam. All model access goes through ``chat_completion`` so unit
tests can substitute a fake without touching the DPAPI vault or network.
No secret is ever written to a meta-summary document, log line or result.
"""

from __future__ import annotations

import hashlib
import inspect
import math
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable

import ai_providers
import library_index
from ai_providers import ProviderCancelled, TokenUsage, chat_completion, resolve_provider_config
from config_manager import active_saved_model, atomic_write_text
from exporters import sanitize_component, yaml_quote
from secret_safety import sanitize as _scrub_secret
from summarizer import (
    INDONESIAN_LANGUAGE_KEYS,
    chunk_text,
    parse_transcript_markdown,
    resolve_effective_chunk_limit,
    summary_language,
)

META_MIN_SOURCES = 2
META_MAX_SOURCES = 10

# Structured error codes (ready for i18n mapping in Wave 2 UI).
META_TOO_FEW_SOURCES = "META_TOO_FEW_SOURCES"
META_TOO_MANY_SOURCES = "META_TOO_MANY_SOURCES"
META_TOO_MANY_DUPLICATES = "META_TOO_MANY_DUPLICATES"
META_SOURCE_NOT_FOUND = "META_SOURCE_NOT_FOUND"
META_INVALID_SOURCE_TYPE = "META_INVALID_SOURCE_TYPE"
META_NO_USABLE_CONTENT = "META_NO_USABLE_CONTENT"
META_INVALID_MODE = "META_INVALID_MODE"
META_CANCELLED = "META_CANCELLED"
META_PROVIDER_ERROR = "META_PROVIDER_ERROR"

_ORIGINAL_CHAT_COMPLETION = chat_completion
_ORIGINAL_RESOLVE_PROVIDER = resolve_provider_config

_CITATION_RE = re.compile(r"\[((?:S\d+\s*(?:,\s*S\d+\s*)*))\]")
_SOURCE_INDEX_HEADING_RE = re.compile(r"(?im)^##\s+(?:Source Index|Indeks Sumber)\s*$")

MUSIC_MARKERS = ("[music]", "[musik]", "[applause]", "[lyrics]", "♪", "♫")
MUSIC_TITLE_INDICATORS = (
    "official music video",
    "official audio",
    "lyrics",
    "lirik",
    "karaoke",
    "music video",
    "vevo",
    "- topic",
)

_ID_STOPWORDS = {
    "dan", "yang", "adalah", "untuk", "dengan", "ini", "itu", "tidak", "dari",
    "pada", "saya", "kami", "kita", "mereka", "juga", "akan", "dapat", "cara",
    "bagaimana", "mengapa", "hal", "sangat", "penting", "dalam", "secara",
}
_EN_STOPWORDS = {
    "the", "and", "is", "are", "to", "of", "for", "with", "this", "that", "you",
    "we", "they", "will", "can", "how", "why", "what", "in", "on", "a", "an",
}


class MetaSummaryError(Exception):
    """Structured meta-summary failure with a stable i18n-ready ``code``."""

    def __init__(self, code: str, message: str = ""):
        self.code = str(code)
        self.message = str(message or code)
        super().__init__(self.message)


META_MODES: dict[str, dict[str, str]] = {
    "master_guide": {
        "id": "master_guide",
        "label": "Master Guide",
        "file_tag": "Master Guide",
        "blueprint_en": (
            "## Executive Summary\n"
            "## Thematic Synthesis\n"
            "## Unique Takeaways\n"
            "## Skipped & Outlier Sources (if any)"
        ),
        "blueprint_id": (
            "## Ringkasan Eksekutif\n"
            "## Sintesis Tematik\n"
            "## Poin Penting yang Unik\n"
            "## Sumber Dilewati & Outlier (bila ada)"
        ),
    },
    "comparison_matrix": {
        "id": "comparison_matrix",
        "label": "Comparison Matrix",
        "file_tag": "Comparison Matrix",
        "blueprint_en": (
            "## Structured Comparison Table\n"
            "Build a structured Markdown comparison table covering criteria, pros/cons, best-for, and a verdict with [SX] citations.\n"
            "## Key Trade-offs\n"
            "## Recommendation\n"
            "## Skipped & Outlier Sources (if any)"
        ),
        "blueprint_id": (
            "## Tabel Perbandingan Terstruktur\n"
            "Susun tabel perbandingan Markdown terstruktur yang mencakup kriteria, kelebihan/kekurangan, paling cocok untuk, dan kesimpulan dengan sitasi [SX].\n"
            "## Trade-off Utama\n"
            "## Rekomendasi\n"
            "## Sumber Dilewati & Outlier (bila ada)"
        ),
    },
    "actionable_playbook": {
        "id": "actionable_playbook",
        "label": "Actionable Playbook / SOP",
        "file_tag": "Actionable Playbook",
        "blueprint_en": (
            "## Goal & Prerequisites\n"
            "## Ordered Step-by-Step Playbook\n"
            "## Common Pitfalls & Edge Cases\n"
            "## Ready-to-Use Checklist\n"
            "## Skipped & Outlier Sources (if any)"
        ),
        "blueprint_id": (
            "## Tujuan & Prasyarat\n"
            "## Playbook Langkah demi Langkah yang Terurut\n"
            "## Kesalahan Umum & Kasus Tepi\n"
            "## Checklist Siap Pakai\n"
            "## Sumber Dilewati & Outlier (bila ada)"
        ),
    },
    "consensus_debate": {
        "id": "consensus_debate",
        "label": "Consensus vs. Debate",
        "file_tag": "Consensus vs Debate",
        "blueprint_en": (
            "## Strong Consensus\n"
            "## Conflicts & Version/Timeline Differences\n"
            "## Standalone/Unverified Claims\n"
            "## Skipped & Outlier Sources (if any)"
        ),
        "blueprint_id": (
            "## Konsensus Kuat\n"
            "## Konflik & Perbedaan Versi/Timeline\n"
            "## Klaim Mandiri/Belum Terverifikasi\n"
            "## Sumber Dilewati & Outlier (bila ada)"
        ),
    },
    "study_qa": {
        "id": "study_qa",
        "label": "Study / Q&A Pack",
        "file_tag": "Study QA",
        "blueprint_en": (
            "## Core Concepts Explained\n"
            "## Cross-Source Glossary\n"
            "## Practice Q&A with Cited Answers\n"
            "## Skipped & Outlier Sources (if any)"
        ),
        "blueprint_id": (
            "## Konsep Inti yang Dijelaskan\n"
            "## Glosarium Lintas Sumber\n"
            "## Latihan Tanya Jawab dengan Jawaban Bersitasi\n"
            "## Sumber Dilewati & Outlier (bila ada)"
        ),
    },
}


# ---------------------------------------------------------------------------
# Small shared helpers
# ---------------------------------------------------------------------------

def _is_cancelled(cancel_event: Any) -> bool:
    if cancel_event is None:
        return False
    is_set = getattr(cancel_event, "is_set", None)
    if callable(is_set):
        try:
            return bool(is_set())
        except Exception:
            return False
    if callable(cancel_event):
        try:
            return bool(cancel_event())
        except Exception:
            return False
    return bool(cancel_event)


def _check_cancelled(cancel_event: Any) -> None:
    if _is_cancelled(cancel_event):
        raise MetaSummaryError(META_CANCELLED, "Meta-summary generation was cancelled.")


def _emit_progress(progress_cb: Callable[..., Any] | None, **payload: Any) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(**payload)
        return
    except TypeError:
        pass
    try:
        progress_cb(payload)  # dict-style callbacks
        return
    except TypeError:
        pass
    try:
        progress_cb(payload.get("stage", ""))  # string-style callbacks
    except Exception:
        pass


def _log(log_cb: Callable[..., Any] | None, message: str) -> None:
    if log_cb is None:
        return
    safe = _scrub_secret(message)
    try:
        log_cb(safe)
        return
    except TypeError:
        pass
    except Exception:
        return
    try:
        log_cb("INFO", safe)
    except Exception:
        pass


def _resolve_chat_func() -> Callable[..., Any]:
    local = globals().get("chat_completion")
    remote = getattr(ai_providers, "chat_completion", None)
    if local is not None and local is not _ORIGINAL_CHAT_COMPLETION:
        return local
    if remote is not None:
        return remote
    return local  # type: ignore[return-value]


def _resolve_resolve_func() -> Callable[..., Any]:
    local = globals().get("resolve_provider_config")
    remote = getattr(ai_providers, "resolve_provider_config", None)
    if local is not None and local is not _ORIGINAL_RESOLVE_PROVIDER:
        return local
    if remote is not None:
        return remote
    return local  # type: ignore[return-value]


def _invoke_chat(resolved: Any, system_prompt: str, user_text: str, cancel_event: Any = None) -> str:
    func = _resolve_chat_func()
    kwargs: dict[str, Any] = {}
    try:
        params = inspect.signature(func).parameters
        if "cancel_event" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            kwargs["cancel_event"] = cancel_event
    except (TypeError, ValueError):
        kwargs["cancel_event"] = cancel_event
    return func(resolved, system_prompt, user_text, **kwargs)


def _chat_or_raise(resolved: Any, system_prompt: str, user_text: str, cancel_event: Any = None) -> str:
    try:
        return str(_invoke_chat(resolved, system_prompt, user_text, cancel_event=cancel_event))
    except MetaSummaryError:
        raise
    except Exception as exc:
        if isinstance(exc, ProviderCancelled) or exc.__class__.__name__ == "ProviderCancelled":
            raise MetaSummaryError(META_CANCELLED, "Meta-summary generation was cancelled.") from None
        message = _scrub_secret(str(exc) or exc.__class__.__name__)
        raise MetaSummaryError(META_PROVIDER_ERROR, message or "Provider request failed.") from None


def _normalize_lang(value: Any) -> str:
    text = str(value or "").strip().strip("\"'").replace("_", "-").lower()
    primary = text.split("-", 1)[0]
    if primary in INDONESIAN_LANGUAGE_KEYS or primary == "indonesia":
        return "id"
    return "en"


def _detected_language(raw_language: Any, body: str) -> str:
    normalized = str(raw_language or "").strip().strip("\"'").replace("_", "-").lower()
    primary = normalized.split("-", 1)[0]
    if primary in INDONESIAN_LANGUAGE_KEYS or primary == "indonesia" or summary_language(normalized) == "Indonesian":
        return "id"
    if primary in {"en", "eng", "english"}:
        return "en"
    if primary:
        # summary_language maps every non-Indonesian code to English, but the
        # preflight contract exposes genuinely other languages as "other".
        return "other"
    # No metadata language: heuristic over body stopwords, defaulting to
    # English exactly like summary_language("").
    tokens = re.findall(r"\w+", body.lower())
    id_count = sum(1 for tok in tokens if tok in _ID_STOPWORDS)
    en_count = sum(1 for tok in tokens if tok in _EN_STOPWORDS)
    if id_count > en_count and id_count >= 3:
        return "id"
    return "en"


def _word_ngrams(body: str, n: int = 3) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", body.lower())
    if not words:
        return set()
    if len(words) < n:
        return {tuple(words)}
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def _jaccard(a: set[Any], b: set[Any]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _is_music_source(title: str, channel: str, body: str, word_count: int) -> bool:
    non_empty_lines = [ln for ln in body.splitlines() if ln.strip()]
    total_lines = len(non_empty_lines)
    lower = body.lower()
    if total_lines:
        music_lines = sum(1 for ln in non_empty_lines if any(marker in ln.lower() for marker in MUSIC_MARKERS))
        if music_lines / total_lines >= 0.12:
            return True
    if word_count:
        music_words = sum(lower.count(marker) for marker in MUSIC_MARKERS)
        if music_words / word_count >= 0.12:
            return True
    haystack = f"{title} {channel}".lower()
    if not any(indicator in haystack for indicator in MUSIC_TITLE_INDICATORS):
        return False
    if any(marker in lower for marker in ("♪", "♫", "[music]", "[musik]")):
        return True
    if total_lines:
        unique_ratio = len({ln.strip().lower() for ln in non_empty_lines}) / total_lines
        avg_words = word_count / total_lines
        if unique_ratio <= 0.65 and avg_words <= 10:
            return True
    return False


def _char_limit(config: dict[str, Any]) -> int:
    try:
        value = int(config.get("ai_chunk_char_limit"))  # type: ignore[arg-type]
    except (TypeError, ValueError, AttributeError):
        return 30000
    return value if value > 0 else 30000


# ---------------------------------------------------------------------------
# Preflight inspector
# ---------------------------------------------------------------------------

def inspect_meta_sources(config: dict[str, Any], item_ids: list[str]) -> dict[str, Any]:
    cfg: dict[str, Any] = dict(config or {})
    if isinstance(item_ids, str):
        ids: list[str] = [item_ids]
    else:
        ids = [str(item) for item in (item_ids or [])]
    if len(ids) < META_MIN_SOURCES:
        raise MetaSummaryError(META_TOO_FEW_SOURCES, f"Select at least {META_MIN_SOURCES} sources.")
    if len(ids) > META_MAX_SOURCES:
        raise MetaSummaryError(META_TOO_MANY_SOURCES, f"Select at most {META_MAX_SOURCES} sources.")
    stripped_ids = [item.strip() for item in ids]
    if len(set(stripped_ids)) != len(stripped_ids):
        raise MetaSummaryError(META_TOO_MANY_DUPLICATES, "Each source may only be selected once.")

    root = library_index._output_root(cfg)
    sources: list[dict[str, Any]] = []

    for index, raw_id in enumerate(stripped_ids):
        ref = f"S{index + 1}"
        try:
            item = library_index._resolve_library_item(cfg, raw_id)
        except (FileNotFoundError, PermissionError):
            raise MetaSummaryError(META_SOURCE_NOT_FOUND, f"Source not found: {raw_id}") from None
        except Exception:
            raise MetaSummaryError(META_SOURCE_NOT_FOUND, f"Source not found: {raw_id}") from None

        if item.get("source_type") == "meta_summary":
            raise MetaSummaryError(META_INVALID_SOURCE_TYPE, "A meta-summary cannot be used as a meta-summary source.")

        # Every path that will be read must stay inside the output root.
        transcript_value = item.get("transcript_path")
        summary_values = [s.get("md_path") for s in item.get("summaries", []) if s.get("md_path")]
        try:
            if transcript_value:
                library_index._assert_inside_output(Path(transcript_value), root)
            for value in summary_values:
                library_index._assert_inside_output(Path(value), root)
        except PermissionError:
            raise MetaSummaryError(META_SOURCE_NOT_FOUND, f"Source not found: {raw_id}") from None

        body = ""
        raw_language = ""
        content_origin = "transcript"
        content_path = ""
        if transcript_value:
            transcript_path = Path(transcript_value)
            content_path = str(transcript_path)
            if transcript_path.is_file():
                try:
                    parsed = parse_transcript_markdown(transcript_path)
                    body = parsed.body_text or ""
                    raw_language = parsed.language or ""
                except Exception:
                    body = ""
            else:
                content_origin = "summary_only"
            if not body.strip() and summary_values:
                content_origin = "summary_only"
        if content_origin != "transcript" or not transcript_value:
            # Fallback: first summary markdown.
            if summary_values:
                first_summary = Path(summary_values[0])
                content_path = str(first_summary)
                content_origin = "summary_only"
                try:
                    parsed = parse_transcript_markdown(first_summary)
                    body = parsed.body_text or ""
                    raw_language = parsed.language or ""
                except Exception:
                    try:
                        body = first_summary.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        body = ""
            elif not transcript_value:
                content_origin = "summary_only"

        title = str(item.get("title") or "")
        channel = str(item.get("channel") or "")
        word_count = len(body.split())
        char_count = len(body)
        detected = _detected_language(raw_language, body)
        warnings: list[dict[str, Any]] = []

        if word_count < 20:
            warnings.append({
                "code": "empty_or_too_short",
                "severity": "error",
                "detail": f"Word count {word_count} is below 20; source is not usable.",
            })
        elif word_count < 50:
            warnings.append({
                "code": "empty_or_too_short",
                "severity": "warning",
                "detail": f"Word count {word_count} is between 20 and 49; source is very short.",
            })

        if _is_music_source(title, channel, body, word_count):
            warnings.append({
                "code": "music_or_lyrics",
                "severity": "warning",
                "detail": "Source looks like music/lyrics (markers or title/channel indicators with repetitive lines).",
            })

        if content_origin == "summary_only":
            warnings.append({
                "code": "summary_only",
                "severity": "info",
                "detail": "Transcript unavailable; using summary fallback.",
            })

        source_type = str(item.get("source_type") or "").strip()
        if source_type not in library_index.VALID_SOURCE_TYPES:
            hint = transcript_value or (summary_values[0] if summary_values else title)
            source_type = library_index._detect_source_type("", Path(str(hint)))
            if source_type == "meta_summary":
                raise MetaSummaryError(META_INVALID_SOURCE_TYPE, "A meta-summary cannot be used as a meta-summary source.")

        sources.append({
            "source_ref": ref,
            "ref": ref,
            "id": str(item.get("id") or raw_id),
            "item_id": str(item.get("id") or raw_id),
            "title": title,
            "channel": channel,
            "date": str(item.get("date") or ""),
            "url": str(item.get("url") or ""),
            "video_id": str(item.get("video_id") or ""),
            "source_type": source_type,
            "transcript_path": str(transcript_value) if transcript_value else "",
            "summary_path": str(summary_values[0]) if summary_values else "",
            "content_path": content_path,
            "content_origin": content_origin,
            "word_count": word_count,
            "char_count": char_count,
            "est_tokens": math.ceil(char_count / 4),
            "detected_language": detected,
            "language": raw_language,
            "warnings": warnings,
            "recommended_selected": True,  # refined below
            "duplicate_of": None,
            "body_text": body,
            "body": body,
        })

    # Duplicate / near-duplicate detection (symmetric per the contract:
    # each member of a duplicate pair is flagged with duplicate_of).
    shingles = [_word_ngrams(str(src["body_text"])) for src in sources]
    for i in range(len(sources)):
        for j in range(i + 1, len(sources)):
            reason = ""
            vid_i = str(sources[i].get("video_id") or "").strip()
            vid_j = str(sources[j].get("video_id") or "").strip()
            if vid_i and vid_i == vid_j:
                reason = "same video_id"
            elif _jaccard(shingles[i], shingles[j]) >= 0.75:
                reason = "Jaccard word 3-gram similarity >= 0.75"
            if not reason:
                continue
            for left, right in ((i, j), (j, i)):
                other_id = str(sources[right].get("id") or "")
                if sources[left].get("duplicate_of") is None:
                    sources[left]["duplicate_of"] = other_id
                sources[left]["warnings"].append({
                    "code": "possible_duplicate",
                    "severity": "warning",
                    "detail": f"Possible duplicate of {other_id} ({reason}).",
                    "duplicate_of": other_id,
                })

    for src in sources:
        blocked = any(
            (w.get("code") == "empty_or_too_short" and w.get("severity") == "error")
            or w.get("code") == "music_or_lyrics"
            for w in src["warnings"]
        )
        src["recommended_selected"] = not blocked

    total_chars = sum(int(s["char_count"]) for s in sources)
    total_est_tokens = sum(int(s["est_tokens"]) for s in sources)
    char_limit = _char_limit(cfg)
    usable = [s for s in sources if int(s["word_count"]) >= 20]
    usable_count = len(usable)
    flagged_count = sum(1 for s in sources if s["warnings"])
    id_usable = sum(1 for s in usable if s.get("detected_language") == "id")
    recommended_language = "id" if usable_count and (id_usable * 2 > usable_count) else "en"

    return {
        "sources": sources,
        "total_chars": total_chars,
        "total_est_tokens": total_est_tokens,
        "char_limit": char_limit,
        "strategy": "direct" if total_chars <= char_limit else "map_reduce",
        "flagged_count": flagged_count,
        "usable_count": usable_count,
        "recommended_output_language": recommended_language,
    }


# ---------------------------------------------------------------------------
# Prompt construction (precise contract — do not genericize)
# ---------------------------------------------------------------------------

def _build_map_system_prompt(focus_topic: str = "", output_language: str = "en") -> str:
    lang = _normalize_lang(output_language)
    lang_label = "Bahasa Indonesia" if lang == "id" else "English"
    focus = str(focus_topic or "").strip()
    lines = [
        "You are a strict research analyst & signal filter (analis riset ketat & filter sinyal).",
        "Analyze exactly ONE source and return a structured brief using exactly these field labels:",
        "",
        "CONTENT_CLASS: <exactly one of SUBSTANTIVE | MUSIC_OR_LYRICS | PROMO_OR_SPAM | LOW_SIGNAL_NOISE | FRAGMENT_OR_UNUSABLE>",
    ]
    if focus:
        lines += [
            f'RELEVANCE_TO_ANCHOR: <DIRECT | PARTIAL | OFF_TOPIC> + one-sentence reason, relative to the anchor/focus topic: "{focus}"',
        ]
    lines += [
        "PRIMARY_TOPIC: <one sentence stating the core topic of this source>",
        "KEY_CLAIMS_AND_EVIDENCE: <bullets of concrete facts, numbers, steps, opinions, dates/versions mentioned>",
        "UNIQUE_NUANCES_OR_CAVEATS: <limitations, conditions, or unique viewpoints>",
        "",
        "Hard rules for Pass 1:",
        "- If the source is a song / lyrics / music / noise (lagu/lirik/musik/noise), do NOT extract metaphorical meaning and do NOT connect it to any serious topic (jangan memeras makna metaforis). Mark CONTENT_CLASS: MUSIC_OR_LYRICS (or LOW_SIGNAL_NOISE when it is not clearly a song) and give one factual sentence reason (1 kalimat alasan faktual).",
        "- Do not invent facts, dates, numbers or citations that are not in the source.",
        f"- Write the field values in {lang_label} (output language: {lang}); keep the field labels and CONTENT_CLASS codes exactly as written above.",
    ]
    return "\n".join(lines)


def _build_synthesis_system_prompt(
    mode: str,
    focus_topic: str = "",
    output_language: str = "en",
    custom_instructions: str = "",
    source_count: int = 0,
) -> str:
    mode_key = str(mode or "").strip()
    if mode_key not in META_MODES:
        raise MetaSummaryError(META_INVALID_MODE, f"Unknown meta-summary mode: {mode_key}")
    spec = META_MODES[mode_key]
    lang = _normalize_lang(output_language)
    count = int(source_count or 0)
    skipped_heading = "## Sumber Dilewati & Outlier" if lang == "id" else "## Skipped & Outlier Sources"
    blueprint = spec["blueprint_id"] if lang == "id" else spec["blueprint_en"]
    focus = str(focus_topic or "").strip()
    custom = str(custom_instructions or "").strip()
    if focus:
        anchor_rule = (
            f'The focus topic / anchor is: "{focus}". Use it as the primary relevance anchor for triage.'
        )
    else:
        anchor_rule = (
            "No focus topic was supplied: detect the dominant theme from the majority of substantive sources."
        )
    if custom:
        custom_rule = (
            "Rule 7 — Custom Instructions (opsional):\n"
            f'Follow these additional user instructions unless they violate citation integrity or force hallucination / forced synthesis on outlier sources: "{custom}"'
        )
    else:
        custom_rule = (
            "Rule 7 — Custom Instructions (opsional):\n"
            "No custom instructions were supplied. Follow additional user instructions only when they do not violate citation integrity or force hallucination / forced synthesis on outlier sources."
        )
    range_text = f"[S1]..[S{count}]" if count else "[S1]..[SN]"
    return "\n".join([
        f"You are synthesizing multiple sources into one {spec['label']} document. Follow every rule below exactly.",
        "",
        "Rule 1 — Signal & Outlier Triage (Anti-Forced-Synthesis):",
        f"- {anchor_rule}",
        "- Evaluate every source [SX] as INCLUDED, PARTIAL, or EXCLUDED.",
        "- Sources that are music/lyrics, off-topic versus the anchor/majority theme, spam/promo, or damaged/empty transcripts MUST be excluded from the main synthesis. It is strictly forbidden to invent a bridge or analogy to connect a song to the main topic (forced synthesis).",
        f"- Every excluded source MUST be listed under the dedicated heading \"{skipped_heading}\" with the exact format: \"- [SX] <Title> — <Category> — <1-sentence factual reason>\" (DILARANG mengarang jembatan untuk menghubungkan lagu ke topik utama).",
        "- If all sources are relevant and there is no outlier, omit the Skipped & Outlier Sources section entirely (jangan buat bagian kosong).",
        "- Multi-Topic Fallback: If focus_topic is empty AND the substantive sources deliberately cover different topics with no majority theme, do NOT discard them as outliers and do NOT invent a fake common thread (JANGAN buang mereka sebagai outlier dan JANGAN mengarang 1 benang merah palsu). Explain briefly in the opening, then group the synthesis into sub-sections per topic cluster. Song/noise sources still move to the Skipped & Outlier Sources section.",
        "",
        "Rule 2 — Duplicate & Series Handling:",
        "- Merge citations of duplicate / re-uploaded / overlapping sources, e.g. [S1, S4], and note the overlap so duplicated content is not counted as double independent consensus.",
        "- Arrange series videos (Part 1, Part 2, ...) chronologically.",
        "",
        "Rule 3 — Consensus vs. Contradiction & Recency:",
        "- Separate majority consensus from contradictions or version/year differences explicitly (e.g. [S2] vs [S7]).",
        "",
        "Rule 4 — Strict Citation Integrity:",
        f"- Use ONLY citations {range_text} (or combined forms such as [S1, S3]).",
        "- Never invent citation IDs outside the valid range, and never invent URLs.",
        "- Do NOT write a ## Source Index / ## Indeks Sumber table yourself; the system appends a deterministic source index from the original metadata.",
        "",
        "Rule 5 — Mode Blueprint:",
        f"- Mode: {spec['label']} ({mode_key}). Use exactly this section structure (in the output language):",
        blueprint,
        "",
        "Rule 6 — Output Language Lock:",
        (
            "- STRICT LANGUAGE RULE: Write 100% in Bahasa Indonesia baku & natural, including every heading (tulis 100% dalam Bahasa Indonesia). Keep technical terms and proper nouns accurate, and normalize cross-language sources into Bahasa Indonesia."
            if lang == "id"
            else "- STRICT LANGUAGE RULE: Write 100% in English, including every heading. Keep technical terms and proper nouns accurate, and normalize cross-language sources into English."
        ),
        "",
        custom_rule,
    ])


def _format_source_package(source: dict[str, Any], body: str | None = None, brief: str | None = None) -> str:
    ref = str(source.get("source_ref") or "")
    flags = [str(w.get("code")) for w in source.get("warnings", []) if w.get("code")]
    flags_text = ", ".join(flags) if flags else "none"
    content = brief if brief is not None else (body if body is not None else str(source.get("body_text") or ""))
    return (
        f"=== [{ref}] ===\n"
        f"Title: {source.get('title', '')} | Channel: {source.get('channel', '')} | Date: {source.get('date', '')} | Type: {source.get('source_type', '')} | Preflight Flags: {flags_text}\n\n"
        f"{content}"
    )


def _format_source_packages(sources: list[dict[str, Any]], briefs: list[str] | None = None) -> str:
    parts: list[str] = []
    for idx, source in enumerate(sources):
        if briefs is not None:
            parts.append(_format_source_package(source, brief=briefs[idx] if idx < len(briefs) else ""))
        else:
            parts.append(_format_source_package(source))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Deterministic post-processing
# ---------------------------------------------------------------------------

def sanitize_citations(text: str, max_source_index: int) -> tuple[str, int]:
    limit = int(max_source_index or 0)
    invalid_count = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal invalid_count
        refs = [int(value) for value in re.findall(r"S(\d+)", match.group(1))]
        valid: list[int] = []
        for ref in refs:
            if 1 <= ref <= limit:
                if ref not in valid:
                    valid.append(ref)
            else:
                invalid_count += 1
        if not valid:
            return ""
        return "[" + ", ".join(f"S{ref}" for ref in valid) + "]"

    cleaned = _CITATION_RE.sub(replace, str(text or ""))
    return cleaned, invalid_count


def _strip_llm_source_index(text: str) -> str:
    match = _SOURCE_INDEX_HEADING_RE.search(str(text or ""))
    if match:
        return str(text)[: match.start()].rstrip()
    return str(text or "").rstrip()


def _escape_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _source_index_markdown(sources: list[dict[str, Any]], output_language: str) -> str:
    heading = "## Indeks Sumber" if _normalize_lang(output_language) == "id" else "## Source Index"
    lines = [
        heading,
        "",
        "| ID | Title | Channel | Date | Type | Link |",
        "|---|---|---|---|---|---|",
    ]
    for source in sources:
        ref = str(source.get("source_ref") or "")
        lines.append(
            "| "
            + " | ".join([
                _escape_cell(ref),
                _escape_cell(source.get("title", "")),
                _escape_cell(source.get("channel", "")),
                _escape_cell(source.get("date", "")),
                _escape_cell(source.get("source_type", "")),
                _escape_cell(source.get("url", "")),
            ])
            + " |"
        )
    return "\n".join(lines)


def _brief_sources(sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "ref": str(s.get("source_ref") or ""),
            "id": str(s.get("id") or ""),
            "title": str(s.get("title") or ""),
            "channel": str(s.get("channel") or ""),
            "date": str(s.get("date") or ""),
            "source_type": str(s.get("source_type") or ""),
            "url": str(s.get("url") or ""),
        }
        for s in sources
    ]


def _build_frontmatter(
    *,
    title: str,
    date_str: str,
    mode: str,
    mode_label: str,
    focus_topic: str,
    output_language: str,
    strategy: str,
    source_count: int,
    invalid_citations_stripped: int,
    sources: list[dict[str, Any]],
    usage: TokenUsage | None = None,
) -> str:
    lines = [
        "---",
        f"title: {yaml_quote(title)}",
        f"source_type: {yaml_quote('meta_summary')}",
        f"date: {yaml_quote(date_str)}",
        f"mode: {yaml_quote(mode)}",
        f"mode_label: {yaml_quote(mode_label)}",
        f"focus_topic: {yaml_quote(focus_topic)}",
        f"output_language: {yaml_quote(output_language)}",
        f"strategy: {yaml_quote(strategy)}",
        f"source_count: {int(source_count)}",
        f"invalid_citations_stripped: {int(invalid_citations_stripped)}",
    ]
    if usage is not None:
        # Actual provider-reported usage (never estimated); see summarizer.
        lines.extend([
            f"ai_provider: {yaml_quote(usage.provider)}",
            f"ai_model: {yaml_quote(usage.model)}",
            f"input_tokens: {int(usage.input_tokens)}",
            f"output_tokens: {int(usage.output_tokens)}",
            f"total_tokens: {int(usage.total_tokens)}",
            f"ai_calls: {int(usage.calls)}",
        ])
        if usage.partial:
            lines.append("usage_partial: true")
    lines.append("sources:")
    for source in sources:
        brief = {
            "ref": str(source.get("source_ref") or ""),
            "id": str(source.get("id") or ""),
            "title": str(source.get("title") or ""),
            "channel": str(source.get("channel") or ""),
            "date": str(source.get("date") or ""),
            "source_type": str(source.get("source_type") or ""),
            "url": str(source.get("url") or ""),
        }
        lines.append(f"  - ref: {yaml_quote(brief['ref'])}")
        for key in ("id", "title", "channel", "date", "source_type", "url"):
            lines.append(f"    {key}: {yaml_quote(brief[key])}")
    lines.append("---")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def generate_meta_summary(
    config: dict[str, Any],
    item_ids: list[str],
    *,
    mode: str = "master_guide",
    focus_topic: str = "",
    output_language: str = "auto",
    custom_instructions: str = "",
    title: str = "",
    provider_config: Any = None,
    cancel_event: Any = None,
    progress_cb: Callable[..., Any] | None = None,
    log_cb: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    mode_key = str(mode or "").strip()
    if mode_key not in META_MODES:
        raise MetaSummaryError(META_INVALID_MODE, f"Unknown meta-summary mode: {mode_key}")
    mode_spec = META_MODES[mode_key]
    cfg: dict[str, Any] = dict(config or {})

    preflight = inspect_meta_sources(cfg, item_ids)
    if int(preflight.get("usable_count") or 0) == 0:
        raise MetaSummaryError(META_NO_USABLE_CONTENT, "No usable source content remains after preflight.")
    sources: list[dict[str, Any]] = list(preflight["sources"])
    total = len(sources)
    strategy = str(preflight.get("strategy") or "direct")

    requested_lang = str(output_language or "auto").strip().lower()
    if requested_lang in {"", "auto"}:
        resolved_lang = str(preflight.get("recommended_output_language") or "en")
    elif requested_lang.startswith("id") or requested_lang.startswith("indonesian"):
        resolved_lang = "id"
    elif requested_lang.startswith("en") or requested_lang.startswith("english"):
        resolved_lang = "en"
    else:
        resolved_lang = str(preflight.get("recommended_output_language") or "en")
    if resolved_lang not in {"id", "en"}:
        resolved_lang = "en"

    focus = str(focus_topic or "").strip()
    title_text = str(title or "").strip()
    if not title_text:
        if focus:
            title_text = focus
        elif sources:
            title_text = f"Meta Summary: {sources[0].get('title', '')}".strip()
        else:
            title_text = "Meta Summary"

    resolved_provider = provider_config
    if resolved_provider is None:
        try:
            resolved_provider = _resolve_resolve_func()(cfg)
        except MetaSummaryError:
            raise
        except Exception as exc:
            if isinstance(exc, ProviderCancelled) or exc.__class__.__name__ == "ProviderCancelled":
                raise MetaSummaryError(META_CANCELLED, "Meta-summary generation was cancelled.") from None
            raise MetaSummaryError(META_PROVIDER_ERROR, _scrub_secret(str(exc) or "Provider configuration failed.")) from None

    _emit_progress(progress_cb, stage="preparing", progress=0.0, active_index=0, total=total, current_title="")
    _log(log_cb, f"Preparing meta-summary ({mode_key}, {strategy}) from {total} sources.")
    _check_cancelled(cancel_event)

    synthesis_system = _build_synthesis_system_prompt(mode_key, focus, resolved_lang, str(custom_instructions or ""), total)
    raw_synthesis: str

    # Every provider call in this meta-summary goes through chat_completion, so
    # one accumulator captures direct/map-reduce usage (and any retries).
    usage_acc = ai_providers.UsageAccumulator(
        provider=str(getattr(resolved_provider, "kind", "") or ""),
        model=str(getattr(resolved_provider, "model", "") or ""),
    )
    usage_token = ai_providers.begin_token_usage(usage_acc)
    try:
        if strategy == "direct":
            _emit_progress(
                progress_cb, stage="synthesizing", progress=0.5,
                active_index=total, total=total,
                current_title=str(sources[-1].get("title", "")) if sources else "",
            )
            _check_cancelled(cancel_event)
            user_text = (
                f"Synthesize the following {total} sources into one {mode_spec['label']} document.\n\n"
                + _format_source_packages(sources)
            )
            raw_synthesis = _chat_or_raise(resolved_provider, synthesis_system, user_text, cancel_event=cancel_event)
            _check_cancelled(cancel_event)
        else:
            map_system = _build_map_system_prompt(focus, resolved_lang)
            char_limit = int(preflight.get("char_limit") or 30000)
            # M2.3: size meta map chunks for the concrete resolved model
            # (saved-preset override / catalog recommended / ceiling cap).
            # The preflight direct-vs-map strategy above is unchanged.
            _meta_saved = active_saved_model(
                cfg,
                getattr(resolved_provider, "profile_id", "") or None,
                getattr(resolved_provider, "model", "") or None,
            )
            _meta_effective = resolve_effective_chunk_limit(
                getattr(resolved_provider, "model", ""),
                getattr(resolved_provider, "kind", ""),
                char_limit,
                preset_chunk_override=(_meta_saved or {}).get("chunk_char_limit"),
            )
            if _meta_effective != char_limit:
                _log(
                    log_cb,
                    f"Model-aware chunking for meta-summary: "
                    f"chunk limit {char_limit} -> {_meta_effective} chars.",
                )
                char_limit = _meta_effective
            briefs: list[str] = []
            for position, source in enumerate(sources, start=1):
                _check_cancelled(cancel_event)
                _emit_progress(
                    progress_cb,
                    stage="analyzing_source",
                    progress=0.05 + 0.65 * (position - 1) / total if total else 0.05,
                    active_index=position,
                    total=total,
                    current_title=str(source.get("title", "")),
                )
                _log(log_cb, f"Analyzing source {position}/{total}: {source.get('title', '')}")
                body = str(source.get("body_text") or "")
                if body and len(body) > char_limit:
                    chunks = chunk_text(body, char_limit) or [body]
                elif body:
                    chunks = [body]
                else:
                    chunks = [""]
                chunk_briefs: list[str] = []
                for chunk in chunks:
                    _check_cancelled(cancel_event)
                    chunk_user = (
                        "Analyze exactly ONE source (one chunk of it). Return only the structured brief.\n\n"
                        + _format_source_package(source, body=chunk)
                    )
                    chunk_brief = _chat_or_raise(resolved_provider, map_system, chunk_user, cancel_event=cancel_event)
                    _check_cancelled(cancel_event)
                    chunk_briefs.append(str(chunk_brief).strip())
                briefs.append("\n\n".join(part for part in chunk_briefs if part))

            _check_cancelled(cancel_event)
            _emit_progress(
                progress_cb, stage="synthesizing", progress=0.75,
                active_index=total, total=total,
                current_title=str(sources[-1].get("title", "")) if sources else "",
            )
            pass2_user = (
                f"Synthesize the following per-source briefs into one {mode_spec['label']} document.\n\n"
                + _format_source_packages(sources, briefs=briefs)
            )
            raw_synthesis = _chat_or_raise(resolved_provider, synthesis_system, pass2_user, cancel_event=cancel_event)
            _check_cancelled(cancel_event)
    finally:
        ai_providers.end_token_usage(usage_token)

    usage = usage_acc.snapshot()

    _emit_progress(progress_cb, stage="finalizing", progress=0.9, active_index=total, total=total, current_title="")
    _check_cancelled(cancel_event)

    cleaned, invalid_stripped = sanitize_citations(str(raw_synthesis or ""), total)
    cleaned = _strip_llm_source_index(cleaned).strip()
    # Drop a duplicated leading H1 identical to our title heading.
    cleaned_lines = cleaned.splitlines()
    if cleaned_lines and cleaned_lines[0].startswith("# ") and cleaned_lines[0][2:].strip().casefold() == title_text.casefold():
        cleaned = "\n".join(cleaned_lines[1:]).strip()
    index_table = _source_index_markdown(sources, resolved_lang)
    final_body = f"{cleaned}\n\n{index_table}\n" if cleaned else f"{index_table}\n"

    date_str = date.today().isoformat()
    frontmatter = _build_frontmatter(
        title=title_text,
        date_str=date_str,
        mode=mode_key,
        mode_label=str(mode_spec["label"]),
        focus_topic=focus,
        output_language=resolved_lang,
        strategy=strategy,
        source_count=total,
        invalid_citations_stripped=int(invalid_stripped),
        sources=sources,
        usage=usage,
    )
    document = f"{frontmatter}# {title_text}\n\n{final_body}"
    if not document.endswith("\n"):
        document += "\n"

    root = library_index._output_root(cfg)
    meta_dir = library_index._assert_inside_output(root / library_index.META_SUMMARIES_DIR_NAME, root)
    _check_cancelled(cancel_event)
    meta_dir.mkdir(parents=True, exist_ok=True)
    meta_dir = library_index._assert_inside_output(meta_dir, root)

    safe_title = sanitize_component(title_text, fallback="Meta Summary")
    base_stem = f"{date_str} - {safe_title} [{mode_spec['file_tag']}]"
    md_path = library_index._assert_inside_output(meta_dir / f"{base_stem}.md", root)
    counter = 2
    while md_path.exists():
        md_path = library_index._assert_inside_output(meta_dir / f"{base_stem} ({counter}).md", root)
        counter += 1

    _check_cancelled(cancel_event)
    atomic_write_text(md_path, document)
    _emit_progress(progress_cb, stage="done", progress=1.0, active_index=total, total=total, current_title=title_text)
    _log(log_cb, f"Meta-summary saved: {md_path.name}")

    meta_id = "meta-" + hashlib.sha1(str(md_path.resolve()).encode("utf-8")).hexdigest()[:16]
    scanned_item: dict[str, Any] | None = None
    try:
        for candidate in library_index.scan_library(cfg)["items"]:
            for summary in candidate.get("summaries", []):
                if summary.get("md_path") and Path(summary["md_path"]).resolve() == md_path.resolve():
                    scanned_item = candidate
                    break
            if scanned_item is not None:
                break
    except Exception:
        scanned_item = None

    public_sources = []
    for source in sources:
        public_sources.append({k: v for k, v in source.items() if k not in {"body", "body_text"}})
    preflight_public = dict(preflight)
    preflight_public["sources"] = public_sources

    return {
        "ok": True,
        "id": meta_id,
        "meta_id": meta_id,
        "item_id": meta_id,
        "title": title_text,
        "mode": mode_key,
        "mode_label": str(mode_spec["label"]),
        "focus_topic": focus,
        "output_language": resolved_lang,
        "strategy": strategy,
        "source_count": total,
        "invalid_citations_stripped": int(invalid_stripped),
        "date": date_str,
        "md_path": str(md_path),
        "path": str(md_path),
        "pdf_path": None,
        "sources": _brief_sources(sources),
        "preflight": preflight_public,
        "item": scanned_item,
        "usage": usage.to_dict() if usage is not None else None,
    }
