param(
    [string]$Time = "09:00",
    [string]$TaskName = "RoboScoutAI-DailyDiscovery"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ScriptPath = Join-Path $PSScriptRoot "run_daily_discovery.py"
$PythonExe = (Get-Command python).Source

$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "`"$ScriptPath`"" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $Time

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Description "RoboScout AI daily discovery-only job (never sends emails automatically)." `
    -Force

Write-Host "Registered Windows Scheduled Task '$TaskName' to run daily at $Time."
Write-Host "Note: This task ONLY discovers, verifies, matches, and drafts. Sending requires manual approval in Streamlit."
