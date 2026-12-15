# Start a ggml-rpc-server GPU worker on this Windows AMD/NVIDIA machine.
# Allows a Raspberry Pi or mini-PC coordinator to pool VRAM across LAN GPUs!
#
# Example:
#   .\variants\rpi-appliance\start-gpu-worker.ps1 -Listen 0.0.0.0 -Port 50052
param(
    [ValidateSet('auto', 'amd-vulkan', 'amd-rocm', 'nvidia-cuda')]
    [string]$Variant = 'auto',
    [string]$Listen = '0.0.0.0',
    [int]$Port = 50052
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Runtime = Join-Path $Root 'variants\runtime'

$running = @(Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    Write-Host "[stop] llama-server is already using the GPU. Stop it before starting an RPC worker; a second GPU process collapses decode."
    exit 0
}

if ($Variant -eq 'auto') {
    $probe = & python (Join-Path $Root 'variants\portable\probe_gpu.py') --json | ConvertFrom-Json
    $Variant = $probe.recommended_variant
    if ($Variant -notin @('amd-vulkan', 'amd-rocm', 'nvidia-cuda')) { $Variant = 'amd-vulkan' }
}

$dirName = switch ($Variant) {
    'amd-rocm'    { 'llama-rocm' }
    'amd-vulkan'  { 'llama-vulkan' }
    'nvidia-cuda' { 'llama-cuda' }
}
$rpcExe = Join-Path (Join-Path $Runtime $dirName) 'ggml-rpc-server.exe'
if ($Variant -eq 'amd-vulkan') {
    $fast = Join-Path $Runtime 'llama-vulkan-qwen4\ggml-rpc-server.exe'
    if (Test-Path $fast) { $rpcExe = $fast }
}
if (-not (Test-Path $rpcExe)) {
    Write-Host "Runtime not extracted yet for $Variant. Run .\variants\portable\deploy.ps1 -Variant $Variant -Bench first."
    exit 2
}

$device = switch ($Variant) {
    'amd-rocm'    { 'ROCm0' }
    'nvidia-cuda' { 'CUDA0' }
    default       { 'Vulkan0' }
}
Remove-Item Env:GGML_BACKEND_PATH -ErrorAction SilentlyContinue
Write-Host "[rpc-worker] $Variant $device -> ${Listen}:${Port}"
Push-Location (Split-Path $rpcExe)
try {
    & .\ggml-rpc-server.exe -H $Listen -p $Port -d $device
} finally {
    Pop-Location
}
