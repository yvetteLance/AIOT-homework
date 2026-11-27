"""Dynamic page crawler using Selenium + Microsoft Edge for Lab 1 (Section 4.1).

Modes:
1. Default (automatic): Crawls public, robots-allowed dynamic pages (Waveshare & Seeed Studio)
   to capture JS-rendered prices, dimensions, and specs across all target MCU families.
2. Interactive (--interactive --url <URL>): Opens a visible Edge window with a dedicated
   local profile so the user can manually review/sign in on a page and capture visible text
   after confirming content is loaded (never automates login or CAPTCHA solving).
"""

from __future__ import annotations

import argparse
import re
import time
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from common import (
    ALL_COMPETITOR_FIELDS,
    DATA_RAW_DIR,
    PROJECT_ROOT,
    anonymize_text,
    check_robots_allowed,
    now_str,
)

WAVESHARE_TARGETS = [
    ("ESP32-S3", "https://www.waveshare.net/shop/ESP32-S3-Touch-LCD-1.28.htm", "屏幕交互+六轴姿态传感"),
    ("ESP32-S3", "https://www.waveshare.net/shop/ESP32-S3-Touch-LCD-1.85C-BOX.htm", "语音交互+触控显示+带壳随身"),
    ("ESP32(基础版)", "https://www.waveshare.net/shop/e-Paper-ESP32-Driver-Board.htm", "Wi-Fi4+BLE无线驱动(无摄像头/语音)"),
    ("STM32(F4系列)", "https://www.waveshare.net/shop/Core405R.htm", "高性能MCU核心板(需外置无线模块)"),
    ("STM32(F4系列)", "https://www.waveshare.net/shop/STM32F4Discovery.htm", "带音频DAC/MEMS麦克风/加速度计(无原生无线)"),
    ("nRF52840", "https://www.waveshare.net/shop/NRF52840-Eval-Kit.htm", "BLE5.0低功耗无线传输"),
    ("RP2040", "https://www.waveshare.net/shop/RP2040-LCD-1.28.htm", "屏幕显示+六轴姿态传感(无原生无线)"),
]

SEEED_SEARCH_TARGETS = [
    ("ESP32-S3", "https://www.seeedstudio.com/catalogsearch/result/?q=XIAO+ESP32S3"),
    ("nRF52840", "https://www.seeedstudio.com/catalogsearch/result/?q=XIAO+nRF52840"),
    ("RP2040", "https://www.seeedstudio.com/catalogsearch/result/?q=XIAO+RP2040"),
]


def build_edge_driver(headless: bool = True, use_profile: bool = False) -> webdriver.Edge:
    """Create a standard Microsoft Edge WebDriver managed by Selenium Manager."""
    options = webdriver.EdgeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1366,900")
    if use_profile:
        profile_dir = PROJECT_ROOT / ".edge_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        options.add_argument(f"--user-data-dir={profile_dir}")
    driver = webdriver.Edge(options=options)
    driver.set_page_load_timeout(25)
    return driver


def extract_price_from_text(text: str) -> str:
    """Find non-zero CNY or USD price string from rendered page text."""
    normalized = re.sub(r"([￥¥$])\s+", r"\1", text)
    normalized = re.sub(r"(\d+)\s*\.\s*(\d+)", r"\1.\2", normalized)

    # 优先匹配明确带有“价格”标签的价格，跳过购物车“¥0 / ¥0.00”
    labeled = re.search(r"价格\s*([￥¥]\s*\d+(?:\.\d{1,2})?)", normalized)
    if labeled:
        val = labeled.group(1).replace(" ", "")
        if not re.fullmatch(r"[￥¥]0(?:\.0+)?", val):
            return val

    for pat in (
        r"[￥¥]\d+(?:\.\d{1,2})?",
        r"RMB\s*\d+(?:\.\d{1,2})?",
        r"\$\d+(?:\.\d{1,2})?",
    ):
        for m in re.finditer(pat, normalized):
            val = m.group(0).replace(" ", "")
            if not re.fullmatch(r"[￥¥$]0(?:\.0+)?", val):
                return val
    return "未公开标价(需询价/登录)"


def extract_dimensions(text: str) -> str:
    """Extract board/product dimensions in mm when present in rendered page text."""
    m = re.search(r"\d+(?:\.\d+)?\s*[×xX*]\s*\d+(?:\.\d+)?(?:\s*[×xX*]\s*\d+(?:\.\d+)?)?\s*mm", text)
    if m:
        return re.sub(r"\s+", "", m.group(0))
    return "见规格图/待补充"


