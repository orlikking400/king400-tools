# -*- coding: utf-8 -*-
"""
מה חסר לי - סרטים ופרקים בלי כתוביות בעברית
----------------------------------------------
גוררים את תיקיית הסרטים על missing-drop.bat (או לחיצה כפולה וגרירה לחלון).
1. סורק ומראה אילו סרטים ופרקים אין להם כתוביות בעברית
   (לא קובץ srt ליד, ולא רצועת עברית בתוך הקובץ). סרטים מדובבים לעברית לא נחשבים חסרים.
2. שואל אם להוריד עכשיו מכתובית (משתמש בכלי "כתוביות מכתובית")
3. ואם לסנכרן אוטומטית אחרי ההורדה (משתמש בכלי "סנכרון כתוביות")
"""
import os, re, sys, json, html, time, string, subprocess, webbrowser, importlib.util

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

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
VIDEO = (".mkv", ".avi", ".m2ts")          # בלי mp4
MIN_SIZE = 50 * 1024 * 1024
SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
             "system volume information", "@eadir", "#recycle", "_כפילויות למחיקה"}
SKIP_NAMES = re.compile(r"(?i)\b(sample|trailer|preview|featurette)\b")
# תוכן למבוגרים - מדלגים תמיד (בשם הקובץ או בשם התיקייה)
ADULT = re.compile(r"(?i)xxx|porn|adult|erotic|brazzers|onlyfans|bangbros|realitykings|naughty|blacked|vixen|tushy|"
                   r"כחולים|כחול|פורנו|למבוגרים|ארוטי")
# רק גרסאות איכות: 2160p / 4K / UHD, או 1080p בלוריי
QUALITY = re.compile(r"(?i)(2160p|\b4k\b|\buhd\b)|(1080p.*(blu-?ray|bdrip|brrip|remux|bdremux)|(blu-?ray|bdrip|brrip|remux).*1080p)")
IGNORE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "תיקיות להתעלם.txt")

def ignored_folders():
    """תיקיות שהמשתמש רשם בקובץ 'תיקיות להתעלם.txt' (שורה לכל תיקייה)"""
    if not os.path.exists(IGNORE_FILE):
        open(IGNORE_FILE, "w", encoding="utf-8").write(
            "# כאן כותבים תיקיות שהכלי לא ייכנס אליהן - שורה לכל תיקייה, למשל:\n# Z:\\פרטי\n")
        return []
    out = []
    for l in open(IGNORE_FILE, encoding="utf-8-sig"):
        l = l.strip().strip('"')
        if l and not l.startswith("#"):
            out.append(os.path.normcase(os.path.normpath(l)))
    return out

QUALITY_ONLY = True
# שם של סרט אמיתי: שנה (1995) או פרק (S01E02)
RELEASE = re.compile(r"(?i)(?<!\d)(19[3-9]\d|20[0-4]\d)(?!\d)|[ ._-]s\d{1,2}[ ._-]?e\d{1,3}")

def bar(done, total, label=""):
    pct = 100 * done / total if total else 100
    full = int(pct / 4)
    sys.stdout.write(f"\r   [{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%  {done}/{total}  {get_display(label)}   ")
    sys.stdout.flush()

# ---------- בדיקות ----------
def has_external(v):
    b = os.path.splitext(v)[0]
    for e in (".srt", ".he.srt", ".heb.srt", ".hebrew.srt", ".ass", ".he.ass"):
        p = b + e
        if os.path.exists(p) and os.path.getsize(p) > 200:
            return True
    return False

def tracks(v):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries",
                              "stream=codec_type:stream_tags=language,title", v],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
        return json.loads(out or "{}").get("streams", [])
    except Exception:
        return []

def is_heb(s):
    t = s.get("tags") or {}
    return (t.get("language") or "").lower() in ("heb", "he", "iw") or "hebrew" in (t.get("title") or "").lower() \
        or "עברית" in (t.get("title") or "")

def kind_of(v):
    return "פרק" if re.search(r"(?i)[ ._-]s\d{1,2}[ ._-]?e\d{1,3}", os.path.basename(v)) else "סרט"

