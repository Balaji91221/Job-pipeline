<#
Install and start the persistent personal monitor for this checkout.
Preview with -WhatIf. Use -Status, -Stop, -Start or -Remove afterwards.
The monitor reads its own settings. Never put secrets in task arguments.
#>
[CmdletBinding(SupportsShouldProcess = $true, DefaultParameterSetName = 'Install')]
param(
    [Parameter(ParameterSetName = 'Install')][switch]$Install,
    [Parameter(ParameterSetName = 'Start')][switch]$Start,
    [Parameter(ParameterSetName = 'Stop')][switch]$Stop,
    [Parameter(ParameterSetName = 'Status')][switch]$Status,
    [Parameter(ParameterSetName = 'Remove')][switch]$Remove
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'scheduled-task-scope.ps1')
$root = Split-Path -Parent $PSScriptRoot
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = Get-RoleTrailTaskName 'RoleTrail-Monitor' $root $identity.User.Value
$exe = Join-Path $root '.venv\Scripts\python.exe'
$arguments = '-m jobfinder.monitor run'
$tasks = @(Get-RoleTrailRootTasks)
$existing = $tasks | Where-Object { $_.TaskName -ieq $name }
if ($existing) {
    Assert-RoleTrailTaskOwner $existing $identity $root $exe $arguments
}
elseif ($Start -or $Stop -or $Status -or $Remove) {
    if ($Start) { throw 'Install the monitor first by running this script without -Start.' }
    Write-Host "No scheduled monitor named '$name' for this checkout."
    return
}

if ($Status) {
    Write-Host "$name is $($existing.State)."
    Get-ScheduledTaskInfo -TaskPath '\' -TaskName $name
    return
}
if ($Stop -or $Remove) {
    $action = if ($Remove) { 'Stop and unregister this monitor' } else { 'Disable and stop this monitor' }
    if ($PSCmdlet.ShouldProcess($name, $action)) {
        $wasActive = $existing.State -in @('Running', 'Queued')
        if ($existing.State -ne 'Disabled') {
            Disable-ScheduledTask -TaskPath '\' -TaskName $name | Out-Null
        }
        if ($wasActive) {
            Stop-ScheduledTask -TaskPath '\' -TaskName $name
        }
        if ($Remove) {
            Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false
        }
    }
    return
}

if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw 'Run setup.ps1 first to create the project environment.'
}
Assert-RoleTrailNoDuplicateTask $tasks $name $root $exe $arguments
if ($existing -and $existing.State -in @('Running', 'Queued')) {
    Write-Host "$name is already $($existing.State). Use -Stop before changing its settings."
    return
}

if (-not $PSCmdlet.ShouldProcess($name, 'Check configuration and start the personal monitor now and at sign-in')) {
    return
}
Push-Location -LiteralPath $root
try {
    & $exe -m jobfinder.monitor check
    if ($LASTEXITCODE -ne 0) {
        throw 'Fix the monitor configuration before starting the task.'
    }
}
finally {
    Pop-Location
}
if ($Start) {
    if ($existing.State -eq 'Disabled') {
        Enable-ScheduledTask -TaskPath '\' -TaskName $name | Out-Null
    }
}
else {
    $action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $root -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $identity.Name
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 2) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    $principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskPath '\' -TaskName $name -Trigger $trigger -Action $action `
        -Settings $settings -Principal $principal -Force:([bool]$existing) `
        -Description 'Personal RoleTrail employer monitor. Runs while this user is signed in.' | Out-Null
}
Start-ScheduledTask -TaskPath '\' -TaskName $name
Write-Host "Requested startup for $name. Check -Status and the monitor heartbeat."
