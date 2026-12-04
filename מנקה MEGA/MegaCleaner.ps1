<#
  MegaCleaner.ps1 - analyze a MEGA.nz account and clean it up safely.

  STEP 1 - report (changes nothing):
      powershell -ExecutionPolicy Bypass -File .\MegaCleaner.ps1
      -> asks for your MEGA login, reads the file list, opens an HTML report
         (duplicates, biggest files, biggest folders, file types).
         In the report you tick files and download "mega_delete_list.txt".

  STEP 2 - dry run (changes nothing, only shows what would happen):
      powershell -ExecutionPolicy Bypass -File .\MegaCleaner.ps1 -DeleteList "$env:USERPROFILE\Downloads\mega_delete_list.txt"

  STEP 3 - really clean up (moves the listed files to the MEGA Rubbish Bin, recoverable from there):
      powershell -ExecutionPolicy Bypass -File .\MegaCleaner.ps1 -DeleteList "$env:USERPROFILE\Downloads\mega_delete_list.txt" -Execute

  Requires MEGAcmd, MEGA's official command-line tool: https://mega.io/cmd
  Your email and password go only to MEGAcmd on this computer. This script does not save them anywhere.
  Nothing is ever deleted permanently by this script - files are only moved to the Rubbish Bin.
#>
[CmdletBinding()]
param(
    [string]$DeleteList,
    [switch]$Execute,
    [switch]$UseSavedListing,
    [string]$OutDir = (Join-Path ([Environment]::GetFolderPath('Desktop')) 'MegaCleaner')
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)

# ---------------------------------------------------------------- MEGAcmd ---
function Find-MegaCmdDir {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'MEGAcmd'),
        $(if ($env:ProgramFiles) { Join-Path $env:ProgramFiles 'MEGAcmd' }),
        $(if (${env:ProgramFiles(x86)}) { Join-Path ${env:ProgramFiles(x86)} 'MEGAcmd' })
    )
    foreach ($d in $candidates) {
        if ($d -and ((Test-Path (Join-Path $d 'MEGAclient.exe')) -or (Test-Path (Join-Path $d 'mega-find.bat')))) { return $d }
    }
    return $null
}

$MegaDir = Find-MegaCmdDir
if (-not $MegaDir) {
    Write-Host ''
    Write-Host 'MEGAcmd was not found on this computer.' -ForegroundColor Red
    Write-Host 'Install the Windows version from https://mega.io/cmd and run this script again.'
    exit 1
}
$MegaClient = Join-Path $MegaDir 'MEGAclient.exe'
$UseClientExe = Test-Path $MegaClient

function Start-MegaServer {
    if (-not (Get-Process -Name 'MEGAcmdServer' -ErrorAction SilentlyContinue)) {
        $srv = Join-Path $MegaDir 'MEGAcmdServer.exe'
        if (Test-Path $srv) {
            Write-Host 'Starting MEGAcmd server...' -ForegroundColor DarkGray
            Start-Process -FilePath $srv -WindowStyle Minimized | Out-Null
            Start-Sleep -Seconds 5
        }
    }
}

# Runs one MEGAcmd command and returns its output lines and exit code.
# MEGAclient.exe is called directly (not the .bat wrappers) so that special
# characters in passwords and file names are not mangled by cmd.exe.
function Invoke-Mega {
    param(
        [Parameter(Mandatory = $true)][string]$Command,
        [string[]]$MegaArgs = @()
    )
    $ErrorActionPreference = 'Continue'
    if ($UseClientExe) {
        $out = & $MegaClient $Command @MegaArgs 2>&1
    } else {
        $bat = Join-Path $MegaDir ('mega-' + $Command + '.bat')
        $out = & $bat @MegaArgs 2>&1
    }
    $code = $LASTEXITCODE
    $lines = @($out | ForEach-Object { "$_" })
    return [pscustomobject]@{ Lines = $lines; ExitCode = $code }
}

function Get-LoggedInEmail {
    $r = Invoke-Mega 'whoami'
    $txt = ($r.Lines -join "`n")
    if ($r.ExitCode -eq 0 -and $txt -match '[^\s:]+@[^\s]+\.[^\s]+') { return $Matches[0] }
    return $null
}

