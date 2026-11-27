"""Compliant crawler for Lab 1 (Section 4.1).

Covers all four required source categories:
1. 电商平台/开源硬件 (Waveshare ESP32-S3, ESP32基础版, STM32, nRF52840, RP2040 + compliance probe)
2. 技术社区 (GitHub public API across 4 MCU families + 21IC)
3. 行业公开报告/资讯 (Espressif Newsroom, Eefocus, 21IC IoT/AIoT summaries)
4. 元器件平台 (Espressif SoC/Module specs + Waveshare BOM sensor/display/audio/camera modules)
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

import pandas as pd
from bs4 import BeautifulSoup

from common import (
    ALL_COMPETITOR_FIELDS,
    DATA_RAW_DIR,
    anonymize_text,
    check_robots_allowed,
    now_str,
    polite_get,
)

# 竞品覆盖四大主控芯片：ESP32/ESP32-S3, STM32, nRF52840, RP2040
CHIP_KEYWORDS = [
    ("ESP32-S3", "xiaozhi-esp32 OR esp32-s3 wearable OR esp32-s3 voice camera"),
    ("ESP32", "esp32 portable voice sensor device"),
    ("STM32", "stm32f4 portable sensor voice wearable"),
    ("nRF52840", "nrf52840 wearable sensor ble portable"),
    ("RP2040", "rp2040 portable sensor display handheld"),
]

BOM_FIELDS = [
    "模块",
    "选型",
    "关键参数",
    "参考单价(元)",
    "参数来源平台",
    "来源URL",
    "采集时间",
]

REPORT_FIELDS = [
    "报告/资讯标题",
    "发布平台",
    "主题标签",
    "核心观点摘要",
    "来源URL",
    "采集时间",
]


def probe_platform_compliance() -> list[dict[str, str]]:
    """Probe robots.txt & public accessibility for required platforms."""
    targets = [
        ("电商平台", "淘宝", "https://s.taobao.com/search?q=ESP32"),
        ("电商平台", "京东", "https://search.jd.com/Search?keyword=ESP32"),
        ("电商平台", "拼多多", "https://mobile.yangkeduo.com/"),
        ("电商平台(开源硬件)", "微雪电子(Waveshare)", "https://www.waveshare.net/left_column/ESP32-Board-Kit.htm"),
        ("电商平台(开源硬件)", "Seeed Studio", "https://www.seeedstudio.com/catalogsearch/result/?q=XIAO+ESP32S3"),
        ("技术社区", "GitHub API", "https://api.github.com/search/repositories?q=xiaozhi-esp32&per_page=3"),
        ("技术社区", "CSDN", "https://so.csdn.net/so/search?q=ESP32-S3"),
        ("技术社区", "电子发烧友", "https://www.elecfans.com/"),
        ("技术社区", "21IC", "https://www.21ic.com/"),
        ("行业资讯", "与非网(Eefocus)", "https://www.eefocus.com/"),
        ("元器件平台", "乐鑫官网(Espressif)", "https://www.espressif.com/zh-hans/products/socs/esp32-s3"),
        ("元器件平台", "立创商城", "https://www.szlcsc.com/"),
        ("元器件平台", "DigiKey", "https://www.digikey.cn/"),
    ]
    logs: list[dict[str, str]] = []
    for category, name, url in targets:
        allowed, robots_msg = check_robots_allowed(url)
        status = robots_msg
        if allowed:
            extra = {"Accept": "application/vnd.github+json"} if "api.github.com" in url else None
            resp, req_status = polite_get(url, delay_seconds=1.5, extra_headers=extra)
            status = f"{req_status} (HTTP {resp.status_code})" if resp is not None else req_status
        logs.append(
            {
                "数据源类别": category,
                "平台": name,
                "入口URL": url,
                "robots允许": str(allowed),
                "试抓状态": status,
                "检测时间": now_str(),
            }
        )
        print(f"[{category}] {name}: robots={allowed} | {status}")
    return logs


def crawl_github_projects(per_chip: int = 2) -> list[dict[str, Any]]:
    """Fetch open-source portable AIoT/hardware projects across 4 MCU families via GitHub public API."""
    rows: list[dict[str, Any]] = []
    for chip, query in CHIP_KEYWORDS:
        resp, status = polite_get(
            "https://api.github.com/search/repositories",
            params={"q": query, "sort": "stars", "order": "desc", "per_page": per_chip},
            delay_seconds=2.0,
            extra_headers={"Accept": "application/vnd.github+json"},
        )
        if resp is None:
            print(f"GitHub query skipped for {chip}: {status}")
            continue
        data = resp.json()
        for item in data.get("items", []):
            desc = anonymize_text(item.get("description") or "")
            topics = ", ".join(item.get("topics", [])[:5])
            rows.append(
                {
                    "产品型号": item.get("name", ""),
                    "主控芯片": chip,
                    "多模态功能": topics or "待从硬件资料补充",
                    "硬件配置": desc[:140],
                    "产品尺寸": "待从规格书/电商补充",
                    "重量": "待从规格书/电商补充",
                    "售价": "开源方案(BOM待核)",
                    "销量": f"GitHub Stars: {item.get('stargazers_count', 0)}",
                    "用户评分": f"Forks: {item.get('forks_count', 0)}",
                    "差评痛点": "待结合Issues/社区评论补充",
                    "迭代版本": item.get("default_branch", "main"),
                    "量产方案": f"开源硬件/参考设计 ({item.get('license', {}).get('spdx_id', 'Open') if item.get('license') else 'Open'})",
                    "数据源类别": "技术社区",
                    "平台": "GitHub",
                    "来源URL": item.get("html_url", ""),
                    "采集时间": now_str(),
                }
            )
    return rows


def crawl_waveshare_products() -> list[dict[str, Any]]:
    """Fetch sample public product specs from Waveshare CN across ESP32-S3, ESP32基础版, STM32, nRF52840, RP2040."""
    sample_pages = [
        ("ESP32-S3", "https://www.waveshare.net/shop/ESP32-S3-Touch-LCD-1.28.htm", "屏幕交互+六轴姿态传感"),
        ("ESP32-S3", "https://www.waveshare.net/shop/ESP32-S3-Touch-LCD-1.85C-BOX.htm", "语音交互+触控显示+带壳随身"),
        ("ESP32(基础版)", "https://www.waveshare.net/shop/e-Paper-ESP32-Driver-Board.htm", "Wi-Fi4+BLE无线驱动(无摄像头/语音)"),
        ("STM32(F4系列)", "https://www.waveshare.net/shop/Core405R.htm", "高性能MCU核心板(需外置无线模块)"),
        ("STM32(F4系列)", "https://www.waveshare.net/shop/STM32F4Discovery.htm", "带音频DAC/MEMS麦克风/加速度计(无原生无线)"),
        ("nRF52840", "https://www.waveshare.net/shop/NRF52840-Eval-Kit.htm", "BLE5.0低功耗无线传输"),
        ("RP2040", "https://www.waveshare.net/shop/RP2040-LCD-1.28.htm", "屏幕显示+六轴姿态传感(无原生无线)"),
    ]
    rows: list[dict[str, Any]] = []
    for chip, url, modal in sample_pages:
        resp, status = polite_get(url, delay_seconds=1.5)
        if resp is None:
            print(f"[Waveshare] {url} -> {status}")
            continue
        soup = BeautifulSoup(resp.text, "html.parser")
        title = soup.title.get_text(strip=True) if soup.title else url.rsplit("/", 1)[-1]
        meta_desc = ""
        meta_tag = soup.find("meta", attrs={"name": "description"})
        if meta_tag and meta_tag.get("content"):
            meta_desc = meta_tag["content"]
        model_code = url.rsplit("/", 1)[-1].replace(".htm", "")
        rows.append(
            {
                "产品型号": model_code,
                "主控芯片": chip,
                "多模态功能": modal,
                "硬件配置": anonymize_text(meta_desc or title)[:150],
                "产品尺寸": "待从规格图/手动核验补充",
                "重量": "待从手动核验补充",
                "售价": "动态加载(需浏览器核验)",
                "销量": "需电商平台补充",
                "用户评分": "需电商平台补充",
                "差评痛点": "待结合淘宝/京东评论补充",
                "迭代版本": "标准版/开发套件",
                "量产方案": "开源硬件商规级小批量量产",
                "数据源类别": "电商平台(开源硬件)",
                "平台": "微雪电子(Waveshare)",
                "来源URL": url,
                "采集时间": now_str(),
            }
        )
    return rows


def crawl_industry_reports() -> list[dict[str, Any]]:
    """Fetch public industry news & AIoT technical trend summaries."""
    reports: list[dict[str, Any]] = []

    # 1. 乐鑫官网新闻室 (Espressif Newsroom)
    news_url = "https://www.espressif.com/zh-hans/company/newsroom/news"
    resp, status = polite_get(news_url, delay_seconds=1.5)
    if resp is not None:
        soup = BeautifulSoup(resp.text, "html.parser")
        seen: set[str] = set()
        for a in soup.select('a[href*="/news/"]'):
            title = anonymize_text(a.get_text(strip=True))
            href = a.get("href", "").split("?")[0]
            if len(title) < 8 or href in seen:
                continue
            seen.add(href)
            full_url = urljoin("https://www.espressif.com", href)
            reports.append(
                {
                    "报告/资讯标题": title,
                    "发布平台": "乐鑫官网(Espressif)",
                    "主题标签": "AIoT/ESP32生态/Matter/BLE",
                    "核心观点摘要": f"官方行业动态：{title}（可点开链接提取具体技术参数与行业背景）",
                    "来源URL": full_url,
                    "采集时间": now_str(),
                }
            )
            if len(reports) >= 6:
                break
    else:
        print(f"[Industry/Espressif] {status}")

    # 2. 与非网 (Eefocus) & 21IC 公开 IoT/MCU 首页动态
    for platform, base_url in [
        ("与非网(Eefocus)", "https://www.eefocus.com/"),
        ("21IC电子网", "https://www.21ic.com/"),
    ]:
        r, st = polite_get(base_url, delay_seconds=1.5)
        if r is None:
            print(f"[Industry/{platform}] {st}")
            continue
        sp = BeautifulSoup(r.text, "html.parser")
        count = 0
        for a in sp.select("a[href]"):
            title = anonymize_text(a.get_text(strip=True))
            href = a.get("href", "")
            if len(title) < 12 or not any(
                kw in title.upper() for kw in ["ESP32", "AI", "物联网", "IOT", "MCU", "边缘", "传感器", "低功耗", "大模型"]
            ):
                continue
            full_url = urljoin(base_url, href)
            reports.append(
                {
                    "报告/资讯标题": title,
                    "发布平台": platform,
                    "主题标签": "物联网/MCU/AIoT行业动态",
                    "核心观点摘要": f"公开行业报道标题：{title}",
                    "来源URL": full_url,
                    "采集时间": now_str(),
                }
            )
            count += 1
            if count >= 4:
                break

    return reports


def crawl_bom_components() -> list[dict[str, Any]]:
    """Fetch public component/module specifications mapped to Table 5 BOM modules."""
    bom_targets = [
        (
            "主控",
            "ESP32-S3 SoC/WROOM-1",
            "乐鑫官网(Espressif)",
            "https://www.espressif.com/zh-hans/products/socs/esp32-s3",
            "约16元(待立创核验)",
        ),
        (
            "语音",
            "WM8960 Audio / 麦克风参考方案",
            "微雪电子(Waveshare)",
            "https://www.waveshare.net/shop/WM8960-Audio-Board.htm",
            "约2元(驻极体MIC+降噪, 待核验)",
        ),
        (
            "图像",
            "OV5640 / OV2640 摄像头模块参考",
            "微雪电子(Waveshare)",
            "https://www.waveshare.net/shop/OV5640-Camera-Board-A.htm",
            "约8元(OV2640模组, 待立创核验)",
        ),
        (
            "姿态",
            "10-DOF IMU (MPU9250/MPU6050参考)",
            "微雪电子(Waveshare)",
            "https://www.waveshare.net/shop/10-DOF-IMU-Sensor-C.htm",
            "约5元(MPU6050裸片/模组, 待核验)",
        ),
        (
            "显示",
            "0.96inch-LCD-Module (SPI彩色屏)",
            "微雪电子(Waveshare)",
            "https://www.waveshare.net/shop/0.96inch-LCD-Module.htm",
            "约8元(裸屏模组, 待立创核验)",
        ),
    ]

    rows: list[dict[str, Any]] = []
    for module_name, model_name, platform, url, price_note in bom_targets:
        resp, status = polite_get(url, delay_seconds=1.5)
        spec_text = ""
        if resp is not None:
            soup = BeautifulSoup(resp.text, "html.parser")
            meta = soup.find("meta", attrs={"name": "description"})
            if meta and meta.get("content"):
                spec_text = anonymize_text(meta["content"])
            elif soup.title:
                spec_text = anonymize_text(soup.title.get_text(strip=True))
        else:
            spec_text = f"抓取状态: {status} (请手动核验参数)"

        rows.append(
            {
                "模块": module_name,
                "选型": model_name,
                "关键参数": spec_text[:160],
                "参考单价(元)": price_note,
                "参数来源平台": platform,
                "来源URL": url,
                "采集时间": now_str(),
            }
        )

    # 补充立创商城/Datasheet检索入口，提示温湿度/电源/结构件在表5模板中完成核价
    lcsc_url = "https://www.szlcsc.com/"
    lcsc_resp, lcsc_status = polite_get(lcsc_url, delay_seconds=1.5)
    lcsc_note = "立创商城首页可访问(HTTP 200)" if lcsc_resp is not None else lcsc_status
    for mod, sel, spec, price in [
        ("温湿度", "SHT30", f"精度±0.3℃/±2%RH, I2C接口 ({lcsc_note})", "约6元(待立创核价)"),
        ("电源", "3.7V 400mAh锂电 + TP4056", "Type-C充电, 过充/过压/过流保护", "约6元(待核价)"),
        ("结构", "ABS卡扣外壳 + 硅胶件", "阻燃、防滑、生活防水结构件", "约4元(开模/3D打印摊销)"),
    ]:
        rows.append(
            {
                "模块": mod,
                "选型": sel,
                "关键参数": spec,
                "参考单价(元)": price,
                "参数来源平台": "立创商城/供应链调研",
                "来源URL": lcsc_url,
                "采集时间": now_str(),
            }
        )

    return rows


def main() -> None:
    DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)

    print("=== 1. 检测目标平台合规性与可访问性 ===")
    probe_logs = probe_platform_compliance()
    pd.DataFrame(probe_logs).to_csv(DATA_RAW_DIR / "platform_compliance_log.csv", index=False, encoding="utf-8-sig")

    print("\n=== 2. 小批量采集技术社区开源硬件方案 (GitHub API) ===")
    github_rows = crawl_github_projects(per_chip=2)
    df_gh = pd.DataFrame(github_rows, columns=ALL_COMPETITOR_FIELDS)
    df_gh.to_csv(DATA_RAW_DIR / "github_competitors_raw.csv", index=False, encoding="utf-8-sig")
    print(f"保存 GitHub 原始数据: {len(df_gh)} 条 -> {DATA_RAW_DIR / 'github_competitors_raw.csv'}")

    print("\n=== 3. 小批量采集微雪电子全系竞品 (ESP32-S3 / ESP32基础版 / STM32 / nRF52840 / RP2040) ===")
    ws_rows = crawl_waveshare_products()
    df_ws = pd.DataFrame(ws_rows, columns=ALL_COMPETITOR_FIELDS)
    df_ws.to_csv(DATA_RAW_DIR / "waveshare_competitors_raw.csv", index=False, encoding="utf-8-sig")
    print(f"保存 Waveshare 原始数据: {len(df_ws)} 条 -> {DATA_RAW_DIR / 'waveshare_competitors_raw.csv'}")

    print("\n=== 4. 小批量采集公开行业报告与技术资讯 ===")
    report_rows = crawl_industry_reports()
    df_rep = pd.DataFrame(report_rows, columns=REPORT_FIELDS)
    df_rep.to_csv(DATA_RAW_DIR / "industry_reports_raw.csv", index=False, encoding="utf-8-sig")
    print(f"保存行业资讯原始数据: {len(df_rep)} 条 -> {DATA_RAW_DIR / 'industry_reports_raw.csv'}")

    print("\n=== 5. 小批量采集元器件 BOM 规格 (对应实验报告表 5) ===")
    bom_rows = crawl_bom_components()
    df_bom = pd.DataFrame(bom_rows, columns=BOM_FIELDS)
    df_bom.to_csv(DATA_RAW_DIR / "bom_components_raw.csv", index=False, encoding="utf-8-sig")
    print(f"保存 BOM 元器件原始数据: {len(df_bom)} 条 -> {DATA_RAW_DIR / 'bom_components_raw.csv'}")

    # 同步导出结构化 JSON 备查
    summary = {
        "generated_at": now_str(),
        "github_rows": len(df_gh),
        "waveshare_rows": len(df_ws),
        "industry_report_rows": len(df_rep),
        "bom_rows": len(df_bom),
    }
    with open(DATA_RAW_DIR / "crawl_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
