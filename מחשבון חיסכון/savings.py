# -*- coding: utf-8 -*-
"""
מחשבון חיסכון ב-NAS
-------------------
גוררים תיקייה (למשל Z:\\סרטים) על savings-drop.bat.
הכלי בודק כל סרט: קידוד, רזולוציה, גודל - ומחשב כמה מקום תחסוך
אם תקודד אותו ל-H.265. בסוף נפתח דוח בדפדפן, ממוין מהחיסכון הכי גדול.
הכלי רק קורא - לא משנה ולא מוחק כלום.
"""
import os, re, sys, json, html, subprocess, shutil, webbrowser, time

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    from bidi.algorithm import get_display
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "python-bidi"])
        from bidi.algorithm import get_display
    except Exception:
        get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".ts", ".m2ts")
OLD = {"h264", "mpeg4", "mpeg2video", "vc1", "msmpeg4v3", "wmv3", "mpeg1video", "divx", "xvid"}
# קצב וידאו טיפוסי אחרי H.265 באיכות טובה (Mbps) לפי גובה
TARGET = [(2160, 14.0), (1440, 7.0), (1080, 4.0), (720, 2.2), (0, 1.2)]

def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    return json.loads(out or "{}")

def target_mbps(h):
    for hh, m in TARGET:
        if h >= hh:
            return m
    return 1.2

def analyze(path):
    info = probe(path)
    size = os.path.getsize(path)
    fmt = info.get("format", {})
    dur = float(fmt.get("duration") or 0)
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1]
    if not vs or not dur:
        return None
    v = vs[0]
    codec = v.get("codec_name", "?")
    h = int(v.get("height") or 0)
    audio_kbps = 0
    for s in info.get("streams", []):
        if s.get("codec_type") == "audio":
            br = s.get("bit_rate") or (s.get("tags") or {}).get("BPS") or (s.get("tags") or {}).get("BPS-eng")
            try:
                audio_kbps += int(br) / 1000
            except Exception:
                audio_kbps += 640 if s.get("channels", 2) > 2 else 192
    total_mbps = size * 8 / dur / 1e6
    video_mbps = max(0.3, total_mbps - audio_kbps / 1000)
    tgt = target_mbps(h)
    if codec in ("hevc", "av1", "vp9"):
        est, note = size, "כבר H.265/AV1"
    elif video_mbps <= tgt * 1.1:
        est, note = size, "כבר קטן"
    else:
        est = int((tgt + audio_kbps / 1000) * 1e6 / 8 * dur)
        note = ""
    return dict(path=path, name=os.path.basename(path), codec=codec, h=h, size=size, est=est,
                save=max(0, size - est), mbps=video_mbps, dur=dur, note=note)

def gb(x):
    return f"{x / 1e9:.2f}"

