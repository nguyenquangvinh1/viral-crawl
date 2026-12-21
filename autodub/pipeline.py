from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np

from autodub import cover, dub, languages, segments as seg_tools, subs, translate, tts
from autodub.render import render
from autodub.utils import ffmpeg, is_url, load_json, log, probe, read_audio, save_json, short_hash, slugify, write_wav

FONT_DIRS = ["/usr/share/fonts", "/usr/local/share/fonts", "/System/Library/Fonts", "/Library/Fonts",
             os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")]


def _job_dir(source: str, cfg) -> Path:
    root = Path(cfg.work).expanduser().resolve()
    if is_url(source):
        return root / f"url-{short_hash(source)}"
    path = Path(source).resolve()
    stat = path.stat()
    return root / f"{slugify(path.stem, 40)}-{short_hash(f'{path}{stat.st_size}{stat.st_mtime}', 6)}"


def _prepare_source(source: str, job_dir: Path, cfg) -> tuple[Path, dict]:
    meta = load_json(job_dir / "job.json", {})
    if is_url(source):
        video = job_dir / meta["video"] if meta.get("video") else None
        if not video or not video.exists() or cfg.force:
            from autodub.download import download_video

            path, info = download_video(source, job_dir, cfg)
            meta = {"source": source, "video": path.name, **info}
            save_json(job_dir / "job.json", meta)
        return job_dir / meta["video"], meta
    path = Path(source).resolve()
    meta = {"source": str(path), "video": str(path), "title": path.stem}
    save_json(job_dir / "job.json", meta)
    return path, meta


def _voices_for(lang: str, segments: list[dict], job_dir: Path, vocals: Path, cfg) -> list[str]:
    if cfg.tts == "elevenlabs":
        if cfg.clone:
            cache = load_json(job_dir / "elevenlabs_clone.json", {})
            if not cache.get("voice_id"):
                sample = job_dir / "clone_sample.wav"
                audio = read_audio(vocals, 44100, 1)[:, 0]
                parts, total = [], 0.0
                for segment in segments:
                    parts.append(audio[int(segment["start"] * 44100): int(segment["end"] * 44100)])
                    total += segment["end"] - segment["start"]
                    if total >= 90:
                        break
                write_wav(sample, np.concatenate(parts) if parts else audio[: 90 * 44100], 44100)
                log("Tạo giọng clone trên ElevenLabs")
                cache = {"voice_id": tts.eleven_clone(sample, f"autodub-{job_dir.name}", cfg)}
                save_json(job_dir / "elevenlabs_clone.json", cache)
            return [cache["voice_id"]] * len(segments)
        male = cfg.voice or cfg.voice_male or tts.ELEVEN_DEFAULTS["Male"]
        female = cfg.voice or cfg.voice_female or tts.ELEVEN_DEFAULTS["Female"]
    else:
        male = cfg.voice or cfg.voice_male or tts.pick_edge_voice(lang, "Male")
        female = cfg.voice or cfg.voice_female or tts.pick_edge_voice(lang, "Female")
    return [female if s.get("gender") == "Female" else male for s in segments]


def _cover_rects(video: Path, job_dir: Path, info: dict, cfg) -> tuple[list[list[int]], list[int] | None]:
    if cfg.cover_box:
        rect = cover.parse_box(cfg.cover_box, info["width"], info["height"])
        return [rect], rect
    if cfg.cover == "none":
        return [], None
    low, _, high = cfg.cover_zone.partition("-")
    zone = (float(low), float(high or 1.0))
    key = f"v3-{zone}"
    cache_path = job_dir / "cover.json"
    cached = load_json(cache_path, {})
    if cached.get("key") != key or cfg.force:
        found = cover.detect(video, job_dir, info["duration"], info["width"], info["height"], zone=zone)
        cached = {"key": key, **found}
        save_json(cache_path, cached)
    return cached["subtitle"], cached.get("main")

def process(source: str, cfg) -> list[Path]:
    started = time.time()
    job_dir = _job_dir(source, cfg)
    job_dir.mkdir(parents=True, exist_ok=True)
    out_dir = Path(cfg.out).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    video, meta = _prepare_source(source, job_dir, cfg)
    info = probe(video)
    if not info["has_audio"] or not info["has_video"]:
        raise RuntimeError("File cần có cả hình và tiếng")
    name = slugify(meta.get("title") or video.stem)
    log(f"Video: {meta.get('title')} ({info['width']}x{info['height']}, {info['duration']:.0f}s)")

    original = job_dir / "audio_original.wav"
    if not original.exists() or cfg.force:
        ffmpeg("-i", str(video), "-vn", "-ac", "2", "-ar", "44100", str(original))

    if cfg.separate:
        vocals, background = job_dir / "vocals.wav", job_dir / "background.wav"
        if not vocals.exists() or not background.exists() or cfg.force:
            from autodub.separate import separate_vocals

            separate_vocals(original, vocals, background, cfg.demucs_model, cfg.device)
    else:
        vocals, background = original, original
    duck = cfg.duck if cfg.duck is not None else (0.5 if cfg.separate else 0.12)

    source_lang = languages.normalize(cfg.source_lang)
    asr_path = job_dir / f"asr-{cfg.asr_model}-{source_lang or 'auto'}-{'sep' if cfg.separate else 'mix'}.json"
    asr = load_json(asr_path)
    if asr is None or cfg.force:
        from autodub.asr import transcribe

        asr = transcribe(read_audio(vocals, 16000, 1)[:, 0], cfg.asr_model, source_lang, cfg.device)
        save_json(asr_path, asr)
    source_lang = asr["language"]

    segments = seg_tools.refine(asr["segments"], source_lang)
    if not segments:
        raise RuntimeError("Không nhận ra lời thoại nào trong video")
    seg_tools.assign_genders(segments, read_audio(vocals, 16000, 1)[:, 0], 16000, cfg.gender_threshold)
    save_json(job_dir / "segments.json", segments)
    subs.write_source_srt(segments, out_dir / f"{name}.{source_lang}.orig.srt")
    genders = [s["gender"] for s in segments]
    log(f"{len(segments)} câu thoại · giọng nam {genders.count('Male')} · giọng nữ {genders.count('Female')}")

    rects, main_rect = _cover_rects(video, job_dir, info, cfg)
    width, height = info["width"], info["height"]
    if cfg.sub_y is not None:
        center_y = int(height * cfg.sub_y)
    elif main_rect and cfg.subs_mode == "burn":
        center_y = main_rect[1] + main_rect[3] // 2
    else:
        center_y = None
    fonts_dir = cfg.fonts_dir or next((d for d in FONT_DIRS if Path(d).exists()), None)

    totals = [s["start"] for s in segments[1:]] + [max(info["duration"], segments[-1]["end"])]
    available = [max(0.25, nxt - s["start"]) for s, nxt in zip(segments, totals)]
    outputs: list[Path] = []
    for lang in [languages.normalize(code) for code in cfg.to.split(",") if code.strip()]:
        lang_dir = job_dir / lang
        texts = [s["text"] for s in segments]
        engine = translate.resolve_engine(cfg)
        engine_tag = f"{engine}{cfg.llm_model}{cfg.llm_prompt}" if engine == "llm" else engine
        key = short_hash("|".join(texts) + f"{engine_tag}{source_lang}", 16)
        cache = load_json(lang_dir / "translated.json", {})
        if cache.get("key") != key or cfg.force:
            lines = translate.translate(texts, [s["end"] - s["start"] for s in segments], source_lang, lang, cfg)
            cache = {"key": key, "source_lang": source_lang, "target": lang,
                     "lines": [{"id": s["id"], "source": s["text"], "text": t} for s, t in zip(segments, lines)]}
            save_json(lang_dir / "translated.json", cache)
        translated = [line["text"] for line in cache["lines"]]

        voices = _voices_for(lang, segments, job_dir, vocals, cfg)
        log(f"Lồng tiếng {languages.name(lang)}: {', '.join(sorted(set(voices)))}")
        items = [
            {"id": s["id"], "text": text, "voice": voice, "avail": avail, "lang": lang}
            for s, text, voice, avail in zip(segments, translated, voices, available)
        ]
        metas = tts.synthesize(items, cfg, lang_dir / "tts")
        voice_track, timeline = dub.build_voice_track(segments, metas, lang_dir / "tts", info["duration"], cfg.max_tempo)
        save_json(lang_dir / "timeline.json", timeline)
        write_wav(lang_dir / "voice.wav", voice_track, dub.MIX_SR)
        dub.mix(voice_track, background if cfg.bg_volume > 0 else None, lang_dir / "mix.wav", cfg.bg_volume, duck)

        events = subs.build_events(timeline, lang, subs.max_chars_for(lang, width, height))
        srt_path = out_dir / f"{name}.{lang}.srt"
        subs.write_srt(events, srt_path)
        ass_file = None
        if cfg.subs != "none" and cfg.subs_mode == "burn":
            subs.write_ass(events, lang_dir / "subs.ass", width, height, cfg.font or languages.font_for(lang),
                           cfg.sub_size, cfg.subs == "karaoke", center_y, cfg.sub_color)
            ass_file = "subs.ass"
        pad = max(0.0, len(voice_track) / dub.MIX_SR - info["duration"])
        out_file = out_dir / f"{name}.{lang}.mp4"
        log(f"Xuất video {out_file.name}")
        render(video, lang_dir / "mix.wav", out_file.resolve(), info, cfg, rects, ass_file, lang_dir, fonts_dir, pad,
               soft_srt=srt_path.resolve() if cfg.subs != "none" and cfg.subs_mode == "soft" else None)
        outputs.append(out_file)
    log(f"Hoàn tất sau {time.time() - started:.0f}s")
    return outputs
