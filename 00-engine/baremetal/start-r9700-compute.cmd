@echo off
setlocal
cd /d "%~dp0"
if not exist "build\llm-asm-r9700-hip.iso" (
    echo Build the QEMU test ISO first with make TARGET=amd-rdna4 hip-iso
    goto failed
)
where nasm.exe >nul 2>nul || (
    echo NASM is missing from PATH. It assembles the two host GPU tests.
    goto failed
)
where qemu-system-x86_64.exe >nul 2>nul || (
    echo QEMU is missing from PATH.
    goto failed
)
if not defined OVMF_CODE for %%I in (qemu-system-x86_64.exe) do set "OVMF_CODE=%%~dp$PATH:Ishare\edk2-x86_64-code.fd"
if not exist "%OVMF_CODE%" (
    echo Set OVMF_CODE to the path of the x64 OVMF code file.
    goto failed
)
echo QEMU uses virtual VGA. Type preflight and compute to test the R9700 via Windows HIP.
echo Type infer to test the local llama.cpp server on port 18080.
python tests\rdna4_boot.py --host-hip --interactive
if not errorlevel 1 exit /b 0
:failed
echo See drivers\amd_rdna4\README.md for setup instructions.
pause
exit /b 1
