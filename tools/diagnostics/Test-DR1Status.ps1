# Read-only status. Reachability does not establish ownership or server version.
$projectRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$ErrorActionPreference = 'Stop'
$client = [Net.Sockets.TcpClient]::new()
$reachable = $false
try {
    $pending = $client.BeginConnect('127.0.0.1', 8443, $null, $null)
    if ($pending.AsyncWaitHandle.WaitOne(750)) {
        try { $client.EndConnect($pending); $reachable = $client.Connected } catch {}
    }
} finally { $client.Dispose() }
$gameProcesses = @(Get-Process -Name drt -ErrorAction SilentlyContinue | ForEach-Object {
    $executablePath = $null
    try { $executablePath = $_.Path } catch {}
    [pscustomobject]@{ processId = $_.Id; path = $executablePath }
})
$latestCapture = Get-ChildItem -LiteralPath (Join-Path $projectRoot 'outputs') -Directory -Filter 'capture-*' |
    Sort-Object Name -Descending | Select-Object -First 1
$captureInfo = $null
if ($latestCapture) {
    $captureLog = Get-Item -LiteralPath (Join-Path $latestCapture.FullName 'events.jsonl') -ErrorAction SilentlyContinue
    $captureInfo = [pscustomobject]@{
        directory = $latestCapture.FullName
        lastWriteUtc = if ($captureLog) { $captureLog.LastWriteTimeUtc.ToString('o') } else { $null }
        note = 'Existing log only; does not prove a capture is currently attached.'
    }
}
[pscustomobject]@{
    checkedUtc = [DateTime]::UtcNow.ToString('o')
    port8443Reachable = $reachable
    portOwner = 'Not verified'
    gameProcesses = $gameProcesses
    latestCapture = $captureInfo
} | ConvertTo-Json -Depth 4
