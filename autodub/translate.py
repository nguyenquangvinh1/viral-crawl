from __future__ import annotations

import json
import os
import re
import time

from autodub import languages
from autodub.utils import log

SYSTEM_PROMPT = (
    "You translate video transcripts for AI voice dubbing. Translate every line into {target}. "
    "Rules: sound like a native creator speaking naturally on TikTok/YouTube; keep names, numbers and meaning; "
    "each translation must be speakable within roughly the given seconds, so be concise and drop filler words when needed; "
    "never merge, split, skip or reorder lines; no notes or romanization. "
    'Reply with JSON only: {{"lines": [{{"id": <id>, "text": "<translation>"}}]}}'
)

ENGINES = ["auto", "llm", "deepl", "azure", "google-cloud", "google"]
AZURE_CODES = {"zh": "zh-Hans", "zh-cn": "zh-Hans", "zh-tw": "zh-Hant", "tl": "fil"}
DEEPL_TARGETS = {"zh": "ZH-HANS", "zh-cn": "ZH-HANS", "zh-tw": "ZH-HANT", "en": "EN-US", "pt": "PT-BR"}

class QuotaError(RuntimeError):
    pass

def _env(*names: str) -> str | None:
    return next((os.environ[n] for n in names if os.environ.get(n)), None)

def _llm_key(cfg) -> str | None:
    return cfg.llm_api_key or _env("LLM_API_KEY", "OPENAI_API_KEY")

def _llm_base(cfg) -> str | None:
    return cfg.llm_base_url or _env("LLM_BASE_URL", "OPENAI_BASE_URL")

def resolve_engine(cfg) -> str:
    if cfg.translator != "auto":
        return cfg.translator
    if _llm_key(cfg) or _llm_base(cfg):
        return "llm"
    if _env("DEEPL_API_KEY"):
        return "deepl"
    if _env("AZURE_TRANSLATOR_KEY"):
        return "azure"
    if _env("GOOGLE_TRANSLATE_API_KEY"):
        return "google-cloud"
    return "google"

def _need(name: str, hint: str) -> str:
    value = _env(name)
    if not value:
        raise SystemExit(f"Thiếu {name} ({hint})")
    return value

def _post(url: str, **kwargs):
    import requests

    for attempt in range(4):
        response = requests.post(url, timeout=60, **kwargs)
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 3:
            time.sleep(3.0 * (attempt + 1))
            continue
        if response.status_code in (401, 403, 456):
            raise QuotaError(f"HTTP {response.status_code}: {response.text[:200]}")
        response.raise_for_status()
        return response.json()
    raise RuntimeError("unreachable")

def _chunks(texts: list[str], max_items: int, max_chars: int) -> list[range]:
    ranges: list[range] = []
    start, size = 0, 0
    for index, text in enumerate(texts):
        if index > start and (index - start >= max_items or size + len(text) > max_chars):
            ranges.append(range(start, index))
            start, size = index, 0
        size += len(text) + 1
    if start < len(texts):
        ranges.append(range(start, len(texts)))
    return ranges

def deepl(texts: list[str], source: str | None, target: str) -> list[str]:
    key = _need("DEEPL_API_KEY", "https://www.deepl.com/pro-api — gói Free 500.000 ký tự/tháng")
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    target_code = DEEPL_TARGETS.get(languages.normalize(target), languages.base(target).upper())
    results: list[str] = []
    for part in _chunks(texts, 50, 100000):
        body = {"text": [texts[i] for i in part], "target_lang": target_code}
        if languages.normalize(source):
            body["source_lang"] = languages.base(source).split("-")[0].upper()
        data = _post(f"https://{host}/v2/translate", json=body, headers={"Authorization": f"DeepL-Auth-Key {key}"})
        results += [item["text"] for item in data["translations"]]
    return results

def azure(texts: list[str], source: str | None, target: str) -> list[str]:
    key = _need("AZURE_TRANSLATOR_KEY", "Azure AI Translator — gói F0 miễn phí 2 triệu ký tự/tháng")
    headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/json"}
    region = _env("AZURE_TRANSLATOR_REGION")
    if region:
        headers["Ocp-Apim-Subscription-Region"] = region
    params = {"api-version": "3.0", "to": AZURE_CODES.get(languages.normalize(target), languages.base(target))}
    if languages.normalize(source):
        params["from"] = AZURE_CODES.get(languages.normalize(source), languages.base(source))
    endpoint = _env("AZURE_TRANSLATOR_ENDPOINT") or "https://api.cognitive.microsofttranslator.com"
    results: list[str] = []
    for part in _chunks(texts, 100, 40000):
        data = _post(f"{endpoint.rstrip('/')}/translate", params=params, headers=headers,
                     json=[{"Text": texts[i]} for i in part])
        results += [item["translations"][0]["text"] for item in data]
    return results

