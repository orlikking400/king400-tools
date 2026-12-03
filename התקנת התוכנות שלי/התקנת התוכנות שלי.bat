<# : batch part (cmd + PowerShell in one file)
@echo off
chcp 65001 >nul
set "MYAPPS_BAT=%~f0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:MYAPPS_BAT,[Text.Encoding]::UTF8); Invoke-Expression $s"
exit /b
#>
# =====================================================================
#  התקנת התוכנות שלי – מתקין בבת אחת את כל התוכנות השימושיות (דרך winget)
#  קובץ אחד: לחיצה כפולה – מתקין. (חלק עליון = cmd, השאר = PowerShell)
# =====================================================================
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

# --- הרשאות מנהל (חלק מההתקנות צריכות) ---
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process cmd -Verb RunAs -ArgumentList "/c `"`"$env:MYAPPS_BAT`"`""
    exit
}
$Host.UI.RawUI.WindowTitle = 'Install my apps'

# --- winget קיים? ---
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host 'winget not found. Install "App Installer" from Microsoft Store and run again.' -ForegroundColor Red
    Start-Process 'ms-windows-store://pdp/?productid=9NBLGGH4NNS1'
    Read-Host 'Press Enter to exit'
    exit
}

# --- רשימת התוכנות ---
$apps = @(
    @{ Cat = "הורדות"; Name = "qBittorrent"; Id = "qBittorrent.qBittorrent" },
    @{ Cat = "הורדות"; Name = "NZBGet"; Id = "nzbget.nzbget" },
    @{ Cat = "הורדות"; Name = "Internet Download Manager"; Id = "Tonec.InternetDownloadManager" },
    @{ Cat = "הורדות"; Name = "MEGA (MEGAsync)"; Id = "Mega.MEGASync" },
    @{ Cat = "הורדות"; Name = "FileZilla"; Id = "TimKosse.FileZilla.Client" },
    @{ Cat = "מדיה"; Name = "VLC"; Id = "VideoLAN.VLC" },
    @{ Cat = "מדיה"; Name = "MediaInfo"; Id = "MediaArea.MediaInfo.GUI" },
    @{ Cat = "מדיה"; Name = "MKVToolNix"; Id = "MoritzBunkus.MKVToolNix" },
    @{ Cat = "מדיה"; Name = "VidCoder"; Id = "RandomEngy.VidCoder" },
    @{ Cat = "מדיה"; Name = "MakeMKV"; Id = "GuinpinSoft.MakeMKV" },
    @{ Cat = "מדיה"; Name = "iTunes"; Id = "Apple.iTunes" },
    @{ Cat = "כלים"; Name = "WinRAR"; Id = "RARLab.WinRAR" },
    @{ Cat = "כלים"; Name = "7-Zip"; Id = "7zip.7zip" },
    @{ Cat = "כלים"; Name = "Everything (חיפוש קבצים)"; Id = "voidtools.Everything" },
    @{ Cat = "כלים"; Name = "TreeSize Free"; Id = "JAMSoftware.TreeSize.Free" },
    @{ Cat = "כלים"; Name = "AnyDesk"; Id = "AnyDeskSoftwareGmbH.AnyDesk" },
    @{ Cat = "כלים"; Name = "LocalSend"; Id = "LocalSend.LocalSend" },
    @{ Cat = "כלים"; Name = "AirDroid"; Id = "SandStudio.AirDroid" },
    @{ Cat = "חומרה"; Name = "HWiNFO"; Id = "REALiX.HWiNFO" },
    @{ Cat = "חומרה"; Name = "Core Temp"; Id = "ALCPU.CoreTemp" },
    @{ Cat = "חומרה"; Name = "FanControl"; Id = "Rem0o.FanControl" },
    @{ Cat = "חומרה"; Name = "OpenRGB"; Id = "CalcProgrammer1.OpenRGB" },
    @{ Cat = "דפדפנים ותקשורת"; Name = "Google Chrome"; Id = "Google.Chrome" },
    @{ Cat = "דפדפנים ותקשורת"; Name = "Opera GX"; Id = "Opera.OperaGX" },
    @{ Cat = "דפדפנים ותקשורת"; Name = "Telegram"; Id = "Telegram.TelegramDesktop" },
    @{ Cat = "דפדפנים ותקשורת"; Name = "Claude"; Id = "Anthropic.Claude" },
    @{ Cat = "משחקים"; Name = "Steam"; Id = "Valve.Steam" },
    @{ Cat = "משחקים"; Name = "EA app"; Id = "ElectronicArts.EADesktop" },
    @{ Cat = "פיתוח"; Name = "GitHub Desktop"; Id = "GitHub.GitHubDesktop" },
    @{ Cat = "פיתוח"; Name = "Python 3.12"; Id = "Python.Python.3.12" },
    @{ Cat = "פיתוח"; Name = "Visual Studio Community"; Id = "Microsoft.VisualStudio.2022.Community" },
    @{ Cat = "רכיבי מערכת"; Name = ".NET Desktop Runtime 8"; Id = "Microsoft.DotNet.DesktopRuntime.8" },
    @{ Cat = "רכיבי מערכת"; Name = ".NET Desktop Runtime 10"; Id = "Microsoft.DotNet.DesktopRuntime.10" },
    @{ Cat = "רכיבי מערכת"; Name = "Visual C++ 2015-2022 (x64)"; Id = "Microsoft.VCRedist.2015+.x64" },
    @{ Cat = "רכיבי מערכת"; Name = "Java 8 (Temurin)"; Id = "EclipseAdoptium.Temurin.8.JRE" },
    @{ Cat = "המלצה של Claude"; Name = "Mp3tag – עריכת שמות ותגיות לשירים"; Id = "Mp3tag.Mp3tag" },
    @{ Cat = "המלצה של Claude"; Name = "MusicBrainz Picard – שמות שירים אוטומטיים לאלבומים"; Id = "MusicBrainz.Picard" },
    @{ Cat = "המלצה של Claude"; Name = "foobar2000 – נגן מוזיקה קל לאוספים גדולים"; Id = "PeterPawlowski.foobar2000" },
    @{ Cat = "המלצה של Claude"; Name = "HandBrake – המרת סרטים"; Id = "HandBrake.HandBrake" },
    @{ Cat = "המלצה של Claude"; Name = "PowerToys – כלים חכמים ל-Windows"; Id = "Microsoft.PowerToys" },
    @{ Cat = "המלצה של Claude"; Name = "ShareX – צילומי מסך והקלטות"; Id = "ShareX.ShareX" },
    @{ Cat = "המלצה של Claude"; Name = "Notepad++"; Id = "Notepad++.Notepad++" },
    @{ Cat = "המלצה של Claude"; Name = "CrystalDiskInfo – בריאות הדיסקים"; Id = "CrystalDewWorld.CrystalDiskInfo" },
    @{ Cat = "המלצה של Claude"; Name = "Revo Uninstaller – הסרת תוכנות עד הסוף"; Id = "RevoUninstaller.RevoUninstaller" }
)

