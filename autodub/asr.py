from __future__ import annotations

import os

import numpy as np

from autodub.utils import fmt_time, log

PROMPTS = {
    "zh": "以下是普通话的句子，使用简体中文，并加上标点符号。",
}


def _load_model(model_name: str, device: str):
    import ctranslate2
    from faster_whisper import WhisperModel

    if device == "auto":
        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    if device == "cuda":
        try:
            import torch
        except Exception:
            pass
        try:
            return WhisperModel(model_name, device="cuda", compute_type="float16"), "cuda"
        except Exception as exc:
            log(f"Không dùng được GPU cho Whisper ({exc}); chuyển sang CPU")
    return WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4), "cpu"


def transcribe(audio: np.ndarray, model_name: str = "small", language: str | None = None, device: str = "auto") -> dict:
    model, used = _load_model(model_name, device)
    try:
        return _transcribe(model, used, model_name, audio, language)
    except Exception as exc:
        if used != "cuda":
            raise
        log(f"Whisper trên GPU lỗi ({str(exc).splitlines()[0][:160]}); chạy lại bằng CPU")
        model, used = _load_model(model_name, "cpu")
        return _transcribe(model, used, model_name, audio, language)

def _transcribe(model, used: str, model_name: str, audio: np.ndarray, language: str | None) -> dict:
    log(f"Nhận dạng giọng nói: Whisper {model_name} ({used})")
    options = dict(
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    segments, info = model.transcribe(audio, language=language, initial_prompt=PROMPTS.get(language or ""), **options)
    if language is None and info.language in PROMPTS:
        segments, info = model.transcribe(audio, language=info.language, initial_prompt=PROMPTS[info.language], **options)
    log(f"Ngôn ngữ gốc: {info.language} ({info.language_probability:.0%}), dài {fmt_time(info.duration)}")
    result = []
    last_report = 0.0
    for segment in segments:
        words = [
            {"start": round(word.start, 3), "end": round(word.end, 3), "word": word.word}
            for word in (segment.words or [])
        ]
        result.append({"start": round(segment.start, 3), "end": round(segment.end, 3), "text": segment.text.strip(), "words": words})
        if segment.end - last_report >= 30:
            last_report = segment.end
            log(f"  ... {fmt_time(segment.end)} / {fmt_time(info.duration)}")
    return {"language": info.language, "language_probability": info.language_probability, "segments": result}
