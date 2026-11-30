"""Caption parsing and Clean Reader paragraph/chapter merging.

json3 is the primary format; WebVTT is the fallback. Parsed cues are
{start_sec, end_sec, text} records that exporters can render verbatim (.srt)
or merge into readable paragraphs (.md, .txt).
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TAG_RE = re.compile(r"<[^>]*>")
NON_SPEECH_RE = re.compile(
    r"\[(Music|Applause|Laughter|Cheering|Silence|Inaudible|[^\]]{1,25})\]",
    re.IGNORECASE,
)
VTT_TIME_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})\s*-->\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3})"
)
TERMINAL_RE = re.compile(r"[.?!][\"')\]]?$")


@dataclass(frozen=True)
class Cue:
    start_sec: float
    end_sec: float
    text: str


def normalize_text(text: str) -> str:
    """Collapse whitespace without changing word order."""
    return re.sub(r"\s+", " ", text).strip()


def clean_vtt_text(raw: str) -> str:
    """Strip karaoke/style tags, unescape entities, then normalize."""
    text = TAG_RE.sub("", raw)
    text = html.unescape(text).replace("\xa0", " ")
    return normalize_text(text)


def parse_vtt_time(value: str) -> float:
    value = value.replace(",", ".")
    parts = [float(part) for part in value.split(":")]
    if len(parts) == 3:
        hours, minutes, seconds = parts
    elif len(parts) == 2:
        hours, minutes, seconds = 0.0, parts[0], parts[1]
    else:
        return float(parts[0]) if parts else 0.0
    return hours * 3600 + minutes * 60 + seconds


def dedupe_rolling_lines(previous: str, current: str) -> str:
    """Remove the tail of `previous` repeated at the head of `current`."""
    if not previous:
        return current
    if current == previous:
        return ""
    longest = 0
    for size in range(min(len(previous), len(current)), 0, -1):
        if previous.endswith(current[:size]):
            longest = size
            break
    if longest >= 3 and longest < len(current):
        return current[longest:].strip()
    return current


def parse_vtt(content: str) -> list[Cue]:
    """Parse WebVTT with inline-tag cleanup and rolling-line dedup."""
    text = str(content).replace("\r\n", "\n").replace("\r", "\n")
    cues: list[Cue] = []
    previous_text = ""

    for block in re.split(r"\n{2,}", text):
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        head = lines[0].upper()
        if head.startswith("WEBVTT") or head.startswith(("KIND:", "LANGUAGE:", "NOTE")):
            continue

        time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_index is None:
            continue
        match = VTT_TIME_RE.search(lines[time_index])
        if not match:
            continue

        start = parse_vtt_time(match.group("start"))
        end = parse_vtt_time(match.group("end"))
        cleaned = clean_vtt_text(" ".join(lines[time_index + 1 :]))
        if not cleaned:
            continue
        cleaned = dedupe_rolling_lines(previous_text, cleaned)
        previous_text = cleaned
        if cleaned:
            cues.append(Cue(start, end, cleaned))

    return cues


def parse_json3(data: dict[str, Any] | str) -> list[Cue]:
    """Parse json3 events, ignoring window setup and deriving safe end times."""
    if isinstance(data, str):
        data = json.loads(data)
    events = (data or {}).get("events") or []
    cues: list[Cue] = []

    for index, event in enumerate(events):
        if not isinstance(event, dict) or "segs" not in event or not event.get("segs"):
            continue
        pieces = [
            str(seg.get("utf8", ""))
            for seg in event["segs"]
            if isinstance(seg, dict)
        ]
        text = normalize_text("".join(pieces).replace("\n", " "))
        if not text:
            continue

        try:
            start = float(event.get("tStartMs", 0)) / 1000.0
        except (TypeError, ValueError):
            start = 0.0

        if "dDurationMs" in event:
            try:
                duration = float(event["dDurationMs"]) / 1000.0
            except (TypeError, ValueError):
                duration = 2.0
        else:
            duration = 0.0
            for following in events[index + 1 :]:
                if isinstance(following, dict) and "tStartMs" in following:
                    try:
                        next_start = float(following["tStartMs"]) / 1000.0
                    except (TypeError, ValueError):
                        continue
                    if next_start > start:
                        duration = next_start - start
                        break
            if duration <= 0:
                duration = 2.0

        cues.append(Cue(start, start + duration, text))

    return cues


def parse_caption_file(path: str | Path) -> list[Cue]:
    """Dispatch to json3 or vtt by file suffix."""
    path = Path(path)
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        content = handle.read()
    return parse_json3(content) if path.suffix.lower() == ".json3" else parse_vtt(content)


def strip_non_speech(text: str, enabled: bool = True) -> str:
    """Remove bracketed sound annotations when the setting is enabled."""
    if not enabled:
        return normalize_text(text)
    return normalize_text(NON_SPEECH_RE.sub("", text))


def chapter_buckets(chapters: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Build gap-free [start, next_start) windows with full coverage."""
    if not chapters:
        return [{"title": "Transcript", "start_sec": 0.0, "end_sec": float("inf")}]

    ordered = sorted(
        [
            {
                "start_sec": float(ch.get("start_time", ch.get("start_sec", 0)) or 0),
                "title": str(ch.get("title") or f"Chapter {index + 1}"),
            }
            for index, ch in enumerate(chapters)
            if isinstance(ch, dict)
        ],
        key=lambda item: item["start_sec"],
    )
    if not ordered:
        return [{"title": "Transcript", "start_sec": 0.0, "end_sec": float("inf")}]

    buckets: list[dict[str, Any]] = []
    if ordered[0]["start_sec"] > 0:
        buckets.append(
            {
                "title": "Introduction",
                "start_sec": 0.0,
                "end_sec": ordered[0]["start_sec"],
            }
        )
    for index, chapter in enumerate(ordered):
        end = (
            ordered[index + 1]["start_sec"]
            if index + 1 < len(ordered)
            else float("inf")
        )
        buckets.append(
            {
                "title": chapter["title"],
                "start_sec": chapter["start_sec"],
                "end_sec": end,
            }
        )
    return buckets


