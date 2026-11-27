"""Data cleaning, jieba pain-point extraction, and Chart 1 generation for Lab 1."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import jieba
import matplotlib
import matplotlib.pyplot as plt
import pandas as pd

from common import (
    ALL_COMPETITOR_FIELDS,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    MANUAL_TEMPLATE_DIR,
    OUTPUTS_DIR,
    anonymize_text,
    now_str,
)

matplotlib.use("Agg")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

PAIN_POINT_KEYWORDS = {
    "续航/功耗": ["续航", "电池", "掉电", "功耗", "待机", "充电", "小时", "没电"],
    "体积/便携": ["体积", "厚", "厚重", "太大", "笨重", "便携", "重量", "偏重", "口袋", "尺寸", "小型化"],
    "发热/散热": ["发热", "烫", "散热", "温升", "温漂", "死机", "卡顿"],
    "识别/降噪精度": ["识别", "误唤醒", "降噪", "噪音", "麦", "拾音", "模糊", "延迟", "不准", "准确率", "误差", "稳定性"],
    "外壳/结构": ["外壳", "表壳", "卡扣", "裸板", "飞线", "防尘", "防水", "防摔", "做工", "按键", "组装", "焊接"],
    "开源/扩展性": ["开源", "二次开发", "引脚", "接口", "固件", "教程", "文档", "生态", "门槛", "无线", "蓝牙", "射频"],
}

NEGATIVE_HINTS = ["差", "慢", "烫", "发热", "短", "卡", "糊", "断", "贵", "丑", "难", "漏", "缺", "坏"]
POSITIVE_HINTS = ["快", "稳", "轻", "小巧", "好用", "清晰", "开源", "便宜", "性价比", "流畅", "丰富"]


def parse_price(val: object) -> float | None:
    if pd.isna(val):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", str(val))
    return float(m.group(1)) if m else None


def normalize_chip_label(val: object) -> str:
    """Standardize MCU family labels into the 5 target categories."""
    s = str(val or "").strip()
    upper = s.upper()
    if "ESP32-S3" in upper or "ESP32S3" in upper:
        return "ESP32-S3"
    if "ESP32" in upper:
        return "ESP32"
    if "STM32" in upper:
        return "STM32"
    if "NRF52840" in upper:
        return "nRF52840"
    if "RP2040" in upper:
        return "RP2040"
    return s


def load_non_comment_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, dtype=str, comment="#").fillna("")
    return df


def clean_competitors() -> tuple[pd.DataFrame, dict]:
    frames = []
    # 按数据优先级合并：静态基础 < Selenium动态采集 < 人工核验模板，使动态价格覆盖占位符
    ordered_raw = [
        p for p in sorted(DATA_RAW_DIR.glob("*competitors*.csv"))
        if "selenium" not in p.name
    ] + [
        p for p in sorted(DATA_RAW_DIR.glob("*selenium*.csv"))
    ]
    for p in ordered_raw:
        frames.append(load_non_comment_csv(p))
    manual_comp = MANUAL_TEMPLATE_DIR / "ecommerce_manual_template.csv"
    if manual_comp.exists():
        frames.append(load_non_comment_csv(manual_comp))

    non_empty = [f for f in frames if not f.empty]
    df = pd.concat(non_empty, ignore_index=True) if non_empty else pd.DataFrame(columns=ALL_COMPETITOR_FIELDS)
    raw_count = len(df)
    if df.empty:
        return df, {"raw_rows": 0, "clean_rows": 0}

    for col in ALL_COMPETITOR_FIELDS:
        if col not in df.columns:
            df[col] = ""

    for col in ["产品型号", "主控芯片", "多模态功能", "硬件配置", "差评痛点", "量产方案"]:
        df[col] = df[col].map(anonymize_text)

    df["主控芯片"] = df["主控芯片"].map(normalize_chip_label)
    df = df[df["产品型号"].str.strip() != ""].copy()

    # 过滤长检索词模糊匹配引入的非目标芯片噪声（如 nRF52840 长词检索误召回图书/非目标芯片）
    noise_removed = 0
    if "芯片匹配校验" in df.columns:
        is_noise = df["芯片匹配校验"].str.contains("非目标芯片噪声", na=False)
        noise_removed = int(is_noise.sum())
        df = df[~is_noise].copy()
    if "主控芯片" in df.columns:
        df = df[df["主控芯片"] != "非目标芯片噪声"].copy()

    before_dedup = len(df)
    df = df.drop_duplicates(subset=["产品型号", "主控芯片"], keep="last").reset_index(drop=True)
    # 同步按来源URL去重（保留首次/优先级较高的主记录，过滤跨关键词重复广告置顶）
    has_item_url = df["来源URL"].str.contains(r"(?:item\.htm|item\.jd\.com|detail\.tmall\.com)", na=False, regex=True)
    df_items = df[has_item_url].drop_duplicates(subset=["来源URL"], keep="first")
    df_others = df[~has_item_url]
    df = pd.concat([df_items, df_others], ignore_index=True).reset_index(drop=True)
    df["售价_数值(元)"] = df["售价"].map(parse_price)

    DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = DATA_PROCESSED_DIR / "competitors_clean.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8-sig")

    stats = {
        "raw_rows": raw_count,
        "noise_filtered": noise_removed,
        "clean_rows": len(df),
        "dedup_removed": before_dedup - len(df),
        "chips_covered": sorted(df["主控芯片"].unique().tolist()),
        "generated_at": now_str(),
    }
    return df, stats


def analyze_pain_points(df_comp: pd.DataFrame) -> pd.DataFrame:
    texts: list[str] = []
    if not df_comp.empty and "差评痛点" in df_comp.columns:
        texts.extend(df_comp["差评痛点"].dropna().tolist())

    review_files = sorted(DATA_RAW_DIR.glob("*reviews*.csv")) + [MANUAL_TEMPLATE_DIR / "reviews_manual_template.csv"]
    for rev_path in review_files:
        df_rev = load_non_comment_csv(rev_path)
        if not df_rev.empty:
            for col in df_rev.columns:
                if "评论" in col:
                    texts.extend(df_rev[col].map(anonymize_text).tolist())

    category_counts: Counter[str] = Counter()
    sentiment_counts = {"正面倾向": 0, "负面倾向": 0, "中性/混合": 0}

    for t in texts:
        if not t or "待结合" in t:
            continue
        words = list(jieba.cut(t))
        joined = " ".join(words)
        for cat, kws in PAIN_POINT_KEYWORDS.items():
            if any(k in joined or k in t for k in kws):
                category_counts[cat] += 1
        neg_hit = any(k in t for k in NEGATIVE_HINTS)
        pos_hit = any(k in t for k in POSITIVE_HINTS)
        if neg_hit and not pos_hit:
            sentiment_counts["负面倾向"] += 1
        elif pos_hit and not neg_hit:
            sentiment_counts["正面倾向"] += 1
        else:
            sentiment_counts["中性/混合"] += 1

    rows = [
        {"痛点维度": k, "命中频次": v, "统计时间": now_str()}
        for k, v in category_counts.most_common()
    ]
    df_pain = pd.DataFrame(rows)
    df_pain.to_csv(DATA_PROCESSED_DIR / "pain_points_summary.csv", index=False, encoding="utf-8-sig")
    with open(DATA_PROCESSED_DIR / "sentiment_summary.json", "w", encoding="utf-8") as f:
        json.dump(sentiment_counts, f, ensure_ascii=False, indent=2)
    return df_pain


def plot_fig1(df_comp: pd.DataFrame, df_pain: pd.DataFrame) -> Path | None:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), dpi=150)

    # 左图：各主控芯片竞品数量分布
    if not df_comp.empty:
        chip_counts = df_comp["主控芯片"].value_counts()
        chip_counts.plot(kind="bar", ax=axes[0], color="#2B6CB0")
        axes[0].set_title("各主控芯片竞品样本分布")
        axes[0].set_xlabel("主控芯片")
        axes[0].set_ylabel("样本数量")
        axes[0].tick_params(axis="x", rotation=20)
    else:
        axes[0].set_title("暂无竞品数据")

    # 右图：用户痛点维度频次统计
    if not df_pain.empty:
        axes[1].barh(df_pain["痛点维度"], df_pain["命中频次"], color="#DD6B20")
        axes[1].set_title("用户反馈核心痛点分布")
        axes[1].set_xlabel("提及频次")
        axes[1].invert_yaxis()
    else:
        axes[1].set_title("待补充评论数据后生成痛点图")

    plt.tight_layout()
    out_path = OUTPUTS_DIR / "fig1_competitor_analysis.png"
    plt.savefig(out_path)
    plt.close(fig)
    return out_path


def export_bom_and_reports() -> dict[str, int]:
    """Clean BOM components (Table 5) and industry reports into processed outputs."""
    bom_raw = DATA_RAW_DIR / "bom_components_raw.csv"
    rep_raw = DATA_RAW_DIR / "industry_reports_raw.csv"
    counts = {"bom_rows": 0, "report_rows": 0}

    if bom_raw.exists():
        df_bom = pd.read_csv(bom_raw, dtype=str).fillna("")
        df_bom["参考单价_数值(元)"] = df_bom["参考单价(元)"].map(parse_price)
        df_bom.to_csv(DATA_PROCESSED_DIR / "bom_table5_clean.csv", index=False, encoding="utf-8-sig")
        counts["bom_rows"] = len(df_bom)

    if rep_raw.exists():
        df_rep = pd.read_csv(rep_raw, dtype=str).fillna("")
        df_rep = df_rep.drop_duplicates(subset=["报告/资讯标题"]).reset_index(drop=True)
        df_rep.to_csv(DATA_PROCESSED_DIR / "industry_reports_clean.csv", index=False, encoding="utf-8-sig")
        counts["report_rows"] = len(df_rep)

    return counts


def main() -> None:
    df_comp, stats = clean_competitors()
    df_pain = analyze_pain_points(df_comp)
    extra_counts = export_bom_and_reports()
    stats.update(extra_counts)
    fig_path = plot_fig1(df_comp, df_pain)

    with open(DATA_PROCESSED_DIR / "data_quality_report.json", "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print("清洗完成:", json.dumps(stats, ensure_ascii=False))
    if fig_path:
        print("图 1 已生成:", fig_path)


if __name__ == "__main__":
    main()
