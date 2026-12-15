# Build a local Vulkan llama.cpp that includes Qwen4 top-k row attention.
# Release b13302/b13304 do not. Uses a portable MinGW in variants/runtime/toolchain
# so no admin install is required. Does not stop or start llama-server.
param(
    [string]$Source = ''
)

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $Source) { $Source = Join-Path $Root 'variants\runtime\llama.cpp-src' }
$Build = Join-Path $Root 'variants\runtime\llama.cpp-build'
$Dest = Join-Path $Root 'variants\runtime\llama-vulkan-qwen4'
$Tool = Join-Path $Root 'variants\runtime\toolchain'
$Downloads = Join-Path $Tool 'downloads'
if (-not (Test-Path (Join-Path $Source 'CMakeLists.txt'))) {
    throw "llama.cpp source not found at $Source"
}

function Expand-Zip([string]$Zip, [string]$Into) {
    if (-not (Test-Path $Zip)) { throw "Missing $Zip" }
    New-Item -ItemType Directory -Force -Path $Into | Out-Null
    & tar.exe -xf $Zip -C $Into
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract $Zip" }
}

$gcc = Join-Path $Tool 'mingw64\bin\g++.exe'
if (-not (Test-Path $gcc)) {
    Expand-Zip (Join-Path $Downloads 'winlibs.zip') $Tool
}
function Find-KitwareCmake {
    Get-ChildItem $Tool -Directory -Filter 'cmake-*' -ErrorAction SilentlyContinue | ForEach-Object {
        $candidate = Join-Path $_.FullName 'bin\cmake.exe'
        if (Test-Path $candidate) { $candidate }
    } | Select-Object -First 1
}
$cmakePath = Find-KitwareCmake
if (-not $cmakePath) {
    Expand-Zip (Join-Path $Downloads 'cmake.zip') $Tool
    $cmakePath = Find-KitwareCmake
}
if (-not $cmakePath) { throw "Kitware cmake.exe not found" }
$cmakeExe = Get-Item $cmakePath
if (-not $cmakeExe) { throw "cmake.exe not found after extract" }
$ninja = Join-Path $Tool 'ninja.exe'
if (-not (Test-Path $ninja)) {
    Expand-Zip (Join-Path $Downloads 'ninja.zip') $Tool
}
$vkHeader = Get-ChildItem $Tool -Recurse -Filter vulkan.h -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $vkHeader) {
    Expand-Zip (Join-Path $Downloads 'vulkan-headers.zip') $Tool
    $vkHeader = Get-ChildItem $Tool -Recurse -Filter vulkan.h | Select-Object -First 1
}
if (-not $vkHeader) { throw "vulkan.h not found" }
$vkInclude = $vkHeader.Directory.Parent.FullName

$vulkanDll = Join-Path $env:SystemRoot 'System32\vulkan-1.dll'
if (-not (Test-Path $vulkanDll)) { throw "vulkan-1.dll is not installed" }

# Kitware CMake must come before MinGW's CMake. MinGW's curl has no CA bundle, so FetchContent fails TLS.
$env:PATH = "$($cmakeExe.DirectoryName);$(Join-Path $Tool 'mingw64\bin');$Tool;" + $env:PATH
if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Build | Out-Null

Write-Host "[build] compiler $gcc"
Write-Host "[build] headers  $vkInclude"
& $cmakeExe.FullName -S $Source -B $Build -G Ninja `
    -DCMAKE_BUILD_TYPE=Release `
    -DCMAKE_C_COMPILER="$(Join-Path $Tool 'mingw64\bin\gcc.exe')" `
    -DCMAKE_CXX_COMPILER="$(Join-Path $Tool 'mingw64\bin\g++.exe')" `
    "-DCMAKE_MAKE_PROGRAM=$ninja" `
    "-DCMAKE_C_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00" `
    "-DCMAKE_CXX_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00" `
    -DGGML_VULKAN=ON `
    -DGGML_RPC=ON `
    -DGGML_NATIVE=ON `
    -DLLAMA_BUILD_TESTS=OFF `
    -DLLAMA_BUILD_EXAMPLES=ON `
    -DLLAMA_BUILD_SERVER=ON `
    "-DVulkan_INCLUDE_DIR=$vkInclude" `
    "-DVulkan_LIBRARY=$vulkanDll"
if ($LASTEXITCODE -ne 0) { throw "cmake configure failed" }

$jobs = [Math]::Max(1, [Environment]::ProcessorCount - 2)
& $cmakeExe.FullName --build $Build --parallel $jobs
if ($LASTEXITCODE -ne 0) { throw "cmake build failed" }

$server = Join-Path $Build 'bin\llama-server.exe'
if (-not (Test-Path $server)) { throw "llama-server.exe was not produced" }
if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
Copy-Item (Join-Path $Build 'bin\*') $Dest -Force
foreach ($dll in @('libstdc++-6.dll', 'libgcc_s_seh-1.dll', 'libwinpthread-1.dll', 'libgomp-1.dll', 'libdl.dll')) {
    $src = Join-Path $Tool "mingw64\bin\$dll"
    if (Test-Path $src) { Copy-Item $src $Dest -Force }
}
$rev = (& git -C $Source rev-parse --short HEAD).Trim()
Set-Content -Path (Join-Path $Dest 'SOURCE.txt') -Value "llama.cpp $rev GGML_VULKAN=ON mingw`n" -Encoding ascii
Write-Host "[build] $Dest  ($rev)"
