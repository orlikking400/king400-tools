param([string]$mode = 'on')
$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'king400 guides sync.lnk'
$script = Join-Path $PSScriptRoot 'sync_guides.py'
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*sync_guides.py*--watch*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
if ($mode -eq 'off') {
    Remove-Item $lnk -ErrorAction SilentlyContinue
    Write-Host 'Automatic guide sync is OFF.'
    exit
}
$pyw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pyw) { Write-Host 'pythonw.exe was not found. Install Python first.'; exit 1 }
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $pyw
$s.Arguments = '"' + $script + '" --watch'
$s.WorkingDirectory = $PSScriptRoot
$s.Save()
Start-Process -FilePath $pyw -ArgumentList ('"' + $script + '" --watch') -WorkingDirectory $PSScriptRoot
Write-Host 'Automatic guide sync is ON: it starts with Windows and checks the folder every minute.'
