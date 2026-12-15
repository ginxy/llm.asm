# Serve Qwen4-35B-A3B (or a larger flagship GGUF) on AMD (priority) or NVIDIA GPUs.
#
# Examples:
#   .\variants\portable\deploy.ps1
#   .\variants\portable\deploy.ps1 -WithOsUi
#   .\variants\portable\deploy.ps1 -Variant amd-rocm
#   .\variants\portable\deploy.ps1 -Variant nvidia-cuda
#   .\variants\portable\deploy.ps1 -Listen 0.0.0.0 -Port 8080
#   .\variants\portable\deploy.ps1 -Bench
#   .\variants\portable\deploy.ps1 -Model models\Qwen4-35B-A3B\UD-IQ4_XS\Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
param(
    [ValidateSet('auto', 'amd-rocm', 'amd-vulkan', 'nvidia-cuda', 'vulkan', 'cpu')]
    [string]$Variant = 'auto',
    [string]$Model = '',
    [string]$Listen = '127.0.0.1',
    [int]$Port = 8080,
    [int]$Context = 8192,
    [ValidateSet('f16', 'q8_0', 'q4_0')]
    [string]$KvQuant = 'f16',
    [int]$MtpDepth = 2,
    [ValidateSet('auto', 'on', 'off')]
    [string]$LazyMode = 'on',
    [int]$NCpuMoe = -1,
    [string]$ApiKey = '',
    [switch]$Bench,
    [switch]$WithOsUi,
    [int]$OsPort = 8088
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Runtime = Join-Path $Root 'variants\runtime'
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null

$ReleaseTag = 'b13302'
$Releases = @{
    'amd-rocm'      = "https://github.com/ggml-org/llama.cpp/releases/download/$ReleaseTag/llama-$ReleaseTag-bin-win-rocm-10.0-x64.zip"
    'amd-vulkan'    = "https://github.com/ggml-org/llama.cpp/releases/download/$ReleaseTag/llama-$ReleaseTag-bin-win-vulkan-x64.zip"
    'vulkan'        = "https://github.com/ggml-org/llama.cpp/releases/download/$ReleaseTag/llama-$ReleaseTag-bin-win-vulkan-x64.zip"
    'nvidia-cuda'   = "https://github.com/ggml-org/llama.cpp/releases/download/$ReleaseTag/llama-$ReleaseTag-bin-win-cuda-13.5-x64.zip"
    'nvidia-cudart' = "https://github.com/ggml-org/llama.cpp/releases/download/$ReleaseTag/cudart-llama-bin-win-cuda-13.5-x64.zip"
}

function Get-HardwareInfo {
    $raw = & python (Join-Path $PSScriptRoot 'probe_gpu.py') --json
    if ($LASTEXITCODE -ne 0) {
        return [pscustomobject]@{
            primary_vendor = 'cpu'
            primary_name = 'CPU'
            primary_vram_mib = 0
            recommended_variant = 'vulkan'
            rocm_libs_ready = $false
        }
    }
    return ($raw | ConvertFrom-Json)
}

function Get-ZipRuntime([string]$ZipName, [string]$Url, [string]$DestName) {
    $zip = Join-Path $Runtime $ZipName
    if (-not (Test-Path $zip) -or (Get-Item $zip).Length -lt 1MB) {
        Write-Host "[download] $ZipName"
        & curl.exe -L --fail --retry 3 -o $zip $Url
        if ($LASTEXITCODE -ne 0) { throw "Failed to download $Url" }
    }
    $dest = Join-Path $Runtime $DestName
    if (-not (Test-Path (Join-Path $dest 'llama-server.exe'))) {
        if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
        New-Item -ItemType Directory -Force -Path $dest | Out-Null
        Write-Host "[extract]  $ZipName -> $DestName"
        $tar = Get-Command tar.exe -ErrorAction SilentlyContinue
        if ($tar) {
            & tar.exe -xf $zip -C $dest
            if ($LASTEXITCODE -ne 0) { Expand-Archive -Path $zip -DestinationPath $dest -Force }
        } else {
            Expand-Archive -Path $zip -DestinationPath $dest -Force
        }
    }
    return $dest
}

function Test-BackendDevices([string]$Folder, [string]$Pattern) {
    $benchExe = Join-Path $Folder 'llama-bench.exe'
    if (-not (Test-Path $benchExe)) { return $false }
    try {
        Push-Location $Folder
        $out = (& .\llama-bench.exe --list-devices 2>&1) -join "`n"
        return ($out -match $Pattern)
    } catch {
        return $false
    } finally {
        Pop-Location
    }
}

function Resolve-ModelFile([string]$ExplicitModel, [int]$VramMib) {
    $py = Join-Path $PSScriptRoot 'resolve_model.py'
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $out = & python $py --root $Root --vram-mib $VramMib --model $ExplicitModel 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($code -eq 3) { return $null }
    $text = ($out | Out-String).Trim()
    if ($code -ne 0) { throw $text }
    return (Get-Item -LiteralPath $text)
}

$running = @(Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    Write-Host "[stop] llama-server is already using the GPU ($($running.Count) process). Stop it before another deploy or bench; a second copy collapses decode."
    exit 0
}

$hw = Get-HardwareInfo
Write-Host "[hardware] $($hw.primary_vendor.ToUpper()): $($hw.primary_name) | VRAM: $($hw.primary_vram_mib) MiB | RAM: $($hw.ram_total_mib) MiB"

$selected = $Variant
if ($selected -eq 'auto') {
    $selected = $hw.recommended_variant
    if (-not $selected) { $selected = 'amd-vulkan' }
}

function Get-VulkanFolder {
    # Local master build includes Vulkan top-k row attention, which b13302 disables.
    $local = Join-Path $Runtime 'llama-vulkan-qwen4\llama-server.exe'
    if (Test-Path $local) {
        Write-Host "[vulkan] local Qwen4 build $(Split-Path $local)"
        return (Split-Path $local)
    }
    return (Get-ZipRuntime 'llama-vulkan.zip' $Releases['amd-vulkan'] 'llama-vulkan')
}

$folder = $null
switch ($selected) {
    'amd-rocm' {
        $folder = Get-ZipRuntime 'llama-rocm.zip' $Releases['amd-rocm'] 'llama-rocm'
        if (-not (Test-BackendDevices $folder 'ROCm\d+:')) {
            Write-Warning "ROCm backend did not detect an AMD GPU (run .\variants\portable\setup-rocm.ps1 to install hipblas.dll). Falling back automatically to amd-vulkan."
            $selected = 'amd-vulkan'
            $folder = Get-VulkanFolder
        }
    }
    'amd-vulkan' {
        $folder = Get-VulkanFolder
    }
    'vulkan' {
        $folder = Get-VulkanFolder
    }
    'nvidia-cuda' {
        $folder = Get-ZipRuntime 'llama-cuda.zip' $Releases['nvidia-cuda'] 'llama-cuda'
        if (-not (Test-Path (Join-Path $folder 'cublas64_13.dll')) -and -not (Test-BackendDevices $folder 'CUDA\d+:')) {
            $cudartZip = Join-Path $Runtime 'llama-cudart.zip'
            if (-not (Test-Path $cudartZip) -or (Get-Item $cudartZip).Length -lt 1MB) {
                Write-Host "[download] llama-cudart.zip (CUDA runtime DLLs)"
                & curl.exe -L --fail --retry 3 -o $cudartZip $Releases['nvidia-cudart']
            }
            if (Test-Path $cudartZip) {
                & tar.exe -xf $cudartZip -C $folder
            }
        }
        if (-not (Test-BackendDevices $folder 'CUDA\d+:')) {
            Write-Warning "CUDA backend did not detect an NVIDIA GPU. Falling back automatically to vulkan."
            $selected = 'vulkan'
            $folder = Get-VulkanFolder
        }
    }
    'cpu' {
        $folder = Get-ZipRuntime 'llama-vulkan.zip' $Releases['vulkan'] 'llama-vulkan'
    }
}

$server = Join-Path $folder 'llama-server.exe'
$benchExe = Join-Path $folder 'llama-bench.exe'
$vramMib = [int]$hw.primary_vram_mib
$shard = Resolve-ModelFile $Model $vramMib
if (-not $shard) {
    $preset = 'qwen4-32gb'
    if ($vramMib -gt 0 -and $vramMib -lt 18000) { $preset = 'qwen4-16gb' }
    elseif ($vramMib -gt 0 -and $vramMib -lt 28000) { $preset = 'qwen4-24gb' }
    Write-Host "[fetch] no weights yet; downloading preset $preset"
    python -m pip install -q -U huggingface_hub hf_xet
    python (Join-Path $PSScriptRoot 'fetch_model.py') --preset $preset
    $shard = Resolve-ModelFile '' $vramMib
}
if (-not $shard) { throw "Qwen4 weights did not land under $Root\models" }

$isQwen4 = ($shard.Name -match 'Qwen4') -or ($shard.DirectoryName -match 'Qwen4')
$ngl = if ($selected -eq 'cpu') { 0 } else { 999 }

# Auto-compute MoE CPU offload for smaller-VRAM GPUs (8-24 GB) when running Qwen4-35B-A3B
$effectiveNCpuMoe = $NCpuMoe
if ($effectiveNCpuMoe -lt 0) {
    if ($isQwen4 -and $selected -ne 'cpu' -and $vramMib -gt 0 -and $vramMib -lt 22000) {
        if ($vramMib -ge 15000) { $effectiveNCpuMoe = 16 }
        elseif ($vramMib -ge 11000) { $effectiveNCpuMoe = 24 }
        else { $effectiveNCpuMoe = 32 }
        Write-Host "[vram-plan] VRAM=${vramMib} MiB < 22 GiB -> enabling -ncmoe $effectiveNCpuMoe for hybrid GPU+CPU MoE"
    } else {
        $effectiveNCpuMoe = 0
    }
}

$device = switch ($selected) {
    'amd-rocm'    { 'ROCm0' }
    'nvidia-cuda' { 'CUDA0' }
    'cpu'         { 'none' }
    default       { 'Vulkan0' }
}
Write-Host "[variant]  $selected ($folder) device $device"
Write-Host "[model]    $($shard.FullName)"

if ($Bench) {
    if (-not (Test-Path $benchExe)) { Write-Host "llama-bench.exe not found in $folder"; exit 2 }
    $benchArgs = @(
        '-m', $shard.FullName,
        '-ngl', "$ngl",
        '-fa', 'on',
        '-p', '512',
        '-n', '128',
        '-r', '3',
        '-lm', 'mmap',
        '-lzm', $LazyMode,
        '-ctk', $KvQuant,
        '-ctv', $KvQuant,
        '--device', $device
    )
    if ($isQwen4) {
        $benchArgs += @('-ot', 'per_layer_token_embd=CPU')
    }
    if ($effectiveNCpuMoe -gt 0) {
        $benchArgs += @('-ncmoe', "$effectiveNCpuMoe")
    }
    Write-Host "[bench]    $benchExe $($benchArgs -join ' ')"
    Remove-Item Env:GGML_BACKEND_PATH -ErrorAction SilentlyContinue
    $env:PATH = "$folder;" + (($env:PATH -split ';' | Where-Object { $_ -notmatch 'llama-(rocm|vulkan|cuda)' }) -join ';')
    try {
        Push-Location $folder
        & .\llama-bench.exe @benchArgs
        exit $LASTEXITCODE
    } finally {
        Pop-Location
    }
}

if (-not $ApiKey -and $Listen -notin @('127.0.0.1', 'localhost', '::1')) {
    $ApiKey = [guid]::NewGuid().ToString('N')
    Write-Host "[auth] LAN bind $Listen has no key. Generated one. Give it to the Pi client: --api-key $ApiKey"
}

$serverArgs = @(
    '--model', $shard.FullName,
    '--host', $Listen,
    '--port', "$Port",
    '-ngl', "$ngl",
    '-np', '1',
    '-c', "$Context",
    '-fa', 'on',
    '-ctk', $KvQuant,
    '-ctv', $KvQuant,
    '--jinja',
    '--load-mode', 'mmap',
    '--lazy-mode', $LazyMode,
    '--temp', '1.0',
    '--top-p', '0.95',
    '--top-k', '20',
    '--min-p', '0.0',
    '--device', $device
)

if ($isQwen4) {
    $serverArgs += @('-ot', 'per_layer_token_embd=CPU')
    if ($MtpDepth -gt 0) {
        $serverArgs += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', "$MtpDepth")
    }
}
if ($effectiveNCpuMoe -gt 0) {
    $serverArgs += @('--n-cpu-moe', "$effectiveNCpuMoe")
}
if ($ApiKey) {
    $serverArgs += @('--api-key', $ApiKey)
}

$osProc = $null
if ($WithOsUi) {
    $osScript = Join-Path $Root 'variants\os-shell\llm_asm_os.py'
    if (Test-Path $osScript) {
        $backendHost = if ($Listen -eq '0.0.0.0') { '127.0.0.1' } else { $Listen }
        $osArgs = @($osScript, '--backend', "http://${backendHost}:${Port}", '--host', $Listen, '--port', "$OsPort", '--backend-label', $selected)
        if ($ApiKey) { $osArgs += @('--api-key', $ApiKey) }
        Write-Host "[os-shell] starting llm.asm split-pane OS UI on http://${backendHost}:${OsPort}"
        $osProc = Start-Process -FilePath 'python' -ArgumentList $osArgs -PassThru -NoNewWindow
    } else {
        Write-Warning "OS shell script not found at $osScript"
    }
}

$displayHost = if ($Listen -eq '0.0.0.0') { '127.0.0.1' } else { $Listen }
Write-Host "[serve]    API: http://${displayHost}:${Port} (OpenAI /v1/chat/completions)"
# Stay in the backend directory so llama.cpp does not also load ggml-*.dll from another folder.
Remove-Item Env:GGML_BACKEND_PATH -ErrorAction SilentlyContinue
$env:PATH = "$folder;" + (($env:PATH -split ';' | Where-Object { $_ -notmatch 'llama-(rocm|vulkan|cuda)' }) -join ';')
try {
    Push-Location $folder
    & .\llama-server.exe @serverArgs
} finally {
    Pop-Location
    if ($osProc -and -not $osProc.HasExited) {
        Stop-Process -Id $osProc.Id -Force -ErrorAction SilentlyContinue
    }
}
