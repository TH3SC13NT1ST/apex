# Registers "APEX continuous recorder": runs src\stream.py around the clock while this computer is on.
# Starts at sign-in and re-checks every 5 minutes, so it restarts itself after a crash, sleep or reboot
# (the recorder's lock file stops a second copy). Public read-only data, no account, never trades.
# Remove with: Unregister-ScheduledTask -TaskName "APEX continuous recorder" -Confirm:$false
$repo = Split-Path -Parent $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "$repo\.venv\Scripts\pythonw.exe" -Argument "src\stream.py" -WorkingDirectory $repo
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$every = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
  -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName "APEX continuous recorder" -Action $action -Trigger $logon, $every -Settings $settings `
  -Description "APEX: record every change in tracked Kalshi markets (research only)" -Force | Out-Null
Start-ScheduledTask -TaskName "APEX continuous recorder"
Get-ScheduledTask -TaskName "APEX continuous recorder" | Select-Object TaskName, State
