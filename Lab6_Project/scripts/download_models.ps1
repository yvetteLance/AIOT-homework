param(
    [switch]$SkipLlamaCpp,
    [switch]$SkipModels,
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$Mirror = "https://hf-mirror.com"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Fetch($url, $dest) {
    if (Test-Path $dest) {
        Write-Host "skip existing: $dest"
        return
    }
    New-Item -ItemType Directory -Force (Split-Path -Parent $dest) | Out-Null
    Write-Host "download: $url"
    Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
}

if (-not $SkipLlamaCpp) {
    $dir = Join-Path $Root "tools\llama.cpp"
    if (-not (Test-Path (Join-Path $dir "llama-server.exe"))) {
        Write-Host "=== llama.cpp (CUDA Windows build) ==="
        $rel = Invoke-RestMethod "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
        $asset = $rel.assets | Where-Object { $_.name -match "bin-win-cuda.*x64\.zip$" } | Select-Object -First 1
        if (-not $asset) {
            $asset = $rel.assets | Where-Object { $_.name -match "bin-win.*x64\.zip$" } | Select-Object -First 1
        }
        if (-not $asset) { throw "no Windows x64 asset found in llama.cpp release" }
        $zip = Join-Path $env:TEMP "llama-cpp-win.zip"
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing
        New-Item -ItemType Directory -Force $dir | Out-Null
        Expand-Archive -LiteralPath $zip -DestinationPath $dir -Force
        Write-Host "extracted to $dir (if files are nested, move llama-server.exe to tools\llama.cpp)"
    } else {
        Write-Host "llama.cpp already installed"
    }
}

if (-not $SkipModels) {
    Write-Host "=== text model: Qwen2.5-1.5B-Instruct Q4_K_M ==="
    $dest = Join-Path $Root "models\text\qwen2.5-1.5b-instruct-q4_k_m.gguf"
    try {
        Fetch "$Mirror/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf" $dest
    } catch {
        Fetch "$Mirror/bartowski/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/Qwen2.5-1.5B-Instruct-Q4_K_M.gguf" $dest
    }

    Write-Host "=== vision model: Qwen2.5-VL-3B-Instruct Q4_K_M + mmproj ==="
    $vl = Join-Path $Root "models\vl\Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
    $mm = Join-Path $Root "models\vl\mmproj-Qwen2.5-VL-3B-Instruct-f16.gguf"
    try {
        Fetch "$Mirror/lmstudio-community/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf" $vl
        Fetch "$Mirror/lmstudio-community/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/mmproj-Qwen2.5-VL-3B-Instruct-f16.gguf" $mm
    } catch {
        Fetch "$Mirror/bartowski/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf" $vl
        Fetch "$Mirror/bartowski/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/mmproj-Qwen2.5-VL-3B-Instruct-f16.gguf" $mm
    }

    Write-Host "=== Piper voice: zh_CN-huayan-medium ==="
    Fetch "$Mirror/rhasspy/piper-voices/resolve/main/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx" (Join-Path $Root "models\piper\zh_CN-huayan-medium.onnx")
    Fetch "$Mirror/rhasspy/piper-voices/resolve/main/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json" (Join-Path $Root "models\piper\zh_CN-huayan-medium.onnx.json")
}

Write-Host "`nDone. Run scripts/check_env.ps1 to verify."