function Connect-Mega {
    Start-MegaServer
    $email = Get-LoggedInEmail
    if ($email) {
        Write-Host "Already logged in to MEGA as $email" -ForegroundColor Green
        return $email
    }
    Write-Host ''
    Write-Host 'Log in to MEGA. Your details are passed only to MEGAcmd on this PC and are not saved by this script.' -ForegroundColor Cyan
    $email = Read-Host 'MEGA email'
    $sec = Read-Host 'MEGA password' -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try { $pw = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    $code = Read-Host '2FA code (just press Enter if you do not use two-factor login)'

    $loginArgs = @()
    if ($code) { $loginArgs += ('--auth-code=' + $code.Trim()) }
    $loginArgs += $email.Trim()
    $loginArgs += $pw
    Write-Host 'Logging in (large accounts can take a minute)...' -ForegroundColor DarkGray
    $r = Invoke-Mega 'login' $loginArgs
    $pw = $null; $loginArgs = $null

    $who = Get-LoggedInEmail
    if (-not $who) {
        Write-Host ''
        Write-Host 'Login failed. MEGAcmd said:' -ForegroundColor Red
        $r.Lines | Select-Object -Last 8 | ForEach-Object { Write-Host "  $_" }
        Write-Host ''
        Write-Host 'Tip: you can also log in once inside "MEGAcmd" (Start menu) with:  login your@email.com'
        Write-Host '     and then run this script again - it will reuse that session.'
        exit 1
    }
    Write-Host "Logged in as $who" -ForegroundColor Green
    return $who
}

function Format-Size([double]$b) {
    $u = 'B', 'KB', 'MB', 'GB', 'TB'
    $n = 0
    while ($b -ge 1024 -and $n -lt $u.Count - 1) { $b /= 1024; $n++ }
    if ($n -eq 0) { return ('{0} B' -f $b) }
    return ('{0:N2} {1}' -f $b, $u[$n])
}

# ------------------------------------------------------------- file list ---
# Format seen from MEGAcmd "find -l --show-handles":  /path/to/file <H:handle> (186.12 KB)
$HumanRegex = '^\s*(?<path>/.*?)\s*<H:(?<h>[A-Za-z0-9_\-]+)>\s*\((?<num>[\d.,]+)\s*(?<unit>B|KB|MB|GB|TB|PB)\)\s*$'
$UnitMul = @{ 'B' = 1.0; 'KB' = 1024.0; 'MB' = 1048576.0; 'GB' = 1073741824.0; 'TB' = 1099511627776.0; 'PB' = 1125899906842624.0 }
# Older/other format:  FLAGS  VERS  SIZE  DATE  /path/to/file <H:handle>
$LineRegex ='^\s*(?<flags>\S+)\s+(?<vers>\S+)\s+(?<size>\d+)\s+(?<date>\d{4}-\d{2}-\d{2}T\S+|\d{1,2}[A-Za-z]{3}\d{4}\s+\d{1,2}:\d{2}:\d{2}|\S+)\s+(?<rest>.+?)\s*$'
$HandleRegex = '^(?<path>.*?)\s*<H:(?<h>[A-Za-z0-9_\-]+)>$'

function Get-MegaFiles {
    $rawPath = Join-Path $OutDir 'raw_listing.txt'
    if ($UseSavedListing -and (Test-Path -LiteralPath $rawPath)) {
        Write-Host "Using the saved file list: $rawPath" -ForegroundColor Cyan
        $lines = [IO.File]::ReadAllLines($rawPath, [Text.Encoding]::UTF8)
    } else {
        Write-Host 'Reading the full file list from MEGA (a few minutes for big accounts)...' -ForegroundColor Cyan
        $r = Invoke-Mega 'find' @('/', '-l', '--type=f', '--show-handles')
        $lines = $r.Lines
        [IO.File]::WriteAllLines($rawPath, [string[]]$lines, (New-Object System.Text.UTF8Encoding($true)))
    }

    $files = New-Object System.Collections.Generic.List[object]
    $skipped = 0
    $inv = [Globalization.CultureInfo]::InvariantCulture
    foreach ($line in $lines) {
        if (-not $line -or $line -match '^\s*FLAGS\s') { continue }
        $hm2 = [regex]::Match($line, $HumanRegex)
        if ($hm2.Success) {
            $num = [double]::Parse($hm2.Groups['num'].Value.Replace(',', ''), $inv)
            $files.Add([pscustomobject]@{
                Path   = $hm2.Groups['path'].Value
                Size   = [long][math]::Round($num * $UnitMul[$hm2.Groups['unit'].Value])
                Date   = ''
                Handle = $hm2.Groups['h'].Value
            })
            continue
        }
        $m = [regex]::Match($line, $LineRegex)
        if (-not $m.Success) { $skipped++; continue }
        $rest = $m.Groups['rest'].Value
        $handle = ''
        $hm = [regex]::Match($rest, $HandleRegex)
        if ($hm.Success) { $rest = $hm.Groups['path'].Value; $handle = $hm.Groups['h'].Value }
        if (-not $rest.StartsWith('/')) { $rest = '/' + $rest }
        $files.Add([pscustomobject]@{
            Path   = $rest
            Size   = [long]$m.Groups['size'].Value
            Date   = $m.Groups['date'].Value
            Handle = $handle
        })
    }
    Write-Host ("Files found: {0}   (unreadable lines skipped: {1})" -f $files.Count, $skipped) -ForegroundColor Green
    Write-Host "Raw MEGAcmd output saved to: $rawPath" -ForegroundColor DarkGray
    return , $files
}

# ------------------------------------------------------------ HTML report ---
function ConvertTo-JsonText([string]$s) {
    if ($null -eq $s) { return '""' }
    $e = $s.Replace('\', '\\').Replace('"', '\"').Replace('<', '<').Replace('>', '>')
    if ([regex]::IsMatch($e, '[\x00-\x1f  ]')) {
    $e = [regex]::Replace($e, '[\x00-\x1f  ]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
    }
    return '"' + $e + '"'
}


$HtmlTemplate = @'
<!DOCTYPE html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8">
<title>דוח ניקוי MEGA</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--muted:#6b7280;--line:#e5e7eb;--accent:#d90007;--ok:#0a7d38}
*{box-sizing:border-box}
body{margin:0;font-family:"Segoe UI",Arial,sans-serif;background:var(--bg);color:var(--ink);font-size:14px}
header{background:#1d2330;color:#fff;padding:18px 24px}
header h1{margin:0;font-size:22px}
header .sub{color:#c7cbd3;margin-top:4px}
main{padding:16px 24px 140px;max-width:1400px;margin:auto}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px;min-width:190px}
.card .v{font-size:22px;font-weight:600;direction:ltr;text-align:right}
.card .k{color:var(--muted)}
nav.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 12px}
nav.tabs button{border:1px solid var(--line);background:#fff;padding:8px 14px;border-radius:8px;cursor:pointer;font-size:14px}
nav.tabs button.on{background:var(--ink);color:#fff;border-color:var(--ink)}
section{display:none}
section.on{display:block}
.hint{color:var(--muted);margin:4px 0 12px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line)}
th,td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:right;vertical-align:top}
th{background:#f0f1f4;font-weight:600;position:sticky;top:0;z-index:1}
td.num{white-space:nowrap;direction:ltr;text-align:left}
td.path{direction:ltr;text-align:left;word-break:break-all;font-family:Consolas,monospace;font-size:12.5px}
td.chk{width:34px;text-align:center}
tr.grp td{background:#f3f4f6;font-weight:600}
tr.sel td{background:#fff1f1}
.keep{color:var(--ok);font-weight:600;font-size:12px;font-family:"Segoe UI",Arial,sans-serif;margin-left:12px;display:inline-block}
.bar{position:fixed;bottom:0;left:0;right:0;background:#fff;border-top:2px solid var(--accent);padding:12px 24px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;box-shadow:0 -4px 12px rgba(0,0,0,.06)}
.bar .info{font-weight:600;margin-left:auto}
button.b{padding:8px 13px;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer;font-size:14px}
button.b.primary{background:var(--accent);color:#fff;border-color:var(--accent)}
button.b.small{padding:3px 9px;font-size:12px}
.filter{margin-bottom:10px}
.filter input{padding:8px 10px;border:1px solid var(--line);border-radius:8px;width:360px;max-width:100%}
.meter{height:8px;background:#eef0f3;border-radius:4px;overflow:hidden;min-width:120px}
.meter span{display:block;height:100%;background:var(--accent)}
.more{color:var(--muted);padding:10px 0}
#howto{display:none;background:#fffbe6;border:1px solid #f0d78c;border-radius:10px;padding:14px 18px;margin-bottom:16px}
#howto code{display:block;direction:ltr;text-align:left;background:#1d2330;color:#fff;padding:10px 12px;border-radius:8px;margin:8px 0;font-family:Consolas,monospace;font-size:13px;white-space:pre-wrap;word-break:break-all}
</style>
</head>
<body>
<header>
  <h1>דוח ניקוי MEGA</h1>
  <div class="sub" id="sub"></div>
</header>
<main>
  <div id="howto"></div>
  <div class="cards" id="cards"></div>
  <nav class="tabs" id="tabs">
    <button data-t="dups" class="on">כפילויות</button>
    <button data-t="maybe">חשד לכפילות</button>
    <button data-t="big">הקבצים הגדולים</button>
    <button data-t="folders">תיקיות לפי גודל</button>
    <button data-t="types">סוגי קבצים</button>
    <button data-t="all">חיפוש בכל הקבצים</button>
  </nav>
  <section id="s-dups" class="on"></section>
  <section id="s-maybe"></section>
  <section id="s-big"></section>
  <section id="s-folders"></section>
  <section id="s-types"></section>
  <section id="s-all"></section>
</main>
<div class="bar">
  <button class="b" id="btnDupExtras">סמן את כל העותקים המיותרים</button>
  <button class="b" id="btnClear">נקה סימון</button>
  <button class="b primary" id="btnDownload">הורד רשימת מחיקה</button>
  <span class="info" id="selInfo"></span>
</div>
<script>
(function () {
  var DATA = /*__DATA__*/;
  var F = DATA.files || [];
  var MAYBE_MIN = 10 * 1024 * 1024;   // "suspected duplicate" only for files of 10 MB and up
  var LIMIT = 400;                     // max rows/groups drawn per table

  for (var i = 0; i < F.length; i++) {
    var f = F[i];
    f.i = i;
    var k = f.p.lastIndexOf('/');
    f.n = f.p.slice(k + 1);
    f.dir = k > 0 ? f.p.slice(0, k) : '/';
    var dot = f.n.lastIndexOf('.');
    f.ext = (dot > 0 && dot < f.n.length - 1) ? f.n.slice(dot + 1).toLowerCase() : '(ללא סיומת)';
    var t = Date.parse(f.d);
    f.t = isNaN(t) ? Infinity : t;
  }

  var sel = new Set();

  function fmt(b) {
    var u = ['B', 'KB', 'MB', 'GB', 'TB'], n = 0, v = b;
    while (v >= 1024 && n < u.length - 1) { v /= 1024; n++; }
    return (n ? v.toFixed(v < 10 ? 2 : 1) : v) + ' ' + u[n];
  }
  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function groupBy(keyFn, filterFn) {
    var m = new Map();
    F.forEach(function (f) {
      if (filterFn && !filterFn(f)) return;
      var key = keyFn(f), a = m.get(key);
      if (!a) { a = []; m.set(key, a); }
      a.push(f);
    });
    return Array.from(m.values()).filter(function (a) { return a.length > 1; });
  }
  // The copy that stays: oldest upload, then shortest path.
  function pickKeep(g) {
    return g.slice().sort(function (a, b) {
      return (a.t - b.t) || (a.p.length - b.p.length) || (a.p < b.p ? -1 : a.p > b.p ? 1 : 0);
    })[0];
  }

  // ---------- analysis ----------
  var dupGroups = groupBy(function (f) { return f.n.toLowerCase() + '|' + f.s; },
                          function (f) { return f.s > 0; })
    .map(function (g) { return { files: g, keep: pickKeep(g), waste: (g.length - 1) * g[0].s }; })
    .sort(function (a, b) { return b.waste - a.waste; });

  var maybeGroups = groupBy(function (f) { return String(f.s); },
                            function (f) { return f.s >= MAYBE_MIN; })
    .filter(function (g) {
      var names = new Set(g.map(function (f) { return f.n.toLowerCase(); }));
      return names.size > 1;
    })
    .map(function (g) { return { files: g, waste: (g.length - 1) * g[0].s }; })
    .sort(function (a, b) { return b.waste - a.waste; });

  var bySize = F.slice().sort(function (a, b) { return b.s - a.s; });

  var folderMap = new Map();
  F.forEach(function (f) {
    var parts = f.p.split('/').filter(Boolean);
    var acc = '';
    for (var j = 0; j < parts.length - 1; j++) {
      acc += '/' + parts[j];
      var e = folderMap.get(acc);
      if (!e) { e = { path: acc, size: 0, count: 0, depth: j + 1 }; folderMap.set(acc, e); }
      e.size += f.s; e.count++;
    }
  });
  var folders = Array.from(folderMap.values()).sort(function (a, b) { return b.size - a.size; });

  var typeMap = new Map();
  F.forEach(function (f) {
    var e = typeMap.get(f.ext);
    if (!e) { e = { ext: f.ext, size: 0, count: 0 }; typeMap.set(f.ext, e); }
    e.size += f.s; e.count++;
  });
  var types = Array.from(typeMap.values()).sort(function (a, b) { return b.size - a.size; });

  var total = F.reduce(function (s, f) { return s + f.s; }, 0);
  var dupWaste = dupGroups.reduce(function (s, g) { return s + g.waste; }, 0);

  // ---------- rendering ----------
  function row(f, extra) {
    var on = sel.has(f.i);
    return '<tr class="' + (on ? 'sel' : '') + '"><td class="chk"><input type="checkbox" data-i="' + f.i + '"' + (on ? ' checked' : '') + '></td>' +
      '<td class="path">' + esc(f.p) + (extra || '') + '</td>' +
      '<td class="num">' + fmt(f.s) + '</td><td class="num">' + esc(f.d || '') + '</td></tr>';
  }
  var HEAD = '<tr><th></th><th>קובץ</th><th>גודל</th><th>תאריך</th></tr>';
  function more(n, shown) {
    return n > shown ? '<div class="more">מוצגים ' + shown + ' מתוך ' + n + '. השתמש בחיפוש כדי למצוא את השאר.</div>' : '';
  }

  function renderCards() {
    document.getElementById('sub').textContent =
      (DATA.account ? 'חשבון: ' + DATA.account + ' · ' : '') + 'נוצר: ' + (DATA.generated || '');
    var c = [
      ['נפח כולל של קבצים', fmt(total)],
      ['מספר קבצים', F.length.toLocaleString('he-IL')],
      ['קבוצות כפילויות', dupGroups.length.toLocaleString('he-IL')],
      ['אפשר לפנות מכפילויות', fmt(dupWaste)]
    ];
    document.getElementById('cards').innerHTML = c.map(function (x) {
      return '<div class="card"><div class="k">' + x[0] + '</div><div class="v">' + x[1] + '</div></div>';
    }).join('');
  }

  function renderDups() {
    var h = '<div class="hint">אותו שם ואותו גודל (MEGA מציג גודל מעוגל, אז זה גודל זהה בקירוב). העותק הישן ביותר מסומן "יישמר". הכפתור "סמן את כל העותקים המיותרים" מסמן את כל השאר.</div>';
    if (!dupGroups.length) { h += '<p>לא נמצאו כפילויות.</p>'; }
    else {
      h += '<table>' + HEAD;
      dupGroups.slice(0, LIMIT).forEach(function (g) {
        h += '<tr class="grp"><td></td><td colspan="3">' + g.files.length + ' עותקים · ' + fmt(g.files[0].s) +
             ' כל אחד · אפשר לפנות ' + fmt(g.waste) + '</td></tr>';
        g.files.forEach(function (f) { h += row(f, f === g.keep ? '<span class="keep">יישמר</span>' : ''); });
      });
      h += '</table>' + more(dupGroups.length, Math.min(LIMIT, dupGroups.length));
    }
    document.getElementById('s-dups').innerHTML = h;
  }

  function renderMaybe() {
    var h = '<div class="hint">קבצים של 10MB ומעלה עם אותו גודל (בקירוב) אבל שם שונה. ייתכן שזה אותו קובץ ששמו שונה, כדאי לבדוק ידנית. שום דבר כאן לא מסומן אוטומטית.</div>';
    if (!maybeGroups.length) { h += '<p>לא נמצאו.</p>'; }
    else {
      h += '<table>' + HEAD;
      maybeGroups.slice(0, LIMIT).forEach(function (g) {
        h += '<tr class="grp"><td></td><td colspan="3">' + g.files.length + ' קבצים באותו גודל · ' + fmt(g.files[0].s) + '</td></tr>';
        g.files.forEach(function (f) { h += row(f); });
      });
      h += '</table>' + more(maybeGroups.length, Math.min(LIMIT, maybeGroups.length));
    }
    document.getElementById('s-maybe').innerHTML = h;
  }

  function renderBig() {
    var list = bySize.slice(0, LIMIT);
    var h = '<div class="hint">הקבצים שתופסים הכי הרבה מקום.</div><table>' + HEAD;
    list.forEach(function (f) { h += row(f); });
    h += '</table>' + more(F.length, list.length);
    document.getElementById('s-big').innerHTML = h;
  }

  function renderFolders() {
    var max = folders.length ? folders[0].size : 1;
    var list = folders.slice(0, LIMIT);
    var h = '<div class="hint">כל תיקייה כולל תתי־התיקיות שלה.</div><table><tr><th>תיקייה</th><th>גודל</th><th>קבצים</th><th></th><th></th></tr>';
    list.forEach(function (d, idx) {
      h += '<tr><td class="path">' + esc(d.path) + '</td><td class="num">' + fmt(d.size) + '</td><td class="num">' +
           d.count.toLocaleString('he-IL') + '</td><td><div class="meter"><span style="width:' +
           Math.max(1, Math.round(d.size / max * 100)) + '%"></span></div></td>' +
           '<td><button class="b small" data-folder="' + idx + '">סמן את כל התיקייה</button></td></tr>';
    });
    h += '</table>' + more(folders.length, list.length);
    document.getElementById('s-folders').innerHTML = h;
  }

  function renderTypes() {
    var max = types.length ? types[0].size : 1;
    var h = '<div class="hint">כמה מקום תופס כל סוג קובץ.</div><table><tr><th>סיומת</th><th>גודל</th><th>קבצים</th><th></th></tr>';
    types.forEach(function (t) {
      h += '<tr><td class="num">' + esc(t.ext) + '</td><td class="num">' + fmt(t.size) + '</td><td class="num">' +
           t.count.toLocaleString('he-IL') + '</td><td><div class="meter"><span style="width:' +
           Math.max(1, Math.round(t.size / max * 100)) + '%"></span></div></td></tr>';
    });
    h += '</table>';
    document.getElementById('s-types').innerHTML = h;
  }

  var lastQuery = '';
  function renderAll() {
    var q = lastQuery.trim().toLowerCase();
    var list = q ? bySize.filter(function (f) { return f.p.toLowerCase().indexOf(q) >= 0; }) : bySize;
    var shown = list.slice(0, LIMIT);
    var h = '<div class="filter"><input id="q" type="search" placeholder="חיפוש לפי שם קובץ או תיקייה" value="' + esc(lastQuery) + '"></div>' +
            '<div class="hint">' + list.length.toLocaleString('he-IL') + ' קבצים תואמים, ממוינים לפי גודל.</div><table>' + HEAD;
    shown.forEach(function (f) { h += row(f); });
    h += '</table>' + more(list.length, shown.length);
    var s = document.getElementById('s-all');
    s.innerHTML = h;
    var inp = document.getElementById('q');
    inp.addEventListener('input', function () {
      lastQuery = inp.value;
      clearTimeout(renderAll._t);
      renderAll._t = setTimeout(function () {
        renderAll();
        var again = document.getElementById('q');
        again.focus(); again.setSelectionRange(again.value.length, again.value.length);
      }, 250);
    });
  }

  function updateBar() {
    var size = 0;
    sel.forEach(function (i) { size += F[i].s; });
    document.getElementById('selInfo').textContent =
      'מסומנים: ' + sel.size.toLocaleString('he-IL') + ' קבצים · ' + fmt(size);
  }

  function setSelected(i, on) {
    if (on) sel.add(i); else sel.delete(i);
    document.querySelectorAll('input[data-i="' + i + '"]').forEach(function (x) {
      x.checked = on;
      var tr = x.closest('tr'); if (tr) tr.classList.toggle('sel', on);
    });
  }

  function renderAllSections() {
    renderDups(); renderMaybe(); renderBig(); renderFolders(); renderTypes(); renderAll(); updateBar();
  }

  // ---------- events ----------
  document.addEventListener('change', function (e) {
    var t = e.target;
    if (t.matches && t.matches('input[type=checkbox][data-i]')) {
      setSelected(Number(t.getAttribute('data-i')), t.checked);
      updateBar();
    }
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest ? e.target.closest('button[data-folder]') : null;
    if (!b) return;
    var d = folders[Number(b.getAttribute('data-folder'))];
    var prefix = d.path + '/', n = 0;
    F.forEach(function (f) { if (f.p.indexOf(prefix) === 0) { sel.add(f.i); n++; } });
    renderAllSections();
    alert('סומנו ' + n + ' קבצים מתוך ' + d.path);
  });
  document.getElementById('tabs').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-t]');
    if (!b) return;
    document.querySelectorAll('#tabs button').forEach(function (x) { x.classList.toggle('on', x === b); });
    document.querySelectorAll('main section').forEach(function (s) {
      s.classList.toggle('on', s.id === 's-' + b.getAttribute('data-t'));
    });
  });
  document.getElementById('btnDupExtras').addEventListener('click', function () {
    dupGroups.forEach(function (g) { g.files.forEach(function (f) { if (f !== g.keep) sel.add(f.i); }); });
    renderAllSections();
  });
  document.getElementById('btnClear').addEventListener('click', function () {
    sel.clear(); renderAllSections();
  });
  document.getElementById('btnDownload').addEventListener('click', function () {
    if (!sel.size) { alert('לא סומן אף קובץ.'); return; }
    var files = Array.from(sel).map(function (i) { return F[i]; }).sort(function (a, b) { return b.s - a.s; });
    var lines = files.map(function (f) { return [f.h || '', f.s, f.p].join('\t'); });
    var blob = new Blob(['﻿' + lines.join('\r\n') + '\r\n'], { type: 'text/plain;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'mega_delete_list.txt';
    document.body.appendChild(a); a.click(); a.remove();
    var script = DATA.script || 'MegaCleaner.ps1';
    var how = document.getElementById('howto');
    how.innerHTML = '<b>הרשימה ירדה לתיקיית ההורדות (mega_delete_list.txt).</b><br>' +
      'שלב 1: בדיקה בלבד, בלי לשנות כלום. פותחים PowerShell ומריצים:' +
      '<code>powershell -ExecutionPolicy Bypass -File "' + esc(script) + '" -DeleteList "$env:USERPROFILE\\Downloads\\mega_delete_list.txt"</code>' +
      'שלב 2: אם הרשימה נכונה, מריצים שוב עם ‎-Execute‎ בסוף. הקבצים יועברו לסל המיחזור של MEGA, ואפשר לשחזר אותם משם:' +
      '<code>powershell -ExecutionPolicy Bypass -File "' + esc(script) + '" -DeleteList "$env:USERPROFILE\\Downloads\\mega_delete_list.txt" -Execute</code>' +
      'המקום מתפנה בפועל רק אחרי שמרוקנים את סל המיחזור (Rubbish bin) באתר של MEGA.';
    how.style.display = 'block';
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });

  renderCards();
  renderAllSections();
})();
</script>
</body>
</html>

'@

function Write-Report($files, [string]$account) {
    $scriptPath = $PSCommandPath
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('{"account":').Append((ConvertTo-JsonText $account))
    [void]$sb.Append(',"generated":').Append((ConvertTo-JsonText (Get-Date -Format 'yyyy-MM-dd HH:mm')))
    [void]$sb.Append(',"script":').Append((ConvertTo-JsonText $scriptPath))
    [void]$sb.Append(',"files":[')
    $first = $true
    foreach ($f in $files) {
        if (-not $first) { [void]$sb.Append(',') }
        $first = $false
        [void]$sb.Append('{"p":').Append((ConvertTo-JsonText $f.Path))
        [void]$sb.Append(',"s":').Append($f.Size.ToString([Globalization.CultureInfo]::InvariantCulture))
        [void]$sb.Append(',"d":').Append((ConvertTo-JsonText $f.Date))
        [void]$sb.Append(',"h":').Append((ConvertTo-JsonText $f.Handle)).Append('}')
    }
    [void]$sb.Append(']}')

    $html = $HtmlTemplate.Replace('/*__DATA__*/', $sb.ToString())
    $reportPath = Join-Path $OutDir ('MEGA_report_' + (Get-Date -Format 'yyyy-MM-dd_HHmm') + '.html')
    [IO.File]::WriteAllText($reportPath, $html, (New-Object System.Text.UTF8Encoding($false)))
    return $reportPath
}

# --------------------------------------------------------------- cleanup ---
function Invoke-Cleanup {
    if (-not (Test-Path -LiteralPath $DeleteList)) {
        Write-Host "List file not found: $DeleteList" -ForegroundColor Red
        exit 1
    }
    $items = New-Object System.Collections.Generic.List[object]
    foreach ($line in (Get-Content -LiteralPath $DeleteList -Encoding UTF8)) {
        if (-not $line -or -not $line.Trim()) { continue }
        $parts = $line.Split([char]9, 3)
        if ($parts.Count -lt 3) { continue }
        $size = 0L
        [void][long]::TryParse($parts[1].Trim(), [ref]$size)
        $items.Add([pscustomobject]@{ Handle = $parts[0].Trim(); Size = $size; Path = $parts[2] })
    }
    if ($items.Count -eq 0) {
        Write-Host 'The list is empty or not in the expected format.' -ForegroundColor Red
        exit 1
    }
    $total = ($items | Measure-Object -Property Size -Sum).Sum

    Write-Host ''
    Write-Host ('Files in the list: {0}    Total size: {1}' -f $items.Count, (Format-Size $total)) -ForegroundColor Cyan
    Write-Host 'Largest items in the list:'
    $items | Select-Object -First 15 | ForEach-Object { Write-Host ('  {0,10}  {1}' -f (Format-Size $_.Size), $_.Path) }
    if ($items.Count -gt 15) { Write-Host ('  ... and {0} more' -f ($items.Count - 15)) }
    Write-Host ''

    if (-not $Execute) {
        Write-Host 'DRY RUN - nothing was changed.' -ForegroundColor Yellow
        Write-Host 'To move these files to the MEGA Rubbish Bin, run the same command again with  -Execute  at the end.'
        return
    }

    [void](Connect-Mega)
    Write-Host ''
    Write-Host 'The files will be MOVED to the MEGA Rubbish Bin (you can restore them from there).' -ForegroundColor Yellow
    $ans = Read-Host ('Type YES (capital letters) to move {0} files' -f $items.Count)
    if ($ans -cne 'YES') { Write-Host 'Cancelled. Nothing was changed.'; return }

    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    $log = Join-Path $OutDir ('cleanup_log_' + (Get-Date -Format 'yyyy-MM-dd_HHmm') + '.txt')
    $ok = 0; $fail = 0; $freed = 0L; $n = 0
    foreach ($it in $items) {
        $n++
        Write-Progress -Activity 'Moving files to the MEGA Rubbish Bin' -Status ("{0}/{1}  {2}" -f $n, $items.Count, $it.Path) -PercentComplete ([int]($n * 100 / $items.Count))
        $r = $null
        if ($it.Handle) { $r = Invoke-Mega 'mv' @(('H:' + $it.Handle), '//bin') }
        if (-not $r -or $r.ExitCode -ne 0) { $r = Invoke-Mega 'mv' @($it.Path, '//bin') }
        if ($r.ExitCode -eq 0) {
            $ok++; $freed += $it.Size
            Add-Content -LiteralPath $log -Value ("OK`t" + $it.Path) -Encoding UTF8
        } else {
            $fail++
            Add-Content -LiteralPath $log -Value ("FAIL`t" + $it.Path + "`t" + (($r.Lines | Select-Object -Last 2) -join ' | ')) -Encoding UTF8
            if ($ok -eq 0 -and $fail -ge 3) {
                Write-Progress -Activity 'Moving files to the MEGA Rubbish Bin' -Completed
                Write-Host ''
                Write-Host 'Stopped: the first 3 moves all failed, so something is wrong. MEGAcmd said:' -ForegroundColor Red
                $r.Lines | Select-Object -Last 5 | ForEach-Object { Write-Host "  $_" }
                Write-Host "Log: $log"
                exit 1
            }
        }
    }
    Write-Progress -Activity 'Moving files to the MEGA Rubbish Bin' -Completed
    Write-Host ''
    Write-Host ('Done. Moved: {0} ({1})   Failed: {2}' -f $ok, (Format-Size $freed), $fail) -ForegroundColor Green
    Write-Host "Log: $log"
    Write-Host ''
    Write-Host 'IMPORTANT: the space is freed only after you empty the Rubbish Bin on mega.nz' -ForegroundColor Yellow
    Write-Host '(Rubbish bin -> Empty). Until then you can still restore anything from there.'
}

# ------------------------------------------------------------------ main ---
if ($DeleteList) {
    Invoke-Cleanup
    exit 0
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$account = Connect-Mega
$files = Get-MegaFiles
if ($files.Count -eq 0) {
    Write-Host ''
    Write-Host 'No files could be read from the MEGAcmd output.' -ForegroundColor Red
    Write-Host ('Please send the first lines of this file for a fix: ' + (Join-Path $OutDir 'raw_listing.txt'))
    exit 1
}
$report = Write-Report $files $account
Write-Host ''
Write-Host "Report created: $report" -ForegroundColor Green
Start-Process $report
