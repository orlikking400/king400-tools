# -*- coding: utf-8 -*-
"""
מוצא כפילויות - סרטים, סדרות ותיקיות - ושואל מה למחוק
--------------------------------------------------------
לחיצה כפולה (בוחרים כוננים מרשימה) או גוררים תיקיות על dupes-drop.bat.
מה נמצא:
  * אותו סרט בכמה גרסאות (למשל 1080p וגם 4K)
  * אותו פרק של סדרה פעמיים
  * קבצים זהים לגמרי (העתק מדויק)
  * תיקיות כפולות (אותו שם / אותו תוכן, כמו "xxx (1)")
אחרי הסריקה עוברים על כל כפילות ובוחרים מה להשאיר.
שום דבר לא נמחק לצמיתות:
  * במחשב - הקבצים עוברים לסל המיחזור
  * בכונן רשת / NAS - הקבצים עוברים לתיקייה "_כפילויות למחיקה" באותו כונן
"""
import os, re, sys, html, time, shutil, string, hashlib, webbrowser, subprocess
from collections import defaultdict

if os.name == "nt":
    os.system("chcp 65001 >nul")

def ensure(mod, pkg):
    try:
        __import__(mod)
    except ImportError:
        try:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
        except Exception:
            pass
ensure("bidi", "python-bidi")
ensure("send2trash", "send2trash")
try:
    from bidi.algorithm import get_display
except Exception:
    get_display = lambda s: s
try:
    from send2trash import send2trash
except Exception:
    send2trash = None
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".ts", ".m2ts", ".mpg", ".mpeg", ".vob")
MIN_SIZE = 50 * 1024 * 1024            # מתעלמים מקבצים קטנים מ-50MB (טריילרים, דוגמאות)
SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
             "system volume information", "recovery", "msocache", "node_modules", ".git", "temp", "tmp",
             "@eadir", "#recycle", "@recycle", ".trash", "_כפילויות למחיקה"}
SKIP_NAMES = re.compile(r"(?i)\b(sample|trailer|preview|featurette)\b")
TRASH_DIR = "_כפילויות למחיקה"

# ---------- מד התקדמות ----------
def bar(done, total, label=""):
    pct = 100 * done / total if total else 100
    full = int(pct / 4)
    sys.stdout.write(f"\r   [{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%  {done}/{total}  {get_display(label)}   ")
    sys.stdout.flush()

def spin(n, path):
    p = path if len(path) < 60 else "..." + path[-57:]
    sys.stdout.write("\r   " + get_display(f"נמצאו {n} סרטים/פרקים...") + f"  {p:<62}")
    sys.stdout.flush()

