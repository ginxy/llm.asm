# After a Windows logon, start Qwen4 on the GPU and the llm.asm OS.
# A Windows Update reboot otherwise leaves the card idle.
# The task has no time limit. deploy.ps1 exits immediately if llama-server is already running.
#
#   .\variants\portable\install-windows-logon.ps1
#   .\variants\portable\install-windows-logon.ps1 -Uninstall
param([switch]$Uninstall)

$ErrorActionPreference = 'Stop'
$TaskName = 'llm-asm-qwen4'
if ($Uninstall) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "[ok] removed $TaskName"
    exit 0
}

$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$script = Join-Path $PSScriptRoot 'deploy.ps1'
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$user = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -WithOsUi" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Description 'Serve Qwen4 on the AMD or NVIDIA GPU and start the llm.asm OS after logon.' -Force | Out-Null
Write-Host "[ok] $TaskName runs at logon for $user"
Get-ScheduledTask -TaskName $TaskName | ForEach-Object { Write-Host "[task] $($_.TaskName) state $($_.State)" }
