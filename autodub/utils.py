from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = os.name == "nt"
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".flv", ".m4v", ".ts", ".wmv"}


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


@lru_cache(maxsize=None)
def binary(name: str) -> str:
    override = os.environ.get(f"AUTODUB_{name.upper()}")
    if override:
        return override
    bundled = ROOT / "tools" / "ffmpeg" / "bin" / (f"{name}.exe" if WINDOWS else name)
    if bundled.exists():
        return str(bundled)
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit(f"Không tìm thấy '{name}'. Chạy {'install.bat' if WINDOWS else './install.sh'} hoặc cài ffmpeg vào PATH.")


def run(cmd: list, cwd: Path | None = None, input_bytes: bytes | None = None) -> bytes:
    result = subprocess.run(
        [str(part) for part in cmd],
        cwd=cwd,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        tail = result.stderr.decode(errors="replace")[-3000:]
        raise RuntimeError(f"Lệnh lỗi ({Path(str(cmd[0])).name}):\n{tail}")
    return result.stdout


def ffmpeg(*args, cwd: Path | None = None, input_bytes: bytes | None = None) -> bytes:
    return run([binary("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, input_bytes=input_bytes)


def probe(path: Path) -> dict:
    raw = run([binary("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    data = json.loads(raw)
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    info = {
        "duration": float(data.get("format", {}).get("duration") or 0.0),
        "has_audio": audio is not None,
        "has_video": video is not None,
        "width": 0,
        "height": 0,
        "fps": 30.0,
    }
    if video:
        width, height = int(video["width"]), int(video["height"])
        rotation = 0
        for side in video.get("side_data_list", []) or []:
            if "rotation" in side:
                rotation = int(side["rotation"])
        rotation = rotation or int(video.get("tags", {}).get("rotate", 0) or 0)
        if abs(rotation) % 180 == 90:
            width, height = height, width
        num, _, den = (video.get("avg_frame_rate") or video.get("r_frame_rate") or "30/1").partition("/")
        try:
            fps = float(num) / float(den or 1)
        except (ValueError, ZeroDivisionError):
            fps = 30.0
        info.update(width=width, height=height, fps=fps if 1 < fps < 241 else 30.0)
        if not info["duration"]:
            info["duration"] = float(video.get("duration") or 0.0)
    return info


def read_audio(path: Path, sr: int, channels: int = 1, filters: str | None = None) -> np.ndarray:
    args = ["-i", str(path), "-vn", "-ac", str(channels), "-ar", str(sr)]
    if filters:
        args += ["-af", filters]
    raw = ffmpeg(*args, "-f", "f32le", "-")
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, channels).copy()


def decode_bytes(data: bytes, sr: int, fmt: str = "mp3") -> np.ndarray:
    raw = ffmpeg("-f", fmt, "-i", "pipe:0", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-", input_bytes=data)
    return np.frombuffer(raw, dtype=np.float32).copy()


def write_wav(path: Path, data: np.ndarray, sr: int) -> None:
    if data.ndim == 1:
        data = data[:, None]
    pcm = (np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as handle:
        handle.setnchannels(pcm.shape[1])
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(pcm.tobytes())
    tmp.replace(path)


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def short_hash(text: str, length: int = 10) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:length]


def slugify(text: str, max_len: int = 60) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|#%&{}$!'`@+=\x00-\x1f]+", " ", text or "")
    cleaned = re.sub(r"\s+", "_", cleaned.strip())
    cleaned = cleaned.strip("._-")[:max_len].rstrip("._-")
    if cleaned.split(".")[0].upper() in WINDOWS_RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned or "video"


def is_url(text: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*://", text, re.I)) or bool(re.match(r"^[a-z]+search\d*:", text))


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"
