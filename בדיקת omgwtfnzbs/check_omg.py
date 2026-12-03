# -*- coding: utf-8 -*-
"""
בודק אם תוכן קיים ב-omgwtfnzbs וניתן עדיין להורדה
----------------------------------------------------
גוררים סרט / פרק / תיקייה על omg-drop.bat, או מריצים ומקלידים שם לחיפוש.
הכלי שואל את ה-API של omgwtfnzbs ומראה לכל תוצאה:
  * האם היא קיימת
  * כמה היא ישנה (ככל שישן יותר, סיכוי גבוה יותר שחלקים נמחקו)
  * גודל, וקישור ישיר להורדת ה-NZB
צריך פעם אחת: שם המשתמש ומפתח ה-API שלך מ-omgwtfnzbs
(בחשבון שלך באתר: Account / Settings -> API).
"""
import os, re, sys, ssl, json, time, html, webbrowser, urllib.parse, urllib.request

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    from bidi.algorithm import get_display
except ImportError:
    get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "omg_check.json")
HERE = os.path.dirname(os.path.abspath(__file__))
HOSTS = ["https://api.omgwtfnzbs.me/json/", "https://api.omgwtfnzbs.org/json/"]
try:
    import certifi, subprocess
    try: import certifi
    except ImportError: subprocess.check_call([sys.executable,"-m","pip","install","-q","certifi"]); import certifi
    SSLCTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    SSLCTX = ssl.create_default_context()
SSLCTX_OFF = ssl.create_default_context(); SSLCTX_OFF.check_hostname=False; SSLCTX_OFF.verify_mode=ssl.CERT_NONE
VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".m4v", ".ts", ".m2ts", ".wmv")

def load():
    try: return json.load(open(CONFIG, encoding="utf-8"))
    except Exception: return {}

def save(c):
    json.dump(c, open(CONFIG, "w", encoding="utf-8"))

