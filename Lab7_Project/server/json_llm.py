"""Shared LLM completion & resilient JSON parsing helper for Lab 7."""
from __future__ import annotations

import json
import re
from typing import Any


async def complete_text(llm: Any, system_prompt: str, user_prompt: str, temperature: float = 0.2) -> str:
    """Call OpenAICompatLLM's async OpenAI client or MockLLM cleanly."""
    if llm is None or llm.__class__.__name__ == "MockLLM":
        return ""
    client = llm._get_client()
    resp = await client.chat.completions.create(
        model=llm.cfg["model"],
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        max_tokens=int(llm.cfg.get("max_tokens", 512)),
        stream=False,
    )
    return (resp.choices[0].message.content or "").strip()


def extract_json_object(raw: str) -> dict | None:
    """Extract a JSON object from ```json ...``` block or raw braces."""
    if not raw:
        return None
    cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.S)
    candidate = m.group(1) if m else cleaned
    if not candidate.startswith("{"):
        l, r = candidate.find("{"), candidate.rfind("}")
        if l != -1 and r > l:
            candidate = candidate[l : r + 1]
    try:
        obj = json.loads(candidate)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


async def parse_json_with_retry(
    llm: Any, system_prompt: str, user_prompt: str
) -> tuple[dict | None, str]:
    """Call LLM and attempt JSON parse with 1 strict retry."""
    raw = await complete_text(llm, system_prompt, user_prompt, temperature=0.2)
    parsed = extract_json_object(raw)
    if parsed is not None:
        return parsed, raw
    retry_prompt = (
        f"{user_prompt}\n\n上次输出不是合法 JSON，请只返回一个严格符合格式的 JSON 对象，禁止任何解释文字。"
    )
    raw2 = await complete_text(llm, system_prompt, retry_prompt, temperature=0.0)
    parsed2 = extract_json_object(raw2)
    return parsed2, (raw2 or raw)
