# autodub — lồng tiếng & dịch video tự động (bản dòng lệnh, không giao diện)

Làm các việc chính giống ViralCrawl:

```
link/file video → tải (yt-dlp) → tách giọng/nhạc nền (Demucs) → nhận dạng lời (Whisper)
→ đoán giọng nam/nữ → dịch → đọc lồng tiếng (Edge TTS / ElevenLabs) → khớp thời lượng
→ làm mờ phụ đề cứng gốc (OCR) → phụ đề karaoke mới → render MP4 (ffmpeg)
```

## Cài đặt

Cần Linux, macOS hoặc Windows 10/11, Python 3.11 trở lên và khoảng 3 GB dung lượng. Có GPU NVIDIA thì chạy nhanh hơn nhiều, không bắt buộc.

**Windows:** chạy `install.bat`, rồi dùng `autodub.bat` thay cho `./autodub.sh` trong mọi lệnh bên dưới. Hướng dẫn chi tiết: [HUONG_DAN_WINDOWS.md](HUONG_DAN_WINDOWS.md).

```bash
./install.sh          # tạo .venv, cài thư viện; tự tải ffmpeg nếu máy chưa có
./autodub.sh doctor   # kiểm tra môi trường, API key, xem bộ dịch nào sẽ được dùng
```

## Dùng nhanh

```bash
# 1 video → tiếng Việt
./autodub.sh run "https://www.youtube.com/shorts/xxxx" --to vi

# nhiều ngôn ngữ cùng lúc, file trên máy hoặc cả thư mục
./autodub.sh run video.mp4 ./thu_muc_video --to vi,en,ko

# danh sách link (mỗi dòng một link)
./autodub.sh run -i links.txt --to vi

# link kênh/playlist: lấy 10 video nhiều view nhất, trên 100k view, dài tối đa 3 phút
./autodub.sh run "https://www.youtube.com/@kenh/shorts" --max-videos 10 --min-views 100000 --max-duration 180 --sort views

# tìm video theo từ khoá (YouTube/Bilibili), lưu danh sách hoặc xử lý luôn
./autodub.sh find "做饭 技巧" --platform bilibili --limit 30 --min-views 50000 --save links.txt
./autodub.sh find "cooking hacks" --run --to vi

# theo dõi kênh: chỉ làm video mới (đặt vào cron)
./autodub.sh follow "https://www.youtube.com/@kenh" --last 5 --to vi
#   crontab: 0 */3 * * * cd /đường/dẫn/autodub && ./autodub.sh follow "https://www.youtube.com/@kenh" --to vi >> follow.log 2>&1

# xem danh sách giọng đọc
./autodub.sh voices --lang vi

# dùng file cấu hình chung (tham số trên lệnh sẽ ghi đè)
cp config.example.toml config.toml
./autodub.sh --config config.toml run -i links.txt
```

- Video kết quả nằm trong `output/`: `<tên>.<ngôn ngữ>.mp4`, `<tên>.<ngôn ngữ>.srt` và `<tên>.<ngôn ngữ gốc>.orig.srt`.
- Dữ liệu trung gian (âm thanh tách, lời nhận dạng, bản dịch, giọng đọc) được lưu trong `work/`. Chạy lại đúng lệnh sẽ làm tiếp từ chỗ dừng; thêm `--force` để làm lại từ đầu.
- Muốn sửa bản dịch bằng tay: sửa `work/<job>/<lang>/translated.json` (trường `text`) rồi chạy lại lệnh. Đừng đổi trường `key`.
- Xem toàn bộ tuỳ chọn: `./autodub.sh run --help`.

## Tuỳ chọn hay dùng

