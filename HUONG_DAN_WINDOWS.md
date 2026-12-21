# Chạy autodub trên Windows

Chạy trực tiếp trên Windows 10/11 bản 64-bit, không cần Ubuntu hay WSL. Nên có từ 8 GB RAM và khoảng 6 GB ổ trống.

> Bản Windows được viết và kiểm tra trên máy Linux (bộ cài, ffmpeg bản Windows, đường dẫn kiểu `C:\`), **chưa chạy thử trên máy Windows thật**. Nếu gặp lỗi, gửi lại nội dung lỗi để sửa.

## 1. Cài phần mềm cần có (làm 1 lần)

1. **Python 3.12 (64-bit)**: tải *Windows installer (64-bit)* ở https://www.python.org/downloads/windows/
   - Ở màn hình cài đầu tiên, **tick ô "Add python.exe to PATH"** rồi bấm *Install Now*.
2. **Git**: tải ở https://git-scm.com/download/win và cứ bấm Next.
3. *(Không bắt buộc)* Có card NVIDIA thì cập nhật driver mới nhất **trước** bước 3.

Nếu máy có `winget`, có thể cài nhanh bằng Command Prompt:

```bat
winget install Python.Python.3.12
winget install Git.Git
```

Không cần tự cài ffmpeg, bộ cài sẽ tự tải.

## 2. Tải project về

Mở **Command Prompt** (bấm Start, gõ `cmd`, Enter):

```bat
cd /d C:\
git clone https://github.com/nguyenquangvinh1/viral-crawl.git
cd viral-crawl
```

Nên đặt ở đường dẫn ngắn như `C:\viral-crawl`. **Không** đặt trong OneDrive, Desktop hay Documents nếu các thư mục đó đang đồng bộ OneDrive: thư mục `.venv` nặng khoảng 2 GB, và đường dẫn dài dễ làm cài thư viện bị lỗi.

## 3. Cài đặt

Bấm đúp **`install.bat`**, hoặc gõ trong cmd:

```bat
install.bat
```

- Bộ cài tự tạo `.venv`, cài PyTorch và các thư viện, rồi tải ffmpeg. Tổng cộng tải khoảng 2–2.5 GB.
- Cuối cùng nó in phần kiểm tra: các dòng thư viện phải là `ok`.
- Lần chạy đầu tiên còn tự tải model Whisper và Demucs, khoảng 0.5–2 GB.

## 4. Chạy

Mở cmd, `cd /d C:\viral-crawl` rồi chạy:

```bat
:: 1 video sang tiếng Việt
autodub.bat run "https://www.youtube.com/shorts/xxxx" --to vi

:: file video trên máy, nhiều ngôn ngữ
autodub.bat run "C:\Users\Ten\Videos\abc.mp4" --to vi,en

:: cả thư mục / danh sách link (mỗi dòng 1 link)
autodub.bat run "D:\video_can_dich" --to vi
autodub.bat run -i links.txt --to vi

:: kênh/playlist: 10 video nhiều view nhất
autodub.bat run "https://www.youtube.com/@kenh/shorts" --max-videos 10 --sort views --to vi

:: tìm theo từ khoá rồi xử lý luôn
autodub.bat find "cooking hacks" --min-views 100000 --run --to vi

:: xem giọng đọc, kiểm tra môi trường, xem mọi tuỳ chọn
autodub.bat voices --lang vi
autodub.bat doctor
autodub.bat run --help
```

- Video kết quả nằm trong thư mục `output`. Gõ `start output` để mở bằng File Explorer.
- Luôn để link và đường dẫn trong **dấu ngoặc kép** `"..."`.
- Nên dùng **Command Prompt (cmd)**. Nếu đang ở PowerShell, gõ `cmd` rồi Enter để chuyển sang; nếu không, link có ký tự `&` sẽ bị cắt.
- Chạy lại đúng lệnh cũ thì tool làm tiếp từ chỗ dừng. Thêm `--force` để làm lại từ đầu.

Các tuỳ chọn khác (phụ đề, logo, che phụ đề gốc, giọng…) xem trong `README.md`.

## 5. API key dịch (nên có)

Không có key thì tool dịch bằng Google web miễn phí, hay bị chặn (lỗi 429). Nên đặt key LLM để dịch ổn định và tự nhiên hơn.

### Dùng dịch vụ LLM chạy trên máy (`http://127.0.0.1:20128/v1`)

Dịch vụ này phải **đang chạy trên chính máy Windows** (`127.0.0.1` nghĩa là máy đang dùng). Chạy trong cmd:

```bat
setx LLM_BASE_URL "http://127.0.0.1:20128/v1"
setx LLM_API_KEY "sk-...key-cua-ban..."
```

**Đóng cmd, mở cmd mới**, chạy `autodub.bat doctor`, phải thấy dòng `Dịch (auto) sẽ dùng : llm`. Sau đó chạy kèm tên model:

```bat
autodub.bat run "https://www.bilibili.com/video/av117682925995616" --to vi --llm-model 44/gpt-6-luna
```

Để khỏi gõ `--llm-model` mỗi lần, ghi `llm_model = "44/gpt-6-luna"` vào `config.toml` (mục 6). Danh sách model: mở `http://127.0.0.1:20128/v1/models` trên trình duyệt.

Thử key có dùng được không (trang `/v1/models` vẫn hiện danh sách dù key sai, nên phải thử dịch một câu):

```bat
curl http://127.0.0.1:20128/v1/chat/completions -H "Authorization: Bearer %LLM_API_KEY%" -H "Content-Type: application/json" -d "{\"model\":\"44/gpt-6-luna\",\"messages\":[{\"role\":\"user\",\"content\":\"hello\"}]}"
```

Trả về câu trả lời là key dùng được; báo `invalid_api_key` là key sai.

### Dịch vụ khác

| Dịch vụ | Cách đặt |
|---|---|
| OpenAI | `setx OPENAI_API_KEY "sk-..."` |
| DeepSeek | `setx LLM_BASE_URL "https://api.deepseek.com"`, `setx LLM_API_KEY "sk-..."`, chạy với `--llm-model deepseek-chat` |
| DeepL (Free 500.000 ký tự/tháng) | `setx DEEPL_API_KEY "...:fx"` |
| ElevenLabs (giọng đọc) | `setx ELEVENLABS_API_KEY "..."`, chạy với `--tts elevenlabs` |

Đổi dịch vụ: xoá biến cũ bằng `reg delete HKCU\Environment /v LLM_BASE_URL /f` (tương tự với `LLM_API_KEY`) rồi mở cmd mới.

**Không** ghi key vào file nào được commit lên Git (repo đang công khai). `config.toml` đã nằm trong `.gitignore`.

## 6. File cấu hình (không bắt buộc)

```bat
copy config.example.toml config.toml
notepad config.toml
autodub.bat --config config.toml run -i links.txt
```

## 7. Card NVIDIA (không bắt buộc)

- Cập nhật driver **trước khi** chạy `install.bat`. Bộ cài thấy card thì tự cài PyTorch bản GPU (driver cần hỗ trợ CUDA 12.6 trở lên).
- Nếu cài driver sau khi đã chạy `install.bat`: xoá `.venv` rồi cài lại:

  ```bat
  rmdir /s /q .venv
  install.bat
  ```

- Nếu nhận dạng giọng trên GPU bị lỗi, tool tự chuyển sang CPU. Muốn ép chạy CPU thì thêm `--device cpu`.

## 8. Cookies (Douyin, TikTok, Instagram…)

Trên Windows, `--cookies-from-browser chrome` thường lỗi vì Chrome mã hoá và khoá file cookie. Thay bằng một trong hai cách:

- Đăng nhập trang đó trên Firefox, rồi dùng `--cookies-from-browser firefox`
- Xuất file `cookies.txt` bằng extension trình duyệt, rồi dùng `--cookies "C:\Users\Ten\Downloads\cookies.txt"`

## 9. Tự chạy định kỳ (lệnh `follow`) bằng Task Scheduler

1. Mở **Task Scheduler** → *Create Basic Task* → đặt tên, chọn lịch chạy (Daily…).
2. Ở bước Action chọn *Start a program*:
   - Program/script: `cmd.exe`
   - Add arguments: `/c C:\viral-crawl\autodub.bat follow "https://www.youtube.com/@kenh" --to vi >> C:\viral-crawl\follow.log 2>&1`
   - Start in: `C:\viral-crawl`

Lệnh `follow` chỉ xử lý video mới, video đã làm được ghi nhớ trong `work\follow_archive.txt`.

## 10. Cập nhật

```bat
cd /d C:\viral-crawl
git pull
.venv\Scripts\python -m pip install -U yt-dlp
```

Nên cập nhật `yt-dlp` mỗi khi tải YouTube, TikTok… bị lỗi.

## 11. Lỗi thường gặp

| Lỗi | Cách xử lý |
|---|---|
| `install.bat` báo *Chua tim thay Python* | Cài Python 64-bit, nhớ tick *Add python.exe to PATH*, rồi mở cmd mới |
| `'git' is not recognized…` | Cài Git rồi mở cmd mới |
| `'autodub.bat' is not recognized…` | Chưa vào thư mục project: `cd /d C:\viral-crawl` |
| `Chua cai dat. Chay install.bat truoc.` | Chạy `install.bat` |
| *Windows protected your PC* khi mở `.bat` | Bấm *More info* → *Run anyway* (hay gặp khi tải ZIP thay vì `git clone`) |
| Cài thư viện lỗi kiểu *path too long* / *No such file* | Đặt project ở `C:\viral-crawl`, xoá `.venv` rồi chạy lại `install.bat` |
| Link bị cắt ở dấu `&`, báo *'list' is not recognized* | Để link trong ngoặc kép và chạy trong cmd (không phải PowerShell) |
| Tải video lỗi | `.venv\Scripts\python -m pip install -U yt-dlp`; trang cần đăng nhập thì thêm cookies (mục 8) |
| Dịch báo 429 / quota | Google miễn phí bị chặn tạm: đợi rồi chạy lại, hoặc đặt API key (mục 5) |
| `LLM lỗi ở đoạn 0 … Connection error` | Dịch vụ ở `LLM_BASE_URL` chưa chạy hoặc sai địa chỉ (mục 5) |
| `LLM lỗi … invalid_api_key` / `401` | Key sai: đặt lại `LLM_API_KEY`, mở cmd mới |
| `LLM lỗi … model` không tồn tại | Sai tên model: xem danh sách ở `http://127.0.0.1:20128/v1/models` |
| TTS lỗi mạng giữa chừng | Chạy lại đúng lệnh cũ, tool làm tiếp từ chỗ dừng |
| Chạy chậm | Thêm `--no-separate` (bỏ tách nhạc nền), dùng card NVIDIA (mục 7) |
| Phụ đề sai font | Chọn font khác: `--font "Segoe UI"` |
