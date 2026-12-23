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
    [string]$Preset = '',
    [string]$Listen = '127.0.0.1',
    [int]$Port = 8080,
    [int]$Context = 8192,
    [ValidateSet('f16', 'q8_0', 'q4_0')]
    [string]$KvQuant = 'f16',
    [int]$MtpDepth = 2,
    [ValidateSet('auto', 'on', 'off')]
    [string]$LazyMode = 'on',
    [int]$NCpuMoe = -1,
    [int]$FitMargin = 1024,
    [int]$MoeCacheMib = 0,
    [string]$ApiKey = '',
    [switch]$Bench,
    [switch]$WithOsUi,
    [switch]$Replace,
    [int]$OsPort = 8088,
    [switch]$PrintPython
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

function Resolve-Python {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and $cmd.Source -notmatch 'WindowsApps') { return $cmd.Source }
    $root = Join-Path $env:LOCALAPPDATA 'Programs\Python'
    if (Test-Path $root) {
        $found = Get-ChildItem $root -Recurse -Filter python.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\Python\d+\\python.exe$' } |
            Sort-Object FullName -Descending |
            Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py -and $py.Source -and $py.Source -notmatch 'WindowsApps') { return $py.Source }
    throw 'python.exe not found. Install Python 3 or add it to PATH.'
}

$script:PythonExe = Resolve-Python
if ($PrintPython) {
    Write-Output $script:PythonExe
    exit 0
}

if ($Preset -and -not $Model) {
    $fetch = Join-Path $PSScriptRoot 'fetch_model.py'
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $located = & $script:PythonExe $fetch --locate-preset $Preset 2>&1
    $locateCode = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($locateCode -eq 3) {
        $already = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -match ('fetch_model\.py' ) -and $_.CommandLine -match ('--preset\s+' + [regex]::Escape($Preset) + '(\s|$)') })
        if ($already.Count -gt 0) {
            Write-Host "[fetch] preset $Preset is already downloading (pid $($already[0].ProcessId)). The running server was left in place."
            exit 3
        }
        Write-Host "[fetch] preset $Preset"
        & $script:PythonExe -m pip install -q -U huggingface_hub hf_xet
        & $script:PythonExe $fetch --preset $Preset
        if ($LASTEXITCODE -ne 0) { throw "Preset $Preset did not download" }
        $located = & $script:PythonExe $fetch --locate-preset $Preset
        if ($LASTEXITCODE -ne 0) { throw "Preset $Preset downloaded but no GGUF shard was found" }
    } elseif ($locateCode -ne 0) {
        throw (($located | Out-String).Trim())
    }
    $Model = (($located | Out-String).Trim())
}

