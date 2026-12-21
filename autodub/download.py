from __future__ import annotations

from pathlib import Path

from autodub.utils import binary, log


def _base_opts(cfg) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ffmpeg_location": str(Path(binary("ffmpeg")).parent),
        "retries": 5,
        "socket_timeout": 30,
    }
    if getattr(cfg, "cookies", None):
        opts["cookiefile"] = cfg.cookies
    if getattr(cfg, "cookies_from_browser", None):
        opts["cookiesfrombrowser"] = (cfg.cookies_from_browser,)
    if getattr(cfg, "proxy", None):
        opts["proxy"] = cfg.proxy
    return opts


def _normalize_entry(entry: dict) -> dict:
    url = entry.get("webpage_url") or entry.get("url") or entry.get("original_url")
    return {
        "url": url,
        "id": entry.get("id"),
        "title": entry.get("title") or entry.get("id") or url,
        "view_count": entry.get("view_count"),
        "like_count": entry.get("like_count"),
        "duration": entry.get("duration"),
        "upload_date": entry.get("upload_date"),
        "timestamp": entry.get("timestamp"),
        "channel": entry.get("channel") or entry.get("uploader"),
    }


def _flatten(ydl, info: dict, limit: int, depth: int = 0) -> list[dict]:
    if info.get("_type") not in ("playlist", "multi_video"):
        return [_normalize_entry(info)]
    found: list[dict] = []
    for entry in info.get("entries") or []:
        if not entry or len(found) >= limit:
            break
        is_container = entry.get("_type") == "playlist" or entry.get("ie_key") in ("YoutubeTab",)
        if is_container and depth < 2:
            nested = ydl.extract_info(entry.get("url") or entry.get("webpage_url"), download=False)
            found.extend(_flatten(ydl, nested, limit - len(found), depth + 1))
        else:
            found.append(_normalize_entry(entry))
    return found[:limit]


def list_videos(source: str, cfg, limit: int) -> list[dict]:
    import yt_dlp

    opts = _base_opts(cfg) | {"extract_flat": "in_playlist", "playlistend": limit, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(source, download=False)
        return [entry for entry in _flatten(ydl, info, limit) if entry.get("url")]


def _enrich(entries: list[dict], cfg, workers: int = 4) -> list[dict]:
    import yt_dlp
    from concurrent.futures import ThreadPoolExecutor

    def fetch(entry: dict) -> dict:
        if entry.get("duration") and entry.get("view_count") is not None:
            return entry
        try:
            with yt_dlp.YoutubeDL(_base_opts(cfg)) as ydl:
                info = ydl.extract_info(entry["url"], download=False, process=False)
        except Exception:
            return entry
        full = _normalize_entry(info)
        merged = {key: entry.get(key) if full.get(key) is None else full[key] for key in full}
        merged["url"] = entry["url"]
        return merged

    log(f"Lấy thông tin {len(entries)} video...")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fetch, entries))

def search(query: str, platform: str, limit: int, cfg) -> list[dict]:
    prefixes = {"youtube": "ytsearch", "bilibili": "bilisearch", "soundcloud": "scsearch"}
    prefix = prefixes.get(platform)
    if not prefix:
        raise SystemExit(f"Nền tảng tìm kiếm chưa hỗ trợ: {platform}. Dùng: {', '.join(prefixes)}")
    entries = list_videos(f"{prefix}{limit}:{query}", cfg, limit)
    if platform == "bilibili":
        entries = _enrich(entries, cfg)
    return entries


def filter_and_sort(entries: list[dict], min_views: int = 0, max_duration: float = 0, sort: str = "none") -> list[dict]:
    result = []
    for entry in entries:
        views = entry.get("view_count")
        if min_views and views is not None and views < min_views:
            continue
        duration = entry.get("duration")
        if max_duration and duration and duration > max_duration:
            continue
        result.append(entry)
    if sort == "views":
        result.sort(key=lambda e: e.get("view_count") or 0, reverse=True)
    elif sort == "likes":
        result.sort(key=lambda e: e.get("like_count") or 0, reverse=True)
    elif sort == "date":
        result.sort(key=lambda e: e.get("timestamp") or int(e.get("upload_date") or 0), reverse=True)
    return result


def download_video(url: str, dest_dir: Path, cfg) -> tuple[Path, dict]:
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    height = int(getattr(cfg, "max_height", 1080) or 1080)
    opts = _base_opts(cfg) | {
        "format": f"bv*[height<={height}]+ba/b[height<={height}]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(dest_dir / "source.%(ext)s"),
        "noplaylist": True,
        "writethumbnail": False,
    }
    log(f"Tải video: {url}")
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        downloads = info.get("requested_downloads") or []
        path = Path(downloads[0]["filepath"]) if downloads and downloads[0].get("filepath") else Path(ydl.prepare_filename(info))
    if not path.exists():
        candidates = sorted(dest_dir.glob("source.*"))
        if not candidates:
            raise RuntimeError("Tải video thất bại: không thấy file đầu ra")
        path = candidates[0]
    meta = _normalize_entry(info)
    meta["extractor"] = info.get("extractor_key")
    return path, meta
