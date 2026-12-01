# -*- coding: utf-8 -*-
"""
下载并清洗 AI-ModelScope/alpaca-gpt4-data-zh 公开中文指令数据集，
抽样 500 条（seed=42）并转换为 OpenAI messages 格式的 data/public_chat.jsonl。
"""
import json
import random
import re
import urllib.request
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RAW_CSV = DATA_DIR / "train.csv"
OUT_JSONL = DATA_DIR / "public_chat.jsonl"

DOWNLOAD_URL = "https://modelscope.cn/datasets/AI-ModelScope/alpaca-gpt4-data-zh/resolve/master/train.csv"
SYSTEM_PROMPT = "你是一个乐于助人的中文 AI 助手，回答要简洁准确。"
SAMPLE_SIZE = 500
SEED = 42
MAX_TOTAL_LEN = 800

ZH_PATTERN = re.compile(r"[\u4e00-\u9fff]")


def download_csv():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if RAW_CSV.exists() and RAW_CSV.stat().st_size > 1_000_000:
        print(f"[数据] 使用已存在原始文件: {RAW_CSV} ({RAW_CSV.stat().st_size / 1024 / 1024:.2f} MB)")
        return
    print(f"[数据] 正在下载: {DOWNLOAD_URL}")
    req = urllib.request.Request(DOWNLOAD_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(RAW_CSV, "wb") as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    print(f"[数据] 下载完成: {RAW_CSV} ({RAW_CSV.stat().st_size / 1024 / 1024:.2f} MB)")


def clean_and_sample():
    df = pd.read_csv(RAW_CSV)
    total_raw = len(df)

    # 兼容不同列名（alpaca-gpt4-data-zh 标准列名为 instruction, input, output）
    cols = {c.lower(): c for c in df.columns}
    inst_col = cols.get("instruction", df.columns[0])
    inp_col = cols.get("input")
    out_col = cols.get("output", df.columns[-1])

    records = []
    seen_questions = set()
    dropped_quality = 0
    dropped_dup = 0

    for _, row in df.iterrows():
        inst = "" if pd.isna(row[inst_col]) else str(row[inst_col]).strip()
        inp = "" if (inp_col is None or pd.isna(row[inp_col])) else str(row[inp_col]).strip()
        ans = "" if pd.isna(row[out_col]) else str(row[out_col]).strip()

        question = f"{inst}\n{inp}".strip() if inp else inst

        # 1. 剔除空样本
        if not question or not ans:
            dropped_quality += 1
            continue
        # 2. 剔除非中文样本
        if not ZH_PATTERN.search(question) or not ZH_PATTERN.search(ans):
            dropped_quality += 1
            continue
        # 3. 剔除超长样本（问+答 <= 800 字）
        if len(question) + len(ans) > MAX_TOTAL_LEN:
            dropped_quality += 1
            continue
        # 4. 按问题去重
        if question in seen_questions:
            dropped_dup += 1
            continue

        seen_questions.add(question)
        records.append({"user": question, "assistant": ans})

    print(
        f"[清洗] 原始样本 {total_raw} 条 | 剔除低质/超长/非中文 {dropped_quality} 条 | "
        f"去重 {dropped_dup} 条 | 保留有效样本 {len(records)} 条"
    )

    rng = random.Random(SEED)
    sampled = rng.sample(records, min(SAMPLE_SIZE, len(records)))

    with open(OUT_JSONL, "w", encoding="utf-8") as f:
        for item in sampled:
            obj = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": item["user"]},
                    {"role": "assistant", "content": item["assistant"]},
                ]
            }
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")

    print(f"[完成] 已抽样 {len(sampled)} 条 (seed={SEED}) 写入 -> {OUT_JSONL}")


if __name__ == "__main__":
    download_csv()
    clean_and_sample()
