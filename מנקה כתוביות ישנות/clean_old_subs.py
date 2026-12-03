# -*- coding: utf-8 -*-
"""
מנקה כתוביות ישנות - משאיר רק את העדכנית ביותר
------------------------------------------------
גוררים תיקייה (סדרה / סרטים / הכול) על cleansubs-drop.bat.
לכל סרט או פרק, אם יש כמה קובצי כתוביות (גרסאות ישנות, גיבויי .orig,
כתוביות כפולות) - הכלי משאיר רק את זו עם תאריך-השינוי הכי חדש,
ומעביר את הישנות לסל המיחזור (בכונן רשת: לתיקייה "_כתוביות ישנות למחיקה").
מראה קודם מה יישאר ומה יימחק, ומבקש אישור. לא נוגע בסרטים עצמם.
"""
import os, re, sys, time, shutil, subprocess
from collections import defaultdict

if os.name == "nt":
    os.system("chcp 65001 >nul")

def ensure(mod, pkg):
    try: __import__(mod)
    except ImportError:
        try: subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
        except Exception: pass
ensure("bidi", "python-bidi")
ensure("send2trash", "send2trash")
try: from bidi.algorithm import get_display
except Exception: get_display = lambda s: s
try: from send2trash import send2trash
except Exception: send2trash = None
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".m4v", ".ts", ".m2ts", ".wmv")
SUB = (".srt", ".ass", ".ssa", ".sub", ".vtt")
TRASH_DIR = "_כתוביות ישנות למחיקה"

def is_network(path):
    if path.startswith("\\\\"): return True
    if os.name == "nt":
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(path)[0] + "\\") == 4
        except Exception: return False
    return False

def safe_delete(path):
    if not is_network(path) and send2trash:
        send2trash(path); return "סל המיחזור"
    drive = os.path.splitdrive(path)[0] or os.path.dirname(path)
    dest_root = os.path.join(drive + os.sep, TRASH_DIR)
    rel = os.path.relpath(path, drive + os.sep)
    dest = os.path.join(dest_root, rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    k = 2
    while os.path.exists(dest):
        b, e = os.path.splitext(os.path.join(dest_root, rel)); dest = f"{b} ({k}){e}"; k += 1
    shutil.move(path, dest); return dest_root

def sub_key(sub_path, videos):
    """לאיזה סרט שייכת הכתובית: לפי הסרט ששמו הכי מתאים בתחילת שם הקובץ"""
    base = os.path.basename(sub_path)
    stem = os.path.splitext(base)[0].lower()
    best = ""
    for v in videos:
        vb = os.path.splitext(os.path.basename(v))[0].lower()
        if stem.startswith(vb) and len(vb) > len(best):
            best = vb
    if best:
        return best
    # אין סרט מתאים - מקבצים לפי השם בלי סיומות גרסה
    k = re.sub(r"(?i)\.(orig|he|heb|hebrew|eng|en|sync|synced|נקי|ערוך|new|old|\d+)$", "", stem)
    return "loose:" + k

def scan(root):
    """מחזיר: רשימת (מפתח, [כתוביות ממוינות חדש->ישן]) לכל קבוצה עם יותר מכתובית אחת"""
    groups = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != TRASH_DIR and not d.startswith("$")]
        videos = [os.path.join(dp, f) for f in fns if f.lower().endswith(VIDEO)]
        subs = [os.path.join(dp, f) for f in fns if f.lower().endswith(SUB)]
        if len(subs) < 2 and not any(f.lower().endswith(".orig.srt") for f in fns):
            # עדיין ייתכן .orig יחיד ליד כתובית - נטפל רק אם יש 2+
            if len(subs) < 2:
                continue
        by = defaultdict(list)
        for s in subs:
            by[sub_key(s, videos)].append(s)
        for key, lst in by.items():
            if len(lst) < 2:
                continue
            lst.sort(key=lambda p: os.path.getmtime(p), reverse=True)   # חדש קודם
            groups.append((dp, key, lst))
    return groups

def mtime_str(p):
    return time.strftime("%d/%m %H:%M", time.localtime(os.path.getmtime(p)))

def run(roots):
    all_groups = []
    for r in roots:
        all_groups += scan(r)
    if not all_groups:
        print("לא נמצאו כתוביות ישנות למחיקה - לכל סרט יש רק כתובית אחת."); return
    to_delete = []
    print(f"\nנמצאו {len(all_groups)} סרטים/פרקים עם יותר מכתובית אחת:\n")
    for dp, key, lst in all_groups:
        keep = lst[0]
        _p("─" * 60)
        _p("  " + (os.path.basename(dp) if not key.startswith("loose") else key[6:]))
        print(f"   ✓ נשאר : {os.path.basename(keep)}   ({mtime_str(keep)})")
        for old in lst[1:]:
            print(f"   ✗ נמחק : {os.path.basename(old)}   ({mtime_str(old)})")
            to_delete.append(old)
    print("\n" + "=" * 60)
    print(f"ישארו {len(all_groups)} כתוביות עדכניות, ויימחקו {len(to_delete)} ישנות.")
    ans = input("למחוק את הישנות? (כ = כן / Enter = לא, רק הצגה): ").strip().lower()
    if ans not in ("כ", "כן", "y", "yes"):
        print("לא נמחק כלום."); return
    done = 0
    where = set()
    for p in to_delete:
        try:
            w = safe_delete(p); where.add(w); done += 1
        except Exception as e:
            print(f"   ✗ {os.path.basename(p)}: {e}")
    print(f"\n✓ נמחקו {done} כתוביות ישנות.")
    for w in where:
        if w != "סל המיחזור":
            print(f"  מכונן רשת הועברו לתיקייה '{TRASH_DIR}' - כשבטוח, מוחקים אותה ידנית.")
        else:
            print("  נמחקו לסל המיחזור - אפשר להחזיר אם צריך.")

if __name__ == "__main__":
    roots = [a.strip('"') for a in sys.argv[1:] if os.path.isdir(a.strip('"'))]
    if not roots:
        line = input("גרור לכאן תיקייה ולחץ Enter: ").strip()
        roots = [x.strip('"') for x in (re.findall(r'"[^"]+"', line) or [line]) if os.path.isdir(x.strip('"'))]
    if not roots:
        print("לא נבחרה תיקייה."); input(); sys.exit()
    run(roots)
    input("\nלחץ Enter לסגירה")
