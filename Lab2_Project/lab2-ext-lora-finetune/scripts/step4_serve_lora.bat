@echo off
chcp 65001 >nul
cd /d "%~dp0.."

set "BASE_GGUF=models\Qwen3.5-0.8B-Q8_0.gguf"
if not exist "%BASE_GGUF%" (
    echo [提示] 未找到 Q8_0 基座，自动回退使用主实验的 Q4_K_M 基座...
    set "BASE_GGUF=..\models\Qwen3.5-0.8B-Q4_K_M.gguf"
)

llama-server -m "%BASE_GGUF%" ^
  --lora output\public-lora.gguf ^
  --host 0.0.0.0 --port 8080 -c 2048 --jinja
pause
