from __future__ import annotations

import argparse
import re
import sys
import tomllib
import traceback
from pathlib import Path

from autodub.utils import ROOT, VIDEO_EXTS, is_url, log

SINGLE_VIDEO = re.compile(
    r"(youtube\.com/(watch|shorts/)|youtu\.be/|tiktok\.com/.+/video/|douyin\.com/(video|note)/|v\.douyin\.com/|"
    r"bilibili\.com/video/|b23\.tv/|facebook\.com/.+/(videos|reel)/|facebook\.com/(reel|watch)|fb\.watch/|"
    r"instagram\.com/(reel|p|tv)/|xiaohongshu\.com/(explore|discovery/item)/|xhslink\.com/|kuaishou\.com/short-video/)",
    re.I,
)


def _processing_options(parser: argparse.ArgumentParser) -> None:
    g = parser.add_argument_group("Đầu ra")
    g.add_argument("-o", "--out", default=str(ROOT / "output"), help="thư mục chứa video kết quả")
    g.add_argument("--work", default=str(ROOT / "work"), help="thư mục cache trung gian (chạy lại sẽ dùng lại)")
    g.add_argument("--force", action="store_true", help="bỏ cache, làm lại từ đầu")

    g = parser.add_argument_group("Ngôn ngữ & nhận dạng")
    g.add_argument("-t", "--to", default="vi", help="ngôn ngữ đích, nhiều ngôn ngữ cách nhau dấu phẩy: vi,en,ko")
    g.add_argument("-f", "--from", dest="source_lang", default="auto", help="ngôn ngữ gốc (mặc định tự nhận)")
    g.add_argument("--asr-model", default="small", help="Whisper: tiny|base|small|medium|large-v3|large-v3-turbo")
    g.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    g.add_argument("--no-separate", dest="separate", action="store_false", help="không tách nhạc nền (nhanh hơn)")
    g.add_argument("--demucs-model", default="htdemucs")
    g.add_argument("--gender-threshold", type=float, default=165.0, help="Hz: cao độ >= ngưỡng coi là giọng nữ")

    g = parser.add_argument_group("Dịch")
    g.add_argument("--translator", default="auto", choices=["auto", "llm", "deepl", "azure", "google-cloud", "google"],
                   help="auto = dùng dịch vụ có API key (LLM > DeepL > Azure > Google Cloud), không có thì Google web miễn phí")
    g.add_argument("--llm-model", default="gpt-4o-mini", help="model của API tương thích OpenAI")
    g.add_argument("--llm-base-url", default=None, help="vd https://api.deepseek.com (mặc định LLM_BASE_URL / OPENAI_BASE_URL)")
    g.add_argument("--llm-api-key", default=None, help="mặc định đọc LLM_API_KEY / OPENAI_API_KEY")
    g.add_argument("--llm-prompt", default="", help="chỉ dẫn thêm cho LLM, vd xưng hô, văn phong")

    g = parser.add_argument_group("Giọng đọc")
    g.add_argument("--tts", default="edge", choices=["edge", "elevenlabs"])
    g.add_argument("--voice", default=None, help="ép một giọng cho mọi câu")
    g.add_argument("--voice-male", default=None)
    g.add_argument("--voice-female", default=None)
    g.add_argument("--max-rate", type=int, default=40, help="%% tăng tốc tối đa của Edge TTS khi câu dài")
    g.add_argument("--max-tempo", type=float, default=1.35, help="hệ số nén thời gian tối đa sau TTS")
    g.add_argument("--tts-workers", type=int, default=3)
    g.add_argument("--elevenlabs-key", default=None, help="mặc định đọc ELEVENLABS_API_KEY")
    g.add_argument("--elevenlabs-model", default="eleven_multilingual_v2")
    g.add_argument("--clone", action="store_true", help="ElevenLabs: clone giọng người nói gốc")

    g = parser.add_argument_group("Âm thanh")
    g.add_argument("--bg-volume", type=float, default=1.0, help="âm lượng nhạc nền (0 = bỏ)")
    g.add_argument("--duck", type=float, default=None, help="hệ số giảm nhạc nền khi có lời (0-1)")

    g = parser.add_argument_group("Phụ đề")
    g.add_argument("--subs", default="karaoke", choices=["karaoke", "plain", "none"])
    g.add_argument("--subs-mode", default="burn", choices=["burn", "soft"], help="burn = in cứng, soft = track phụ đề")
    g.add_argument("--font", default=None)
    g.add_argument("--fonts-dir", default=None)
    g.add_argument("--sub-size", type=float, default=1.0)
    g.add_argument("--sub-color", default="&H0000E5FF", help="màu chữ karaoke dạng ASS &HAABBGGRR")
    g.add_argument("--sub-y", type=float, default=None, help="vị trí tâm phụ đề theo chiều cao (0-1)")

    g = parser.add_argument_group("Che phụ đề gốc")
    g.add_argument("--cover", default="auto", choices=["auto", "none"])
    g.add_argument("--cover-mode", default="blur", choices=["blur", "box"])
    g.add_argument("--cover-box", default=None, help="tự chỉ định vùng che x,y,w,h (pixel hoặc tỉ lệ 0-1)")
    g.add_argument("--cover-zone", default="0.35-1.0", help="dải chiều cao để dò phụ đề")

    g = parser.add_argument_group("Logo & biến đổi hình")
    g.add_argument("--logo", default=None, help="file PNG logo")
    g.add_argument("--logo-pos", default="tr", choices=["tl", "tr", "bl", "br"])
    g.add_argument("--logo-size", type=float, default=0.15, help="tỉ lệ bề ngang logo so với video")
    g.add_argument("--logo-opacity", type=float, default=0.85)
    g.add_argument("--flip", action="store_true", help="lật ngang")
    g.add_argument("--zoom", type=float, default=1.0, help="phóng to, vd 1.05")
    g.add_argument("--speed", type=float, default=1.0, help="tốc độ toàn video, vd 1.05")
    g.add_argument("--brightness", type=float, default=0.0)
    g.add_argument("--contrast", type=float, default=1.0)
    g.add_argument("--saturation", type=float, default=1.0)
    g.add_argument("--hue", type=float, default=0.0, help="xoay màu (độ)")

    g = parser.add_argument_group("Mã hoá")
    g.add_argument("--encoder", default="auto", choices=["auto", "cpu", "nvenc"])
    g.add_argument("--crf", type=int, default=20)
    g.add_argument("--preset", default="veryfast")

    g = parser.add_argument_group("Tải video")
    g.add_argument("--max-height", type=int, default=1080)
    g.add_argument("--cookies", default=None, help="file cookies.txt (Douyin/Instagram... thường cần)")
    g.add_argument("--cookies-from-browser", default=None, help="chrome|firefox|edge...")
    g.add_argument("--proxy", default=None)
    g.add_argument("--max-videos", type=int, default=20, help="giới hạn khi nhập link kênh/playlist")
    g.add_argument("--min-views", type=int, default=0)
    g.add_argument("--max-duration", type=float, default=0, help="bỏ video dài hơn (giây)")
    g.add_argument("--sort", default="none", choices=["none", "views", "likes", "date"])