def build_paragraphs(
    cues: list[Cue],
    chapters: list[dict[str, Any]] | None,
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Group cues into paragraphs inside gap-free chapter windows."""
    settings = config or {}
    pause_sec = float(settings.get("paragraph_pause_sec", 1.5))
    remove_noise = bool(settings.get("strip_non_speech", True))

    cleaned = [
        Cue(cue.start_sec, cue.end_sec, strip_non_speech(cue.text, remove_noise))
        for cue in cues
    ]
    cleaned = [cue for cue in cleaned if cue.text]

    result: list[dict[str, Any]] = []
    for bucket in chapter_buckets(chapters):
        selected = [
            cue
            for cue in cleaned
            if bucket["start_sec"] <= cue.start_sec < bucket["end_sec"]
        ]
        if not selected:
            continue

        groups: list[list[Cue]] = []
        current: list[Cue] = []
        for cue in selected:
            if current:
                accumulated = " ".join(item.text for item in current)
                pause = cue.start_sec - current[-1].end_sec > pause_sec
                terminal_and_long = bool(TERMINAL_RE.search(accumulated)) and len(accumulated) > 280
                hard_cap = len(accumulated) + 1 + len(cue.text) > 550
                if pause or terminal_and_long or hard_cap:
                    groups.append(current)
                    current = []
            current.append(cue)
        if current:
            groups.append(current)

        result.append(
            {
                "title": bucket["title"],
                "start_sec": bucket["start_sec"],
                "paragraphs": [
                    {
                        "start_sec": group[0].start_sec,
                        "text": normalize_text(" ".join(item.text for item in group)),
                    }
                    for group in groups
                ],
            }
        )
    return result


def format_clock(seconds: float, force_hours: bool = False) -> str:
    """MM:SS under an hour, H:MM:SS otherwise."""
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours or force_hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_duration(seconds: float) -> str:
    return format_clock(seconds)


def slugify(text: str) -> str:
    """GitHub-like anchor: punctuation removed, each space becomes '-'."""
    value = str(text).lower().strip()
    value = re.sub(r"[^\w\s-]", "", value)
    return re.sub(r"\s", "-", value)


def jump_url(video_id: str, start_sec: float) -> str:
    return f"https://youtu.be/{video_id}?t={int(start_sec)}"
