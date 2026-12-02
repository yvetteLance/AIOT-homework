@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
set "MODEL_PATH=%SCRIPT_DIR%..\Lab2_Project\models\Qwen3.5-2B-Q4_K_M.gguf"
if not exist "%MODEL_PATH%" (
    set "MODEL_PATH=%SCRIPT_DIR%..\lab2\models\Qwen3.5-2B-Q4_K_M.gguf"
)

if not exist "%MODEL_PATH%" (
    echo [错误] 未找到模型文件 Qwen3.5-2B-Q4_K_M.gguf
    echo 请先下载模型并放入:
    echo   %SCRIPT_DIR%..\Lab2_Project\models\Qwen3.5-2B-Q4_K_M.gguf
    pause
    exit /b 1
)

set "LLAMA_SERVER=%SCRIPT_DIR%..\Lab2_Project\llama.cpp-bin\llama-server.exe"
if not exist "%LLAMA_SERVER%" (
    set "LLAMA_SERVER=llama-server"
)

echo ==================================================
echo 启动 Lab3 本地 RAG 推理服务 (Qwen3.5-2B-Q4_K_M)
echo 模型路径: %MODEL_PATH%
echo 服务地址: http://127.0.0.1:8080
echo ==================================================

"%LLAMA_SERVER%" -m "%MODEL_PATH%" --host 127.0.0.1 --port 8080 -c 4096 --jinja --reasoning off --alias qwen3.5-2b
pause
