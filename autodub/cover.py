from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from autodub.utils import ffmpeg, log


def _ocr_engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "error"})


def _norm_text(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


def _lines(boxes: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for frame in sorted({b["frame"] for b in boxes}):
        row = sorted((b for b in boxes if b["frame"] == frame), key=lambda b: b["x0"])
        lines: list[dict] = []
        for box in row:
            target = None
            for line in lines:
                overlap = min(line["y1"], box["y1"]) - max(line["y0"], box["y0"])
                gap = box["x0"] - line["x1"]
                if overlap >= 0.5 * min(line["h"], box["h"]) and gap <= 1.5 * max(line["h"], box["h"]):
                    target = line
                    break
            if target is None:
                lines.append(dict(box))
                continue
            target.update(x0=min(target["x0"], box["x0"]), y0=min(target["y0"], box["y0"]),
                          x1=max(target["x1"], box["x1"]), y1=max(target["y1"], box["y1"]),
                          text=target["text"] + box["text"])
            target.update(yc=(target["y0"] + target["y1"]) / 2, h=target["y1"] - target["y0"])
        merged += lines
    return merged

def _cluster(boxes: list[dict]) -> list[list[dict]]:
    boxes = sorted(boxes, key=lambda b: b["yc"])
    clusters: list[list[dict]] = []
    for box in boxes:
        if clusters:
            last = clusters[-1]
            mean_yc = float(np.mean([b["yc"] for b in last]))
            mean_h = float(np.median([b["h"] for b in last]))
            if abs(box["yc"] - mean_yc) <= 0.6 * max(mean_h, box["h"]):
                last.append(box)
                continue
        clusters.append([box])
    return clusters

def _rect(cluster: list[dict], width: int, height: int) -> list[int]:
    x0 = float(np.percentile([b["x0"] for b in cluster], 3))
    x1 = float(np.percentile([b["x1"] for b in cluster], 97))
    y0 = float(np.percentile([b["y0"] for b in cluster], 5))
    y1 = float(np.percentile([b["y1"] for b in cluster], 95))
    box_h = float(np.median([b["h"] for b in cluster]))
    pad_y = 0.35 * box_h
    half = max(width / 2 - x0, x1 - width / 2) + 0.6 * box_h
    x0, x1 = width / 2 - half, width / 2 + half
    x0, x1 = max(0, int(x0)) // 2 * 2, min(width, int(x1)) // 2 * 2
    y0, y1 = max(0, int(y0 - pad_y)) // 2 * 2, min(height, int(y1 + pad_y)) // 2 * 2
    return [x0, y0, max(2, x1 - x0), max(2, y1 - y0)]

def _subtitle_clusters(lines: list[dict], width: int, samples: int) -> list[dict]:
    centered = [b for b in lines if abs((b["x0"] + b["x1"]) / 2 - width / 2) <= 0.1 * width]
    candidates: list[dict] = []
    for cluster in _cluster(centered):
        median_h = float(np.median([b["h"] for b in cluster]))
        steady = [b for b in cluster if 0.75 * median_h <= b["h"] <= 1.33 * median_h]
        frames = {b["frame"] for b in steady}
        texts = [b["text"] for b in steady]
        if len(frames) < 2 or len(steady) < 0.6 * len(cluster):
            continue
        dominant = max(texts.count(t) for t in set(texts)) / len(texts)
        if len(set(texts)) < 2 or dominant > 0.6:
            continue
        candidates.append({"boxes": steady, "frames": len(frames), "h": median_h,
                           "y0": min(b["y0"] for b in steady), "y1": max(b["y1"] for b in steady)})
    if not candidates:
        return []
    best = max(c["frames"] for c in candidates)
    if best < max(2, 0.15 * samples):
        return []
    kept = [c for c in candidates if c["frames"] >= 0.4 * best]
    for candidate in sorted(candidates, key=lambda c: -c["frames"]):
        if candidate in kept:
            continue
        for anchor in kept:
            gap = max(candidate["y0"] - anchor["y1"], anchor["y0"] - candidate["y1"])
            if gap <= 1.6 * anchor["h"] and 0.7 <= candidate["h"] / anchor["h"] <= 1.43:
                kept.append(candidate)
                break
    return kept

def detect(video: Path, work: Path, duration: float, width: int, height: int, samples: int = 24, zone: tuple[float, float] = (0.35, 1.0)) -> dict:
    frames_dir = work / "cover_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    engine = _ocr_engine()
    top = int(height * zone[0]) // 2 * 2
    band = max(2, int(height * zone[1]) - top) // 2 * 2
    scale = min(1.0, 720 / max(width, height))
    times = np.linspace(min(1.0, duration * 0.05), max(duration - 0.5, 0.1), samples)
    boxes: list[dict] = []
    log(f"Dò phụ đề gốc trên {samples} khung hình")
    for index, moment in enumerate(times):
        frame = frames_dir / f"{index:03d}-{top}-{band}.png"
        if not frame.exists():
            try:
                ffmpeg("-ss", f"{moment:.2f}", "-i", str(video), "-frames:v", "1",
                       "-vf", f"crop={width}:{band}:0:{top},scale=trunc(iw*{scale}/2)*2:-2", str(frame))
            except RuntimeError:
                continue
        if not frame.exists():
            continue
        result = engine(str(frame))
        if result.boxes is None:
            continue
        for points, text, score in zip(result.boxes, result.txts, result.scores):
            if score < 0.6 or not _norm_text(text):
                continue
            pts = np.asarray(points, dtype=float) / scale
            x0, y0 = pts[:, 0].min(), pts[:, 1].min() + top
            x1, y1 = pts[:, 0].max(), pts[:, 1].max() + top
            boxes.append({"frame": index, "text": _norm_text(text), "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                          "yc": (y0 + y1) / 2, "h": y1 - y0})
    clusters = sorted(_subtitle_clusters(_lines(boxes), width, samples), key=lambda c: c["y0"])
    merged: list[list[int]] = []
    weights: list[int] = []
    for cluster in clusters:
        rect = _rect(cluster["boxes"], width, height)
        if merged and rect[1] <= merged[-1][1] + merged[-1][3] + rect[3]:
            last = merged[-1]
            x0, y0 = min(last[0], rect[0]), min(last[1], rect[1])
            x1, y1 = max(last[0] + last[2], rect[0] + rect[2]), max(last[1] + last[3], rect[1] + rect[3])
            merged[-1] = [x0, y0, x1 - x0, y1 - y0]
            weights[-1] = max(weights[-1], cluster["frames"])
        else:
            merged.append(rect)
            weights.append(cluster["frames"])
    main = merged[int(np.argmax(weights))] if merged else None
    if merged:
        log(f"  thấy vùng phụ đề: {merged}")
    else:
        log("  không thấy phụ đề cứng")
    return {"subtitle": merged, "main": main}

def parse_box(spec: str, width: int, height: int) -> list[int]:
    values = [float(v) for v in spec.replace(" ", "").split(",")]
    if len(values) != 4:
        raise SystemExit("--cover-box cần dạng x,y,w,h (pixel hoặc tỉ lệ 0-1)")
    if all(v <= 1.0 for v in values):
        values = [values[0] * width, values[1] * height, values[2] * width, values[3] * height]
    x, y, w, h = (int(v) // 2 * 2 for v in values)
    return [max(0, x), max(0, y), max(2, min(w, width - x)), max(2, min(h, height - y))]