def search(term, user, api):
    q = urllib.parse.urlencode({"search": term, "user": user, "api": api})
    last = None
    for host in HOSTS:
        for ctx in (SSLCTX, SSLCTX_OFF):
            try:
                req = urllib.request.Request(host + "?" + q, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
                    data = json.loads(r.read().decode("utf-8", "replace"))
                if isinstance(data, dict):
                    if data.get("notice") or data.get("error"):
                        raise RuntimeError(data.get("notice") or data.get("error"))
                    return []
                return data
            except RuntimeError:
                raise
            except Exception as e:
                last = e
    raise last if last else RuntimeError("no response")

def clean_term(path):
    """שם לחיפוש מתוך שם קובץ"""
    base = os.path.splitext(os.path.basename(path))[0]
    if " - " in base:
        base = base.split(" - ")[-1]
    base = re.sub(r"-[A-Za-z0-9]+$", " ", base)       # קבוצת הפצה בסוף
    base = re.sub(r"[._]+", " ", base)
    # חותכים מהמילה הטכנית הראשונה והלאה (כל מה שאחרי זה הוא פרטי גרסה)
    base = re.split(r"(?i)\b(1080p|2160p|720p|480p|x264|x265|h ?26[45]|hevc|web ?dl|webrip|bluray|blu ray|"
                    r"bdrip|remux|hdtv|dsnp|amzn|nf|dd[p+]?5 ?1|atmos|dts|hdr|dv|hebdub|hebsub|proper|repack|"
                    r"internal|multi|complete)\b", base)[0]
    return re.sub(r"\s+", " ", base).strip(" -")

def age_days(row):
    for k in ("usenetage", "age"):
        v = row.get(k)
        if v is None: continue
        m = re.search(r"\d+", str(v))
        if m:
            d = int(m.group())
            if "year" in str(v).lower(): d *= 365
            elif "month" in str(v).lower(): d *= 30
            return d
    return None

def human_size(row):
    for k in ("sizebytes", "size"):
        v = row.get(k)
        try:
            n = float(v); return f"{n / 1e9:.2f} GB" if n > 1e8 else f"{n / 1e6:.0f} MB"
        except (TypeError, ValueError):
            if v: return str(v)
    return "?"

def status(days):
    if days is None: return "✓ קיים", "ok"
    if days < 1500:  return f"✓ קיים · {days} ימים · סביר שזמין במלואו", "ok"
    if days < 3000:  return f"⚠ קיים · {days} ימים · ייתכן שחלקים חסרים", "warn"
    return f"⚠ ישן מאוד · {days} ימים · ייתכן שלא ניתן להורדה מלאה", "old"

def report(blocks):
    secs = []
    for term, rows in blocks:
        if not rows:
            secs.append(f"<h3>{html.escape(term)}</h3><p class='none'>✗ לא נמצא ב-omgwtfnzbs</p>")
            continue
        tr = []
        for r in rows[:40]:
            days = age_days(r)
            st, cls = status(days)
            name = r.get("release") or r.get("rls") or r.get("name") or "?"
            nzb = r.get("getnzb") or r.get("nzb") or ""
            link = f"<a href='{html.escape(nzb)}'>הורד NZB</a>" if nzb else ""
            tr.append(f"<tr class='{cls}'><td class='p'>{html.escape(str(name))}</td><td>{human_size(r)}</td>"
                      f"<td>{html.escape(st)}</td><td>{link}</td></tr>")
        secs.append(f"<h3>{html.escape(term)} · {len(rows)} תוצאות</h3>"
                    f"<table><tr><th>שם</th><th>גודל</th><th>מצב</th><th>NZB</th></tr>{''.join(tr)}</table>")
    page = f"""<!DOCTYPE html><html dir="rtl" lang="he"><meta charset="utf-8"><title>omgwtfnzbs</title>
<style>body{{font-family:Segoe UI,Arial;background:#f4f5f8;margin:24px;color:#1d2433}}
h3{{margin-top:26px}} table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 3px #0002}}
th,td{{padding:6px 10px;border-bottom:1px solid #eee;font-size:14px;text-align:right}} th{{background:#2d3646;color:#fff}}
.p{{direction:ltr;unicode-bidi:embed;font-family:Consolas,monospace;font-size:13px}} a{{text-decoration:none;color:#0b5}}
tr.warn td{{background:#fffbe8}} tr.old td{{background:#fdecec}} .none{{color:#cf222e}} .sub{{color:#667}}</style>
<h1>omgwtfnzbs - בדיקת זמינות</h1><div class="sub">{time.strftime('%d/%m/%Y %H:%M')}</div>
{''.join(secs)}</html>"""
    out = os.path.join(HERE, "דוח omgwtfnzbs.html")
    open(out, "w", encoding="utf-8").write(page)
    return out

if __name__ == "__main__":
    c = load()
    if not c.get("user") or not c.get("api"):
        print("=========== בדיקת omgwtfnzbs ===========\n")
        print("בפעם הראשונה אני צריך את פרטי ה-API שלך (נשמרים רק במחשב).")
        print("איפה: באתר omgwtfnzbs -> החשבון שלך / Settings -> API.\n")
        c["user"] = input("שם משתמש: ").strip()
        c["api"] = input("מפתח API: ").strip()
        save(c)
    terms = []
    for a in sys.argv[1:]:
        a = a.strip('"')
        if os.path.isdir(a):
            for root, _, fs in os.walk(a):
                for f in fs:
                    if f.lower().endswith(VIDEO):
                        terms.append(clean_term(f))
        elif a.lower().endswith(VIDEO):
            terms.append(clean_term(a))
        elif a:
            terms.append(a)
    if not terms:
        t = input("\nמה לחפש? (שם סרט / סדרה): ").strip()
        if t: terms.append(t)
    # בלי כפילויות, שומר סדר
    seen, uniq = set(), []
    for t in terms:
        if t and t.lower() not in seen:
            seen.add(t.lower()); uniq.append(t)
    if not uniq:
        print("אין מה לחפש."); input(); sys.exit()
    print()
    blocks = []
    for i, t in enumerate(uniq, 1):
        print(f"[{i}/{len(uniq)}] מחפש: {t}")
        try:
            rows = search(t, c["user"], c["api"])
            if not rows:
                print("   ✗ לא נמצא")
            else:
                newest = min([d for d in (age_days(r) for r in rows) if d is not None], default=None)
                tail = f", הכי חדש לפני {newest} ימים" if newest is not None else ""
                print(f"   ✓ {len(rows)} תוצאות{tail}")
            blocks.append((t, rows))
        except Exception as e:
            print(f"   שגיאה: {e}")
            if "api" in str(e).lower() or "user" in str(e).lower():
                print("   אולי שם המשתמש/מפתח שגוי - מחק את הקובץ omg_check.json והזן מחדש.")
            blocks.append((t, []))
        time.sleep(1)
    out = report(blocks)
    print("\nהדוח נפתח בדפדפן.")
    webbrowser.open("file:///" + out.replace("\\", "/"))
    input("\nלחץ Enter לסגירה")
