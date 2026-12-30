param([ValidateSet('test','incident','repair','attention')] [string]$Kind)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Information
$icon.BalloonTipTitle = 'Whodunit'
$icon.BalloonTipText = switch ($Kind) {
 'test' { 'Test notification. No store change was made.' }
 'incident' { 'A checkout investigation needs review. Open your private case files.' }
 'repair' { 'The repair journal changed. Open Whodunit to review the result.' }
 'attention' { 'An operation stopped. Review the store journal before continuing.' }
}
$script:confirmed = $false
$icon.add_BalloonTipShown({ $script:confirmed = $true })
try {
 $icon.Visible = $true
 $icon.ShowBalloonTip(5000)
 $until = [DateTime]::UtcNow.AddSeconds(12)
 while ([DateTime]::UtcNow -lt $until) {
   [System.Windows.Forms.Application]::DoEvents()
   Start-Sleep -Milliseconds 80
   if ($script:confirmed) { Start-Sleep -Milliseconds 3500; break }
 }
 if ($script:confirmed) { Write-Output 'confirmed' } else { Write-Output 'attempted' }
} finally { $icon.Dispose() }
