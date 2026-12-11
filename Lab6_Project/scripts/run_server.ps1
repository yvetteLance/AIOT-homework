param(
    [switch]$Mock,
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = "Stop"
Set-Location $Root

if ($Mock) {
    Write-Host "starting gateway in MOCK mode (no models needed)"
    python server/gateway.py --mock
    exit $LASTEXITCODE
}

$llama = Join-Path $Root "tools\llama.cpp\llama-server.exe"
$text  = Join-Path $Root "models\text\Qwen3-1.7B-Q4_K_M.gguf"
$vl    = Join-Path $Root "models\vlm\Qwen3VL-2B-Instruct-Q4_K_M.gguf"
$mm    = Join-Path $Root "models\vlm\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"

foreach ($f in @($llama, $text, $vl, $mm)) {
    if (-not (Test-Path $f)) {
        Write-Host "missing: $f"
        Write-Host "run scripts/download_models.ps1 first"
        exit 1
    }
}

Write-Host "starting text model on :8080"
Start-Process -FilePath $llama -ArgumentList @(
    "-m", $text, "--host", "127.0.0.1", "--port", "8080",
    "--alias", "qwen3-1.7b",
    "-ngl", "99", "-c", "4096", "-fa", "on", "--jinja"
) -WindowStyle Minimized

Write-Host "starting vision model on :8081 (mmproj)"
Start-Process -FilePath $llama -ArgumentList @(
    "-m", $vl, "--mmproj", $mm, "--host", "127.0.0.1", "--port", "8081",
    "--alias", "qwen3-vl-2b-instruct",
    "-ngl", "99", "-c", "2048", "-fa", "on", "--jinja"
) -WindowStyle Minimized

Write-Host "waiting for llama-server..."
Start-Sleep -Seconds 6

Write-Host "starting gateway on :8765"
python server/gateway.py
