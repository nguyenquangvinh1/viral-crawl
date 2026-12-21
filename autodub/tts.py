from __future__ import annotations

import asyncio
import base64
import math
import os
import random
import re
import statistics
import time
from pathlib import Path

import numpy as np

from autodub import languages
from autodub.utils import decode_bytes, load_json, log, save_json, write_wav

TTS_SR = 24000
ELEVEN_URL = "https://api.elevenlabs.io/v1"
ELEVEN_DEFAULTS = {"Male": "pNInz6obpgDQGcFmaJgB", "Female": "21m00Tcm4TlvDq8ikWAM"}
VOICE_CACHE = Path.home() / ".cache" / "autodub" / "edge_voices.json"
SECONDS_PER_UNIT = {"vi": 0.2285}
RETRY_OVER = 1.15


def edge_voice_list(refresh: bool = False) -> list[dict]:
    cached = load_json(VOICE_CACHE)
    if cached and not refresh and time.time() - cached.get("time", 0) < 7 * 86400:
        return cached["voices"]
    import edge_tts

    voices = asyncio.run(edge_tts.list_voices())
    slim = [{"ShortName": v["ShortName"], "Locale": v["Locale"], "Gender": v["Gender"]} for v in voices]
    save_json(VOICE_CACHE, {"time": time.time(), "voices": slim})
    return slim


def pick_edge_voice(lang: str, gender: str) -> str:
    voices = edge_voice_list()
    names = {v["ShortName"] for v in voices}
    preferred = languages.PREFERRED_VOICES.get((languages.base(lang), gender))
    if preferred in names:
        return preferred
    lang = languages.normalize(lang) or "en"
    locale = languages.EDGE_LOCALE.get(lang) or languages.EDGE_LOCALE.get(languages.base(lang))
    candidates = [v for v in voices if locale and v["Locale"] == locale]
    candidates = candidates or [v for v in voices if v["Locale"].lower().split("-")[0] == languages.base(lang)]
    if not candidates:
        raise SystemExit(f"Edge TTS không có giọng cho ngôn ngữ '{lang}'")
    same = [v for v in candidates if v["Gender"] == gender]
    plain = [v for v in same if "Multilingual" not in v["ShortName"]]
    return (plain or same or candidates)[0]["ShortName"]


def trim_silence(pcm: np.ndarray, words: list[dict], sr: int = TTS_SR) -> tuple[np.ndarray, list[dict]]:
    loud = np.flatnonzero(np.abs(pcm) > 0.012)
    if len(loud) == 0:
        return pcm[:0], []
    pad = int(0.03 * sr)
    start = max(0, loud[0] - pad)
    end = min(len(pcm), loud[-1] + pad)
    shift = start / sr
    limit = (end - start) / sr
    trimmed = [
        {"start": max(0.0, w["start"] - shift), "end": min(limit, max(0.0, w["end"] - shift)), "text": w["text"]}
        for w in words
    ]
    return pcm[start:end], trimmed


async def _edge_once(text: str, voice: str, rate: int) -> tuple[bytes, list[dict]]:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice, rate=f"{rate:+d}%", boundary="WordBoundary")
    audio = bytearray()
    words: list[dict] = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
        elif chunk["type"] == "WordBoundary":
            words.append({
                "start": chunk["offset"] / 1e7,
                "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                "text": chunk["text"],
            })
    if not audio:
        raise RuntimeError("Edge TTS trả về âm thanh rỗng")
    return bytes(audio), words


async def edge_synth(text: str, voice: str, rate: int, attempts: int = 6) -> tuple[np.ndarray, list[dict]]:
    for attempt in range(attempts):
        try:
            audio, words = await _edge_once(text, voice, rate)
            pcm = await asyncio.to_thread(decode_bytes, audio, TTS_SR, "mp3")
            return trim_silence(pcm, words)
        except Exception:
            if attempt == attempts - 1:
                raise
            await asyncio.sleep(min(20.0, 2.0 * 1.7 ** attempt) + random.random())
    raise RuntimeError("unreachable")


def _eleven_key(cfg) -> str:
    key = cfg.elevenlabs_key or os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise SystemExit("Thiếu ElevenLabs API key: đặt ELEVENLABS_API_KEY hoặc --elevenlabs-key")
    return key


def eleven_clone(sample_wav: Path, name: str, cfg) -> str:
    import requests

    with open(sample_wav, "rb") as handle:
        response = requests.post(
            f"{ELEVEN_URL}/voices/add",
            headers={"xi-api-key": _eleven_key(cfg)},
            data={"name": name},
            files={"files": (sample_wav.name, handle, "audio/wav")},
            timeout=120,
        )
    response.raise_for_status()
    return response.json()["voice_id"]


