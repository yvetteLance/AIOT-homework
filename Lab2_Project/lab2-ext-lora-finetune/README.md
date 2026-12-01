# Lab 2 延伸实验：Qwen3.5-0.8B LoRA 参数高效微调

本目录对应《实验二的延伸实验 - TRAE IDE 大模型 LoRA 微调实验》，实现 **公开数据清洗 → LoRA 微调 → GGUF 适配器转换 → `llama-server --lora` 挂载部署 → 8 题微调前后对比** 全流程。

## 关联外部资源（未直接上传至 Git，可通过脚本自动拉取）

| 资源 | 来源地址 | 本地目标路径 | 获取方式 |
| :--- | :--- | :--- | :--- |
| Python 训练依赖 (`lab2-ext`) | PyTorch CUDA 11.8 + PyPI | Conda 环境 `lab2-ext` | 运行 `scripts\step0_setup_env.bat` |
| `llama.cpp` 转换脚本 (`convert_lora_to_gguf.py`) | `https://github.com/ggml-org/llama.cpp` | `llama.cpp-src/` | 运行 `scripts\step0_setup_env.bat` |
| 训练用原始权重（HF 格式） | `https://modelscope.cn/models/Qwen/Qwen3.5-0.8B` | `models/Qwen3.5-0.8B-hf/` | 运行 `scripts\step1_download_models.bat` |
| 部署用高精度基座 (`Q8_0`) | `https://modelscope.cn/models/unsloth/Qwen3.5-0.8B-GGUF` | `models/Qwen3.5-0.8B-Q8_0.gguf` | 运行 `scripts\step1_download_models.bat` |
| 公开指令数据集 (`alpaca-gpt4-data-zh`) | `https://modelscope.cn/datasets/AI-ModelScope/alpaca-gpt4-data-zh` | `data/train.csv` → `data/public_chat.jsonl` | 运行 `python scripts\prepare_public_data.py` |

> **注**：仓库已直接保留抽样后的 500 条训练集 `data/public_chat.jsonl`、完整训练日志 `output/train_log.txt` 以及微调前后对比记录 `output/baseline_test.txt` / `output/finetuned_test.txt`。

## 复现运行顺序

```powershell
# 步骤 0：搭建 Conda 环境与克隆 llama.cpp-src
scripts\step0_setup_env.bat

# 步骤 1：从 ModelScope 下载 HF 原始权重与 Q8_0 部署基座
scripts\step1_download_models.bat

# 步骤 2：数据清洗抽样并执行 LoRA 微调（产出 output/lora-adapter）
scripts\step2_train.bat

# 步骤 3：将 safetensors 适配器转换为 GGUF（产出 output/public-lora.gguf）
scripts\step3_export_adapter.bat

# 步骤 4：挂载 LoRA 启动 llama-server（8080 端口），并运行 8 题对比测试
scripts\step4_serve_lora.bat
python scripts\chat_test.py --mode finetuned
```
