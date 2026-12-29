param([switch]$NoIcon, [string]$Destination, [string]$Icon)
$ErrorActionPreference='Stop'
if (!$Destination) { $Destination = Join-Path $PSScriptRoot '..\..' }
if (!$Icon) { $Icon = Join-Path $PSScriptRoot '..\..\.build\VideoVoice.ico' }
$Destination = [IO.Path]::GetFullPath($Destination)
Push-Location -LiteralPath $PSScriptRoot
try {
    $compiler="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    $options=@('/nologo','/codepage:65001','/optimize+','/target:winexe','/platform:anycpu',
      '/resource:release-public.xml,release-public.xml',
      '/reference:System.IO.Compression.dll','/reference:System.IO.Compression.FileSystem.dll',
      '/reference:System.Security.dll','/reference:System.Web.Extensions.dll',
      '/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll')
    if (!$NoIcon) { $options+="/win32icon:$Icon" }
    & $compiler @options "/out:$Destination\backends\VideoVoice.Update.exe" '..\distribute\Files.cs' 'Contract.cs' 'Updater.cs'
    if($LASTEXITCODE -ne 0){throw 'Updater compilation failed'}
    & $compiler @options "/out:$Destination\VideoVoice-Publisher.exe" '..\distribute\Files.cs' 'Contract.cs' 'Publisher.cs'
    if($LASTEXITCODE -ne 0){throw 'Publisher compilation failed'}
} finally { Pop-Location }
