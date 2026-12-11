param(
    [switch]$Real
)

# 端到端自检：默认自起 mock 网关跑断言；-Real 额外对 127.0.0.1:8765 做冒烟。
$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"

if ($Real) {
    python "$PSScriptRoot\selfcheck.py" --real
} else {
    python "$PSScriptRoot\selfcheck.py"
}
exit $LASTEXITCODE
