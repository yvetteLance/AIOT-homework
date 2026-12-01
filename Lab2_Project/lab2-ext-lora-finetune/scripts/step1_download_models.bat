@echo off
chcp 65001 >nul
cd /d "%~dp0.."

if not exist "models\Qwen3.5-0.8B-hf" mkdir "models\Qwen3.5-0.8B-hf"

echo [1/2] 下载 Qwen3.5-0.8B HF 原始权重...
powershell -NoProfile -Command "$files = (Invoke-RestMethod 'https://modelscope.cn/api/v1/models/Qwen/Qwen3.5-0.8B/repo/files?Revision=master').Data.Files; foreach ($f in $files) { if ($f.Name -eq '.gitattributes') { continue }; $out = Join-Path 'models\Qwen3.5-0.8B-hf' $f.Name; if (-not (Test-Path $out) -or (Get-Item $out).Length -ne $f.Size) { Write-Host 'Downloading' $f.Name; curl.exe -L --fail --retry 3 -o $out ('https://modelscope.cn/models/Qwen/Qwen3.5-0.8B/resolve/master/' + $f.Name) } }"

echo [2/2] 下载 Qwen3.5-0.8B-Q8_0.gguf 部署基座...
if not exist "models\Qwen3.5-0.8B-Q8_0.gguf" (
    curl.exe -L --fail --retry 3 -o "models\Qwen3.5-0.8B-Q8_0.gguf" "https://modelscope.cn/models/unsloth/Qwen3.5-0.8B-GGUF/resolve/master/Qwen3.5-0.8B-Q8_0.gguf"
)

echo [完成] 模型下载检查完毕
pause
