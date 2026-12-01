# -*- coding: utf-8 -*-
"""
使用 transformers + PEFT + TRL 对 Qwen3.5-0.8B 进行 LoRA 参数高效微调。
数据读取自 data/public_chat.jsonl，训练完成后适配器保存至 output/lora-adapter。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import torch
from datasets import Dataset
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoModelForImageTextToText, AutoTokenizer
from trl import SFTConfig, SFTTrainer

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "public_chat.jsonl"
BASE_MODEL_DIR = ROOT_DIR / "models" / "Qwen3.5-0.8B-hf"
ADAPTER_OUT_DIR = ROOT_DIR / "output" / "lora-adapter"
PREPARE_SCRIPT = ROOT_DIR / "scripts" / "prepare_public_data.py"

TARGET_SUFFIXES = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")


def pick_target_modules(model) -> list[str]:
    """筛选语言主干网络中的 attention 与 FFN 线性投影层，避免注入视觉塔或融合输入层。"""
    matched = []
    for name, module in model.named_modules():
        if not isinstance(module, torch.nn.Linear):
            continue
        if "visual" in name or "mtp" in name:
            continue
        if name.split(".")[-1] in TARGET_SUFFIXES:
            matched.append(name)
    if not matched:
        raise RuntimeError("未匹配到任何目标投影层，请检查模型结构。")
    return matched


def load_prompt_completion_dataset(tokenizer) -> Dataset:
    if not DATA_FILE.exists():
        print("[数据] 未发现 data/public_chat.jsonl，自动执行数据准备脚本...")
        subprocess.run([sys.executable, str(PREPARE_SCRIPT)], check=True)

    rows = []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            msgs = obj["messages"]
            prompt = tokenizer.apply_chat_template(
                msgs[:-1],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
            completion = msgs[-1]["content"].strip() + tokenizer.eos_token + "\n"
            rows.append({"prompt": prompt, "completion": completion})

    print(f"[数据] 共 {len(rows)} 条样本")
    return Dataset.from_list(rows)


def main():
    parser = argparse.ArgumentParser(description="Qwen3.5-0.8B LoRA 微调脚本")
    parser.add_argument("--epochs", type=float, default=2.0, help="训练轮数，默认 2")
    parser.add_argument("--lr", type=float, default=2e-4, help="学习率，默认 2e-4")
    parser.add_argument("--r", type=int, default=16, help="LoRA 秩 r，默认 16")
    parser.add_argument("--batch-size", type=int, default=2, help="单卡 batch size，默认 2")
    parser.add_argument("--grad-accum", type=int, default=8, help="梯度累积步数，默认 8")
    parser.add_argument("--max-len", type=int, default=512, help="最大序列长度，默认 512")
    parser.add_argument("--unsloth", action="store_true", help="可选：尝试使用 unsloth 加速")
    args = parser.parse_args()

    if args.unsloth:
        try:
            import unsloth  # noqa: F401
            print("[加速] 检测到 unsloth，可启用加速环境。")
        except ImportError:
            print("[提示] 当前环境未安装 unsloth，自动回退至标准 PEFT + TRL 路线。")

    print("=" * 60)
    tokenizer = AutoTokenizer.from_pretrained(str(BASE_MODEL_DIR))
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    dataset = load_prompt_completion_dataset(tokenizer)

    use_bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    dtype = torch.bfloat16 if use_bf16 else (torch.float16 if torch.cuda.is_available() else torch.float32)

    try:
        model = AutoModelForImageTextToText.from_pretrained(
            str(BASE_MODEL_DIR),
            dtype=dtype,
            device_map="auto" if torch.cuda.is_available() else None,
        )
    except Exception:
        model = AutoModelForCausalLM.from_pretrained(
            str(BASE_MODEL_DIR),
            dtype=dtype,
            device_map="auto" if torch.cuda.is_available() else None,
        )

    model.config.use_cache = False

    # LoRA 关键配置
    lora_cfg = LoraConfig(
        r=args.r,
        lora_alpha=args.r * 2,
        lora_dropout=0.05,
        target_modules=pick_target_modules(model),
        task_type="CAUSAL_LM",
    )
    model = get_peft_model(model, lora_cfg)

    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total_params = sum(p.numel() for p in model.parameters())
    print(
        f"[LoRA] 可训练参数: {trainable_params / 1e6:.2f}M / 总参数: {total_params / 1e6:.2f}M "
        f"({trainable_params / total_params * 100:.3f}%)"
    )

    ADAPTER_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_dir = ROOT_DIR / "output" / "_checkpoints"

    sft_config = SFTConfig(
        output_dir=str(ckpt_dir),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=3,
        logging_steps=5,
        save_strategy="no",
        bf16=use_bf16,
        fp16=(torch.cuda.is_available() and not use_bf16),
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_length=args.max_len,
        completion_only_loss=True,
        packing=False,
        report_to="none",
        seed=42,
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=dataset,
        processing_class=tokenizer,
    )

    train_result = trainer.train()
    print(train_result.metrics)

    model.save_pretrained(str(ADAPTER_OUT_DIR))
    tokenizer.save_pretrained(str(ADAPTER_OUT_DIR))
    print(f"[完成] LoRA 适配器已保存到: {ADAPTER_OUT_DIR}")


if __name__ == "__main__":
    main()
