$ErrorActionPreference='Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /optimize+ /target:winexe /platform:anycpu /win32icon:..\..\.build\VideoVoice.ico /out:..\..\VideoVoice-Distributor.exe /resource:clone.vvlist,clone.vvlist /resource:speed.vvlist,speed.vvlist /resource:three.vvlist,three.vvlist /resource:lite.vvlist,lite.vvlist /reference:System.IO.Compression.dll /reference:System.IO.Compression.FileSystem.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll Files.cs Builder.cs Distribution.cs
    if ($LASTEXITCODE -ne 0) {throw 'Build failed'}
} finally {
    Pop-Location
}