def scan(roots):
    vids = []
    ign = ignored_folders()
    for root in roots:
        for dp, dns, fns in os.walk(root, onerror=lambda e: None):
            dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS and not d.startswith("$") and not ADULT.search(d)
                      and not any(os.path.normcase(os.path.join(dp, d)).startswith(x) for x in ign)]
            for f in fns:
                if QUALITY_ONLY and not (QUALITY.search(f) and RELEASE.search(" " + f)):
                    continue
                if f.lower().endswith(VIDEO) and not SKIP_NAMES.search(f) and not ADULT.search(f):
                    p = os.path.join(dp, f)
                    try:
                        if os.path.getsize(p) >= MIN_SIZE:
                            vids.append(p)
                    except OSError:
                        pass
            sys.stdout.write("\r   " + get_display(f"נמצאו {len(vids)} סרטים/פרקים...")); sys.stdout.flush()
    _p()
    return sorted(vids)

def check(vids):
    missing, dubbed, ok = [], [], 0
    for i, v in enumerate(vids, 1):
        bar(i, len(vids), "בודק")
        if has_external(v):
            ok += 1; continue
        st = tracks(v)
        if any(s.get("codec_type") == "subtitle" and is_heb(s) for s in st):
            ok += 1; continue
        if re.search(r"(?i)hebdub|heb\.?dub|מדובב", os.path.basename(v)) or \
           any(s.get("codec_type") == "audio" and is_heb(s) for s in st):
            dubbed.append(v); continue
        missing.append(v)
    _p()
    return missing, dubbed, ok

# ---------- דוח ----------
def report(missing, dubbed, ok, roots, results):
    def rows(lst):
        r = []
        for v in lst:
            st = results.get(v, "")
            cls = "got" if st.startswith("✓") else ""
            url = "file:///" + os.path.dirname(v).replace("\\", "/")
            r.append(f"<tr class='{cls}'><td>{kind_of(v)}</td><td><a href='{html.escape(url)}'>📁</a> "
                     f"<span class='p'>{html.escape(os.path.basename(v))}</span></td><td>{html.escape(st)}</td></tr>")
        return "".join(r) or "<tr><td colspan=3>אין 🎉</td></tr>"
    got = sum(1 for s in results.values() if s.startswith("✓"))
    page = f"""<!DOCTYPE html><html dir="rtl" lang="he"><meta charset="utf-8"><title>מה חסר לי</title>
<style>body{{font-family:Segoe UI,Arial;background:#f4f5f8;margin:24px;color:#1d2433}}
.cards{{display:flex;gap:14px;margin:14px 0;flex-wrap:wrap}}.card{{background:#fff;border-radius:10px;padding:12px 18px;box-shadow:0 1px 3px #0002}}
.card b{{display:block;font-size:24px}} table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 3px #0002}}
td{{padding:6px 10px;border-bottom:1px solid #eee;font-size:14px}} .p{{direction:ltr;unicode-bidi:embed;font-family:Consolas,monospace;font-size:13px}}
tr.got td{{background:#eaf7ee}} a{{text-decoration:none}} .sub{{color:#667}}</style>
<h1>מה חסר לי - כתוביות בעברית</h1><div class="sub">{html.escape(', '.join(roots))} · {time.strftime('%d/%m/%Y %H:%M')}</div>
<div class="cards"><div class="card">יש כתוביות<b>{ok}</b></div><div class="card">חסר<b style="color:#cf222e">{len(missing)}</b></div>
<div class="card">מדובבים (לא צריך)<b>{len(dubbed)}</b></div><div class="card">הורדו עכשיו<b style="color:#1a7f37">{got}</b></div></div>
<h2>בלי כתוביות ({len(missing)})</h2><table>{rows(missing)}</table>
<h2>מדובבים לעברית ({len(dubbed)})</h2><table>{rows(dubbed)}</table></html>"""
    out = os.path.join(HERE, "דוח מה חסר לי.html")
    open(out, "w", encoding="utf-8").write(page)
    return out

