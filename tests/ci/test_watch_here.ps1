# Run with powershell.exe -NoProfile -File tests/ci/test_watch_here.ps1
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'watch-here.ps1')

function Assert-WatchTest([bool]$Passed, [string]$Reason) {
    if (!$Passed) { throw $Reason }
}

$sample = 'C:\folder & space\watch-here.ps1'
[xml]$xml = New-WatchTaskXml $sample 'S-1-5-21-123'
$trigger = $xml.Task.Triggers.TimeTrigger
Assert-WatchTest ($trigger.Repetition.Interval -eq 'PT10M') 'wrong interval'
Assert-WatchTest ($trigger.StartBoundary -eq '2026-12-27T00:10:00Z') 'wrong start'
Assert-WatchTest ($trigger.EndBoundary -eq '2027-01-09T12:00:00Z') 'wrong end'
Assert-WatchTest ($xml.Task.Principals.Principal.LogonType -eq 'InteractiveToken') 'needs a desktop'
Assert-WatchTest ($xml.Task.Settings.MultipleInstancesPolicy -eq 'IgnoreNew') 'overlapping runs'
$action = $xml.Task.Actions.Exec
Assert-WatchTest ($action.Command.EndsWith('\powershell.exe')) 'wrong host'
Assert-WatchTest ($action.Arguments.EndsWith("-File ""$sample""")) 'wrong path or switches'

# Keep the test offline. No scheduled task or notification is created.
function python.exe {
    $script:called = $args
    Set-Variable -Scope 1 -Name LASTEXITCODE -Value $script:status
    $script:reply
}
function Show-WatchAlarm([string]$Message) {
    $script:alarms += $Message
}

$log = Join-Path $PSScriptRoot ([guid]::NewGuid().ToString() + '.log')
$now = [DateTimeOffset]'2027-01-09T11:59:59Z'
$alarms = @()
try {
    $status = 0
    $reply = @('good page example', 'good run watch.yml')
    $result = Invoke-LinkWatch $now $log
    Assert-WatchTest ($result -eq 0 -and !$alarms.Count) 'false alarm'
    Assert-WatchTest ($called.Count -eq 5 -and $called[2] -eq (Join-Path $PSScriptRoot 'watch.py')) 'wrong checker'
    Assert-WatchTest ($called[3] -eq '--extra' -and $called[4] -eq 'run watch.yml 24') 'missing schedule check'

    $status = 1
    $reply = @('good page example', 'BAD run watch.yml: too old')
    $result = Invoke-LinkWatch $now $log
    Assert-WatchTest ($result -eq 1 -and $alarms.Count -eq 1 -and $alarms[0].Contains('too old')) 'missed stale run'

    $reply = @('BAD page https://alarm.invalid/ missing')
    $result = Invoke-LinkWatch $now $log -Plant
    Assert-WatchTest ($called[-1] -eq '--plant' -and $alarms.Count -eq 2 -and $result -eq 1) 'missed planted fault'
    $entries = @(Get-Content -LiteralPath $log -Encoding UTF8)
    Assert-WatchTest ($entries.Count -eq 5) 'missing log entries'
    foreach ($entry in $entries) {
        Assert-WatchTest ($entry -match '^\d{4}-\d\d-\d\dT\S+Z (good|BAD) ') "bad timestamp $entry"
    }
    Assert-WatchTest ($entries[3].EndsWith('too old')) 'lost error reason'

    $status = 2
    $reply = @('BAD list')
    $result = Invoke-LinkWatch $now $log
    Assert-WatchTest ($result -eq 2 -and $alarms.Count -eq 3) 'missed bad list'
    $status = 0
    $reply = @()
    $result = Invoke-LinkWatch $now $log
    Assert-WatchTest ($result -eq 1 -and $alarms.Count -eq 4) 'silent checker'

    $called = $null
    $result = Invoke-LinkWatch $now.AddSeconds(1) $log -Plant
    Assert-WatchTest ($result -eq 0 -and !$called -and $alarms.Count -eq 4) 'asked after retirement'
    Write-Host 'Windows watch tests passed.'
} finally {
    if (Test-Path -LiteralPath $log) { Remove-Item -LiteralPath $log }
}
