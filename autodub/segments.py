from __future__ import annotations

import numpy as np

from autodub.languages import no_space

PUNCT = set(",.!?;:，。！？；：…、")
END_PUNCT = set(".!?。！？…")


def _join(left: str, right: str, lang: str) -> str:
    return f"{left}{right}" if no_space(lang) else f"{left} {right}".strip()


def _make(words: list[dict]) -> dict:
    return {
        "start": words[0]["start"],
        "end": words[-1]["end"],
        "text": "".join(w["word"] for w in words).strip(),
    }


def refine(asr_segments: list[dict], lang: str, max_dur: float = 8.0, soft_dur: float = 3.5, gap_split: float = 0.7) -> list[dict]:
    pieces: list[dict] = []
    for segment in asr_segments:
        words = [w for w in segment.get("words", []) if w["word"].strip()]
        if not words:
            if segment.get("text"):
                pieces.append({"start": segment["start"], "end": segment["end"], "text": segment["text"]})
            continue
        current = [words[0]]
        for prev, word in zip(words, words[1:]):
            duration = prev["end"] - current[0]["start"]
            last_char = prev["word"].strip()[-1:]
            gap = word["start"] - prev["end"]
            if (
                duration >= max_dur
                or gap >= gap_split
                or (last_char in END_PUNCT and duration >= 1.2)
                or (last_char in PUNCT and duration >= soft_dur)
            ):
                pieces.append(_make(current))
                current = [word]
            else:
                current.append(word)
        pieces.append(_make(current))

    merged: list[dict] = []
    for piece in pieces:
        if not piece["text"]:
            continue
        short = piece["end"] - piece["start"] < 0.8 or len(piece["text"]) <= 2
        if (
            merged
            and short
            and piece["start"] - merged[-1]["end"] < 0.4
            and piece["end"] - merged[-1]["start"] <= max_dur
        ):
            merged[-1]["end"] = piece["end"]
            merged[-1]["text"] = _join(merged[-1]["text"], piece["text"], lang)
        else:
            merged.append(dict(piece))
    for index, piece in enumerate(merged):
        piece["id"] = index
        piece["start"] = round(piece["start"], 3)
        piece["end"] = round(piece["end"], 3)
    return merged


def median_f0(samples: np.ndarray, sr: int) -> float | None:
    frame = int(0.04 * sr)
    hop = int(0.01 * sr)
    if len(samples) < frame * 3:
        return None
    count = 1 + (len(samples) - frame) // hop
    index = np.arange(frame)[None, :] + hop * np.arange(count)[:, None]
    frames = samples[index]
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    keep = rms > max(1e-3, 0.25 * np.percentile(rms, 95))
    frames = frames[keep]
    if len(frames) < 5:
        return None
    frames = (frames - frames.mean(axis=1, keepdims=True)) * np.hanning(frame)
    nfft = 1 << (2 * frame - 1).bit_length()
    spectrum = np.fft.rfft(frames, nfft)
    corr = np.fft.irfft(np.abs(spectrum) ** 2, nfft)[:, :frame]
    corr = corr / (corr[:, :1] + 1e-9)
    low, high = int(sr / 400), int(sr / 60)
    window = corr[:, low:high]
    lags = []
    for row in window:
        best = row.max()
        if best < 0.3:
            continue
        position = int(np.argmax(row >= 0.85 * best))
        while position + 1 < len(row) and row[position + 1] > row[position]:
            position += 1
        lags.append(low + position)
    if len(lags) < 5:
        return None
    return float(np.median(sr / np.asarray(lags)))


def _two_means(values: np.ndarray, weights: np.ndarray) -> tuple[float, float, float]:
    low, high = float(values.min()), float(values.max())
    for _ in range(30):
        boundary = (low + high) / 2
        lower = values < boundary
        if lower.all() or not lower.any():
            break
        low = float(np.average(values[lower], weights=weights[lower]))
        high = float(np.average(values[~lower], weights=weights[~lower]))
    share = float(weights[values < (low + high) / 2].sum() / weights.sum())
    return low, high, share


def assign_genders(segments: list[dict], vocals: np.ndarray, sr: int, threshold: float = 165.0) -> None:
    for segment in segments:
        chunk = vocals[int(segment["start"] * sr): int(segment["end"] * sr)]
        f0 = median_f0(chunk, sr)
        segment["f0"] = round(f0, 1) if f0 else None

    reliable = [s for s in segments if s["f0"] and s["end"] - s["start"] >= 1.0]
    boundary, low_gender, high_gender = np.log(threshold), "Male", "Female"
    if len(reliable) >= 2:
        values = np.log([s["f0"] for s in reliable])
        weights = np.asarray([s["end"] - s["start"] for s in reliable])
        low, high, share = _two_means(values, weights)
        if high - low >= np.log(1.3) and 0.1 <= share <= 0.9:
            boundary = (low + high) / 2
            low_gender = "Male" if np.exp(low) < threshold + 25 else "Female"
            high_gender = "Female" if np.exp(high) >= threshold - 15 else "Male"
    for segment in segments:
        if segment["f0"] and segment["end"] - segment["start"] >= 1.0:
            segment["gender"] = high_gender if np.log(segment["f0"]) >= boundary else low_gender
        else:
            segment["gender"] = None

    for index, segment in enumerate(segments):
        if segment["gender"]:
            continue
        best, best_gap = None, 1.5
        for j in (index - 1, index + 1):
            if 0 <= j < len(segments) and segments[j]["gender"]:
                gap = segment["start"] - segments[j]["end"] if j < index else segments[j]["start"] - segment["end"]
                if gap < best_gap:
                    best, best_gap = segments[j]["gender"], gap
        if best is None and segment["f0"]:
            best = high_gender if np.log(segment["f0"]) >= boundary else low_gender
        segment["gender"] = best
    known = [s["gender"] for s in segments if s["gender"]]
    majority = max(set(known), key=known.count) if known else "Female"
    for segment in segments:
        segment["gender"] = segment["gender"] or majority