# ---------- שימוש בכלים האחרים ----------
def load_tool(folder, file):
    p = os.path.join(TOOLS, folder, file)
    if not os.path.exists(p):
        return None
    spec = importlib.util.spec_from_file_location(os.path.splitext(file)[0], p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def download(missing, do_sync):
    kt = load_tool("כתוביות מכתובית", "ktuvit_subs.py")
    if not kt:
        print("לא מצאתי את הכלי 'כתוביות מכתובית' בתיקייה 'הכלים שלי'."); return {}
    sy = load_tool("סנכרון כתוביות", "sync_subs.py") if do_sync else None
    if do_sync and not sy:
        print("לא מצאתי את הכלי 'סנכרון כתוביות' - מוריד בלי לסנכרן.")
    k = kt.Ktuvit()
    if not k.login(kt.load_login()):
        print("ההתחברות לכתובית נכשלה."); return {}
    print("מחובר לכתובית.\n")
    results, cache = {}, {}
    for i, v in enumerate(missing, 1):
        title, year, season, episode, rel = kt.parse_name(v)
        series = season is not None
        print(f"[{i}/{len(missing)}] {os.path.basename(v)}")
        try:
            key = (title.lower(), year, series)
            if key not in cache:
                cache[key] = kt.pick_film(k.search(title, year, series), title, year)
            film = cache[key]
            if not film:
                results[v] = "✗ לא נמצא בכתובית"; print("   " + results[v]); continue
            subs = k.episode_subs(film["ID"], season, episode) if series else k.movie_subs(film["ID"])
            best = kt.pick_release(subs, rel)
            if not best:
                results[v] = "✗ אין עדיין כתוביות בעברית"; print("   " + results[v]); continue
            data = k.download(film["ID"], best[1])
            if not data:
                results[v] = "✗ ההורדה נכשלה"; print("   " + results[v]); continue
            out = os.path.splitext(v)[0] + ".srt"
            with open(out, "w", encoding="utf-8-sig", newline="") as f:
                f.write(kt.to_utf8(data))
            results[v] = f"✓ הורד ({best[0]})"
            print("   ✓ הורד")
            if sy:
                try:
                    sy.sync(v, out)
                    results[v] += " + סונכרן"
                except Exception as e:
                    print(f"   סנכרון נכשל: {e}")
        except Exception as e:
            results[v] = f"✗ שגיאה: {e}"; print("   " + results[v])
    return results

def pick_roots():
    drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    print("\nאיפה לחפש?")
    for i, d in enumerate(drives, 1):
        _p(f"  {i} - {d}")
    print("או לגרור לכאן תיקייה")
    ans = input("מספרים או תיקייה, ואז Enter: ").strip()
    if not ans:
        return []
    if re.fullmatch(r"[\d\s,]+", ans):
        return [drives[int(x) - 1] for x in re.findall(r"\d+", ans) if 0 < int(x) <= len(drives)]
    return [x.strip('"') for x in (re.findall(r'"[^"]+"', ans) or [ans])]

def main(roots):
    print("\nבודק רק 1080p בלוריי ו-2160p / 4K (MKV), בלי MP4")
    print("\nשלב 1 מתוך 3: מחפש סרטים ופרקים...")
    vids = scan(roots)
    if not vids:
        print("לא נמצאו סרטים מתאימים בתיקייה."); return
    print(f"\nשלב 2 מתוך 3: בודק כתוביות ({len(vids)} קבצים)")
    missing, dubbed, ok = check(vids)
    print(f"\n✓ יש כתוביות: {ok}   ✗ חסר: {len(missing)}   מדובבים: {len(dubbed)}")
    results = {}
    if missing:
        print(f"\nשלב 3 מתוך 3: מוריד ומסנכרן כתוביות ל-{len(missing)} סרטים\n")
        results = download(missing, True)
        got = sum(1 for x in results.values() if x.startswith("✓"))
        print(f"\n✓ הורדו {got} מתוך {len(missing)}")
    out = report(missing, dubbed, ok, roots, results)
    print("הדוח נפתח בדפדפן.")
    webbrowser.open("file:///" + out.replace("\\", "/"))

if __name__ == "__main__":
    roots = [a.strip('"') for a in sys.argv[1:] if os.path.isdir(a.strip('"'))]
    if not roots:
        line = input("גרור לכאן את תיקיית הסרטים ולחץ Enter: ").strip()
        roots = [x.strip('"') for x in (re.findall(r'"[^"]+"', line) or ([line] if line else [])) if os.path.isdir(x.strip('"'))]
    if roots:
        main(roots)
    else:
        print("לא נבחרה תיקייה.")
    input("\nלחץ Enter לסגירה")
