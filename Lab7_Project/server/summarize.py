"""Meeting summarization endpoint handler (/api/meeting/summarize)."""
from __future__ import annotations

import time
from typing import Any

from json_llm import parse_json_with_retry

SYSTEM_PROMPT = (
    "你是严谨的会议纪要助手。请仅输出一个合法 JSON 对象，字段必须包含："
    '{"summary":"一两句核心总结","decisions":["决议1"],"actions":[{"task":"待办事项","owner":"","due":""}],"keywords":["关键词1"]}。'
    "不要输出任何 Markdown 之外的解释。\n/no_think"
)


def _as_str_list(val: Any) -> list[str]:
    if not isinstance(val, list):
        return []
    return [str(x).strip() for x in val if str(x).strip()]


def _as_actions(val: Any) -> list[dict]:
    if not isinstance(val, list):
        return []
    out = []
    for item in val:
        if isinstance(item, dict):
            task = str(item.get("task", "")).strip()
            if task:
                out.append(
                    {
                        "task": task,
                        "owner": str(item.get("owner", "")).strip(),
                        "due": str(item.get("due", "")).strip(),
                    }
                )
        elif isinstance(item, str) and item.strip():
            out.append({"task": item.strip(), "owner": "", "due": ""})
    return out


async def summarize_meeting(llm: Any, store: Any, payload: dict, mock: bool) -> dict:
    transcript = str(payload.get("transcript", "")).strip()
    title = str(payload.get("title", "")).strip() or "语音会议记录"
    asr_engine = str(payload.get("asr_engine", "server")).strip() or "server"
    duration_ms = int(payload.get("duration_ms", 0) or 0)

    t0 = time.perf_counter()
    if mock or llm.__class__.__name__ == "MockLLM":
        snippet = transcript[:42] + ("…" if len(transcript) > 42 else "")
        summary = f"会议围绕「{snippet}」展开讨论并达成联调共识。"
        decisions = ["确定统一采用 16kHz 单声道 PCM 与 REST+WS 契约"]
        actions = [{"task": "完成端侧与服务器侧基准对比测试", "owner": "全组", "due": "本周"}]
        keywords = ["会议纪要", "语音识别", "联调"]
        degraded = False
    else:
        prompt = f"会议标题：{title}\n会议转写：\n{transcript}\n\n请提炼结构化纪要 JSON。"
        parsed, raw = await parse_json_with_retry(llm, SYSTEM_PROMPT, prompt)
        if parsed is not None:
            summary = str(parsed.get("summary", "")).strip() or (raw[:160] if raw else transcript[:120])
            decisions = _as_str_list(parsed.get("decisions"))
            actions = _as_actions(parsed.get("actions"))
            keywords = _as_str_list(parsed.get("keywords"))
            degraded = False
        else:
            summary = (raw or transcript)[:240].strip()
            decisions, actions, keywords = [], [], []
            degraded = True

    ms = round((time.perf_counter() - t0) * 1000, 1)
    row = store.insert_meeting(
        title=title,
        duration_ms=duration_ms,
        asr_engine=asr_engine,
        transcript=transcript,
        summary=summary,
        decisions=decisions,
        actions=actions,
        keywords=keywords,
        degraded=degraded,
    )
    row["ms"] = ms
    return row
