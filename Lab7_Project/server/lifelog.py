"""Structured lifelog parser (/api/lifelog/parse)."""
from __future__ import annotations

import time
from typing import Any

from json_llm import parse_json_with_retry

DEFAULT_CATEGORIES = ["工作", "学习", "健康", "家庭", "财务", "旅行", "其他"]

SYSTEM_PROMPT = (
    "你是个人生活记录结构化助手。请仅输出一个合法 JSON 对象，字段如下：\n"
    '{"title":"简短标题","category":"工作|学习|健康|家庭|财务|旅行|其他","tags":["标签1","标签2"],"mood":"情绪词","actions":["待办1"]}\n'
    "注意 category 必须严格从上述 7 个中文词中选择，tags 与 actions 必须是 JSON 数组。\n/no_think"
)


def _norm_list(val: Any) -> list[str]:
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    if isinstance(val, str) and val.strip():
        return [s.strip() for s in val.replace("，", ",").split(",") if s.strip()]
    return []


def _rule_category(text: str, allowed: list[str]) -> str:
    rules = [
        ("健康", ("跑", "运动", "健身", "睡", "医院", "体检", "喝水")),
        ("学习", ("复习", "实验", "论文", "作业", "课程", "读书", "代码")),
        ("工作", ("开会", "项目", "加班", "汇报", "需求", "上线")),
        ("家庭", ("爸妈", "家人", "做饭", "买菜", "打扫")),
        ("财务", ("花", "消费", "报销", "工资", "理财", "买单")),
        ("旅行", ("机票", "高铁", "酒店", "旅游", "景点", "出发")),
    ]
    for cat, kws in rules:
        if cat in allowed and any(k in text for k in kws):
            return cat
    return "其他" if "其他" in allowed else allowed[-1]


async def parse_lifelog(llm: Any, store: Any, payload: dict, allowed_categories: list[str], mock: bool) -> dict:
    text = str(payload.get("text", "")).strip()
    asr_engine = str(payload.get("asr_engine", "server")).strip() or "server"
    allowed = allowed_categories or DEFAULT_CATEGORIES

    t0 = time.perf_counter()
    if mock or llm.__class__.__name__ == "MockLLM":
        cat = _rule_category(text, allowed)
        title = text[:16] + ("…" if len(text) > 16 else "")
        tags = [cat, "语音记录"]
        mood = "积极" if "开心" in text or "完成" in text else "平和"
        actions = ["明天继续保持"] if cat == "健康" else []
        degraded = False
    else:
        parsed, raw = await parse_json_with_retry(llm, SYSTEM_PROMPT, f"记录内容：{text}")
        if parsed is not None:
            cat_raw = str(parsed.get("category", "")).strip()
            cat = cat_raw if cat_raw in allowed else _rule_category(text, allowed)
            title = str(parsed.get("title", "")).strip() or text[:18]
            tags = _norm_list(parsed.get("tags")) or [cat]
            mood = str(parsed.get("mood", "")).strip() or "平和"
            actions = _norm_list(parsed.get("actions"))
            degraded = False
        else:
            cat = _rule_category(text, allowed)
            title = text[:18]
            tags = [cat]
            mood = "平和"
            actions = []
            degraded = True

    ms = round((time.perf_counter() - t0) * 1000, 1)
    row = store.insert_lifelog(
        raw_text=text,
        title=title,
        category=cat,
        tags=tags,
        mood=mood,
        actions=actions,
        asr_engine=asr_engine,
        degraded=degraded,
    )
    row["ms"] = ms
    return row
