#Requires -Version 7.0
# Run in a new pwsh process so SDK selection is local to this invocation.
[CmdletBinding()]
param([switch]$Offline)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$local = Join-Path $PSScriptRoot '.local'
if (Test-Path -LiteralPath "$local/sdk/platforms/android-36/android.jar") {
    $env:ANDROID_HOME = "$local/sdk"
}
if (-not $env:ANDROID_HOME -and -not (Test-Path -LiteralPath 'local.properties')) {
    throw '请配置 ANDROID_HOME 或通过 Android Studio 设置 sdk.dir。'
}
$env:ANDROID_USER_HOME = "$local/user"
$env:GRADLE_USER_HOME = "$local/g"
$env:GRADLE_OPTS = "$env:GRADLE_OPTS `"-Duser.home=$local/user`" -Dfile.encoding=UTF-8"
$runner = if (Test-Path -LiteralPath "$local/gradle-8.11.1/bin/gradle.bat") {
    "$local/gradle-8.11.1/bin/gradle.bat"
} else {
    "$PSScriptRoot/gradlew.bat"
}
$flags = @()
if ($Offline) { $flags += '--offline' }
else {
    & python -B prepare.py
    if ($LASTEXITCODE) { throw '安卓引擎准备失败。' }
}
& $runner @flags test lintRelease assembleDebug verifyReleaseApk
if ($LASTEXITCODE) { throw 'Android 构建失败。' }
Write-Output "调试包位于 $PSScriptRoot/app/build/outputs/apk/debug/app-debug.apk"
Write-Output "发行包在安装前需要签名，详见 android/README.md。"
