param([string]$PreviousWorkspace = '', [switch]$SecondDaily, [switch]$KeepRunning)
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$ErrorActionPreference = 'Stop'
$portClient = [Net.Sockets.TcpClient]::new()
$portReachable = $false
try {
    $pending = $portClient.BeginConnect('127.0.0.1', 8443, $null, $null)
    if ($pending.AsyncWaitHandle.WaitOne(750)) {
        try { $portClient.EndConnect($pending); $portReachable = $portClient.Connected } catch {}
    }
} finally { $portClient.Dispose() }
if ($portReachable) {
    throw 'Port 8443 is in use. Stop the existing DR1 server with Ctrl+C in its window before starting this version.'
}
$certDirectory = Join-Path $projectRoot 'outputs\dr1-certs'
if (-not (Test-Path -LiteralPath (Join-Path $certDirectory 'server-key.pem')) -and -not [string]::IsNullOrWhiteSpace($PreviousWorkspace)) {
    $certDirectory = Join-Path $PreviousWorkspace 'outputs\dr1-certs'
}
Push-Location (Join-Path $projectRoot 'outputs\dirtforever')
try {
    $extraArguments = @()
    if ($SecondDaily) { $extraArguments += @('--extra-event-file', 'data/dr1/second-daily.json') }
    if (-not $KeepRunning) {
        $extraArguments += @('--stop-with-game', 'C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe')
    }
    & python -m dr1server.server --cert (Join-Path $certDirectory 'server-cert.pem') --key (Join-Path $certDirectory 'server-key.pem') --event-file data/dr1/test-event.json --enable-delta --delta-registry data/dr1/delta-registry.json @extraArguments
    if ($LASTEXITCODE -ne 0) { throw "Server exited with code $LASTEXITCODE" }
} finally { Pop-Location }
