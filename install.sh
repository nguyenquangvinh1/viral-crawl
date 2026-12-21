#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"
PYTHON="${PYTHON:-python3}"

"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || { echo "Cần Python 3.11 trở lên"; exit 1; }
[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip

if command -v nvidia-smi >/dev/null 2>&1; then
  echo "==> Cài PyTorch (GPU NVIDIA)"
  .venv/bin/pip install -q torch torchaudio
else
  echo "==> Cài PyTorch (CPU)"
  .venv/bin/pip install -q torch torchaudio --index-url https://download.pytorch.org/whl/cpu
fi
echo "==> Cài thư viện"
.venv/bin/pip install -q -r requirements.txt

if [ ! -x tools/ffmpeg/bin/ffmpeg ]; then
  if command -v ffmpeg >/dev/null 2>&1 && ffmpeg -hide_banner -filters 2>/dev/null | grep -q ' ass '; then
    echo "==> Dùng ffmpeg có sẵn: $(command -v ffmpeg)"
  else
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64) asset="ffmpeg-master-latest-linux64-gpl.tar.xz" ;;
      Linux-aarch64) asset="ffmpeg-master-latest-linuxarm64-gpl.tar.xz" ;;
      *) echo "Hãy tự cài ffmpeg (macOS: brew install ffmpeg) rồi chạy lại"; exit 1 ;;
    esac
    echo "==> Tải ffmpeg ($asset)"
    mkdir -p tools/ffmpeg
    curl -fL --retry 3 -o tools/ffmpeg.tar.xz "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/$asset"
    tar -xf tools/ffmpeg.tar.xz -C tools/ffmpeg --strip-components=1
    rm -f tools/ffmpeg.tar.xz
  fi
fi

chmod +x autodub.sh
./autodub.sh doctor
echo
echo "Xong. Ví dụ: ./autodub.sh run \"https://www.youtube.com/shorts/xxxx\" --to vi"