def build_parser() -> tuple[argparse.ArgumentParser, list[argparse.ArgumentParser]]:
    parser = argparse.ArgumentParser(prog="autodub", description="Tải → nhận giọng → dịch → lồng tiếng → phụ đề → render")
    parser.add_argument("--config", default=None, help="file TOML chứa cấu hình mặc định")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="xử lý link / file / thư mục / danh sách .txt")
    run.add_argument("sources", nargs="*", help="URL video, URL kênh/playlist, file video, thư mục hoặc file .txt")
    run.add_argument("-i", "--input", default=None, help="file .txt mỗi dòng một nguồn")
    _processing_options(run)

    find = sub.add_parser("find", help="tìm video theo từ khoá, lọc theo view")
    find.add_argument("query")
    find.add_argument("--platform", default="youtube", choices=["youtube", "bilibili"])
    find.add_argument("--limit", type=int, default=20)
    find.add_argument("--save", default=None, help="lưu danh sách URL ra file .txt")
    find.add_argument("--run", action="store_true", help="xử lý luôn các video tìm được")
    _processing_options(find)
    find.set_defaults(sort="views")

    follow = sub.add_parser("follow", help="theo dõi kênh: chỉ xử lý video mới (dùng với cron)")
    follow.add_argument("channels", nargs="+")
    follow.add_argument("--last", type=int, default=5, help="số video mới nhất cần kiểm tra mỗi kênh")
    _processing_options(follow)

    voices = sub.add_parser("voices", help="liệt kê giọng Edge TTS")
    voices.add_argument("--lang", default="vi")

    sub.add_parser("doctor", help="kiểm tra môi trường")
    return parser, [run, find, follow]


def _load_config(argv: list[str], subparsers: list[argparse.ArgumentParser]) -> None:
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config", default=None)
    known, _ = pre.parse_known_args(argv)
    if not known.config:
        return
    with open(known.config, "rb") as handle:
        data = tomllib.load(handle)
    defaults = {key.replace("-", "_"): value for key, value in data.items()}
    if "from" in defaults:
        defaults["source_lang"] = defaults.pop("from")
    if isinstance(defaults.get("to"), list):
        defaults["to"] = ",".join(defaults["to"])
    for parser in subparsers:
        parser.set_defaults(**defaults)


def expand_sources(items: list[str], cfg) -> list[str]:
    from autodub.download import filter_and_sort, list_videos

    sources: list[str] = []
    for item in items:
        item = item.strip()
        if not item or item.startswith("#"):
            continue
        path = Path(item).expanduser()
        if not is_url(item) and path.is_dir():
            sources += sorted(str(p) for p in path.iterdir() if p.suffix.lower() in VIDEO_EXTS)
        elif not is_url(item) and path.suffix.lower() == ".txt" and path.exists():
            sources += expand_sources(path.read_text(encoding="utf-8").splitlines(), cfg)
        elif not is_url(item):
            if not path.exists():
                log(f"Bỏ qua (không tồn tại): {item}")
                continue
            sources.append(str(path))
        elif SINGLE_VIDEO.search(item):
            sources.append(item)
        else:
            log(f"Đọc danh sách video từ {item}")
            entries = filter_and_sort(list_videos(item, cfg, cfg.max_videos), cfg.min_views, cfg.max_duration, cfg.sort)
            log(f"  {len(entries)} video")
            sources += [entry["url"] for entry in entries]
    return list(dict.fromkeys(sources))


