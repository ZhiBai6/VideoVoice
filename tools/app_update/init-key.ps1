# Run only for the first release on the publishing Windows account.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Project)
$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath $Project).Path
if((Get-Item -LiteralPath $root).LinkType -or !(Test-Path -LiteralPath "$root\tools\build.py")){throw 'Invalid publisher directory'}
$dir=Join-Path $root '.publisher'
$private=Join-Path $dir 'signing.dpapi'
$public=Join-Path $dir 'public.xml'
if((Test-Path -LiteralPath $dir) -or (Test-Path -LiteralPath "$root\tools\app_update\release-public.xml")) {throw 'Publisher already initialized. Do not replace existing signing keys.'}
Add-Type -AssemblyName System.Security
$rsa=[System.Security.Cryptography.RSACryptoServiceProvider]::new(3072)
$rsa.PersistKeyInCsp=$false
try {
    $plain=$rsa.ExportCspBlob($true)
    $protected=[System.Security.Cryptography.ProtectedData]::Protect($plain,$null,[System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    $check=[System.Security.Cryptography.ProtectedData]::Unprotect($protected,$null,[System.Security.Cryptography.DataProtectionScope]::CurrentUser)
    if($plain.Length -ne $check.Length -or [System.Linq.Enumerable]::SequenceEqual([byte[]]$plain,[byte[]]$check) -eq $false){throw 'Key protection test failed'}
    New-Item -ItemType Directory -Path $dir | Out-Null
    [System.IO.File]::WriteAllBytes($private,$protected)
    [System.IO.File]::WriteAllText($public,$rsa.ToXmlString($false),[System.Text.UTF8Encoding]::new($false))
    'Created a Windows-account protected release signing key. Never distribute .publisher.'
} finally {
    if($plain){[Array]::Clear($plain,0,$plain.Length)}
    if($check){[Array]::Clear($check,0,$check.Length)}
    $rsa.Dispose()
}
