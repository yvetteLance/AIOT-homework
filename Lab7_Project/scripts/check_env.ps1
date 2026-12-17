param([string]$Root = (Split-Path -Parent $PSScriptRoot))
$Lab6Venv = Join-Path (Split-Path -Parent $Root) "Lab6_Project\.venv\Scripts"
$Py = Join-Path $Lab6Venv "python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$env:Path = "D:\myApp\flutter\bin;$Lab6Venv;$env:Path"

Write-Host "=== 1. Python 依赖检查 ==="
& $Py -c "
for m in ('aiohttp','websockets','numpy','yaml','soundfile','scipy','openai','sherpa_onnx'):
    try:
        __import__(m); print('[OK] py package:', m)
    except Exception as e:
        print('[MISS] py package:', m, e)
"
Write-Host "=== 2. 模型与工具复用检查（Lab6_Project） ==="
$Lab6Dir = Join-Path (Split-Path -Parent $Root) "Lab6_Project"
foreach ($p in @(
  "models\text\Qwen3-1.7B-Q4_K_M.gguf",
  "models\vlm\Qwen3VL-2B-Instruct-Q4_K_M.gguf",
  "models\sherpa\encoder-epoch-99-avg-1.int8.onnx",
  "models\piper\zh_CN-huayan-medium.onnx",
  "tools\llama.cpp\llama-server.exe"
)) {
  $fp = Join-Path $Lab6Dir $p
  if (Test-Path $fp) { Write-Host "[OK] $p" } else { Write-Host "[MISS] $p" }
}
Write-Host "=== 3. 端口检查（8080/8081/8775/8776） ==="
foreach ($port in @(8080, 8081, 8775, 8776)) {
  $used = netstat -ano | findstr ":$port " | findstr "LISTENING"
  if ($used) { Write-Host "[IN-USE] :$port" } else { Write-Host "[FREE] :$port" }
}
Write-Host "=== 4. Flutter 检查 ==="
if (Get-Command flutter -ErrorAction SilentlyContinue) {
  flutter --version
} else {
  Write-Host "[MISS] flutter not found"
}
