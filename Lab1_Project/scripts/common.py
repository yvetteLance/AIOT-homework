"""Shared utilities for Lab 1 compliant crawling, anonymization, and logging."""

from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
MANUAL_TEMPLATE_DIR = PROJECT_ROOT / "data" / "manual_templates"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

USER_AGENT = "HITsz-AIOT-Lab1-ResearchBot/1.0 (Educational Research; respectful rate-limit)"

# 实验指导书 4.1.1 规定的 12 个核心抓取字段 + 溯源元数据
COMPETITOR_CORE_FIELDS = [
    "产品型号",
    "主控芯片",
    "多模态功能",
    "硬件配置",
    "产品尺寸",
    "重量",
    "售价",
    "销量",
    "用户评分",
    "差评痛点",
    "迭代版本",
    "量产方案",
]

COMPETITOR_META_FIELDS = [
    "数据源类别",
    "平台",
    "来源URL",
    "采集时间",
]

ALL_COMPETITOR_FIELDS = COMPETITOR_CORE_FIELDS + COMPETITOR_META_FIELDS

_ROBOTS_CACHE: dict[str, RobotFileParser | None] = {}
_LAST_REQUEST_TIME: dict[str, float] = {}

_SESSION = requests.Session()
_SESSION.mount(
    "https://",
    HTTPAdapter(max_retries=Retry(total=1, backoff_factor=0.3, status_forcelist=[500, 502, 503, 504])),
)


def now_str() -> str:
    """Return current timestamp formatted for report citations."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def check_robots_allowed(url: str, user_agent: str = USER_AGENT, timeout: int = 5) -> tuple[bool, str]:
    """Check robots.txt for the target URL without bypassing any restrictions."""
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    robots_url = f"{origin}/robots.txt"

    if origin not in _ROBOTS_CACHE:
        rp = RobotFileParser()
        rp.set_url(robots_url)
        try:
            resp = _SESSION.get(
                robots_url,
                headers={"User-Agent": user_agent, "Connection": "close"},
                timeout=timeout,
            )
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
                _ROBOTS_CACHE[origin] = rp
            elif resp.status_code in (401, 403):
                # 无法读取 robots.txt 且明确拒绝访问时保守处理
                _ROBOTS_CACHE[origin] = None
                return False, f"robots.txt HTTP {resp.status_code}"
            else:
                # 404 表示无 robots.txt 声明，允许公开页按礼貌限速访问
                rp.parse([])
                _ROBOTS_CACHE[origin] = rp
        except requests.RequestException as exc:
            _ROBOTS_CACHE[origin] = None
            return False, f"robots.txt check failed: {exc}"

    cached = _ROBOTS_CACHE[origin]
    if cached is None:
        return False, "robots.txt inaccessible"
    allowed = cached.can_fetch(user_agent, url)
    return allowed, "allowed" if allowed else "disallowed by robots.txt"


def polite_get(
    url: str,
    params: dict[str, Any] | None = None,
    delay_seconds: float = 1.5,
    timeout: int = 8,
    extra_headers: dict[str, str] | None = None,
) -> tuple[requests.Response | None, str]:
    """Perform a compliant, rate-limited GET request without bypassing auth/anti-bot checks."""
    allowed, reason = check_robots_allowed(url)
    if not allowed:
        return None, f"SKIP ({reason})"

    domain = urlparse(url).netloc
    elapsed = time.time() - _LAST_REQUEST_TIME.get(domain, 0.0)
    if elapsed < delay_seconds:
        time.sleep(delay_seconds - elapsed)

    headers = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "close",
    }
    if extra_headers:
        headers.update(extra_headers)

    try:
        resp = _SESSION.get(url, params=params, headers=headers, timeout=timeout)
        _LAST_REQUEST_TIME[domain] = time.time()
    except requests.RequestException as exc:
        return None, f"ERROR ({exc})"

    if resp.status_code in (401, 403, 429):
        return None, f"BLOCKED (HTTP {resp.status_code})"

    lowered = resp.text[:2000].lower()
    if any(marker in lowered for marker in ("captcha", "geetest", "验证码", "请先登录", "安全验证")):
        return None, "BLOCKED (login/captcha gate detected - skipping compliantly)"

    if resp.status_code >= 400:
        return None, f"ERROR (HTTP {resp.status_code})"

    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp, "OK"


def anonymize_text(text: str | None) -> str:
    """Remove or hash personally identifiable information from scraped text."""
    if not text:
        return ""
    cleaned = str(text)
    # 脱敏手机号、邮箱、@用户名、QQ/微信号线索
    cleaned = re.sub(r"1[3-9]\d{9}", "[PHONE_MASKED]", cleaned)
    cleaned = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[EMAIL_MASKED]", cleaned)
    cleaned = re.sub(r"@[\w\u4e00-\u9fff-]{1,30}", "@[USER_MASKED]", cleaned)
    cleaned = re.sub(r"(?:微信号?|WX|wx|QQ|qq)[:：\s]*[A-Za-z0-9_-]{5,20}", "[CONTACT_MASKED]", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def hash_user_id(raw_id: str | None) -> str:
    """Convert raw user handle to irreversible short SHA-256 tag."""
    if not raw_id:
        return "anon_unknown"
    digest = hashlib.sha256(str(raw_id).encode("utf-8")).hexdigest()[:10]
    return f"user_{digest}"