def process_all(sources: list[str], cfg, archive: Path | None = None) -> int:
    from autodub.pipeline import process

    failures = 0
    produced: list[Path] = []
    for index, source in enumerate(sources, 1):
        log(f"===== [{index}/{len(sources)}] {source}")
        try:
            produced += process(source, cfg)
            if archive:
                with archive.open("a", encoding="utf-8") as handle:
                    handle.write(source + "\n")
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            failures += 1
            log(f"LỖI: {exc}")
            if "--debug" in sys.argv or __import__("os").environ.get("AUTODUB_DEBUG"):
                traceback.print_exc()
    log(f"Xong {len(sources) - failures}/{len(sources)} nguồn")
    for path in produced:
        print(f"  -> {path}")
    return 1 if failures else 0


def _print_entries(entries: list[dict]) -> None:
    for i, entry in enumerate(entries, 1):
        views = entry.get("view_count")
        duration = entry.get("duration")
        views_text = f"{views:,}".replace(",", ".") if isinstance(views, int) else "?"
        duration_text = f"{int(duration) // 60}:{int(duration) % 60:02d}" if duration else "?"
        print(f"{i:>3}. {views_text:>14} view  {duration_text:>6}  {str(entry.get('title'))[:70]}\n     {entry['url']}")


def cmd_voices(args) -> int:
    from autodub import languages
    from autodub.tts import edge_voice_list

    prefix = (languages.normalize(args.lang) or "").split("-")[0]
    for voice in edge_voice_list():
        if not prefix or voice["Locale"].lower().startswith(prefix):
            print(f"{voice['ShortName']:<40} {voice['Gender']:<7} {voice['Locale']}")
    return 0


def cmd_doctor() -> int:
    import importlib
    import os

    from autodub.render import nvenc_available
    from autodub.utils import binary, run

    ok = True
    ffmpeg_path = binary("ffmpeg")
    print("ffmpeg :", ffmpeg_path, "|", run([ffmpeg_path, "-version"]).decode().splitlines()[0])
    print("NVENC  :", "có" if nvenc_available() else "không (dùng libx264)")
    for module in ["yt_dlp", "faster_whisper", "edge_tts", "openai", "demucs", "torch", "rapidocr"]:
        try:
            importlib.import_module(module)
            print(f"{module:<16} ok")
        except Exception as exc:
            ok = False
            print(f"{module:<16} LỖI: {exc}")
    for key in ["LLM_API_KEY", "LLM_BASE_URL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "DEEPL_API_KEY",
                "AZURE_TRANSLATOR_KEY", "AZURE_TRANSLATOR_REGION", "GOOGLE_TRANSLATE_API_KEY", "ELEVENLABS_API_KEY"]:
        print(f"{key:<26} {'đã đặt' if os.environ.get(key) else '-'}")
    from argparse import Namespace

    from autodub.translate import resolve_engine

    print("Dịch (auto) sẽ dùng :", resolve_engine(Namespace(translator="auto", llm_api_key=None, llm_base_url=None)))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    argv = [a for a in (sys.argv[1:] if argv is None else argv) if a != "--debug"]
    parser, processing = build_parser()
    _load_config(argv, processing)
    args = parser.parse_args(argv)
    if args.command == "voices":
        return cmd_voices(args)
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "run":
        items = list(args.sources)
        if args.input:
            items.append(args.input)
        if not items:
            parser.error("cần ít nhất một nguồn (URL, file, thư mục hoặc -i list.txt)")
        sources = expand_sources(items, args)
        if not sources:
            log("Không có nguồn hợp lệ")
            return 1
        return process_all(sources, args)
    if args.command == "find":
        from autodub.download import filter_and_sort, search

        entries = filter_and_sort(search(args.query, args.platform, args.limit, args), args.min_views, args.max_duration, args.sort)
        _print_entries(entries)
        if args.save:
            Path(args.save).write_text("\n".join(e["url"] for e in entries) + "\n", encoding="utf-8")
            log(f"Đã lưu {len(entries)} URL vào {args.save}")
        return process_all([e["url"] for e in entries], args) if args.run and entries else 0
    if args.command == "follow":
        from autodub.download import filter_and_sort, list_videos

        archive = Path(args.work) / "follow_archive.txt"
        archive.parent.mkdir(parents=True, exist_ok=True)
        done = set(archive.read_text(encoding="utf-8").split()) if archive.exists() else set()
        fresh: list[str] = []
        for channel in args.channels:
            entries = filter_and_sort(list_videos(channel, args, args.last), args.min_views, args.max_duration, "none")
            new = [e["url"] for e in entries if e["url"] not in done]
            log(f"{channel}: {len(new)} video mới")
            fresh += new
        return process_all(fresh, args, archive=archive) if fresh else 0
    return 0
