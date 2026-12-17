param(
  [switch]$Mock,
  [switch]$Real
)
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path (Split-Path -Parent $Root) "Lab6_Project\.venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { $Py = "python" }
$argsList = @("$PSScriptRoot\selfcheck.py")
if ($Real) { $argsList += "--real" }
& $Py @argsList
exit $LASTEXITCODE
