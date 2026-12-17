param([string]$Base = "http://127.0.0.1:8776")
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path (Split-Path -Parent $Root) "Lab6_Project\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
& $Py (Join-Path $Root "tools\app_sim.py") --base $Base --bench-only
exit $LASTEXITCODE
