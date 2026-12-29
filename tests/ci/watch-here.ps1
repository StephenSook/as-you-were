# Run once by default. -Plant also asks for a missing page on this run only.
[CmdletBinding(DefaultParameterSetName='Once')]
param(
    [Parameter(ParameterSetName='Install')][switch]$Install,
    [Parameter(ParameterSetName='Remove')][switch]$Remove,
    [Parameter(ParameterSetName='Once')][switch]$Plant
)

$taskName = 'As You Were - public links'
$endUtc = [DateTimeOffset]'2027-01-09T12:00:00Z'

function New-WatchTaskXml([string]$ScriptPath, [string]$Sid) {
    $escaped = [Security.SecurityElement]::Escape($ScriptPath)
    $end = $endUtc.UtcDateTime.ToString('s') + 'Z'
    # Use UTC on both boundaries. A notification needs the signed-in desktop.
    @"
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <TimeTrigger>
      <Repetition><Interval>PT10M</Interval></Repetition>
      <StartBoundary>2026-12-27T00:10:00Z</StartBoundary>
      <EndBoundary>$end</EndBoundary>
      <Enabled>true</Enabled>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="user">
      <UserId>$Sid</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT9M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="user">
    <Exec>
      <Command>$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe</Command>
      <Arguments>-NoProfile -NonInteractive -WindowStyle Hidden -File "$escaped"</Arguments>
    </Exec>
  </Actions>
</Task>
"@
}

function Show-WatchAlarm([string]$Message) {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $icon = New-Object System.Windows.Forms.NotifyIcon
    try {
        $icon.Icon = [Drawing.SystemIcons]::Warning
        $icon.Visible = $true
        $icon.ShowBalloonTip(10000, 'As You Were', $Message, [Windows.Forms.ToolTipIcon]::Warning)
        Start-Sleep -Seconds 10
    } finally {
        $icon.Dispose()
    }
}

function Invoke-LinkWatch([DateTimeOffset]$Now, [string]$LogPath, [switch]$Plant) {
    if ($Now -ge $endUtc) {
        Write-Host 'Watch ended on 9 January 2027 at 12:00 UTC.'
        return 0
    }
    # GitHub began only 3 scheduled runs of watch.yml from 27 December 23:17 UTC to 28 December 23:37 UTC, the last one
    # 12.4 hours before. A limit of 3 hours would warn every 10 minutes. This computer checks the links itself, so it warns
    # about GitHub's own watch only after a whole day without a run.
    $arguments = @('-I', '-B', (Join-Path $PSScriptRoot 'watch.py'), '--extra', 'run watch.yml 24')
    if ($Plant) { $arguments += '--plant' }
    try {
        $lines = @(& python.exe @arguments 2>&1)
        $code = $LASTEXITCODE
    } catch {
        $lines = @("BAD could not run the watch. $_")
        $code = 1
    }
    if (!$lines.Count) {
        $lines = @('BAD watch returned no results')
        $code = 1
    }
    $faults = @($lines -match '^BAD ')
    if ($code -ne 0 -and !$faults.Count) {
        $lines += "BAD watch exited with code $code"
        $faults = @($lines[-1])
    }
    foreach ($line in $lines) {
        $entry = "$([DateTime]::UtcNow.ToString('o')) $line"
        Add-Content -LiteralPath $LogPath -Value $entry -Encoding UTF8
        Write-Host $entry
    }
    if ($faults.Count) {
        Show-WatchAlarm "$($faults[0]) (see $LogPath)"
        if ($code -eq 0) { return 1 }
    }
    return $code
}

# Dot sourcing makes the functions available to the offline tests.
if ($MyInvocation.InvocationName -eq '.') { return }
if ($Install) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $xml = New-WatchTaskXml $PSCommandPath $sid
    Register-ScheduledTask -TaskName $taskName -Xml $xml -ErrorAction Stop
} elseif ($Remove) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop
} else {
    $log = Join-Path $PSScriptRoot 'watch-here.log'
    $result = Invoke-LinkWatch ([DateTimeOffset]::UtcNow) $log -Plant:$Plant
    exit $result
}
