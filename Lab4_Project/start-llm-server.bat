@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
set "MODEL_FILE=Qwen3.5-2B-Q4_K_M.gguf"
if /I "%~1"=="0.8b" set "MODEL_FILE=Qwen3.5-0.8B-Q4_K_M.gguf"

set "MODEL_PATH=%SCRIPT_DIR%..\Lab2_Project\models\%MODEL_FILE%"
if not exist "%MODEL_PATH%" (
    echo [错误] 未找到模型文件: %MODEL_PATH%
    pause
    exit /b 1
)

set "LLAMA_SERVER=llama-server"
if exist "D:\myApp\llama.cpp\llama-server.exe" (
    set "LLAMA_SERVER=D:\myApp\llama.cpp\llama-server.exe"
)
if exist "%SCRIPT_DIR%..\Lab2_Project\llama.cpp-bin\llama-server.exe" (
    set "LLAMA_SERVER=%SCRIPT_DIR%..\Lab2_Project\llama.cpp-bin\llama-server.exe"
)

echo ==================================================
echo 启动 Lab4 本地大模型推理服务 (%MODEL_FILE%)
echo 服务地址: http://127.0.0.1:8080
echo ==================================================

"%LLAMA_SERVER%" -m "%MODEL_PATH%" --host 0.0.0.0 --port 8080 -c 4096 --jinja --reasoning off
pause
