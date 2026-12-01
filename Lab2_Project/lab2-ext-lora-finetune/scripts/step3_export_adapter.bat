@echo off
chcp 65001 >nul
cd /d "%~dp0.."
call conda activate lab2-ext

python llama.cpp-src\convert_lora_to_gguf.py output\lora-adapter ^
  --base models\Qwen3.5-0.8B-hf ^
  --outfile output\public-lora.gguf --outtype f16

echo [完成] LoRA 适配器 GGUF: output\public-lora.gguf
pause