# --- בחירה: חלון עם כל התוכנות (מסמנים מה להתקין; Ctrl+A = הכול) ---
Write-Host 'Checking what is already installed...' -ForegroundColor Cyan
$installed = (winget list --accept-source-agreements --disable-interactivity 2>$null) -join "`n"
$list = foreach ($a in $apps) {
    [pscustomobject]@{
        'קטגוריה' = $a.Cat
        'תוכנה'   = $a.Name
        'מצב'     = $(if ($installed -match [regex]::Escape($a.Id)) { 'מותקן כבר' } else { 'לא מותקן' })
        'Id'      = $a.Id
    }
}
$pick = $list | Out-GridView -Title 'סמן את התוכנות להתקנה (Ctrl+A = הכול, Ctrl+קליק = כמה) ולחץ OK' -PassThru
$pick = @($pick)

# --- להוסיף תוכנות משלך לפי שם ---
Write-Host ""
Write-Host 'Want to add more programs? Type a name (e.g. Discord / Spotify / Zoom), or just Enter to start installing.' -ForegroundColor Cyan
while ($true) {
    $q = Read-Host 'Program name (Enter = done)'
    if ([string]::IsNullOrWhiteSpace($q)) { break }
    winget search $q --accept-source-agreements --disable-interactivity | Select-Object -First 15 | Out-Host
    $id = Read-Host 'Copy the Id from the list above to add it (Enter = skip)'
    if (-not [string]::IsNullOrWhiteSpace($id)) {
        $pick += [pscustomobject]@{ 'קטגוריה' = 'הוספת'; 'תוכנה' = $id.Trim(); 'מצב' = 'לא מותקן'; 'Id' = $id.Trim() }
        Write-Host "   + added $($id.Trim())" -ForegroundColor Green
    }
}
if (-not $pick.Count) { Write-Host 'Nothing selected.'; Start-Sleep 2; exit }

# --- התקנה ---
$ok = @(); $skip = @(); $fail = @()
$i = 0
foreach ($p in $pick) {
    $i++
    Write-Host ""
    Write-Host ("[{0}/{1}] {2}" -f $i, $pick.Count, $p.'תוכנה') -ForegroundColor Yellow
    if ($p.'מצב' -eq 'מותקן כבר') {
        Write-Host '   already installed - checking for update' -ForegroundColor DarkGray
        winget upgrade --id $p.Id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Host
        $skip += $p.'תוכנה'
        continue
    }
    winget install --id $p.Id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Host
    if ($LASTEXITCODE -eq 0 -or $LASTEXITCODE -eq -1978335189) { $ok += $p.'תוכנה' } else { $fail += $p.'תוכנה' }
}

# --- סיכום ---
Write-Host ""
Write-Host "==============================" -ForegroundColor Cyan
Write-Host ("Installed: {0}" -f $ok.Count) -ForegroundColor Green
$ok   | ForEach-Object { Write-Host "   + $_" -ForegroundColor Green }
Write-Host ("Already installed / updated: {0}" -f $skip.Count) -ForegroundColor DarkGray
if ($fail.Count) {
    Write-Host ("Failed: {0} (install these manually)" -f $fail.Count) -ForegroundColor Red
    $fail | ForEach-Object { Write-Host "   x $_" -ForegroundColor Red }
}
$log = Join-Path (Split-Path $env:MYAPPS_BAT) 'install-log.txt'
@("Installed:") + $ok + @("", "Already installed:") + $skip + @("", "Failed:") + $fail | Set-Content -Encoding UTF8 $log
Write-Host "Log saved: $log"
Read-Host 'Press Enter to exit'