def crawl_waveshare_dynamic(driver: webdriver.Edge) -> list[dict[str, Any]]:
    """Render Waveshare product pages with Edge and extract dynamic price & specs."""
    rows: list[dict[str, Any]] = []
    for chip, url, modal in WAVESHARE_TARGETS:
        allowed, reason = check_robots_allowed(url)
        if not allowed:
            print(f"[SKIP] {url} ({reason})")
            continue

        try:
            driver.get(url)
            WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            time.sleep(2.5)  # 等待 Ajax 价格接口完成 DOM 渲染
            driver.execute_script("window.scrollBy(0, 600);")
            time.sleep(1.0)
        except Exception as exc:
            print(f"[ERROR] {url}: {exc}")
            continue

        soup = BeautifulSoup(driver.page_source, "html.parser")
        body_text = soup.get_text(" ", strip=True)
        title = soup.title.get_text(strip=True) if soup.title else ""
        meta_desc = ""
        meta_tag = soup.find("meta", attrs={"name": "description"})
        if meta_tag and meta_tag.get("content"):
            meta_desc = meta_tag["content"]

        # 优先在价格区域元素查找，找不到再回退全局正文正则
        price_zone = " ".join(
            el.get_text(" ", strip=True)
            for el in soup.select(".price, .product-price, #price, [class*='price'], [id*='price']")
        )
        price_str = extract_price_from_text(price_zone) if price_zone else "未公开标价(需询价/登录)"
        if price_str.startswith("未公开"):
            price_str = extract_price_from_text(body_text)

        dims = extract_dimensions(body_text)
        model_code = url.rsplit("/", 1)[-1].replace(".htm", "")
        rows.append(
            {
                "产品型号": model_code,
                "主控芯片": chip,
                "多模态功能": modal,
                "硬件配置": anonymize_text(meta_desc or title)[:150],
                "产品尺寸": dims,
                "重量": "待称重/规格书补充",
                "售价": price_str,
                "销量": "官网未公开销量(待电商补充)",
                "用户评分": "官网未公开评分(待电商补充)",
                "差评痛点": "待结合电商/社区评论补充",
                "迭代版本": "标准版/开发套件",
                "量产方案": "开源硬件商规级小批量量产",
                "数据源类别": "电商平台(动态渲染-Selenium)",
                "平台": "微雪电子(Waveshare)",
                "来源URL": url,
                "采集时间": now_str(),
            }
        )
        print(f"[Waveshare Selenium] {model_code} | 售价={price_str} | 尺寸={dims}")
    return rows


def crawl_seeed_dynamic(driver: webdriver.Edge) -> list[dict[str, Any]]:
    """Render Seeed Studio search pages with Edge and extract visible product cards."""
    rows: list[dict[str, Any]] = []
    for chip, url in SEEED_SEARCH_TARGETS:
        allowed, reason = check_robots_allowed(url)
        if not allowed:
            print(f"[SKIP] {url} ({reason})")
            continue

        try:
            driver.get(url)
            WebDriverWait(driver, 15).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            time.sleep(3.5)
            driver.execute_script("window.scrollBy(0, 800);")
            time.sleep(1.5)
        except Exception as exc:
            print(f"[ERROR] {url}: {exc}")
            continue

        soup = BeautifulSoup(driver.page_source, "html.parser")
        lower_txt = soup.get_text(" ", strip=True)[:1500].lower()
        if any(m in lower_txt for m in ("verify you are human", "captcha", "cloudflare")):
            print(f"[BLOCKED] {url}: anti-bot challenge detected, stopping cleanly.")
            continue

        cards = soup.select(".product-item-info, .product-item, .ais-Hits-item, [class*='product-card']")
        added = 0
        for card in cards:
            link = card.select_one("a[href]")
            title_el = card.select_one(".product-item-link, h2, h3, .product-name, a[title]")
            price_el = card.select_one(".price, [class*='price']")
            name = title_el.get_text(strip=True) if title_el else (link.get_text(strip=True) if link else "")
            if len(name) < 4:
                continue
            price_str = extract_price_from_text(price_el.get_text(" ", strip=True)) if price_el else "待核验"
            href = link.get("href", url) if link else url
            if href.startswith("/"):
                href = "https://www.seeedstudio.com" + href
            rows.append(
                {
                    "产品型号": anonymize_text(name)[:60],
                    "主控芯片": chip,
                    "多模态功能": "详见商品页(XIAO系列便携硬件)",
                    "硬件配置": anonymize_text(name)[:140],
                    "产品尺寸": "待核验",
                    "重量": "待核验",
                    "售价": price_str,
                    "销量": "未公开(待补充)",
                    "用户评分": "未公开(待补充)",
                    "差评痛点": "待结合社区评论补充",
                    "迭代版本": "标准版",
                    "量产方案": "Seeed标准模块化量产",
                    "数据源类别": "电商平台(动态渲染-Selenium)",
                    "平台": "Seeed Studio",
                    "来源URL": href,
                    "采集时间": now_str(),
                }
            )
            added += 1
            if added >= 2:
                break
        print(f"[Seeed Selenium] {chip}: 采集 {added} 条 (候选卡片 {len(cards)} 个)")
    return rows


