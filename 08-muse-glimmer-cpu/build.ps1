$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot '..\variants\runtime'
$previousPath = $env:Path
try {
    $env:Path = "$runtime\toolchain\mingw64\bin;$env:Path"
    New-Item -ItemType Directory -Force "$PSScriptRoot\build" | Out-Null
    & g++.exe -O3 -Wall -Wextra -shared -fopenmp -march=znver2 "-I$runtime\llama.cpp-src\ggml\include" "$PSScriptRoot\bench.cpp" "$PSScriptRoot\q4k.S" -o "$PSScriptRoot\build\bench.dll"
    if ($LASTEXITCODE) { throw 'Benchmark build failed' }
} finally {
    $env:Path = $previousPath
}
