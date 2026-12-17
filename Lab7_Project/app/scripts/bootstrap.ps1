param(
  [string]$AppDir = (Split-Path -Parent $PSScriptRoot)
)
$env:Path = "D:\myApp\flutter\bin;$env:Path"
Set-Location $AppDir

Write-Host "=== 1. 生成全平台工程目录（android / ios / windows / web / macos / linux）==="
flutter create --project-name lab7_voice_app --platforms=android,ios,windows,web,macos,linux .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 清理默认 widget_test.dart 若与自定义测试冲突时保留我们自己的测试
$manifest = Join-Path $AppDir "android\app\src\main\AndroidManifest.xml"
if (Test-Path $manifest) {
  $xml = Get-Content $manifest -Raw -Encoding UTF8
  if ($xml -notmatch 'android.permission.RECORD_AUDIO') {
    $perms = @"
    <uses-permission android:name="android.permission.RECORD_AUDIO"/>
    <uses-permission android:name="android.permission.INTERNET"/>
"@
    $xml = $xml -replace '(<application)', "$perms`n    `$1"
  }
  if ($xml -notmatch 'usesCleartextTraffic') {
    $xml = $xml -replace '<application', '<application android:usesCleartextTraffic="true"'
  }
  Set-Content $manifest -Value $xml -Encoding UTF8
  Write-Host "[OK] AndroidManifest.xml 已补齐 RECORD_AUDIO / INTERNET / usesCleartextTraffic=true"
}

$plist = Join-Path $AppDir "ios\Runner\Info.plist"
if (Test-Path $plist) {
  $p = Get-Content $plist -Raw -Encoding UTF8
  if ($p -notmatch 'NSMicrophoneUsageDescription') {
    $add = @"
	<key>NSMicrophoneUsageDescription</key>
	<string>用于会议记录、语音翻译与对比实验拾音</string>
	<key>NSSpeechRecognitionUsageDescription</key>
	<string>用于端侧系统语音识别</string>
	<key>NSAppTransportSecurity</key>
	<dict>
		<key>NSAllowsArbitraryLoads</key>
		<true/>
	</dict>
"@
    $p = $p -replace '</dict>\s*</plist>', "$add`n</dict>`n</plist>"
    Set-Content $plist -Value $p -Encoding UTF8
    Write-Host "[OK] ios/Runner/Info.plist 已补齐隐私权限与 ATS 明文配置"
  }
}

Write-Host "=== 2. 安装 Flutter 依赖 (flutter pub get) ==="
flutter pub get
exit $LASTEXITCODE