def run_interactive_capture(url: str, platform: str, chip: str, model_name: str) -> None:
    """Open a visible Edge browser so the user can manually verify/sign in and save visible text."""
    allowed, reason = check_robots_allowed(url)
    if not allowed:
        print(f"[COMPLIANCE STOP] 目标 URL 的 robots.txt 不允许抓取 ({reason})，已中止。")
        return

    driver = build_edge_driver(headless=False, use_profile=True)
    try:
        driver.get(url)
        print("\n请在弹出的 Edge 窗口中确认页面内容已完全加载（如需登录请自行登录；如遇验证码请终止）。")
        input("确认目标商品/评论内容已显示后，按 Enter 键采集当前可见 DOM 文本...")

        soup = BeautifulSoup(driver.page_source, "html.parser")
        visible_text = anonymize_text(soup.get_text(" ", strip=True))
        if any(m in visible_text[:1000] for m in ("请先登录", "安全验证", "验证码")):
            print("[BLOCKED] 当前页面仍处于登录或验证拦截状态，未保存。")
            return

        price_str = extract_price_from_text(visible_text)
        dims = extract_dimensions(visible_text)
        row = {
            "产品型号": model_name or (soup.title.get_text(strip=True)[:40] if soup.title else "未命名"),
            "主控芯片": chip,
            "多模态功能": "见可见摘要",
            "硬件配置": visible_text[:180],
            "产品尺寸": dims,
            "重量": "待核验",
            "售价": price_str,
            "销量": "见可见摘要",
            "用户评分": "见可见摘要",
            "差评痛点": visible_text[180:360],
            "迭代版本": "待核验",
            "量产方案": "待核验",
            "数据源类别": "电商平台(人工确认可见-Selenium)",
            "平台": platform,
            "来源URL": driver.current_url,
            "采集时间": now_str(),
        }
        out_path = DATA_RAW_DIR / "interactive_selenium_raw.csv"
        df_new = pd.DataFrame([row], columns=ALL_COMPETITOR_FIELDS)
        if out_path.exists():
            df_old = pd.read_csv(out_path, dtype=str).fillna("")
            df_new = pd.concat([df_old, df_new], ignore_index=True)
        df_new.to_csv(out_path, index=False, encoding="utf-8-sig")
        print(f"已脱敏保存至: {out_path}")
    finally:
        driver.quit()


def main() -> None:
    parser = argparse.ArgumentParser(description="Lab 1 Selenium Dynamic Crawler")
    parser.add_argument("--interactive", action="store_true", help="打开可见浏览器等待人工确认后再采集当前页面")
    parser.add_argument("--url", default="", help="交互模式目标URL")
    parser.add_argument("--platform", default="电商平台", help="平台名称")
    parser.add_argument("--chip", default="ESP32-S3", help="主控芯片标签")
    parser.add_argument("--model", default="", help="产品型号")
    args = parser.parse_args()

    DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)

    if args.interactive:
        if not args.url:
            raise SystemExit("交互模式需要传入 --url 参数")
        run_interactive_capture(args.url, args.platform, args.chip, args.model)
        return

    driver = build_edge_driver(headless=True, use_profile=False)
    try:
        rows: list[dict[str, Any]] = []
        rows.extend(crawl_waveshare_dynamic(driver))
        rows.extend(crawl_seeed_dynamic(driver))
        df = pd.DataFrame(rows, columns=ALL_COMPETITOR_FIELDS)
        out_path = DATA_RAW_DIR / "selenium_competitors_raw.csv"
        df.to_csv(out_path, index=False, encoding="utf-8-sig")
        print(f"保存 Selenium 动态采集原始数据: {len(df)} 条 -> {out_path}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
