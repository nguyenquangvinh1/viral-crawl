# Chạy autodub trên Windows (qua WSL2)

autodub dùng script bash và công cụ Linux, nên trên Windows sẽ chạy bên trong **WSL2**, tức một Ubuntu thật chạy trong Windows. Code không cần sửa gì.

Yêu cầu: Windows 10 bản 2004 (build 19041) trở lên hoặc Windows 11, bật ảo hoá (Virtualization) trong BIOS, trống khoảng 10 GB ổ C, nên có từ 8 GB RAM trở lên.

## 1. Cài WSL2 + Ubuntu 24.04 (làm 1 lần)

Mở **PowerShell bằng quyền Administrator** rồi chạy:

```powershell
wsl --install -d Ubuntu-24.04
```

Khởi động lại máy. Mở **Ubuntu 24.04** từ menu Start, đặt username và password Linux (gõ mật khẩu sẽ không hiện ký tự, cứ gõ rồi Enter).

Kiểm tra trong PowerShell: `wsl -l -v` phải thấy `Ubuntu-24.04` với VERSION là `2`.

> Dùng đúng Ubuntu **24.04**: bản này có Python 3.12. Ubuntu 22.04 chỉ có Python 3.10 nên `install.sh` sẽ báo lỗi.

## 2. Cài gói hệ thống (trong cửa sổ Ubuntu)

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git python3 python3-venv python3-pip curl xz-utils fonts-noto-core fonts-noto-cjk
```

## 3. Clone và cài autodub

```bash
cd ~
git clone https://github.com/nguyenquangvinh1/viral-crawl.git
cd viral-crawl
chmod +x install.sh autodub.sh
./install.sh
./autodub.sh doctor
```

- Clone bằng `git` **trong Ubuntu**, vào thư mục `~`. Không clone vào `/mnt/c/...`, vì ở đó chạy chậm hơn rất nhiều.
- `install.sh` tải khoảng 2–2.5 GB (PyTorch, thư viện, ffmpeg).
- Lần chạy đầu tiên còn tự tải model Whisper và Demucs, khoảng 0.5–2 GB.

## 4. Chạy

```bash
cd ~/viral-crawl

# link video
./autodub.sh run "https://www.youtube.com/shorts/xxxx" --to vi

# video có sẵn trên ổ C của Windows (ổ C nằm ở /mnt/c)
./autodub.sh run "/mnt/c/Users/<TenWindows>/Videos/abc.mp4" --to vi,en

# danh sách link
./autodub.sh run -i links.txt --to vi
```

Xem thêm lệnh trong `README.md` hoặc `./autodub.sh run --help`.

## 5. Lấy video kết quả

- Video nằm trong `~/viral-crawl/output/`. Trong Ubuntu gõ `explorer.exe output` để mở bằng File Explorer.
- Hoặc dán vào thanh địa chỉ File Explorer: `\\wsl.localhost\Ubuntu-24.04\home\<user-linux>\viral-crawl\output` (Windows 10 cũ dùng `\\wsl$\...`).
- Hoặc chép ra ổ C: `cp output/*.mp4 /mnt/c/Users/<TenWindows>/Videos/`

## 6. API key (không bắt buộc)

Không có key thì tool dùng Google web + Edge TTS miễn phí (hay bị giới hạn). Để đặt key, thêm vào `~/.profile`:

```bash
nano ~/.profile
# thêm vào cuối file, ví dụ:
export LLM_API_KEY=sk-...
export LLM_BASE_URL=https://api.deepseek.com
# Ctrl+O, Enter để lưu; Ctrl+X để thoát
source ~/.profile
./autodub.sh doctor     # kiểm tra key đã nhận chưa
```

## 7. Dùng GPU NVIDIA (không bắt buộc)

1. Cài driver NVIDIA **bản cho Windows** (Game Ready hoặc Studio). **Không** cài driver bên trong Ubuntu.
2. Trong Ubuntu chạy `nvidia-smi`. Thấy tên card là được.
3. Chạy `./install.sh` sau bước 2 để nó cài PyTorch bản GPU. Nếu trước đó đã cài bản CPU thì cài lại: `rm -rf .venv && ./install.sh`
4. Nếu bước nhận dạng lời trên GPU báo lỗi thiếu thư viện CUDA, thêm `--device cpu`.

## 8. Cookies (Douyin, TikTok, Instagram…)

Trong WSL, `--cookies-from-browser chrome` **không** đọc được Chrome của Windows. Làm thế này:

1. Cài extension xuất cookies dạng `cookies.txt` trên Chrome hoặc Edge, đăng nhập trang web rồi xuất file.
2. Chạy với `--cookies "/mnt/c/Users/<TenWindows>/Downloads/cookies.txt"`

## 9. Tăng RAM/CPU cho WSL (nếu bị chậm hoặc bị tắt giữa chừng)

Mặc định WSL dùng tối đa 50% RAM của máy. Tạo file `C:\Users\<TenWindows>\.wslconfig`:

```ini
[wsl2]
memory=8GB
processors=4
```

Rồi chạy `wsl --shutdown` trong PowerShell và mở lại Ubuntu.

## 10. Tự chạy định kỳ (lệnh follow)

WSL không chạy cron khi đã tắt, nên dùng **Task Scheduler** của Windows:

- Program: `wsl.exe`
- Arguments:

```
-d Ubuntu-24.04 -- bash -lc "cd ~/viral-crawl && ./autodub.sh follow 'https://www.youtube.com/@kenh' --to vi >> follow.log 2>&1"
```

## 11. Cập nhật

```bash
cd ~/viral-crawl
git pull
.venv/bin/pip install -U yt-dlp    # nên làm thường xuyên khi tải YouTube lỗi
```

## 12. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `/usr/bin/env: 'bash\r': No such file or directory` | File bị đổi sang xuống dòng kiểu Windows vì clone bằng Git for Windows. Clone lại bằng `git` trong Ubuntu, hoặc chạy `sed -i 's/\r$//' *.sh` |
| `Permission denied` khi chạy `./install.sh` | `chmod +x install.sh autodub.sh` |
| `Cần Python 3.11 trở lên` | Đang dùng Ubuntu cũ. Cài lại bằng `wsl --install -d Ubuntu-24.04` |
| `WslRegisterDistribution failed` / lỗi ảo hoá | Bật Virtualization (Intel VT-x / AMD-V) trong BIOS và bật tính năng *Virtual Machine Platform* trong Windows Features |
| Tải video lỗi | `.venv/bin/pip install -U yt-dlp`, thêm `--cookies` nếu trang cần đăng nhập |
| Dịch báo 429 / quota | Google miễn phí bị chặn tạm thời: đợi rồi chạy lại, hoặc đặt API key (mục 6) |
| TTS lỗi mạng giữa chừng | Chạy lại đúng lệnh cũ, tool làm tiếp từ chỗ dừng |
| Chạy rất chậm | Để project trong `~` (không để ở `/mnt/c`), thêm `--no-separate`, tăng RAM/CPU (mục 9) |
| `Killed` giữa chừng | Hết RAM: tăng `memory` trong `.wslconfig` (mục 9) hoặc dùng `--asr-model small` |
| Phụ đề tiếng Trung/Nhật/Hàn hiện ô vuông | `sudo apt install -y fonts-noto-cjk` |
