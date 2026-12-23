@echo off
setlocal
cd /d "%~dp0"
if not exist "build\rdna-agent\console.iso" (
    echo Build the assistant first with python agent\build.py
    goto failed
)
where qemu-system-x86_64.exe >nul 2>nul || (
    echo QEMU is missing from PATH.
    goto failed
)
if not defined OVMF_CODE for %%I in (qemu-system-x86_64.exe) do set "OVMF_CODE=%%~dp$PATH:Ishare\edk2-x86_64-code.fd"
if not exist "%OVMF_CODE%" (
    echo Set OVMF_CODE to the x64 OVMF code file.
    goto failed
)
echo Running one automatic diagnosis. Wait for the next m0 prompt to type.
echo Try model, status, ask or diag. Type shutdown to exit.
echo Local session logs include typed questions. Avoid secrets.
python agent\run.py --auto %*
if not errorlevel 1 exit /b 0
:failed
echo See agent\README.md for setup instructions.
pause
exit /b 1
