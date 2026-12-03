# -*- coding: utf-8 -*-
"""
מחליף את שם קבוצת ההפצה ב--king400
------------------------------------
גוררים תיקייה (סדרות / סרטים / הכול) על king-drop.bat.
לכל סרט ופרק הכלי מוחק את שם המשחרר (החלק האחרון אחרי המקף, כמו -d3g,
-HBRW, -playHD) ושם במקומו -king400. גם קובצי הכתוביות עם אותו שם משתנים.
מראה קודם מה ישתנה, ומבקש אישור. לא מזיז קבצים - רק משנה שמות.
"""
import os, re, sys, subprocess
from collections import defaultdict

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

MEDIA = (".mkv", ".mp4", ".avi", ".mov", ".m4v", ".ts", ".m2ts", ".wmv")
SUB = (".srt", ".ass", ".ssa", ".sub", ".vtt")
TAG = "king400"
# שם קבוצת הפצה בסוף: -XXXX  (אותיות/ספרות, לפעמים עם נקודות כמו -FraMeSToR)
GROUP_RE = re.compile(r"-[A-Za-z0-9]+(?:\[[^\]]*\])?$")

def new_stem(stem):
    # אם כבר king400 - לא נוגעים
    if stem.lower().endswith("-" + TAG):
        return stem
    if GROUP_RE.search(stem):
        return GROUP_RE.sub("-" + TAG, stem)      # מחליף את הקבוצה
    return stem + "-" + TAG                        # אין קבוצה - מוסיף בסוף

def collect(root):
    """מקבץ כל סרט עם הכתוביות שלו, ומחזיר רשימת (תיקייה, שם-ישן, שם-חדש) לכל הקבצים שישתנו"""
    changes = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith("$") and not d.startswith("_")]
        media = [f for f in fns if f.lower().endswith(MEDIA)]
        subs = [f for f in fns if f.lower().endswith(SUB)]
        for m in media:
            stem, ext = os.path.splitext(m)
            ns = new_stem(stem)
            if ns != stem:
                changes.append((dp, m, ns + ext))
            # כתוביות ששייכות לסרט (מתחילות באותו שם) - משנים באותה צורה
            for s in subs:
                ss, se = os.path.splitext(s)
                if ss.lower().startswith(stem.lower()):
                    suffix = ss[len(stem):]            # למשל .he / .orig
                    changes.append((dp, s, ns + suffix + se))
    # בלי כפילויות
    seen, uniq = set(), []
    for c in changes:
        k = (c[0], c[1])
        if k not in seen:
            seen.add(k); uniq.append(c)
    return uniq

def unique(path):
    if not os.path.exists(path): return path
    b, e = os.path.splitext(path); k = 2
    while os.path.exists(f"{b} ({k}){e}"): k += 1
    return f"{b} ({k}){e}"

def run(roots):
    changes = []
    for r in roots:
        changes += collect(r)
    if not changes:
        print("לא נמצא מה לשנות (או שהכול כבר עם -king400)."); return
    print(f"\nישתנו {len(changes)} קבצים:\n")
    for dp, old, new in changes[:200]:
        _p(f"  {old}")
        _p(f"    ->  {new}")
    if len(changes) > 200:
        print(f"  ...ועוד {len(changes) - 200}")
    ans = input(f"\nלשנות את {len(changes)} השמות? (כ = כן / Enter = לא): ").strip().lower()
    if ans not in ("כ", "כן", "y", "yes"):
        print("לא שונה כלום."); return
    done = 0
    for dp, old, new in changes:
        src, dst = os.path.join(dp, old), os.path.join(dp, new)
        try:
            if os.path.abspath(src) != os.path.abspath(dst):
                os.rename(src, unique(dst))
            done += 1
        except Exception as e:
            print(f"   ✗ {old}: {e}")
    print(f"\n✓ שונו {done} שמות.")

if __name__ == "__main__":
    roots = [a.strip('"') for a in sys.argv[1:] if os.path.isdir(a.strip('"'))]
    files = [a.strip('"') for a in sys.argv[1:] if os.path.isfile(a.strip('"'))]
    if not roots and not files:
        line = input("גרור לכאן תיקייה ולחץ Enter: ").strip()
        roots = [x.strip('"') for x in (re.findall(r'"[^"]+"', line) or [line]) if os.path.isdir(x.strip('"'))]
    if not roots:
        print("לא נבחרה תיקייה."); input(); sys.exit()
    run(roots)
    input("\nלחץ Enter לסגירה")
