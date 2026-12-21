from __future__ import annotations

import os

LANG_NAMES = {
    "vi": "Vietnamese", "en": "English", "zh": "Simplified Chinese", "zh-tw": "Traditional Chinese",
    "ja": "Japanese", "ko": "Korean", "th": "Thai", "id": "Indonesian", "ms": "Malay", "fil": "Filipino",
    "tl": "Filipino", "km": "Khmer", "lo": "Lao", "my": "Burmese", "hi": "Hindi", "bn": "Bengali",
    "es": "Spanish", "pt": "Portuguese", "fr": "French", "de": "German", "it": "Italian", "ru": "Russian",
    "uk": "Ukrainian", "pl": "Polish", "nl": "Dutch", "tr": "Turkish", "ar": "Arabic", "fa": "Persian",
    "he": "Hebrew", "sv": "Swedish", "cs": "Czech", "ro": "Romanian", "hu": "Hungarian", "el": "Greek",
}

EDGE_LOCALE = {
    "vi": "vi-VN", "en": "en-US", "zh": "zh-CN", "zh-tw": "zh-TW", "ja": "ja-JP", "ko": "ko-KR",
    "th": "th-TH", "id": "id-ID", "ms": "ms-MY", "fil": "fil-PH", "tl": "fil-PH", "km": "km-KH",
    "lo": "lo-LA", "my": "my-MM", "hi": "hi-IN", "bn": "bn-IN", "es": "es-ES", "pt": "pt-BR",
    "fr": "fr-FR", "de": "de-DE", "it": "it-IT", "ru": "ru-RU", "uk": "uk-UA", "pl": "pl-PL",
    "nl": "nl-NL", "tr": "tr-TR", "ar": "ar-SA", "fa": "fa-IR", "he": "he-IL",
}

PREFERRED_VOICES = {
    ("vi", "Male"): "vi-VN-NamMinhNeural",
    ("vi", "Female"): "vi-VN-HoaiMyNeural",
    ("en", "Male"): "en-US-AndrewNeural",
    ("en", "Female"): "en-US-AvaNeural",
    ("zh", "Male"): "zh-CN-YunxiNeural",
    ("zh", "Female"): "zh-CN-XiaoxiaoNeural",
    ("ja", "Male"): "ja-JP-KeitaNeural",
    ("ja", "Female"): "ja-JP-NanamiNeural",
    ("ko", "Male"): "ko-KR-InJoonNeural",
    ("ko", "Female"): "ko-KR-SunHiNeural",
    ("th", "Male"): "th-TH-NiwatNeural",
    ("th", "Female"): "th-TH-PremwadeeNeural",
}

GOOGLE_CODES = {"zh": "zh-CN", "zh-cn": "zh-CN", "zh-tw": "zh-TW", "he": "iw", "fil": "tl", "jw": "jw"}

NO_SPACE_LANGS = {"zh", "zh-tw", "ja", "th", "lo", "km", "my", "yue"}
WIDE_LANGS = {"zh", "zh-tw", "ja", "ko", "yue"}

FONTS = {
    "zh": "Noto Sans CJK SC",
    "yue": "Noto Sans CJK TC",
    "zh-tw": "Noto Sans CJK TC",
    "ja": "Noto Sans CJK JP",
    "ko": "Noto Sans CJK KR",
    "th": "Noto Sans Thai",
}
DEFAULT_FONT = "Noto Sans"
WINDOWS_FONTS = {
    "zh": "Microsoft YaHei",
    "yue": "Microsoft JhengHei",
    "zh-tw": "Microsoft JhengHei",
    "ja": "Yu Gothic",
    "ko": "Malgun Gothic",
    "th": "Leelawadee UI",
}
WINDOWS_DEFAULT_FONT = "Arial"


def normalize(code: str | None) -> str | None:
    if not code or code.lower() == "auto":
        return None
    return code.strip().lower().replace("_", "-")


def base(code: str) -> str:
    code = normalize(code) or ""
    return code if code in ("zh-tw",) else code.split("-")[0]


def name(code: str) -> str:
    code = normalize(code) or ""
    return LANG_NAMES.get(code) or LANG_NAMES.get(base(code)) or code


def google_code(code: str | None) -> str:
    code = normalize(code)
    if not code:
        return "auto"
    return GOOGLE_CODES.get(code, code)


def no_space(code: str) -> bool:
    return (normalize(code) or "") in NO_SPACE_LANGS or base(code) in NO_SPACE_LANGS


def font_for(code: str) -> str:
    code = normalize(code) or ""
    fonts, default = (WINDOWS_FONTS, WINDOWS_DEFAULT_FONT) if os.name == "nt" else (FONTS, DEFAULT_FONT)
    return fonts.get(code) or fonts.get(base(code)) or default
