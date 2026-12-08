$ErrorActionPreference = 'Stop'
$resultFile = Join-Path $PSScriptRoot '..\runs\windows-time-sync.json'
try {
    Set-Service -Name W32Time -StartupType Automatic
    Start-Service -Name W32Time
    $config = & w32tm /config '/manualpeerlist:106.55.184.199,0x8 203.107.6.88,0x8' /syncfromflags:manual /update 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($config -join "`n") }
    Restart-Service -Name W32Time
    $sync = & w32tm /resync /rediscover 2>&1
    $syncExitCode = $LASTEXITCODE
    $status = & w32tm /query /status 2>&1
    @{success=(($status -join "`n") -match '(?m)^Leap[^:]*:\s*0\b');time=(Get-Date).ToUniversalTime().ToString('o');resync=($sync -join "`n");status=($status -join "`n")} | ConvertTo-Json | Set-Content -LiteralPath $resultFile -Encoding UTF8
} catch {
    @{success=$false;error=$_.Exception.Message} | ConvertTo-Json | Set-Content -LiteralPath $resultFile -Encoding UTF8
    exit 1
}
