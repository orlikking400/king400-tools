# Creates a desktop shortcut "Close All" with the hotkey Ctrl+Alt+Q
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$desk = [Environment]::GetFolderPath('Desktop')
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path $desk 'Close All.lnk'))
$lnk.TargetPath = 'powershell.exe'
$lnk.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Minimized -File "' + (Join-Path $here 'close_all.ps1') + '"'
$lnk.WorkingDirectory = $here
$lnk.IconLocation = "$env:WINDIR\System32\shell32.dll,27"
$lnk.Hotkey = 'Ctrl+Alt+Q'
$lnk.WindowStyle = 7
$lnk.Save()
Write-Host 'Shortcut "Close All" created on the desktop. Hotkey: Ctrl+Alt+Q' -ForegroundColor Green