def report(rows, folder):
    rows.sort(key=lambda r: -r["save"])
    tot = sum(r["size"] for r in rows); save = sum(r["save"] for r in rows)
    cand = [r for r in rows if r["save"] > 0]
    trs = []
    for r in rows:
        pct = 100 * r["save"] / r["size"] if r["size"] else 0
        cls = "good" if pct >= 40 else ("mid" if pct > 0 else "none")
        trs.append(f"<tr class='{cls}'><td class='n' title='{html.escape(r['path'])}'>{html.escape(r['name'])}</td>"
                   f"<td>{r['codec'].upper()}</td><td>{r['h']}p</td><td>{r['mbps']:.1f}</td>"
                   f"<td>{gb(r['size'])}</td><td>{gb(r['est'])}</td><td><b>{gb(r['save'])}</b></td>"
                   f"<td>{pct:.0f}%</td><td>{html.escape(r['note'])}</td></tr>")
    page = f"""<!DOCTYPE html><html dir="rtl" lang="he"><meta charset="utf-8"><title>מחשבון חיסכון</title>
<style>
body{{font-family:Segoe UI,Arial;background:#f4f5f8;margin:24px;color:#1d2433}}
h1{{margin:0 0 4px}} .sub{{color:#667;margin-bottom:18px}}
.cards{{display:flex;gap:14px;margin-bottom:18px}} .card{{background:#fff;border-radius:10px;padding:14px 20px;box-shadow:0 1px 3px #0002}}
.card b{{display:block;font-size:26px}} table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 3px #0002}}
th,td{{padding:7px 10px;border-bottom:1px solid #eee;text-align:right;font-size:14px}} th{{background:#2d3646;color:#fff;cursor:pointer;position:sticky;top:0}}
td.n{{max-width:520px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;direction:ltr;text-align:left}}
tr.good td{{background:#eaf7ee}} tr.mid td{{background:#fffbe8}} tr.none td{{color:#999}}
</style><h1>מחשבון חיסכון - H.265</h1>
<div class="sub">{html.escape(folder)} · {time.strftime('%d/%m/%Y %H:%M')} · הערכה בלבד (איכות טובה, CRF 21-23)</div>
<div class="cards"><div class="card">סרטים שנבדקו<b>{len(rows)}</b></div>
<div class="card">גודל היום<b>{gb(tot)} GB</b></div>
<div class="card">אחרי קידוד (הערכה)<b>{gb(tot - save)} GB</b></div>
<div class="card">חיסכון אפשרי<b style="color:#1a7f37">{gb(save)} GB</b></div>
<div class="card">כדאי לקודד<b>{len(cand)}</b></div></div>
<table id="t"><thead><tr><th>קובץ</th><th>קידוד</th><th>רזולוציה</th><th>Mbps</th><th>גודל GB</th><th>אחרי GB</th><th>חיסכון GB</th><th>%</th><th>הערה</th></tr></thead>
<tbody>{''.join(trs)}</tbody></table>
<script>
document.querySelectorAll('th').forEach((th,i)=>th.onclick=()=>{{const b=document.querySelector('tbody');
const r=[...b.rows];const asc=th.dataset.a!=='1';th.dataset.a=asc?'1':'0';
r.sort((x,y)=>{{let a=x.cells[i].innerText,c=y.cells[i].innerText;let na=parseFloat(a),nc=parseFloat(c);
if(!isNaN(na)&&!isNaN(nc))return asc?na-nc:nc-na;return asc?a.localeCompare(c):c.localeCompare(a)}});r.forEach(e=>b.appendChild(e))}});
</script></html>"""
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "דוח חיסכון.html")
    open(out, "w", encoding="utf-8").write(page)
    return out, save, len(cand)

if __name__ == "__main__":
    if not shutil.which("ffprobe"):
        print("צריך ffmpeg. התקנה: winget install ffmpeg"); input(); sys.exit()
    args = sys.argv[1:]
    if not args:
        line = input("גרור לכאן תיקייה (למשל Z:\\סרטים) ולחץ Enter: ").strip()
        args = re.findall(r'"[^"]+"', line) or ([line] if line else [])
    files = []
    for a in args:
        a = a.strip('"')
        if os.path.isdir(a):
            for root, _, fs in os.walk(a):
                files += [os.path.join(root, f) for f in fs if f.lower().endswith(VIDEO)]
        elif a.lower().endswith(VIDEO):
            files.append(a)
    if not files:
        print("לא נמצאו סרטים."); input(); sys.exit()
    print(f"בודק {len(files)} סרטים...")
    rows = []
    for i, f in enumerate(files, 1):
        pct = i / len(files) * 100; full = int(pct / 4)
        sys.stdout.write(f"\r[{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%  ({i}/{len(files)})"); sys.stdout.flush()
        try:
            r = analyze(f)
            if r: rows.append(r)
        except Exception:
            pass
    _p()
    out, save, n = report(rows, ", ".join(a.strip('"') for a in args))
    print(f"\n✓ חיסכון אפשרי: {save / 1e9:.1f} GB ב-{n} סרטים")
    print("הדוח נפתח בדפדפן.")
    webbrowser.open("file:///" + out.replace("\\", "/"))
    input("\nלחץ Enter לסגירה")
