# Close All - King400
# Closes every open program in one click.
#   -Background : also close background/tray programs (qBittorrent, Telegram in tray, etc.)
#   -NoForce    : only ask nicely, never force-kill
#   -WhatIf     : only list what would be closed
param([switch]$Background, [switch]$NoForce, [switch]$WhatIf, [int]$Wait = 8)

$ErrorActionPreference = 'SilentlyContinue'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$keepFile = Join-Path $here 'keep.txt'

# Never touch these (Windows itself, this script, drivers, sync and VPN)
$protected = @(
  'System','Idle','Registry','smss','csrss','wininit','winlogon','services','lsass','lsaiso','svchost','fontdrvhost','dwm',
  'explorer','sihost','ctfmon','taskhostw','RuntimeBroker','dllhost','conhost','OpenConsole','WindowsTerminal','powershell','pwsh','cmd',
  'ShellExperienceHost','StartMenuExperienceHost','SearchHost','SearchApp','SearchIndexer','TextInputHost','ApplicationFrameHost',
  'LockApp','Widgets','WidgetService','SecurityHealthSystray','SecurityHealthService','MsMpEng','NisSrv','smartscreen','audiodg',
  'Taskmgr','SystemSettingsBroker','UserOOBEBroker','backgroundTaskHost','CompPkgSrv','WmiPrvSE','spoolsv','dasHost',
  'msedgewebview2','crashpad_handler',
  'nvcontainer','NVDisplay.Container','nvsphelper64','NVIDIA Share','RtkAudUService64','igfxEM','igfxCUIService',
  'ArmouryCrate','ArmouryCrate.Service','ArmourySocketServer','AsusOptimization','AsusOSD','LightingService',
  'OneDrive','GoogleDriveFS','tailscale-ipn','tailscaled'
)
# Your own list: one name per line in keep.txt (e.g. Claude)
if (Test-Path $keepFile) {
  $protected += Get-Content $keepFile -Encoding UTF8 | ForEach-Object { $_.Trim() -replace '\.exe$','' } | Where-Object { $_ -and -not $_.StartsWith('#') }
}
$protectedSet = @{}; foreach ($p in $protected) { $protectedSet[$p.ToLower()] = $true }

$me = $PID
$session = (Get-Process -Id $PID).SessionId
$parent = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID").ParentProcessId

$all = Get-Process | Where-Object {
  $_.Id -ne $me -and $_.Id -ne $parent -and $_.SessionId -eq $session -and -not $protectedSet.ContainsKey($_.ProcessName.ToLower())
}

if ($Background) {
  # Everything the user runs that is not part of Windows
  $targets = $all | Where-Object { $_.Path -and $_.Path -notlike "$env:WINDIR\*" }
} else {
  # Only programs with a visible window (the "Apps" section in Task Manager)
  $targets = $all | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -ne '' }
}
$targets = $targets | Sort-Object ProcessName -Unique

if (-not $targets) { Write-Host 'Nothing to close.' -ForegroundColor Green; exit 0 }

Write-Host ''
Write-Host ("Closing {0} program(s):" -f $targets.Count) -ForegroundColor Cyan
$targets | ForEach-Object { Write-Host ('  - ' + $_.ProcessName) }
if ($WhatIf) { exit 0 }

# 1) Ask nicely (lets programs ask "Save changes?")
$names = $targets.ProcessName | Sort-Object -Unique
foreach ($n in $names) {
  Get-Process -Name $n | ForEach-Object { if ($_.MainWindowHandle -ne 0) { [void]$_.CloseMainWindow() } }
}

# 2) Wait for them to close
$deadline = (Get-Date).AddSeconds($Wait)
do {
  Start-Sleep -Milliseconds 500
  $left = $names | Where-Object { Get-Process -Name $_ }
} while ($left -and (Get-Date) -lt $deadline)

# 3) Force-close what is left
if ($left -and -not $NoForce) {
  Write-Host ''
  Write-Host 'Force-closing what did not close by itself:' -ForegroundColor Yellow
  foreach ($n in $left) {
    Write-Host ('  - ' + $n)
    Get-Process -Name $n | Stop-Process -Force
  }
} elseif ($left) {
  Write-Host ''
  Write-Host 'Still open (waiting for you, e.g. "Save changes?"):' -ForegroundColor Yellow
  $left | ForEach-Object { Write-Host ('  - ' + $_) }
}

Write-Host ''
Write-Host 'Done.' -ForegroundColor Green
