param(
    [string]$Bind = '192.168.0.117',
    [string]$Upstream = '192.168.0.1',
    [string[]]$CarIP = @('192.168.0.217','192.168.0.85')
)
$ErrorActionPreference = 'Stop'
$TaskArgs = @('-u', (Join-Path $PSScriptRoot 'run_test.py'), '--bind', $Bind, '--upstream', $Upstream)
foreach ($TaskAddress in $CarIP) { $TaskArgs += @('--car-ip', $TaskAddress) }
& python @TaskArgs
exit $LASTEXITCODE
