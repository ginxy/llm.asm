# Launch the portable llm.asm Self-Evolving Split-Pane AI OS UI.
# Connects to an already-running GPU backend (local or LAN).
param(
    [string]$Backend = 'http://127.0.0.1:8080',
    [string]$Listen = '127.0.0.1',
    [int]$Port = 8088,
    [string]$BackendLabel = 'amd-vulkan',
    [string]$ApiKey = ''
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'llm_asm_os.py'
$pyArgs = @($script, '--backend', $Backend, '--host', $Listen, '--port', "$Port", '--backend-label', $BackendLabel)
if ($ApiKey) { $pyArgs += @('--api-key', $ApiKey) }
& python @pyArgs