# ---------- זיהוי שם ----------
def norm_title(s):
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[\[\(].*?[\]\)]", " ", s)
    s = re.sub(r"[^\w֐-׿]+", " ", s)
    s = re.sub(r"\b(the|a|an)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def parse(path):
    """מחזיר (סוג, מפתח, שם לתצוגה, רזולוציה)"""
    base = os.path.splitext(os.path.basename(path))[0]
    if " - " in base and re.search(r"[֐-׿]", base.split(" - ")[0]):
        base = base.split(" - ")[-1]            # "שם בעברית - English.Name.2024..."
    res = 2160 if re.search(r"(?i)2160p|4k|uhd", base) else 1080 if "1080" in base else 720 if "720" in base else \
          480 if re.search(r"(?i)480|dvd|xvid", base) else 0
    m = re.search(r"(?i)[ ._-]s(\d{1,2})[ ._-]?e(\d{1,3})", " " + base)
    if m:
        t = norm_title((" " + base)[: m.start()])
        if t:
            s, e = int(m.group(1)), int(m.group(2))
            return "פרק", f"ep|{t}|{s}|{e}", f"{t.title()} S{s:02}E{e:02}", res
    y = re.search(r"(?<!\d)(19[3-9]\d|20[0-4]\d)(?!\d)", base)
    title = base[: y.start()] if y else re.split(r"(?i)[ ._](1080p|720p|2160p|4k|bluray|web|hdtv|dvdrip|x264|x265)", base)[0]
    t = norm_title(title) or norm_title(base)
    year = y.group(1) if y else ""
    return "סרט", f"mv|{t}|{year}", f"{t.title()} {year}".strip(), res

def folder_key(name):
    n = name.lower().replace("‏", "").replace("‎", "")
    n = re.sub(r"\s*(\(\d+\)|- ?copy|- ?עותק|עותק|copy)\s*$", "", n)
    return re.sub(r"[\s._-]+", " ", n).strip()

def quick_hash(path, size):
    h = hashlib.md5(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
        if size > 2 << 20:
            f.seek(-(1 << 20), 2); h.update(f.read(1 << 20))
    return h.hexdigest()

def gb(x):
    return f"{x / 1e9:.2f}"

def dir_size(d):
    t = 0
    for dp, _, fns in os.walk(d):
        for f in fns:
            try: t += os.path.getsize(os.path.join(dp, f))
            except OSError: pass
    return t

# ---------- סריקה ----------
def scan(roots):
    vids, folders = [], defaultdict(list)
    n = 0
    for root in roots:
        for dp, dns, fns in os.walk(root, onerror=lambda e: None):
            dns[:] = [d for d in dns if d.lower() not in SKIP_DIRS and not d.startswith("$")]
            media = []
            for f in fns:
                if f.lower().endswith(VIDEO) and not SKIP_NAMES.search(f):
                    p = os.path.join(dp, f)
                    try:
                        sz = os.path.getsize(p)
                    except OSError:
                        continue
                    if sz >= MIN_SIZE:
                        vids.append((p, sz)); media.append((f.lower(), sz)); n += 1
            if media:
                folders[folder_key(os.path.basename(dp))].append((dp, tuple(sorted(media))))
            spin(n, dp)
    _p()
    return vids, folders

def find_all(roots):
    print("\nשלב 1 מתוך 3: סורק תיקיות...")
    vids, folders = scan(roots)
    if not vids:
        return None

    print(f"\nשלב 2 מתוך 3: מזהה שמות ({len(vids)} קבצים)")
    groups = defaultdict(list)
    for i, (p, sz) in enumerate(vids, 1):
        kind, key, disp, res = parse(p)
        groups[key].append(dict(path=p, size=sz, res=res, kind=kind, disp=disp))
        if i % 50 == 0 or i == len(vids):
            bar(i, len(vids), "מזהה")
    _p()
    title_dupes = [v for v in groups.values() if len(v) > 1]
    in_title = {x["path"] for v in title_dupes for x in v}

    print("\nשלב 3 מתוך 3: מחפש קבצים זהים לגמרי")
    by_size = defaultdict(list)
    for p, sz in vids:
        by_size[sz].append(p)
    cand = [ps for ps in by_size.values() if len(ps) > 1]
    total = sum(len(c) for c in cand); done = 0
    exact = []
    for ps in cand:
        hs = defaultdict(list)
        for p in ps:
            try:
                hs[quick_hash(p, os.path.getsize(p))].append(p)
            except OSError:
                pass
            done += 1; bar(done, total, "משווה")
        for v in hs.values():
            if len(v) > 1 and not set(v) <= in_title:     # כבר מופיע ברשימת הסרטים הכפולים
                exact.append([dict(path=p, size=os.path.getsize(p), res=0, kind="העתק", disp=os.path.basename(p)) for p in v])
    if total:
        _p()

    folder_dupes = [lst for lst in folders.values() if len(lst) > 1]
    sig = defaultdict(list)                               # אותו תוכן בשמות שונים
    for lst in folders.values():
        for dp, media in lst:
            sig[media].append(dp)
    seen = {d for lst in folder_dupes for d, _ in lst}
    for dps in sig.values():
        if len(dps) > 1 and not set(dps) <= seen:
            folder_dupes.append([(d, None) for d in dps])
    return title_dupes, exact, folder_dupes, len(vids)

# ---------- מחיקה בטוחה ----------
def is_network(path):
    if path.startswith("\\\\"):
        return True
    if os.name == "nt":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(path)[0] + "\\") == 4
        except Exception:
            return False
    return False

def safe_delete(path):
    """מחזיר לאן זה הלך"""
    if not is_network(path) and send2trash:
        send2trash(path)
        return "סל המיחזור"
    drive = os.path.splitdrive(path)[0] or os.path.dirname(path)
    dest_root = os.path.join(drive + os.sep, TRASH_DIR)
    rel = os.path.relpath(path, drive + os.sep)
    dest = os.path.join(dest_root, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    k = 2
    while os.path.exists(dest):
        dest = f"{os.path.splitext(os.path.join(dest_root, rel))[0]} ({k}){os.path.splitext(rel)[1]}"; k += 1
    shutil.move(path, dest)
    return dest_root

def best_index(items):
    return max(range(len(items)), key=lambda i: (items[i]["res"], items[i]["size"]))

# ---------- מעבר אחד-אחד ----------
def ask_groups(groups, label, freed, log):
    for gi, items in enumerate(groups, 1):
        items = [x for x in items if os.path.exists(x["path"])]
        if len(items) < 2:
            continue
        keep = {best_index(items)}
        print("\n" + "─" * 70)
        print(f"[{gi}/{len(groups)}] {items[0]['disp']}  ·  {label}  ·  {len(items)} עותקים")
        for i, x in enumerate(items, 1):
            mark = "✓ להשאיר" if (i - 1) in keep else "✗ למחוק "
            sz = f"{x['size'] / 1e9:6.2f} GB"
            res = f"{x['res']}p" if x["res"] else "    "
            _p(f"  {i}. {get_display(mark)}  {res:>6} {sz}   {x['path']}")
        print("  Enter = כמו שמסומן   |   ד = לדלג, לא למחוק כלום")
        print("  מספרים = מה להשאיר (למשל: 2  או  1 2)   |   ס = לסיים ולצאת")
        ans = input("  > ").strip().lower()
        if ans in ("ס", "s", "q"):
            return False
        if ans in ("ד", "d"):
            continue
        if ans:
            pick = {int(n) - 1 for n in re.findall(r"\d+", ans) if 0 < int(n) <= len(items)}
            if not pick:
                print("  לא הבנתי - מדלג."); continue
            keep = pick
        for i, x in enumerate(items):
            if i in keep:
                continue
            try:
                where = safe_delete(x["path"])
                freed[0] += x["size"]
                log.append((x["path"], where))
                print(f"  🗑 הועבר ל{'' if where == 'סל המיחזור' else ': '}{where}")
            except Exception as e:
                print(f"  ✗ לא הצלחתי: {e}")
    return True

def ask_folders(folder_dupes, freed, log):
    for gi, lst in enumerate(folder_dupes, 1):
        dirs = [d for d, _ in lst if os.path.isdir(d)]
        if len(dirs) < 2:
            continue
        sizes = [dir_size(d) for d in dirs]
        print("\n" + "─" * 70)
        print(f"[{gi}/{len(folder_dupes)}] תיקיות כפולות: {os.path.basename(dirs[0])}")
        for i, (d, s) in enumerate(zip(dirs, sizes), 1):
            _p(f"  {i}. {s / 1e9:6.2f} GB   {d}")
        print("  Enter / ד = לדלג (ברירת מחדל בתיקיות)   |   מספרים = מה להשאיר   |   ס = לסיים")
        ans = input("  > ").strip().lower()
        if ans in ("ס", "s", "q"):
            return False
        pick = {int(n) - 1 for n in re.findall(r"\d+", ans) if 0 < int(n) <= len(dirs)}
        if not pick:
            continue
        for i, d in enumerate(dirs):
            if i in pick:
                continue
            try:
                where = safe_delete(d)
                freed[0] += sizes[i]; log.append((d, where))
                print(f"  🗑 הועבר ל{'' if where == 'סל המיחזור' else ': '}{where}")
            except Exception as e:
                print(f"  ✗ לא הצלחתי: {e}")
    return True

# ---------- דוח ----------
def link(p):
    url = "file:///" + os.path.dirname(p).replace("\\", "/")
    return f"<a href='{html.escape(url)}' title='פתח תיקייה'>📁</a> <span class='p'>{html.escape(p)}</span>"

def report(title_dupes, exact, folder_dupes, roots, n, secs, log, freed):
    def table(groups, label):
        rows = []
        for v in groups:
            b = best_index(v)
            rows.append(f"<tr class='h'><td colspan=3><b>{html.escape(v[0]['disp'])}</b> · {label} · {len(v)} עותקים</td></tr>")
            for i, x in enumerate(v):
                gone = any(x["path"] == a for a, _ in log)
                tag = "<span class='gone'>הועבר למחיקה</span>" if gone else ("<span class='keep'>מומלץ להשאיר</span>" if i == b else "<span class='del'>כפול</span>")
                rows.append(f"<tr><td>{tag}</td><td>{x['res'] or '?'}p · {gb(x['size'])} GB</td><td>{link(x['path'])}</td></tr>")
        return f"<table>{''.join(rows) or '<tr><td>אין 🎉</td></tr>'}</table>"
    frows = []
    for lst in folder_dupes:
        frows.append(f"<tr class='h'><td><b>{html.escape(os.path.basename(lst[0][0]))}</b> · {len(lst)} תיקיות</td></tr>")
        frows += [f"<tr><td>📁 <a href='{html.escape('file:///' + d.replace(chr(92), '/'))}'><span class='p'>{html.escape(d)}</span></a></td></tr>" for d, _ in lst]
    moved = "".join(f"<tr><td><span class='p'>{html.escape(a)}</span></td><td><span class='p'>{html.escape(w)}</span></td></tr>" for a, w in log)
    page = f"""<!DOCTYPE html><html dir="rtl" lang="he"><meta charset="utf-8"><title>כפילויות</title>
<style>body{{font-family:Segoe UI,Arial;background:#f4f5f8;margin:24px;color:#1d2433}}
.cards{{display:flex;gap:14px;margin:14px 0;flex-wrap:wrap}}.card{{background:#fff;border-radius:10px;padding:12px 18px;box-shadow:0 1px 3px #0002}}
.card b{{display:block;font-size:24px}} h2{{margin-top:28px}} table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 3px #0002}}
td{{padding:6px 10px;border-bottom:1px solid #eee;font-size:14px;vertical-align:top}} tr.h td{{background:#2d3646;color:#fff}}
.p{{direction:ltr;unicode-bidi:embed;font-family:Consolas,monospace;font-size:13px}} a{{text-decoration:none}}
.keep,.del,.gone{{color:#fff;border-radius:4px;padding:1px 7px;font-size:12px}}.keep{{background:#1a7f37}}.del{{background:#bf8700}}.gone{{background:#cf222e}}
.sub{{color:#667}}</style>
<h1>כפילויות במחשב</h1><div class="sub">{html.escape(', '.join(roots))} · {time.strftime('%d/%m/%Y %H:%M')} · נסרק ב-{secs / 60:.1f} דקות</div>
<div class="cards"><div class="card">סרטים/פרקים שנבדקו<b>{n}</b></div><div class="card">כפולים<b>{len(title_dupes)}</b></div>
<div class="card">זהים לגמרי<b>{len(exact)}</b></div><div class="card">תיקיות כפולות<b>{len(folder_dupes)}</b></div>
<div class="card">פונה<b style="color:#1a7f37">{gb(freed)} GB</b></div></div>
<h2>סרטים ופרקים כפולים ({len(title_dupes)})</h2>{table(title_dupes, 'כפילות')}
<h2>קבצים זהים לגמרי ({len(exact)})</h2>{table(exact, 'העתק זהה')}
<h2>תיקיות כפולות ({len(folder_dupes)})</h2><table>{''.join(frows) or '<tr><td>אין 🎉</td></tr>'}</table>
<h2>מה הועבר למחיקה ({len(log)})</h2><div class="sub">אפשר להחזיר מסל המיחזור / מהתיקייה "{TRASH_DIR}"</div>
<table>{moved or '<tr><td>כלום</td></tr>'}</table></html>"""
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "דוח כפילויות.html")
    open(out, "w", encoding="utf-8").write(page)
    return out

def pick_drives():
    drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    print("\nאיפה לחפש?")
    for i, d in enumerate(drives, 1):
        _p(f"  {i} - {d}")
    print("או לגרור לכאן תיקייה")
    ans = input("מספרים (למשל: 1 3) או תיקייה, ואז Enter: ").strip()
    if not ans:
        return []
    if re.fullmatch(r"[\d\s,]+", ans):
        return [drives[int(x) - 1] for x in re.findall(r"\d+", ans) if 0 < int(x) <= len(drives)]
    return [x.strip('"') for x in (re.findall(r'"[^"]+"', ans) or [ans])]

def main(roots):
    t0 = time.time()
    r = find_all(roots)
    if not r:
        print("לא נמצאו סרטים."); return
    title_dupes, exact, folder_dupes, n = r
    title_dupes.sort(key=lambda v: -(sum(x["size"] for x in v) - v[best_index(v)]["size"]))
    secs = time.time() - t0
    can = sum(sum(x["size"] for x in v) - v[best_index(v)]["size"] for v in title_dupes) + \
          sum(sum(x["size"] for x in v[1:]) for v in exact)
    print(f"\n✓ נמצאו: {len(title_dupes)} סרטים/פרקים כפולים · {len(exact)} קבצים זהים · {len(folder_dupes)} תיקיות כפולות")
    print(f"  אפשר לפנות בערך {can / 1e9:.1f} GB")

    freed, log = [0], []
    if title_dupes or exact or folder_dupes:
        print("\nמה עכשיו?")
        print("  1 - לעבור על הכפילויות אחת-אחת ולבחור מה למחוק")
        print("  2 - רק דוח בדפדפן, בלי למחוק כלום")
        if input("בחר ולחץ Enter (ברירת מחדל 1): ").strip() != "2":
            print("\n(הסימון ✓ = הגרסה עם הרזולוציה הכי גבוהה. מחיקה = לסל המיחזור, אפשר להחזיר)")
            go = ask_groups(title_dupes, "כפילות", freed, log)
            if go:
                go = ask_groups(exact, "העתק זהה", freed, log)
            if go and folder_dupes:
                ask_folders(folder_dupes, freed, log)
            print(f"\n✓ פונו {freed[0] / 1e9:.1f} GB ({len(log)} פריטים הועברו למחיקה)")
            if any(w != "סל המיחזור" for _, w in log):
                print(f"  קבצים מכונן רשת הועברו לתיקייה '{TRASH_DIR}' - כשבטוח, מוחקים אותה ידנית.")
    out = report(title_dupes, exact, folder_dupes, roots, n, secs, log, freed[0])
    print("  הדוח נפתח בדפדפן.")
    webbrowser.open("file:///" + out.replace("\\", "/"))

if __name__ == "__main__":
    roots = [a.strip('"') for a in sys.argv[1:] if os.path.isdir(a.strip('"'))]
    if not roots:
        roots = pick_drives()
    if roots:
        main(roots)
    input("\nלחץ Enter לסגירה")
