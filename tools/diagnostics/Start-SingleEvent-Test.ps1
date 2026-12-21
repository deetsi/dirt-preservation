param(
    [string]$PreviousWorkspace = '',
    [int]$Seconds = 1800,
    [switch]$ObserveStageIds,
    [switch]$ObserveRestrictions
)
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
$certDirectory = Join-Path $projectRoot 'outputs\dr1-certs'
if (-not (Test-Path -LiteralPath (Join-Path $certDirectory 'issuer.der')) -and -not [string]::IsNullOrWhiteSpace($PreviousWorkspace)) {
    $certDirectory = Join-Path $PreviousWorkspace 'outputs\dr1-certs'
}
foreach ($name in @('issuer.der', 'server-cert.pem')) {
    if (-not (Test-Path -LiteralPath (Join-Path $certDirectory $name))) {
        throw 'Existing certificates not found. Run python outputs/prepare-dr1-certificate.py first.'
    }
}
if (Get-Process -Name drt -ErrorAction SilentlyContinue) {
    throw 'Close DiRT Rally first, then run this launcher and launch the game through Steam.'
}
if (-not $portReachable) {
    throw 'Start the existing DR1 delta server first. See docs/SETUP.md.'
}
$savedPythonPath = $env:PYTHONPATH
try {
    if (-not [string]::IsNullOrWhiteSpace($PreviousWorkspace)) {
        # Reuse local investigation dependencies without copying them into the repo.
        $localLibraries = Join-Path $PreviousWorkspace 'work\python-libs'
        if (Test-Path -LiteralPath $localLibraries) {
            $env:PYTHONPATH = $localLibraries + [IO.Path]::PathSeparator + $savedPythonPath
        }
    }
    $extraArguments = @()
    if ($ObserveStageIds) { $extraArguments += '--observe-stage-ids' }
    if ($ObserveRestrictions) { $extraArguments += '--observe-restrictions' }
    & python (Join-Path $projectRoot 'outputs\capture-egonet.py') --seconds $Seconds --redirect-port 8443 --dr1-certificate --certificate-dir $certDirectory --observe-delta-state --single-event-delta @extraArguments
    if ($LASTEXITCODE -ne 0) { throw "Capture exited with code $LASTEXITCODE" }
} finally {
    $env:PYTHONPATH = $savedPythonPath
}
