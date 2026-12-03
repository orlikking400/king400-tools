# -*- coding: utf-8 -*-
"""
מסדר סדרות לאמבי (Emby / Jellyfin / Plex)
--------------------------------------------
גוררים על emby-drop.bat את התיקייה של הסדרה (זו שבתוכה S01, S02...).
הכלי משנה את שמות התיקיות כך ש-Emby יזהה אותן ויוריד פוסטרים ומידע:
  S01 / Season.1 / עונה 1  ->  Season 01
ואם צריך, גם מוודא ששם הפרקים כולל SxxEyy.
הכלי משנה רק שמות - לא מוחק ולא מזיז קבצים. אפשר לגרור כמה סדרות יחד.
"""
import os, re, sys, shutil, subprocess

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

VIDEO = (".mkv", ".mp4", ".avi", ".m4v", ".ts", ".m2ts", ".wmv")
# צורות שונות של "עונה N" שצריך להמיר ל-Season NN
SEASON_PAT = re.compile(r"^(s|season|סדרה|עונה|season[ ._-]*)\s*[._-]*\s*(\d{1,2})$", re.I)
SEASON_IN_NAME = re.compile(r"(?i)\bs(\d{1,2})(?:[ ._-]?e\d{1,3})?")

def season_num(name):
    n = name.strip()
    m = SEASON_PAT.match(n)
    if m:
        return int(m.group(2))
    # "Fargo S01" וכד'
    m = re.search(r"(?i)[ ._-]s(\d{1,2})(?![ ._-]?e\d)", " " + n)
    if m and len(n) < 40:
        return int(m.group(1))
    return None

def unique(path):
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    k = 2
    while os.path.exists(f"{base} ({k}){ext}"):
        k += 1
    return f"{base} ({k}){ext}"

def organize(series_dir):
    name = os.path.basename(series_dir.rstrip("\\/"))
    print(f"\n▶ {name}")
    renamed = 0
    entries = sorted(os.listdir(series_dir))
    # יש תיקיות עונה?
    season_dirs = [d for d in entries if os.path.isdir(os.path.join(series_dir, d)) and season_num(d) is not None]
    if season_dirs:
        for d in season_dirs:
            num = season_num(d)
            target = f"Season {num:02}"
            if d == target:
                continue
            src = os.path.join(series_dir, d)
            dst = os.path.join(series_dir, target)
            if os.path.exists(dst):
                print(f"   ⚠ כבר קיימת '{target}' - משאיר את '{d}'")
                continue
            os.rename(src, dst)
            print(f"   {d}  ->  {target}")
            renamed += 1
    else:
        # אין תיקיות עונה - אולי כל הפרקים ישר בתיקייה. מסדרים אותם לפי העונה בשם הקובץ.
        moved = 0
        for f in entries:
            fp = os.path.join(series_dir, f)
            if not (os.path.isfile(fp) and f.lower().endswith(VIDEO)):
                continue
            m = SEASON_IN_NAME.search(f)
            if not m:
                continue
            target = f"Season {int(m.group(1)):02}"
            td = os.path.join(series_dir, target)
            os.makedirs(td, exist_ok=True)
            # מעבירים גם כתוביות עם אותו שם
            stem = os.path.splitext(f)[0]
            for g in entries:
                if g.startswith(stem) and os.path.isfile(os.path.join(series_dir, g)):
                    try:
                        os.rename(os.path.join(series_dir, g), unique(os.path.join(td, g)))
                    except OSError:
                        pass
            moved += 1
        if moved:
            print(f"   סודרו {moved} פרקים לתיקיות Season")
            renamed += moved
        else:
            print("   לא נמצאו עונות לסידור כאן.")
    return renamed

def clean_series_name(folder):
    n = os.path.basename(folder.rstrip("\\/"))
    # חותכים מטווח עונות / ממילה טכנית והלאה
    n = re.split(r"(?i)\bS\d{1,2}[ ._-]?S\d{1,2}\b", n)[0]      # S01-S05
    n = re.split(r"(?i)\b(s\d{1,2}\b|season|1080p|2160p|720p|web ?dl|webrip|bluray|bdrip|remux|hdtv|"
                 r"x264|x265|h ?26[45]|hevc|10 ?bit|ddp?5|dd\+|complete|internal|multi)\b", n)[0]
    n = re.sub(r"[._]+", " ", n)
    return re.sub(r"\s+", " ", n).strip(" -") or os.path.basename(folder.rstrip("\\/"))

def split_seasons(series_dir):
    """כל עונה -> תיקייה נפרדת בשורש: '<שם> Season N'"""
    parent = os.path.dirname(series_dir.rstrip("\\/"))
    name = clean_series_name(series_dir)
    print(f"\n▶ {os.path.basename(series_dir.rstrip(chr(92)+chr(47)))}  ->  מפצל לעונות נפרדות בשם '{name}'")
    made = 0
    # קודם מוודאים שיש תיקיות Season (ממירים S01 וכו')
    organize(series_dir)
    for d in sorted(os.listdir(series_dir)):
        src = os.path.join(series_dir, d)
        num = season_num(d)
        if not (os.path.isdir(src) and num is not None):
            continue
        target = os.path.join(parent, f"{name} Season {num}")
        os.makedirs(target, exist_ok=True)
        for item in os.listdir(src):
            try:
                shutil.move(os.path.join(src, item), unique(os.path.join(target, item)))
            except Exception as e:
                print(f"   ⚠ {item}: {e}")
        try:
            if not os.listdir(src):
                os.rmdir(src)
        except OSError:
            pass
        print(f"   {d}  ->  {name} Season {num}")
        made += 1
    # אם התיקייה הראשית ריקה עכשיו - מוחקים אותה
    try:
        if not os.listdir(series_dir):
            os.rmdir(series_dir)
    except OSError:
        pass
    return made

if __name__ == "__main__":
    split = "--split" in sys.argv[1:]
    args = [a.strip('"') for a in sys.argv[1:] if a != "--split" and os.path.isdir(a.strip('"'))]
    if not args:
        line = input("גרור לכאן את תיקיית הסדרה ולחץ Enter: ").strip()
        args = [x.strip('"') for x in (re.findall(r'"[^"]+"', line) or [line]) if os.path.isdir(x.strip('"'))]
    if not args:
        print("לא נבחרה תיקייה."); input(); sys.exit()
    total = 0
    for d in args:
        try:
            total += (split_seasons(d) if split else organize(d))
        except Exception as e:
            print(f"   שגיאה: {e}")
    print(f"\n✓ סודרו {total} תיקיות/פרקים.")
    print("\nעכשיו באמבי:")
    print("  1. כנס להגדרות הספרייה -> 'סרוק ספרייה' / Scan library files")
    print("  2. או על הסדרה: ... -> 'רענן מטא-דאטה' -> 'חפש חסר' / Refresh metadata")
    print("  אמבי יוריד פוסטרים לכל עונה ולפרקים.")
    input("\nלחץ Enter לסגירה")
