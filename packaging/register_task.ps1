<#
.SYNOPSIS
    Creates, updates or removes the scheduled task that shows the water reminder.

.DESCRIPTION
    The task has two triggers:
      1. at logon of the current user   -> one reminder after logging in
      2. every N minutes                -> a fixed grid, counted from the moment you run this
    While a popup is open, new starts are ignored (MultipleInstances IgnoreNew), so popups
    never pile up. Running this again replaces the task (same name), so there is never
    more than one timer. Note that the grid restarts: the next popup is N minutes from now.

    Which days and hours actually show a popup is set in settings.json (schedule section);
    the app checks that itself. The settings window runs this script for you when the interval changes.

.EXAMPLE
    .\register_task.ps1                 # interval from settings.json (default 60 minutes)
.EXAMPLE
    .\register_task.ps1 -Minutes 45     # every 45 minutes, ignoring settings.json
.EXAMPLE
    .\register_task.ps1 -Unregister     # remove the task (the app stays installed)
.EXAMPLE
    .\register_task.ps1 -WhatIf         # show what would happen
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateRange(0, 1440)]
    [int]$Minutes = 0,

    [string]$Exe = (Join-Path $PSScriptRoot "PixelWaterReminder.exe"),

    [string]$ConfigPath = $(if ($env:PIXELWATER_CONFIG) { $env:PIXELWATER_CONFIG } else { Join-Path $env:LOCALAPPDATA "PixelWaterReminder\settings.json" }),

    [string]$TaskName = "PixelWaterReminder",

    [switch]$Unregister
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$DefaultMinutes = 60   # keep in sync with interval_minutes in src/pixel_water_reminder/config.py

if ($Unregister) {
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        if ($PSCmdlet.ShouldProcess($TaskName, "Unregister scheduled task")) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
            Write-Host "Removed scheduled task '$TaskName'."
        }
    } else {
        Write-Host "Scheduled task '$TaskName' does not exist; nothing to do."
    }
    return
}

if ($Minutes -le 0) {
    $Minutes = $DefaultMinutes
    if (Test-Path -LiteralPath $ConfigPath) {
        try {
            $json = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
            $prop = $json.PSObject.Properties["interval_minutes"]   # StrictMode-safe lookup
            $value = if ($prop) { $prop.Value } else { $null }
            if ($value -is [ValueType] -and -not ($value -is [bool]) -and [int]$value -ge 1 -and [int]$value -le 1440) {
                $Minutes = [int]$value
            } else {
                Write-Warning "interval_minutes in $ConfigPath is missing or out of range (1-1440); using $DefaultMinutes."
            }
        } catch {
            Write-Warning "Could not read ${ConfigPath}: $($_.Exception.Message). Using $DefaultMinutes minutes."
        }
    }
}

if (-not (Test-Path -LiteralPath $Exe)) {
    throw "Reminder executable not found: $Exe"
}

# --remind = show a reminder; starting the exe without arguments opens the settings window
$action = New-ScheduledTaskAction -Execute $Exe -Argument "--remind" -WorkingDirectory (Split-Path -Parent $Exe)
$logon  = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$timer  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes($Minutes) `
    -RepetitionInterval (New-TimeSpan -Minutes $Minutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0)   # 0 = no limit: the popup may wait for a click

if ($PSCmdlet.ShouldProcess($TaskName, "Register scheduled task every $Minutes minutes")) {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($logon, $timer) `
        -Settings $settings -Description "Shows the Pixel Water Reminder popup." -Force | Out-Null
    Write-Host "Scheduled task '$TaskName': at logon and every $Minutes minutes (next: $((Get-Date).AddMinutes($Minutes).ToString('HH:mm')))."
}
