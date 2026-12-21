from __future__ import annotations

import re
from pathlib import Path

from autodub import languages

PUNCT = set(",.!?;:，。！？；：…、")


def _proportional(text: str, start: float, end: float, lang: str) -> list[tuple[str, float, float]]:
    tokens = list(text) if languages.no_space(lang) else re.findall(r"\S+\s*", text)
    tokens = [t for t in tokens if t]
    if not tokens:
        return []
    weights = [max(1, len(t.strip())) for t in tokens]
    total = sum(weights)
    pieces = []
    cursor = start
    for token, weight in zip(tokens, weights):
        step = (end - start) * weight / total
        pieces.append((token, cursor, cursor + step))
        cursor += step
    return pieces


def word_pieces(entry: dict, lang: str) -> list[tuple[str, float, float]]:
    text = entry["text"]
    lower = text.lower()
    found: list[tuple[int, dict]] = []
    cursor = 0
    for word in entry.get("words", []):
        token = word["text"].strip().lower()
        if not token:
            continue
        index = lower.find(token, cursor)
        if index < 0 or index - cursor > 40:
            continue
        found.append((index, word))
        cursor = index + len(token)
    words_total = len([w for w in entry.get("words", []) if w["text"].strip()])
    if not found or len(found) < 0.5 * words_total:
        return _proportional(text, entry["start"], entry["end"], lang)
    pieces = []
    for k, (index, word) in enumerate(found):
        char_start = 0 if k == 0 else index
        char_end = found[k + 1][0] if k + 1 < len(found) else len(text)
        time_end = found[k + 1][1]["start"] if k + 1 < len(found) else max(word["end"], entry["end"])
        pieces.append((text[char_start:char_end], word["start"], max(time_end, word["start"] + 0.05)))
    return pieces


def build_events(timeline: list[dict], lang: str, max_chars: int) -> list[dict]:
    events: list[dict] = []
    for entry in timeline:
        current: list[tuple[str, float, float]] = []
        length = 0
        for piece in word_pieces(entry, lang):
            size = len(piece[0].strip())
            if current and length + size > max_chars:
                events.append({"pieces": current})
                current, length = [], 0
            current.append(piece)
            length += len(piece[0])
            if length >= 0.6 * max_chars and piece[0].strip()[-1:] in PUNCT:
                events.append({"pieces": current})
                current, length = [], 0
        if current:
            events.append({"pieces": current})
    for event in events:
        first, last = event["pieces"][0], event["pieces"][-1]
        event["start"], event["end"] = first[1], last[2]
        event["text"] = "".join(p[0] for p in event["pieces"]).strip()
    events = [e for e in events if e["text"]]
    for index, event in enumerate(events):
        limit = events[index + 1]["start"] if index + 1 < len(events) else event["end"] + 0.5
        event["end"] = max(event["end"], min(event["end"] + 0.35, limit))
    return events


def _ass_time(seconds: float) -> str:
    centis = max(0, int(round(seconds * 100)))
    return f"{centis // 360000}:{centis // 6000 % 60:02d}:{centis // 100 % 60:02d}.{centis % 100:02d}"


def _srt_time(seconds: float) -> str:
    millis = max(0, int(round(seconds * 1000)))
    return f"{millis // 3600000:02d}:{millis // 60000 % 60:02d}:{millis // 1000 % 60:02d},{millis % 1000:03d}"


def _escape(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "（").replace("}", "）").replace("\n", " ")


def write_ass(events: list[dict], path: Path, width: int, height: int, font: str, size_scale: float, karaoke: bool, center_y: int | None, color: str) -> None:
    size = max(18, round(min(width, height) * 0.062 * size_scale))
    vertical = height > width
    margin_v = int(height * (0.14 if vertical else 0.07))
    margin_h = int(width * 0.06)
    primary = color if karaoke else "&H00FFFFFF"
    header = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding\n"
        f"Style: Default,{font},{size},{primary},&H00FFFFFF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(2, size // 14)},{max(1, size // 22)},2,{margin_h},{margin_h},{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    for event in events:
        prefix = f"{{\\an5\\pos({width // 2},{center_y})}}" if center_y else ""
        if karaoke:
            body = "".join(
                f"{{\\kf{max(1, round((p[2] - p[1]) * 100))}}}{_escape(p[0])}" for p in event["pieces"]
            )
        else:
            body = _escape(event["text"])
        lines.append(f"Dialogue: 0,{_ass_time(event['start'])},{_ass_time(event['end'])},Default,,0,0,0,,{prefix}{body}")
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


def write_srt(events: list[dict], path: Path) -> None:
    blocks = [
        f"{i}\n{_srt_time(e['start'])} --> {_srt_time(e['end'])}\n{e['text']}\n"
        for i, e in enumerate(events, 1)
    ]
    path.write_text("\n".join(blocks), encoding="utf-8")


def write_source_srt(segments: list[dict], path: Path) -> None:
    write_srt([{"start": s["start"], "end": s["end"], "text": s["text"]} for s in segments], path)


def max_chars_for(lang: str, width: int, height: int) -> int:
    vertical = height > width
    if languages.base(lang) in languages.WIDE_LANGS or languages.normalize(lang) in languages.WIDE_LANGS:
        return 11 if vertical else 18
    return 26 if vertical else 42