| Nhóm | Tuỳ chọn |
|---|---|
| Nhận dạng | `--asr-model small` (mặc định) · `large-v3-turbo` chính xác hơn nhưng chậm trên CPU · `--from zh` ép ngôn ngữ gốc · `--no-separate` bỏ bước tách nhạc nền cho nhanh |
| Dịch | `--translator auto/llm/deepl/azure/google-cloud/google` · `--llm-model` · `--llm-prompt "xưng hô anh/em"` |
| Giọng | `--voice-male`, `--voice-female`, `--voice` (một giọng cho mọi câu) · `--tts elevenlabs` · `--clone` (ElevenLabs, nhân bản giọng gốc) · `--gender-threshold 165` |
| Âm thanh | `--bg-volume 0.8` · `--duck 0.5` (giảm nhạc nền khi có lời) · `--max-rate 40` · `--max-tempo 1.35` |
| Phụ đề | `--subs karaoke/plain/none` · `--subs-mode soft` (track phụ đề, không in cứng) · `--sub-size 1.2` · `--sub-y 0.8` · `--font "Noto Sans"` |
| Che phụ đề gốc | `--cover auto/none` · `--cover-mode blur/box` · `--cover-box x,y,w,h` (pixel hoặc tỉ lệ 0–1) · `--cover-zone 0.5-1.0` |
| Logo | `--logo logo.png --logo-pos tr --logo-size 0.15` |
| Hình ảnh | `--flip --zoom --speed --brightness --contrast --saturation --hue` |
| Xuất | `--encoder auto/cpu/nvenc` · `--crf 20` · `--max-height 1080` |
| Tải | `--cookies cookies.txt` hoặc `--cookies-from-browser chrome` · `--proxy` |

## API key (đặt bằng biến môi trường)

Không có key nào thì công cụ vẫn chạy: dịch bằng Google web miễn phí, đọc bằng Edge TTS. Hai dịch vụ này không có cam kết và hay bị chặn khi dùng nhiều. Muốn chạy số lượng lớn và ổn định thì nên dùng dịch vụ có key:

```bash
# Dịch bằng LLM (tốt nhất cho lời thoại) — mọi API tương thích OpenAI
export LLM_API_KEY=sk-...                      # hoặc OPENAI_API_KEY
export LLM_BASE_URL=https://api.deepseek.com   # bỏ trống = OpenAI
./autodub.sh run "<url>" --to vi --llm-model deepseek-chat

export DEEPL_API_KEY=...            # DeepL (key gói Free kết thúc bằng :fx)
export AZURE_TRANSLATOR_KEY=...     # Azure Translator (gói F0 miễn phí 2 triệu ký tự/tháng)
export AZURE_TRANSLATOR_REGION=southeastasia
export GOOGLE_TRANSLATE_API_KEY=... # Google Cloud Translation v2
export ELEVENLABS_API_KEY=...       # giọng ElevenLabs / --clone
```

`--translator auto` chọn theo thứ tự: LLM → DeepL → Azure → Google Cloud → Google web miễn phí. Chạy `./autodub.sh doctor` để xem bộ dịch đang được chọn. Hãy kiểm tra DeepL có hỗ trợ ngôn ngữ đích bạn cần hay không.

## Giới hạn

- **Tốc độ**: CPU 4 nhân mất khoảng 3–4 phút cho video 1 phút (model `small`), phần lớn là thời gian tách nhạc nền và TTS. Có GPU thì nhanh hơn nhiều.
- **Google web và Edge TTS miễn phí** bị giới hạn theo IP. Khi bị chặn (lỗi 429), công cụ báo lỗi và giữ cache; đợi một lúc rồi chạy lại hoặc dùng API key.
- **Douyin/TikTok/Instagram** thường bắt đăng nhập: dùng `--cookies-from-browser chrome`.
- **Phát hiện phụ đề gốc** dựa vào OCR chữ nằm giữa khung hình và thay đổi theo thời gian, nên chữ tiêu đề cố định không bị che. Nếu dò sai, dùng `--cover-box` để chỉ định vùng che.
- **Giọng nam/nữ** được đoán theo cao độ giọng nên có thể nhầm; chỉnh bằng `--gender-threshold`.
- **Đã chạy thử**: `run` với file trên máy và YouTube Shorts, dịch bằng Google web, giọng Edge, phụ đề karaoke, che phụ đề kiểu blur. **Chưa chạy thử** (mã có sẵn): `follow`, phụ đề plain/soft, ElevenLabs/clone, dịch bằng LLM/DeepL/Azure/Google Cloud, Douyin/TikTok, `--cover-mode box`, `--config`.

## Bản quyền

Chỉ dùng cho video bạn sở hữu, được cấp phép, hoặc được phép dịch và đăng lại. Tải và đăng lại video của người khác có thể vi phạm bản quyền và điều khoản của nền tảng. Lật hình, zoom, đổi màu hay đổi tốc độ không làm thay đổi điều đó. Clone giọng người thật chỉ dùng khi có sự đồng ý của họ.