def google_cloud(texts: list[str], source: str | None, target: str) -> list[str]:
    key = _need("GOOGLE_TRANSLATE_API_KEY", "Google Cloud Translation API v2")
    results: list[str] = []
    for part in _chunks(texts, 120, 25000):
        body = {"q": [texts[i] for i in part], "target": languages.google_code(target), "format": "text"}
        if languages.normalize(source):
            body["source"] = languages.google_code(source)
        data = _post("https://translation.googleapis.com/language/translate/v2", params={"key": key}, json=body)
        results += [item["translatedText"] for item in data["data"]["translations"]]
    return results

def _google_free_call(text: str, source: str | None, target: str) -> str:
    import requests

    response = requests.get(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": languages.google_code(source), "tl": languages.google_code(target), "dt": "t", "q": text},
        timeout=30,
    )
    if response.status_code == 429:
        raise QuotaError(
            "Google Translate miễn phí đã giới hạn IP này (HTTP 429). Hãy cấu hình một dịch vụ chính thức: "
            "LLM_API_KEY/OPENAI_API_KEY, DEEPL_API_KEY, AZURE_TRANSLATOR_KEY hoặc GOOGLE_TRANSLATE_API_KEY (xem README)."
        )
    response.raise_for_status()
    return "".join(part[0] for part in response.json()[0] if part and part[0])

def google_free(texts: list[str], source: str | None, target: str) -> list[str]:
    results = list(texts)
    for part in _chunks(texts, 40, 1800):
        batch = [texts[i].replace("\n", " ") for i in part]
        lines = [line.strip() for line in _google_free_call("\n".join(batch), source, target).split("\n")]
        lines = [line for line in lines if line]
        if len(lines) != len(batch):
            lines = []
            for text in batch:
                time.sleep(0.4)
                lines.append(_google_free_call(text, source, target).strip())
        for i, line in zip(part, lines):
            results[i] = line
        time.sleep(1.0)
    return results

MACHINE = {"deepl": deepl, "azure": azure, "google-cloud": google_cloud, "google": google_free}

def _parse_json(content: str) -> dict:
    content = content.strip()
    fenced = re.search(r"\{.*\}", content, re.S)
    return json.loads(fenced.group(0) if fenced else content)

def llm(texts: list[str], durations: list[float], target: str, cfg) -> list[str | None]:
    from openai import OpenAI

    client = OpenAI(api_key=_llm_key(cfg) or "none", base_url=_llm_base(cfg))
    system = SYSTEM_PROMPT.format(target=languages.name(target))
    if cfg.llm_prompt:
        system += " Extra instructions: " + cfg.llm_prompt
    results: list[str | None] = [None] * len(texts)
    chunk = 30
    for start in range(0, len(texts), chunk):
        items = [
            {"id": i, "text": texts[i], "seconds": round(durations[i], 1)}
            for i in range(start, min(start + chunk, len(texts)))
        ]
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps({"lines": items}, ensure_ascii=False)},
        ]
        for attempt in range(2):
            try:
                try:
                    response = client.chat.completions.create(
                        model=cfg.llm_model, messages=messages, temperature=0.3, response_format={"type": "json_object"}
                    )
                except Exception:
                    response = client.chat.completions.create(model=cfg.llm_model, messages=messages, temperature=0.3)
                data = _parse_json(response.choices[0].message.content or "")
                for line in data.get("lines", []):
                    index = int(line.get("id", -1))
                    if start <= index < start + chunk and str(line.get("text", "")).strip():
                        results[index] = str(line["text"]).strip()
                break
            except Exception as exc:
                log(f"  LLM lỗi ở đoạn {start} (lần {attempt + 1}): {str(exc)[:200]}")
    return results

def _fallback_engine() -> str | None:
    for engine, env in [("deepl", "DEEPL_API_KEY"), ("azure", "AZURE_TRANSLATOR_KEY"), ("google-cloud", "GOOGLE_TRANSLATE_API_KEY")]:
        if _env(env):
            return engine
    return "google"

def translate(texts: list[str], durations: list[float], source: str | None, target: str, cfg) -> list[str]:
    if languages.normalize(source) and languages.base(source) == languages.base(target) and target != "zh-tw":
        return list(texts)
    engine = resolve_engine(cfg)
    if engine == "llm":
        log(f"Dịch sang {languages.name(target)} bằng LLM ({cfg.llm_model})")
        results = llm(texts, durations, target, cfg)
        missing = [i for i, text in enumerate(results) if not text]
        if missing:
            fallback = _fallback_engine()
            log(f"  {len(missing)} câu LLM không trả về — dịch bù bằng {fallback}")
            filled = MACHINE[fallback]([texts[i] for i in missing], source, target)
            for i, text in zip(missing, filled):
                results[i] = text
        return [text or "" for text in results]
    log(f"Dịch sang {languages.name(target)} bằng {engine}")
    if engine == "google":
        log("  (Google Translate web miễn phí, không chính thức — chỉ hợp dùng ít; nên đặt API key, xem README)")
    results = MACHINE[engine](texts, source, target)
    if len(results) != len(texts):
        raise RuntimeError(f"{engine} trả về {len(results)}/{len(texts)} dòng")
    return [text.strip() for text in results]
