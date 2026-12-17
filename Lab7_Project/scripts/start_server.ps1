param(
  [switch]$Mock
)
$Root = Split-Path -Parent $PSScriptRoot
$Lab6Dir = Join-Path (Split-Path -Parent $Root) "Lab6_Project"
$Lab6Venv = Join-Path $Lab6Dir ".venv\Scripts"
$Py = Join-Path $Lab6Venv "python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$env:Path = "$Lab6Venv;$env:Path"

if ($Mock) {
  Write-Host "Starting Lab 7 backend in MOCK mode (:8775 ESP32 / :8776 APP)..."
  & $Py -u (Join-Path $Root "server\main.py") --mock --log-file (Join-Path $Root "logs\server_mock.log")
  exit $LASTEXITCODE
}

$llamaExe = Join-Path $Lab6Dir "tools\llama.cpp\llama-server.exe"
$textModel = Join-Path $Lab6Dir "models\text\Qwen3-1.7B-Q4_K_M.gguf"
$vlmModel = Join-Path $Lab6Dir "models\vlm\Qwen3VL-2B-Instruct-Q4_K_M.gguf"
$mmproj = Join-Path $Lab6Dir "models\vlm\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"

$procs = @()
try {
  if (-not (netstat -ano | findstr ":8080 " | findstr "LISTENING")) {
    Write-Host "Starting Qwen3-1.7B on :8080..."
    $procs += Start-Process -FilePath $llamaExe -ArgumentList "-m `"$textModel`" --host 127.0.0.1 --port 8080 --alias qwen3-1.7b -ngl 99 -c 4096 -fa on --jinja" -PassThru -WindowStyle Hidden
  } else {
    Write-Host ":8080 already listening, reusing."
  }
  if (-not (netstat -ano | findstr ":8081 " | findstr "LISTENING")) {
    Write-Host "Starting Qwen3-VL-2B on :8081..."
    $procs += Start-Process -FilePath $llamaExe -ArgumentList "-m `"$vlmModel`" --mmproj `"$mmproj`" --host 127.0.0.1 --port 8081 --alias qwen3-vl-2b-instruct -ngl 99 -c 2048 -fa on --jinja" -PassThru -WindowStyle Hidden
  } else {
    Write-Host ":8081 already listening, reusing."
  }
  Start-Sleep -Seconds 3
  Write-Host "Starting Lab 7 backend (:8775 ESP32 / :8776 APP)..."
  & $Py -u (Join-Path $Root "server\main.py") --log-file (Join-Path $Root "logs\server_real.log")
} finally {
  foreach ($p in $procs) {
    if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
  }
}
