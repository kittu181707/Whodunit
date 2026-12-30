# Create a per-user shortcut. Requires an existing authorized demo operator profile.
param(
    [Parameter(Mandatory)] [string]$Pythonw,
    [Parameter(Mandatory)] [string]$Fly,
    [string]$Destination = [Environment]::GetFolderPath('DesktopDirectory')
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'Whodunit\fly') -PathType Container)) {
    throw 'An existing Whodunit owner profile is required.'
}
$target = Join-Path (Resolve-Path -LiteralPath $Destination).Path 'Whodunit Owner.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($target)
$link.TargetPath = (Resolve-Path -LiteralPath $Pythonw).Path
$link.WorkingDirectory = $repo
$link.Arguments = '-m ops.launch --fly "' + (Resolve-Path -LiteralPath $Fly).Path + '"'
$link.Description = 'Review verified repairs for the private Whodunit demo'
$link.Save()
Write-Output $target
