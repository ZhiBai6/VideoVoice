param([switch]$NoIcon)
$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $compiler="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    $options=@('/nologo','/codepage:65001','/optimize+','/target:winexe','/platform:anycpu',
      '/resource:release-public.xml,release-public.xml',
      '/reference:System.IO.Compression.dll','/reference:System.IO.Compression.FileSystem.dll',
      '/reference:System.Security.dll','/reference:System.Web.Extensions.dll',
      '/reference:System.Windows.Forms.dll','/reference:System.Drawing.dll')
    if (!$NoIcon) { $options+='/win32icon:..\..\.build\VideoVoice.ico' }
    & $compiler @options '/out:..\..\backends\VideoVoice.Update.exe' '..\distribute\Files.cs' 'Contract.cs' 'Updater.cs'
    if($LASTEXITCODE -ne 0){throw 'Updater compilation failed'}
    & $compiler @options '/out:..\..\VideoVoice-Publisher.exe' '..\distribute\Files.cs' 'Contract.cs' 'Publisher.cs'
    if($LASTEXITCODE -ne 0){throw 'Publisher compilation failed'}
} finally { Pop-Location }