def _eleven_once(text: str, voice_id: str, cfg) -> tuple[np.ndarray, list[dict]]:
    import requests

    response = requests.post(
        f"{ELEVEN_URL}/text-to-speech/{voice_id}/with-timestamps",
        headers={"xi-api-key": _eleven_key(cfg), "Content-Type": "application/json"},
        json={"text": text, "model_id": cfg.elevenlabs_model},
        timeout=120,
    )
    response.raise_for_status()
    data = response.json()
    pcm = decode_bytes(base64.b64decode(data["audio_base64"]), TTS_SR, "mp3")
    words: list[dict] = []
    alignment = data.get("alignment") or {}
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    current = None
    for char, start, end in zip(chars, starts, ends):
        if char.isspace():
            if current:
                words.append(current)
            current = None
        elif current is None:
            current = {"start": start, "end": end, "text": char}
        else:
            current["end"] = end
            current["text"] += char
    if current:
        words.append(current)
    return trim_silence(pcm, words)


async def eleven_synth(text: str, voice_id: str, cfg) -> tuple[np.ndarray, list[dict]]:
    for attempt in range(4):
        try:
            return await asyncio.to_thread(_eleven_once, text, voice_id, cfg)
        except Exception:
            if attempt == 3:
                raise
            await asyncio.sleep(3 * (attempt + 1))
    raise RuntimeError("unreachable")


def _units(text: str, lang: str) -> int:
    if languages.no_space(lang):
        return max(1, len(re.sub(r"[\W_]", "", text)))
    return max(1, len(re.findall(r"\w+", text)))

def _rate_for(duration: float, current: int, avail: float, max_rate: int) -> int:
    base_duration = duration * (1 + current / 100)
    if max_rate <= 0 or base_duration <= avail * 1.03:
        return 0
    return min(max_rate, int(math.ceil((base_duration / avail - 1) * 100)) + 3)

async def _edge_fit(text: str, item: dict, cfg, pace: dict[str, list[float]]) -> tuple[np.ndarray, list[dict], int]:
    lang = item.get("lang") or "en"
    units = _units(text, lang)
    seen = pace.get(item["voice"], [])
    per_unit = statistics.median(seen) if len(seen) >= 3 else SECONDS_PER_UNIT.get(languages.base(lang))
    rate = _rate_for(per_unit * units, 0, item["avail"], cfg.max_rate) if per_unit else 0
    pcm, words = await edge_synth(text, item["voice"], rate)
    duration = len(pcm) / TTS_SR
    if duration > item["avail"] * RETRY_OVER:
        better = _rate_for(duration, rate, item["avail"], cfg.max_rate)
        if better > rate:
            rate = better
            pcm, words = await edge_synth(text, item["voice"], rate)
            duration = len(pcm) / TTS_SR
    if duration > 0:
        pace.setdefault(item["voice"], []).append(duration * (1 + rate / 100) / units)
    return pcm, words, rate

async def _synth_segment(item: dict, cfg, out_dir: Path, semaphore: asyncio.Semaphore, pace: dict[str, list[float]]) -> dict | None:
    text = item["text"].strip()
    if not text:
        return None
    meta_path = out_dir / f"{item['id']:04d}.json"
    wav_path = out_dir / f"{item['id']:04d}.wav"
    signature = {"text": text, "voice": item["voice"], "avail": round(item["avail"], 2), "engine": cfg.tts}
    cached = load_json(meta_path)
    if cached and wav_path.exists() and all(cached.get(k) == v for k, v in signature.items()):
        return cached
    async with semaphore:
        rate = 0
        if cfg.tts == "elevenlabs":
            pcm, words = await eleven_synth(text, item["voice"], cfg)
        else:
            pcm, words, rate = await _edge_fit(text, item, cfg, pace)
    if len(pcm) == 0:
        return None
    write_wav(wav_path, pcm, TTS_SR)
    meta = signature | {"file": wav_path.name, "duration": round(len(pcm) / TTS_SR, 3), "rate": rate, "words": words}
    save_json(meta_path, meta)
    return meta

async def _synth_all(items: list[dict], cfg, out_dir: Path) -> list[dict | None]:
    semaphore = asyncio.Semaphore(max(1, cfg.tts_workers))
    results: list[dict | None] = [None] * len(items)
    failed: list[int] = []
    pace: dict[str, list[float]] = {}
    done = 0

    async def run_one(position: int, lock: asyncio.Semaphore) -> None:
        nonlocal done
        try:
            results[position] = await _synth_segment(items[position], cfg, out_dir, lock, pace)
        except Exception as exc:
            failed.append(position)
            results[position] = None
            items[position]["error"] = str(exc).splitlines()[0][:200]
            return
        done += 1
        if done % 20 == 0 or done == len(items):
            log(f"  giọng đọc {done}/{len(items)}")

    await asyncio.gather(*(run_one(i, semaphore) for i in range(len(items))))
    if failed:
        log(f"  {len(failed)} câu lỗi mạng TTS, thử lại tuần tự...")
        retry, failed[:] = sorted(failed), []
        single = asyncio.Semaphore(1)
        for position in retry:
            await asyncio.sleep(3)
            await run_one(position, single)
    if failed:
        first = items[failed[0]].get("error", "")
        raise RuntimeError(
            f"TTS lỗi {len(failed)}/{len(items)} câu ({first}). Kết quả đã lưu cache — chạy lại đúng lệnh để làm tiếp."
        )
    return results


def synthesize(items: list[dict], cfg, out_dir: Path) -> list[dict | None]:
    out_dir.mkdir(parents=True, exist_ok=True)
    return asyncio.run(_synth_all(items, cfg, out_dir))