function Get-HardwareInfo {
    $raw = & $script:PythonExe (Join-Path $PSScriptRoot 'probe_gpu.py') --json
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

function Resolve-ModelFile([string]$ExplicitModel, [int]$VramMib, [int]$RamMib) {
    $py = Join-Path $PSScriptRoot 'resolve_model.py'
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $out = & $script:PythonExe $py --root $Root --vram-mib $VramMib --ram-mib $RamMib --model $ExplicitModel 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($code -eq 3) { return $null }
    $text = ($out | Out-String).Trim()
    if ($code -ne 0) { throw $text }
    return (Get-Item -LiteralPath $text)
}

$running = @(Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue)
if ($running.Count -gt 0) {
    if ($Replace) {
        $targetLabel = if ($Model) { $Model } else { 'selected model' }
        Write-Host "[replace] stopping llama-server so $targetLabel can load"
        foreach ($proc in $running) { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue }
        $deadline = (Get-Date).AddSeconds(30)
        do {
            Start-Sleep -Seconds 1
            $running = @(Get-CimInstance Win32_Process -Filter "Name='llama-server.exe'" -ErrorAction SilentlyContinue)
        } while ($running.Count -gt 0 -and (Get-Date) -lt $deadline)
        if ($running.Count -gt 0) { throw "llama-server did not exit" }
    } else {
        Write-Host "[stop] llama-server is already using the GPU ($($running.Count) process). Stop it before another deploy or bench; a second copy collapses decode."
        exit 0
    }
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
$ramMib = [int]$hw.ram_total_mib
$shard = Resolve-ModelFile $Model $vramMib $ramMib
if (-not $shard) {
    $preset = 'qwen4-32gb'
    if ($vramMib -gt 0 -and $vramMib -lt 18000) { $preset = 'qwen4-16gb' }
    elseif ($vramMib -gt 0 -and $vramMib -lt 28000) { $preset = 'qwen4-24gb' }
    Write-Host "[fetch] no weights yet; downloading preset $preset"
    & $script:PythonExe -m pip install -q -U huggingface_hub hf_xet
    & $script:PythonExe (Join-Path $PSScriptRoot 'fetch_model.py') --preset $preset
    $shard = Resolve-ModelFile '' $vramMib $ramMib
}
if (-not $shard) { throw "Qwen4 weights did not land under $Root\models" }

$inspectRaw = & $script:PythonExe (Join-Path $PSScriptRoot 'resolve_model.py') --root $Root --vram-mib $vramMib --ram-mib $ramMib --model $shard.FullName --inspect
if ($LASTEXITCODE -ne 0) { throw "Failed to inspect GGUF metadata for $($shard.FullName)" }
$meta = $inspectRaw | ConvertFrom-Json
$hasPle = [bool]$meta.has_ple
$hasMtp = [bool]$meta.has_mtp
$isMoe = [bool]$meta.is_moe
$fitsVramOnly = [bool]$meta.fits_vram_only

$blockCount = [int]$meta.block_count
$estGpuGib = [double]$meta.est_gpu_gib
$vramGib = if ($vramMib -gt 0) { $vramMib / 1024.0 } else { 32.0 }

# llama.cpp's -fit on aborts if -ot (tensor_buft_overrides) is also set.
# So when has_ple=True AND the active core exceeds VRAM, compute --n-cpu-moe directly.
$effectiveNCpuMoe = if ($NCpuMoe -ge 0) { $NCpuMoe } else { 0 }
$useAutoFit = ($selected -ne 'cpu') -and (-not $fitsVramOnly) -and ($NCpuMoe -lt 0) -and (-not $hasPle)
if (($selected -ne 'cpu') -and (-not $fitsVramOnly) -and ($NCpuMoe -lt 0) -and $hasPle -and $isMoe) {
    $layers = if ($blockCount -gt 0) { $blockCount } else { 48 }
    $usableVramGib = [Math]::Max(4.0, $vramGib - 5.0)
    $gpuRatio = [Math]::Min(0.95, [Math]::Max(0.1, $usableVramGib / [Math]::Max($estGpuGib, 1.0)))
    $effectiveNCpuMoe = [int][Math]::Ceiling($layers * (1.0 - $gpuRatio))
    Write-Host "[vram-plan] has_ple=True + est_gpu=${estGpuGib}GiB > VRAM=${vramMib}MiB -> auto --n-cpu-moe $effectiveNCpuMoe / $layers layers"
}
$ngl = if ($selected -eq 'cpu') { '0' } elseif ($useAutoFit) { 'auto' } else { '999' }

$device = switch ($selected) {
    'amd-rocm'    { 'ROCm0' }
    'nvidia-cuda' { 'CUDA0' }
    'cpu'         { 'none' }
    default       { 'Vulkan0' }
}
Write-Host "[variant]  $selected ($folder) device $device"
Write-Host "[model]    $($shard.FullName)"
Write-Host "[inspect]  arch=$($meta.arch) size=$($meta.total_gib)GiB est_gpu=$($meta.est_gpu_gib)GiB ple=$hasPle mtp=$hasMtp moe=$isMoe fits_vram=$fitsVramOnly auto_fit=$useAutoFit"

if ($Bench) {
    if (-not (Test-Path $benchExe)) { Write-Host "llama-bench.exe not found in $folder"; exit 2 }
    $benchArgs = @(
        '-m', $shard.FullName,
        '-fa', 'on',
        '-p', '512',
        '-n', '128',
        '-r', '2',
        '-lm', 'mmap',
        '-lzm', $LazyMode,
        '-ctk', $KvQuant,
        '-ctv', $KvQuant,
        '--device', $device
    )
    if ($useAutoFit) {
        $benchArgs += @('-fitt', "$FitMargin")
    } else {
        $benchArgs += @('-ngl', "$ngl")
    }
    if ($hasPle) {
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

if ($useAutoFit) {
    $serverArgs += @('-fit', 'on', '-fitt', "$FitMargin")
}
if ($hasPle) {
    $serverArgs += @('-ot', 'per_layer_token_embd=CPU')
}
if ($hasMtp -and $MtpDepth -gt 0) {
    $serverArgs += @('--spec-type', 'draft-mtp', '--spec-draft-n-max', "$MtpDepth")
}
if ($effectiveNCpuMoe -gt 0) {
    $serverArgs += @('--n-cpu-moe', "$effectiveNCpuMoe")
}
if ($MoeCacheMib -gt 0) {
    $serverArgs += @('--moe-cache-mib', "$MoeCacheMib")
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
        $quotedOsArgs = ($osArgs | ForEach-Object { if ($_ -match '\s') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ } }) -join ' '
        Write-Host "[os-shell] starting llm.asm split-pane OS UI on http://${backendHost}:${OsPort}"
        $osProc = Start-Process -FilePath $script:PythonExe -ArgumentList $quotedOsArgs -PassThru -NoNewWindow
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
