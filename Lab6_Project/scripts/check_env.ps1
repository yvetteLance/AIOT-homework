param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "Continue"   # 原生命令（如 llama-server --version）的 stderr 不应中断检查

Write-Host "=== Lab5 environment check ==="
Write-Host "Python:"
python --version

Write-Host "`nPython modules:"
python -c "import websockets,numpy,yaml; print('  websockets/numpy/pyyaml: OK')"
python -c "import soundfile,scipy; print('  soundfile/scipy: OK')" 2>$null

Write-Host "`nGPU:"
$gpu = & nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>$null
if ($LASTEXITCODE -eq 0) { $gpu } else { Write-Host "  no NVIDIA GPU detected (use CPU mode in config.yaml)" }

Write-Host "`nllama.cpp:"
$llama = Join-Path $Root "tools\llama.cpp\llama-server.exe"
if (Test-Path $llama) { (& $llama --version 2>&1 | Select-Object -First 1) } else { Write-Host "  missing: run scripts/download_models.ps1" }

Write-Host "`nModels:"
$files = @(
    "models\text\Qwen3-1.7B-Q4_K_M.gguf",
    "models\vlm\Qwen3VL-2B-Instruct-Q4_K_M.gguf",
    "models\vlm\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf",
    "models\sherpa\encoder-epoch-99-avg-1.int8.onnx",
    "models\sherpa\decoder-epoch-99-avg-1.onnx",
    "models\sherpa\joiner-epoch-99-avg-1.int8.onnx",
    "models\piper\zh_CN-huayan-medium.onnx"
)
foreach ($f in $files) {
    $p = Join-Path $Root $f
    if (Test-Path $p) { Write-Host ("  OK   " + $f) } else { Write-Host ("  MISS " + $f) }
}

Write-Host "`nESP-IDF:"
$idf = Get-Command idf.py -ErrorAction SilentlyContinue
if ($idf) { idf.py --version } else { Write-Host "  idf.py not in PATH (firmware build needs ESP-IDF 5.5.6)" }
