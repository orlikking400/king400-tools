# -*- coding: utf-8 -*-
"""בודק איכות שירים - מציג bitrate ופורמט לכל קובץ שמע בתיקייה שגוררים."""
import os, sys, csv

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# הפעלת צבעים ב-Windows
if os.name == "nt":
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleMode(k.GetStdHandle(-11), 7)
    except Exception:
        pass

def ensure(mod, pip_name=None):
    try:
        __import__(mod)
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                        pip_name or mod], check=False)

ensure("mutagen")
ensure("bidi", "python-bidi")

try:
    from bidi.algorithm import get_display
    def H(s): return get_display(str(s))
except Exception:
    def H(s): return str(s)

from mutagen import File as MFile

RESET = "\033[0m"; GREEN = "\033[92m"; YELLOW = "\033[93m"
RED = "\033[91m"; CYAN = "\033[96m"; GRAY = "\033[90m"; BOLD = "\033[1m"

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".flac", ".wav", ".ogg",
             ".opus", ".wma", ".aiff", ".aif", ".ape", ".mp4", ".alac"}
LOSSLESS_EXT = {".flac", ".wav", ".aiff", ".aif", ".ape", ".alac"}


def analyze(path):
    ext = os.path.splitext(path)[1].lower()
    try:
        audio = MFile(path)
    except Exception:
        return None
    if audio is None or not getattr(audio, "info", None):
        return None
    info = audio.info
    br = getattr(info, "bitrate", 0) or 0
    kbps = int(round(br / 1000.0)) if br else 0
    lossless = ext in LOSSLESS_EXT
    cname = type(audio).__name__.lower()
    codec = str(getattr(info, "codec", "") or "").lower()
    if ext in (".m4a", ".mp4") and ("alac" in cname or "alac" in codec):
        lossless = True
    return {"kbps": kbps, "lossless": lossless, "ext": ext.replace(".", "")}


def label(info):
    if info["lossless"]:
        return CYAN, "לוסלס - איכות מלאה", "לוסלס"
    k = info["kbps"]
    if k >= 320:  return GREEN,  "מצוין (320+)",     "מצוין"
    if k >= 256:  return GREEN,  "טוב מאוד (256)",   "256"
    if k >= 192:  return YELLOW, "בינוני",           "בינוני"
    if k > 0:     return RED,    "נמוך",             "נמוך"
    return GRAY, "לא ידוע", "לא ידוע"


def scan(folder):
    out = []
    for root, _, names in os.walk(folder):
        for n in names:
            if os.path.splitext(n)[1].lower() in AUDIO_EXT:
                out.append(os.path.join(root, n))
    return out


def run(args):
    files, base_dir = [], None
    for a in args:
        if os.path.isfile(a):
            files.append(a)
        elif os.path.isdir(a):
            files += scan(a)
            if base_dir is None:
                base_dir = a
    files = sorted(set(files))

    if not files:
        print(H("לא נמצאו קבצי שמע."))
        print(H("גרור תיקייה עם שירים על הקובץ הזה."))
        return

    print()
    print(BOLD + H(f"בודק {len(files)} קבצים...") + RESET)
    print("=" * 72)

    counts = {"מצוין": 0, "256": 0, "בינוני": 0, "נמוך": 0, "לוסלס": 0, "לא ידוע": 0}
    rows = []
    for p in files:
        name = os.path.basename(p)
        info = analyze(p)
        if not info:
            print(GRAY + H(f"  ?           לא נקרא            {name}") + RESET)
            rows.append([name, "", 0, "לא נקרא", os.path.dirname(p)])
            counts["לא ידוע"] += 1
            continue
        color, lab, key = label(info)
        counts[key] += 1
        br_txt = f"{info['kbps']} kbps" if info["kbps"] else "-"
        line = f"  {br_txt:<10}  {lab:<18}  {name}"
        print(color + H(line) + RESET)
        rows.append([name, info["ext"], info["kbps"], lab, os.path.dirname(p)])

    print("=" * 72)
    print(BOLD + H("סיכום לפי איכות:") + RESET)
    order = [("לוסלס", CYAN), ("מצוין", GREEN), ("256", GREEN),
             ("בינוני", YELLOW), ("נמוך", RED), ("לא ידוע", GRAY)]
    labels = {"לוסלס": "לוסלס (איכות מלאה)", "מצוין": "320+ (מצוין)",
              "256": "256 (טוב מאוד)", "בינוני": "192-255 (בינוני)",
              "נמוך": "מתחת ל-192 (נמוך)", "לא ידוע": "לא ידוע"}
    for key, col in order:
        if counts[key]:
            print(col + H(f"   {counts[key]:>4}  -  {labels[key]}") + RESET)

    # דוח לאקסל
    try:
        report = os.path.join(base_dir or os.path.dirname(files[0]), "דוח_איכות.csv")
        rows_sorted = sorted(rows, key=lambda r: (r[2] if isinstance(r[2], int) else 0))
        with open(report, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["שם קובץ", "פורמט", "bitrate (kbps)", "איכות", "תיקייה"])
            w.writerows(rows_sorted)
        print()
        print(BOLD + H("נשמר דוח מלא (אפשר לפתוח באקסל):") + RESET)
        print("   " + report)
    except Exception as e:
        print(GRAY + H(f"לא הצלחתי לשמור דוח: {e}") + RESET)


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as e:
        print(H(f"שגיאה: {e}"))
