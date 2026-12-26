#Requires -Version 7.0
# Sign an existing Android release with its own local Windows account key.
[CmdletBinding()]
param([switch]$CreateKey)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw '此脚本使用 Windows 用户凭据保护签名密码。' }
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $PSScriptRoot '.local/sdk' }
$tools = Join-Path $sdk 'build-tools/35.0.0'
$signer = Join-Path $tools 'apksigner.bat'
$align = Join-Path $tools 'zipalign.exe'
$output = Join-Path $PSScriptRoot 'app/build/outputs/apk/release'
$metadata = Get-Content -Raw -LiteralPath (Join-Path $output 'output-metadata.json') | ConvertFrom-Json
if ($metadata.applicationId -ne 'com.zhibai.videovoice' -or $metadata.variantName -ne 'release') {
    throw '请先构建 VideoVoice 安卓 release 版本。'
}
$version = $metadata.elements[0].versionName
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw '安卓版本号应为三段数字。' }
$unsigned = Join-Path $output 'app-release-unsigned.apk'
& $align -c -P 16 4 $unsigned
if ($LASTEXITCODE) { throw '安装包未对齐。' }

$dir = Join-Path $PSScriptRoot '.signing'
$key = Join-Path $dir 'android.p12'
$passFile = Join-Path $dir 'android.dpapi'
$aliasName = 'videovoice-android'
$dist = Join-Path $PSScriptRoot 'dist'
$name = "VideoVoice-$version-android.apk"
$apk = Join-Path $dist $name
if (Test-Path -LiteralPath $apk) { throw "文件已存在，请检查版本号或先备份旧包。$apk" }

try {
    if ($CreateKey) {
        if (Test-Path -LiteralPath $dir) { throw '已有签名目录，不会新建或覆盖密钥。' }
        New-Item -ItemType Directory -Path $dir | Out-Null
        $bytes = [byte[]]::new(32)
        [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
        $env:VV_ANDROID_SIGNING_SECRET = [Convert]::ToBase64String($bytes)
        $protected = ConvertTo-SecureString -AsPlainText -Force -String $env:VV_ANDROID_SIGNING_SECRET
        ConvertFrom-SecureString -SecureString $protected | Set-Content -LiteralPath $passFile
        & keytool.exe -genkeypair -storetype PKCS12 -keystore $key -alias $aliasName `
            -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=VideoVoice Android' `
            -storepass:env VV_ANDROID_SIGNING_SECRET
        if ($LASTEXITCODE) { throw '生成安卓密钥失败，请检查 JDK。' }
    } else {
        if (!(Test-Path -LiteralPath $key) -or !(Test-Path -LiteralPath $passFile)) {
            throw '缺少本机安卓签名文件。仅首次签名可使用 -CreateKey。'
        }
        $secret = Get-Content -LiteralPath $passFile | ConvertTo-SecureString
        $env:VV_ANDROID_SIGNING_SECRET = [System.Net.NetworkCredential]::new('', $secret).Password
    }

    New-Item -ItemType Directory -Force -Path $dist | Out-Null
    & $signer sign --ks $key --ks-key-alias $aliasName --ks-pass env:VV_ANDROID_SIGNING_SECRET `
        --v4-signing-enabled false --out $apk $unsigned
    if ($LASTEXITCODE) { throw '签名失败。' }
} finally {
    $env:VV_ANDROID_SIGNING_SECRET = $null
}

& $signer verify --verbose --print-certs $apk
if ($LASTEXITCODE) { throw '签名验证失败。' }
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $apk).Hash.ToLowerInvariant()
"$hash  $name" | Set-Content -LiteralPath "$apk.sha256" -Encoding ascii
Write-Output $apk
