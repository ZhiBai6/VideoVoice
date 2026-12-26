# Run from the project root after the pinned static qwentts.cpp builds.
param([ValidateSet("cpu","gpu","both")] [string]$Target = 'both', [string]$BuildRoot)
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (!$BuildRoot) { $BuildRoot = Join-Path $workspace '.build' }
$build = Join-Path $BuildRoot 'qwen'
$dest = Join-Path $workspace 'backends'
New-Item -ItemType Directory -Path $dest -Force | Out-Null
$bridge=Join-Path $PSScriptRoot 'qwen_worker.cpp'
foreach ($kind in @('cpu','gpu')) {
    if ($Target -notin @('both',$kind)) {continue}
    Push-Location -LiteralPath (Join-Path $build $kind)
    try {
        $extra=@()
        $name='qwen-cpu.exe'
        if ($kind -eq 'gpu') {
            $extra=@('-DVV_VULKAN','ggml/src/ggml-vulkan/ggml-vulkan.a','ggml/src/ggml-base.a','C:/Windows/System32/vulkan-1.dll')
            $name='qwen-vulkan.exe'
        }
        $executable=Join-Path $dest $name
        g++.exe -std=c++17 -static -s -O3 -DQWEN_STATIC -I../upstream/src $bridge libqwen-core.a ggml/src/ggml.a ggml/src/ggml-base.a ggml/src/ggml-cpu.a ggml/src/ggml-base.a @extra -o $executable
        if ($LASTEXITCODE -ne 0) {throw "Link failed for $kind"}
        Get-Item -LiteralPath $executable | Format-List Name,Length
        objdump.exe -p $executable | Select-String 'DLL Name'
    } finally {
        Pop-Location
    }
}
Copy-Item -LiteralPath (Join-Path $build 'upstream\LICENSE') -Destination (Join-Path $dest 'LICENSE-qwentts.txt')
Copy-Item -LiteralPath (Join-Path $build 'upstream\ggml\LICENSE') -Destination (Join-Path $dest 'LICENSE-ggml.txt')
$ffmpeg = Get-ChildItem -LiteralPath (Join-Path $BuildRoot 'venv\Lib\site-packages\imageio_ffmpeg\binaries') -Filter 'ffmpeg-*.exe' | Select-Object -First 1
Copy-Item -LiteralPath $ffmpeg.FullName -Destination (Join-Path $dest 'ffmpeg.exe')
