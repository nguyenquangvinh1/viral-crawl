from __future__ import annotations

import re
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from autodub.utils import WINDOWS, binary, ffmpeg, log


@lru_cache(maxsize=None)
def nvenc_available() -> bool:
    try:
        ffmpeg("-f", "lavfi", "-i", "color=black:s=256x256:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-")
        return True
    except RuntimeError:
        return False


def encoder_args(cfg) -> list[str]:
    use_nvenc = cfg.encoder == "nvenc" or (cfg.encoder == "auto" and nvenc_available())
    if use_nvenc:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(cfg.crf + 3), "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf)]


def _cover_filters(source: str, rects: list[list[int]], mode: str) -> tuple[list[str], str]:
    graph: list[str] = []
    current = source
    for i, (x, y, w, h) in enumerate(rects):
        if mode == "box":
            graph.append(f"{current}drawbox=x={x}:y={y}:w={w}:h={h}:color=black@0.88:t=fill[c{i}]")
        else:
            radius = max(2, min(24, h // 4, w // 4))
            chroma = max(1, min(radius, h // 8, w // 8))
            graph.append(
                f"{current}split=2[b{i}][t{i}];"
                f"[t{i}]crop={w}:{h}:{x}:{y},boxblur=luma_radius={radius}:luma_power=3:"
                f"chroma_radius={chroma}:chroma_power=3[z{i}];[b{i}][z{i}]overlay={x}:{y}[c{i}]"
            )
        current = f"[c{i}]"
    return graph, current


def _filter_path(value: str) -> str:
    if WINDOWS:
        value = value.replace("\\", "/")
    value = re.sub(r"([:'\\])", r"\\\1", value)
    return re.sub(r"([\\'\[\],;])", r"\\\1", value)

def _logo_position(position: str, margin: int) -> str:
    return {
        "tl": f"{margin}:{margin}",
        "tr": f"main_w-overlay_w-{margin}:{margin}",
        "bl": f"{margin}:main_h-overlay_h-{margin}",
        "br": f"main_w-overlay_w-{margin}:main_h-overlay_h-{margin}",
    }.get(position, f"main_w-overlay_w-{margin}:{margin}")


def render(video: Path, audio: Path, out: Path, info: dict, cfg, rects: list[list[int]], ass_file: str | None,
           cwd: Path, fonts_dir: str | None, pad_seconds: float, soft_srt: Path | None = None) -> None:
    width, height = info["width"], info["height"]
    graph, current = _cover_filters("[0:v]", rects, cfg.cover_mode)
    chain: list[str] = []
    if cfg.flip:
        chain.append("hflip")
    if cfg.zoom and cfg.zoom > 1.0:
        chain += [f"scale=trunc(iw*{cfg.zoom}/2)*2:trunc(ih*{cfg.zoom}/2)*2", f"crop={width}:{height}"]
    if cfg.brightness or cfg.contrast != 1.0 or cfg.saturation != 1.0:
        chain.append(f"eq=brightness={cfg.brightness}:contrast={cfg.contrast}:saturation={cfg.saturation}")
    if cfg.hue:
        chain.append(f"hue=h={cfg.hue}")
    if pad_seconds > 0.05:
        chain.append(f"tpad=stop_mode=clone:stop_duration={pad_seconds:.2f}")
    if ass_file:
        fonts = f":fontsdir={_filter_path(fonts_dir)}" if fonts_dir else ""
        chain.append(f"ass=filename={_filter_path(ass_file)}{fonts}")
    graph.append(f"{current}{','.join(chain) or 'null'}[v]")
    current = "[v]"
    inputs = ["-i", str(Path(video).resolve()), "-i", str(Path(audio).resolve())]
    if cfg.logo:
        inputs += ["-i", str(Path(cfg.logo).expanduser().resolve())]
        logo_w = max(16, int(width * cfg.logo_size)) // 2 * 2
        margin = int(min(width, height) * 0.03)
        graph.append(
            f"[2:v]scale={logo_w}:-2,format=rgba,colorchannelmixer=aa={cfg.logo_opacity}[lg];"
            f"{current}[lg]overlay={_logo_position(cfg.logo_pos, margin)}[vl]"
        )
        current = "[vl]"
    speed = cfg.speed or 1.0
    video_tail = f"setpts=PTS/{speed}," if speed != 1.0 else ""
    graph.append(f"{current}{video_tail}format=yuv420p[vout]")
    audio_tail = f",atempo={speed}" if speed != 1.0 else ""
    graph.append(f"[1:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000{audio_tail}[aout]")
    args = [
        binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-nostats", "-progress", "pipe:1",
        *inputs,
    ]
    if soft_srt:
        args += ["-i", str(soft_srt)]
    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]"]
    if soft_srt:
        args += ["-map", f"{len(inputs) // 2}:s", "-c:s", "mov_text"]
    args += [*encoder_args(cfg), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    out.parent.mkdir(parents=True, exist_ok=True)
    total = (info["duration"] + pad_seconds) / speed
    started = time.time()
    process = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, encoding="utf-8", errors="replace")
    next_report = 0.25
    assert process.stdout is not None
    for line in process.stdout:
        if line.startswith("out_time_us=") and total > 0:
            try:
                done = int(line.split("=", 1)[1]) / 1e6 / total
            except ValueError:
                continue
            if done >= next_report:
                log(f"  render {min(done, 1.0):.0%}")
                next_report += 0.25
    stderr = process.stderr.read() if process.stderr else ""
    if process.wait() != 0:
        raise RuntimeError(f"Render lỗi:\n{stderr[-3000:]}")
    log(f"  render xong trong {time.time() - started:.0f}s")
