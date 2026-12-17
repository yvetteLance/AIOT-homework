"""Bilingual translation with CJK heuristic language detection (/api/translate)."""
from __future__ import annotations

import re
import time
from typing import Any

from json_llm import complete_text


def detect_lang(text: str) -> str:
    """Heuristic: CJK ratio > 20% -> 'zh', otherwise 'en'."""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return "zh"
    cjk = sum(1 for c in chars if "\u4e00" <= c <= "\u9fff")
    return "zh" if (cjk / len(chars)) > 0.2 else "en"


async def translate_text(llm: Any, store: Any, payload: dict, mock: bool) -> dict:
    text = str(payload.get("text", "")).strip()
    asr_engine = str(payload.get("asr_engine", "server")).strip() or "server"
    source_lang = detect_lang(text)
    req_target = payload.get("target")
    if req_target is None or req_target == "":
        target_lang = "en" if source_lang == "zh" else "zh"
    else:
        target_lang = str(req_target).strip().lower()

    t0 = time.perf_counter()
    same_language = source_lang == target_lang
    if same_language:
        out_text = text
    elif mock or llm.__class__.__name__ == "MockLLM":
        if target_lang == "en":
            out_text = f"[Mock EN] Today's meeting covers speech recognition and TTS alignment. ({text[:24]})"
        else:
            out_text = f"【模拟译文】{text}"
    else:
        lang_name = "英文" if target_lang == "en" else "简体中文"
        sys_p = f"你是专业中英翻译助手。请将用户输入直接翻译成自然流畅的{lang_name}，只输出译文不要解释。\n/no_think"
        raw = await complete_text(llm, sys_p, text, temperature=0.2)
        out_text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip() or text

    ms = round((time.perf_counter() - t0) * 1000, 1)
    row = store.insert_translation(
        source_lang=source_lang,
        target_lang=target_lang,
        source_text=text,
        target_text=out_text,
        asr_engine=asr_engine,
    )
    row["same_language"] = same_language
    row["ms"] = ms
    return row
