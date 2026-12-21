from __future__ import annotations

import os
from pathlib import Path

from autodub.utils import log, read_audio, write_wav


def separate_vocals(audio_path: Path, vocals_out: Path, background_out: Path, model_name: str = "htdemucs", device: str = "auto") -> None:
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    torch.set_num_threads(os.cpu_count() or 4)
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    log(f"Tách giọng / nhạc nền bằng {model_name} ({device})")
    model = get_model(model_name)
    model.eval()
    sr = model.samplerate
    mix = torch.from_numpy(read_audio(audio_path, sr, 2).T.copy())
    ref = mix.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        sources = apply_model(model, ((mix - mean) / std)[None], device=device, shifts=1, split=True, overlap=0.25, progress=True)[0]
    sources = sources * std + mean
    vocals_index = model.sources.index("vocals")
    vocals = sources[vocals_index]
    background = sources.sum(0) - vocals
    write_wav(vocals_out, vocals.T.numpy(), sr)
    write_wav(background_out, background.T.numpy(), sr)
