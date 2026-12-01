# -*- coding: utf-8 -*-
"""
对当前运行在 8080 端口的 llama-server（基座模型或挂载 LoRA 模型）运行同一组 8 道测试问题，
并将完整回答分别保存至 output/baseline_test.txt 或 output/finetuned_test.txt。
"""
import argparse
import json
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT_DIR / "output"

API_URL = "http://localhost:8080/v1/chat/completions"
MODELS_URL = "http://localhost:8080/v1/models"
SYSTEM_PROMPT = "你是一个乐于助人的中文 AI 助手，回答要简洁准确。"

TEST_QUESTIONS = [
    ("第1题（人设与自我介绍）", "你好，请用一句话介绍你自己。"),
    ("第2题（科学事实问答）", "水的沸点是多少？高海拔地区会有什么变化？"),
    ("第3题（语言扩写）", "请将下面这句话扩写得更生动：“春天来了，花儿开了。”"),
    ("第4题（物联网概念）", "什么是物联网（IoT）？请举两个生活中的例子。"),
    ("第5题（科普解释）", "为什么天空是蓝色的？请用通俗的语言解释。"),
    ("第6题（实用建议）", "请总结养成高效学习习惯的三个实用建议。"),
    ("第7题（专业概念）", "什么是深度学习中的过拟合？如何缓解？"),
    ("第8题（超纲编程题）", "用 Python 写一个快速排序"),
]


def query_model(question: str, temperature: float = 0.2, max_tokens: int = 512) -> str:
    payload = {
        "model": "qwen3.5-0.8b",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    return res["choices"][0]["message"]["content"].strip()


def get_server_model_name() -> str:
    try:
        with urllib.request.urlopen(MODELS_URL, timeout=5) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        return info["data"][0]["id"]
    except Exception:
        return "unknown"


def main():
    parser = argparse.ArgumentParser(description="LoRA 微调前后 8 题对比测试脚本")
    parser.add_argument(
        "--mode",
        choices=["auto", "baseline", "finetuned"],
        default="auto",
        help="输出目标：baseline -> baseline_test.txt, finetuned -> finetuned_test.txt",
    )
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--max-tokens", type=int, default=512)
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    baseline_file = OUTPUT_DIR / "baseline_test.txt"
    finetuned_file = OUTPUT_DIR / "finetuned_test.txt"

    if args.mode == "baseline":
        out_file = baseline_file
        label = "基座模型（未挂载 LoRA）"
    elif args.mode == "finetuned":
        out_file = finetuned_file
        label = "微调模型（挂载 LoRA）"
    else:
        if not baseline_file.exists():
            out_file = baseline_file
            label = "基座模型（未挂载 LoRA）"
        else:
            out_file = finetuned_file
            label = "微调模型（挂载 LoRA）"

    model_id = get_server_model_name()
    lines = [
        f"================ {label} 测试记录 ================",
        f"服务端模型: {model_id}",
        f"System Prompt: {SYSTEM_PROMPT}",
        f"参数: temperature={args.temperature}, max_tokens={args.max_tokens}, enable_thinking=False",
        "=" * 60,
        "",
    ]

    print(f"[测试] 模式: {label} | 服务端模型: {model_id}")
    for idx, (tag, q) in enumerate(TEST_QUESTIONS, start=1):
        print(f"({idx}/{len(TEST_QUESTIONS)}) {tag}: {q}")
        try:
            ans = query_model(q, temperature=args.temperature, max_tokens=args.max_tokens)
        except Exception as e:
            ans = f"[请求失败: {e}]"
        block = f"【{tag}】\n【问】{q}\n【答】{ans}\n" + "-" * 50 + "\n"
        lines.append(block)
        print(f"  -> {ans[:120].replace(chr(10), ' ')}...")

    out_file.write_text("\n".join(lines), encoding="utf-8")
    print(f"[完成] 完整测试记录已保存至: {out_file}")


if __name__ == "__main__":
    main()
