@echo off
chcp 65001 >nul
setlocal

set "SCRIPT_DIR=%~dp0"
set "MODEL_PATH=%SCRIPT_DIR%models\Qwen3VL-2B-Instruct-Q4_K_M.gguf"
set "MMPROJ_PATH=%SCRIPT_DIR%models\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"

set "NGL=99"
set "MODE_LABEL=GPU 加速 (-ngl 99)"
if /I "%~1"=="cpu" (
    set "NGL=0"
    set "MODE_LABEL=纯 CPU (-ngl 0)"
)

if not exist "%MODEL_PATH%" (
    echo [错误] 未找到模型文件: %MODEL_PATH%
    exit /b 1
)
if not exist "%MMPROJ_PATH%" (
    echo [错误] 未找到视觉投影文件: %MMPROJ_PATH%
    exit /b 1
)

set "LLAMA_SERVER=llama-server"
if exist "D:\myApp\llama.cpp\llama-server.exe" (
    set "LLAMA_SERVER=D:\myApp\llama.cpp\llama-server.exe"
)

echo ==================================================
echo 启动 Lab5 Qwen3-VL-2B 多模态推理服务 [%MODE_LABEL%]
echo 模型: %MODEL_PATH%
echo 投影: %MMPROJ_PATH%
echo 地址: http://127.0.0.1:8080
echo ==================================================

"%LLAMA_SERVER%" -m "%MODEL_PATH%" --mmproj "%MMPROJ_PATH%" --host 0.0.0.0 --port 8080 -c 4096 --jinja -ngl %NGL%
