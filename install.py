from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
VENV = ROOT / ".venv"
VENV_PY = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
FFMPEG_DIR = ROOT / "tools" / "ffmpeg"
FFMPEG_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-{}-gpl.{}"
TORCH_INDEX = "https://download.pytorch.org/whl/{}"

def say(message: str) -> None:
    print(f"==> {message}", flush=True)

def pip(*args: str) -> bool:
    return subprocess.call([str(VENV_PY), "-m", "pip", *args]) == 0

def check_python() -> None:
    if sys.version_info < (3, 11):
        raise SystemExit(f"Cần Python 3.11 trở lên (đang dùng {platform.python_version()})")
    if sys.maxsize <= 2**32:
        raise SystemExit("Cần Python bản 64-bit")

def make_venv() -> None:
    if VENV_PY.exists():
        return
    say("Tạo môi trường .venv")
    venv.EnvBuilder(with_pip=True).create(VENV)

def cuda_version() -> tuple[int, int] | None:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        output = subprocess.run([smi], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", output)
    return (int(match.group(1)), int(match.group(2))) if match else None

def torch_index(cuda: tuple[int, int] | None) -> str | None:
    if sys.platform == "darwin":
        return None
    if not cuda:
        return TORCH_INDEX.format("cpu")
    if not WINDOWS:
        return None
    if cuda >= (12, 8):
        return TORCH_INDEX.format("cu128")
    if cuda >= (12, 6):
        return TORCH_INDEX.format("cu126")
    say(f"Driver NVIDIA chỉ hỗ trợ CUDA {cuda[0]}.{cuda[1]} (cần 12.6+): dùng PyTorch CPU")
    return TORCH_INDEX.format("cpu")

def install_torch() -> None:
    cuda = cuda_version()
    index = torch_index(cuda)
    label = "CPU" if index and index.endswith("/cpu") else "GPU NVIDIA" if cuda else "mặc định"
    say(f"Cài PyTorch ({label})")
    args = ["install", "torch", "torchaudio"] + (["--index-url", index] if index else [])
    if pip(*args):
        return
    if index and not index.endswith("/cpu"):
        say("Cài bản GPU lỗi, chuyển sang bản CPU")
        if pip("install", "torch", "torchaudio", "--index-url", TORCH_INDEX.format("cpu")):
            return
    raise SystemExit("Cài PyTorch lỗi")

def ffmpeg_asset() -> tuple[str, str] | None:
    machine = platform.machine().lower()
    if WINDOWS:
        return ("winarm64" if machine in {"arm64", "aarch64"} else "win64"), "zip"
    if sys.platform.startswith("linux"):
        return ("linuxarm64" if machine in {"arm64", "aarch64"} else "linux64"), "tar.xz"
    return None

def system_ffmpeg_ok() -> bool:
    found = shutil.which("ffmpeg")
    if not found:
        return False
    try:
        filters = subprocess.run([found, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(re.search(r"^\s*\S+\s+ass\s", filters, re.M))

def download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as response, open(dest, "wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done, step = 0, 0.1
        while chunk := response.read(1 << 20):
            handle.write(chunk)
            done += len(chunk)
            if total and done / total >= step:
                print(f"    {done / total:.0%}", flush=True)
                step += 0.1

def extract_bin(archive: Path, target: Path) -> None:
    bin_dir = target / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                parts = member.filename.split("/")
                if len(parts) == 3 and parts[1] == "bin" and parts[2]:
                    with bundle.open(member) as source, open(bin_dir / parts[2], "wb") as handle:
                        shutil.copyfileobj(source, handle)
        return
    with tarfile.open(archive) as bundle:
        for member in bundle.getmembers():
            parts = member.name.split("/")
            if len(parts) == 3 and parts[1] == "bin" and member.isfile():
                source = bundle.extractfile(member)
                if source is None:
                    continue
                path = bin_dir / parts[2]
                with source, open(path, "wb") as handle:
                    shutil.copyfileobj(source, handle)
                path.chmod(0o755)

def install_ffmpeg(target: Path = FFMPEG_DIR, asset: tuple[str, str] | None = None) -> None:
    exe = target / "bin" / ("ffmpeg.exe" if WINDOWS else "ffmpeg")
    if exe.exists():
        return
    asset = asset or ffmpeg_asset()
    if asset is None:
        if system_ffmpeg_ok():
            say(f"Dùng ffmpeg có sẵn: {shutil.which('ffmpeg')}")
            return
        raise SystemExit("Hãy tự cài ffmpeg (macOS: brew install ffmpeg) rồi chạy lại")
    url = FFMPEG_URL.format(*asset)
    archive = target.parent / url.rsplit("/", 1)[1]
    archive.parent.mkdir(parents=True, exist_ok=True)
    say(f"Tải ffmpeg ({archive.name})")
    try:
        download(url, archive)
        extract_bin(archive, target)
    finally:
        archive.unlink(missing_ok=True)

def main() -> int:
    check_python()
    os.chdir(ROOT)
    make_venv()
    pip("install", "-q", "--upgrade", "pip")
    install_torch()
    say("Cài thư viện")
    if not pip("install", "-r", "requirements.txt"):
        raise SystemExit("Cài thư viện lỗi")
    install_ffmpeg()
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1")
    code = subprocess.call([str(VENV_PY), "-m", "autodub", "doctor"], env=env)
    runner = "autodub.bat" if WINDOWS else "./autodub.sh"
    print()
    print(f'Xong. Ví dụ: {runner} run "https://www.youtube.com/shorts/xxxx" --to vi')
    return code

if __name__ == "__main__":
    raise SystemExit(main())
