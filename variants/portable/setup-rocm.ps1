# Install the ROCm 10 libraries for this AMD GPU and place them next to the ROCm llama.cpp build.
# The upstream Windows zip omits hipblas.dll, so the GPU is invisible until this runs.
param([switch]$SelfTest)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Runtime = Join-Path $Root 'variants\runtime'
$Venv = Join-Path $Runtime 'rocm-venv'
$Dest = Join-Path $Runtime 'llama-rocm'
$Zip = Join-Path $Runtime 'llama-rocm.zip'

function Get-GfxTarget([string]$Name) {
    $n = $Name.ToLower()
    foreach ($pair in @(
        @('r9700|9070|gfx1201', 'gfx1201'),
        @('9060|9050|gfx1200', 'gfx1200'),
        @('7900|gfx1100', 'gfx1100'),
        @('7800|7700|gfx1101', 'gfx1101'),
        @('7600|gfx1102', 'gfx1102'),
        @('6900|6800|gfx1030', 'gfx1030'),
        @('6700|gfx1031', 'gfx1031'),
        @('6600|gfx1032', 'gfx1032')
    )) {
        if ($n -match $pair[0]) { return $pair[1] }
    }
    throw "No ROCm device package mapped for '$Name'. Use -Variant amd-vulkan."
}

if ($SelfTest) {
    $expect = @{
        'AMD Radeon AI PRO R9700' = 'gfx1201'
        'AMD Radeon RX 9070 XT'   = 'gfx1201'
        'AMD Radeon RX 9070 GRE'  = 'gfx1201'
        'AMD Radeon RX 9060 XT'   = 'gfx1200'
        'AMD Radeon RX 9060'      = 'gfx1200'
        'AMD Radeon RX 7900 XTX'  = 'gfx1100'
        'AMD Radeon RX 7800 XT'   = 'gfx1101'
        'AMD Radeon RX 7600'      = 'gfx1102'
        'AMD Radeon RX 6600'      = 'gfx1032'
    }
    foreach ($name in $expect.Keys) {
        $got = Get-GfxTarget $name
        if ($got -ne $expect[$name]) { throw "$name -> $got, expected $($expect[$name])" }
        Write-Host "[ok] $name -> $got"
    }
    try { Get-GfxTarget 'Some Unknown GPU' | Out-Null; throw 'unknown GPU was accepted' } catch {
        if ($_.Exception.Message -notmatch 'No ROCm device package') { throw }
        Write-Host "[ok] unknown GPU refused"
    }
    exit 0
}

New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
if (-not (Test-Path $Zip) -or (Get-Item $Zip).Length -lt 1MB) {
    curl.exe -L --fail --retry 3 -o $Zip "https://github.com/ggml-org/llama.cpp/releases/download/b13302/llama-b13302-bin-win-rocm-10.0-x64.zip"
}
if (-not (Test-Path (Join-Path $Dest 'llama-server.exe'))) {
    if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force }
    Expand-Archive -Path $Zip -DestinationPath $Dest -Force
}
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
    python -m venv $Venv
}
$probe = & python (Join-Path $PSScriptRoot 'probe_gpu.py') --json --no-vulkan-bench | ConvertFrom-Json
$gfx = Get-GfxTarget $probe.primary_name
Write-Host "[rocm] $($probe.primary_name) -> $gfx"
$marker = Join-Path $Dest '.gfx'
$have = (Test-Path (Join-Path $Dest 'hipblas.dll')) -and (Test-Path $marker) -and ((Get-Content $marker -Raw).Trim() -eq $gfx)
if (-not $have) {
    & (Join-Path $Venv 'Scripts\python.exe') -m pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "rocm[libraries,device-$gfx]==10.0.0"
} else {
    Write-Host "[rocm] $gfx libraries already installed"
}
$site = Join-Path $Venv 'Lib\site-packages'
Copy-Item (Join-Path $site '_rocm_sdk_core\bin\*.dll') $Dest -Force
Copy-Item (Join-Path $site '_rocm_sdk_libraries\bin\*.dll') $Dest -Force
foreach ($dir in @('rocblas', 'hipblaslt')) {
    $src = Join-Path $site "_rocm_sdk_libraries\bin\$dir"
    if (Test-Path $src) { Copy-Item $src (Join-Path $Dest $dir) -Recurse -Force }
}
Set-Content -Path $marker -Value $gfx -Encoding ascii
$busy = Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "[rocm] skipped device listing because a server already holds the GPU"
} else {
    Push-Location $Dest
    try { & .\llama-cli.exe --list-devices } finally { Pop-Location }
}
