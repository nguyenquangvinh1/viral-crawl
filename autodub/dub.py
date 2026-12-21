from __future__ import annotations

from pathlib import Path

import numpy as np

from autodub.utils import read_audio, write_wav

MIX_SR = 44100


def build_voice_track(segments: list[dict], metas: list[dict | None], tts_dir: Path, total: float, max_tempo: float) -> tuple[np.ndarray, list[dict]]:
    track = np.zeros(int((total + 120) * MIX_SR), dtype=np.float32)
    timeline: list[dict] = []
    cursor = 0.0
    for index, (segment, meta) in enumerate(zip(segments, metas)):
        if not meta:
            continue
        slot_end = segments[index + 1]["start"] if index + 1 < len(segments) else max(total, segment["end"])
        available = max(slot_end - segment["start"], 0.25)
        tempo = 1.0
        if meta["duration"] > available * 1.01:
            tempo = min(meta["duration"] / available, max_tempo)
        filters = f"atempo={tempo:.4f}" if tempo > 1.001 else None
        pcm = read_audio(tts_dir / meta["file"], MIX_SR, 1, filters)[:, 0]
        start = max(segment["start"], cursor)
        begin = int(start * MIX_SR)
        if begin + len(pcm) > len(track):
            track = np.concatenate([track, np.zeros(begin + len(pcm) - len(track) + MIX_SR, dtype=np.float32)])
        fade = min(len(pcm) // 4, int(0.01 * MIX_SR))
        if fade:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            pcm[:fade] *= ramp
            pcm[-fade:] *= ramp[::-1]
        track[begin: begin + len(pcm)] += pcm
        end = start + len(pcm) / MIX_SR
        cursor = end + 0.05
        timeline.append({
            "id": segment["id"],
            "start": round(start, 3),
            "end": round(end, 3),
            "text": meta["text"],
            "tempo": round(tempo, 3),
            "words": [
                {"start": round(start + w["start"] / tempo, 3), "end": round(start + w["end"] / tempo, 3), "text": w["text"]}
                for w in meta.get("words", [])
            ],
        })
    length = int(max(total, cursor) * MIX_SR)
    return track[:length], timeline


def _moving_average(values: np.ndarray, width: int) -> np.ndarray:
    width = max(1, width)
    cumsum = np.cumsum(np.concatenate([[0.0], values.astype(np.float64)]))
    head = width // 2
    padded = np.concatenate([np.full(head, cumsum[0]), cumsum, np.full(width - head, cumsum[-1])])
    return ((padded[width:width + len(values)] - padded[:len(values)]) / width).astype(np.float32)


def _active_rms(signal: np.ndarray) -> float:
    if signal.size == 0:
        return 0.0
    mono = np.abs(signal if signal.ndim == 1 else signal.mean(axis=1))
    block = MIX_SR // 10
    usable = len(mono) // block * block
    if usable == 0:
        return float(np.sqrt(np.mean(mono ** 2)))
    blocks = np.sqrt(np.mean(mono[:usable].reshape(-1, block) ** 2, axis=1))
    active = blocks[blocks > max(1e-4, 0.1 * blocks.max())]
    return float(np.sqrt(np.mean(active ** 2))) if active.size else 0.0


def mix(voice: np.ndarray, background: Path | None, out_path: Path, bg_volume: float, duck: float) -> None:
    voice_rms = _active_rms(voice)
    if voice_rms > 0:
        voice = voice * min(0.1 / voice_rms, 4.0)
    out = np.repeat(voice[:, None], 2, axis=1)
    if background is not None and bg_volume > 0:
        bg = read_audio(background, MIX_SR, 2)
        if len(bg) < len(out):
            bg = np.concatenate([bg, np.zeros((len(out) - len(bg), 2), dtype=np.float32)])
        bg = bg[: len(out)]
        bg_rms = _active_rms(bg)
        if bg_rms > 0.05:
            bg = bg * (0.05 / bg_rms)
        envelope = _moving_average(np.abs(voice), int(0.15 * MIX_SR))
        mask = np.clip(envelope / 0.01, 0.0, 1.0)
        mask = _moving_average(mask, int(0.3 * MIX_SR))
        gain = (1.0 - mask * (1.0 - duck)) * bg_volume
        out = out + bg * gain[:, None]
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.98:
        out = out * (0.98 / peak)
    write_wav(out_path, out, MIX_SR)
