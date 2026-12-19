# Registers the weekly Evolution Engine task: Sundays 9:00 AM local time (Central on this laptop).
# Catches up at the next opportunity if the laptop was asleep or off at 9:00 (StartWhenAvailable),
# gives up after 45 minutes, and never runs two copies at once. Runs as the current user, only when
# signed in; it needs no administrator rights and stores no password.
# To remove it:  Unregister-ScheduledTask -TaskName "APEX weekly research cycle" -Confirm:$false

$repo = Split-Path -Parent $PSScriptRoot
$action = New-ScheduledTaskAction -Execute "$repo\scripts\evolution_weekly.cmd" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 9:00am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 45) `
    -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "APEX weekly research cycle" -Action $action -Trigger $trigger -Settings $settings `
    -Description "APEX Evolution Engine: weekly research cycle (simulated research only, no trading)." -Force
