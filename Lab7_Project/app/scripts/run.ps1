param(
  [string]$Device = "windows",
  [switch]$List
)
$AppDir = Split-Path -Parent $PSScriptRoot
$env:Path = "D:\myApp\flutter\bin;$env:Path"
if (Test-Path "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe") {
  $env:CHROME_EXECUTABLE = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
}
Set-Location $AppDir

if ($List) {
  flutter devices
  exit $LASTEXITCODE
}
flutter run -d $Device
