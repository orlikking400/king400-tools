# -*- coding: utf-8 -*-
"""מנקה כתוביות לפני עריכה.
סורק תיקייה, ולכל סרט/פרק משאיר רק את הכתובית האחרונה (הכי חדשה = המסונכרנת),
ומוחק את הישנות/גיבויים לסל המיחזור. עם תצוגה מקדימה ואישור."""
import os, sys, time

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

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

ensure("bidi", "python-bidi")
ensure("send2trash", "Send2Trash")

try:
    from bidi.algorithm import get_display
    def H(s): return get_display(str(s))
except Exception:
    def H(s): return str(s)

try:
    from send2trash import send2trash
    HAVE_TRASH = True
except Exception:
    HAVE_TRASH = False

GREEN = "\033[92m"; YELLOW = "\033[93m"; RED = "\033[91m"
CYAN = "\033[96m"; GRAY = "\033[90m"; BOLD = "\033[1m"; RESET = "\033[0m"

SUB_EXT = ".srt"
# טוקנים של שפה (נשמור כתובית אחרונה בנפרד לכל שפה)
LANG = {"he", "heb", "iw", "hebrew", "en", "eng", "english", "ar", "ara",
        "arabic", "ru", "rus", "fr", "fre", "fra", "es", "spa", "de", "ger",
        "tr", "tur", "forced", "sdh"}
# טוקנים שהם לא חלק מהשם (גיבוי/סנכרון) - מורידים אותם כדי לקבץ יחד
STRIP = {"orig", "original", "sync", "synced", "backup", "bak", "old",
         "new", "final", "copy", "fixed"}


def split_sub(filename):
    """מחזיר (בסיס, שפה) לקיבוץ."""
    name = filename[:-len(SUB_EXT)] if filename.lower().endswith(SUB_EXT) else filename
    tokens = name.split(".")
    lang = ""
    # מקלפים מהסוף טוקנים של גיבוי/שפה
    while len(tokens) > 1:
        t = tokens[-1].lower()
        if t in STRIP:
            tokens.pop()
        elif t in LANG and lang == "":
            lang = t
            tokens.pop()
        else:
            break
    base = ".".join(tokens).lower()
    return base, lang


def scan(folder):
    subs = []
    for root, _, names in os.walk(folder):
        for n in names:
            if n.lower().endswith(SUB_EXT):
                p = os.path.join(root, n)
                try:
                    mt = os.path.getmtime(p)
                except Exception:
                    mt = 0
                subs.append((p, mt))
    return subs


def fmt_date(mt):
    try:
        return time.strftime("%d/%m/%Y %H:%M", time.localtime(mt))
    except Exception:
        return "?"


def run(args):
    folders = [a for a in args if os.path.isdir(a)]
    if not folders:
        print(H("גרור תיקייה עם סרטים/כתוביות על הקובץ."))
        return

    groups = {}  # (dir, base, lang) -> list[(path, mtime)]
    for folder in folders:
        for p, mt in scan(folder):
            d = os.path.dirname(p)
            base, lang = split_sub(os.path.basename(p))
            groups.setdefault((d, base, lang), []).append((p, mt))

    to_delete = []
    kept = []
    for key, files in groups.items():
        files.sort(key=lambda x: x[1], reverse=True)  # חדש -> ישן
        kept.append(files[0])
        to_delete.extend(files[1:])

    if not to_delete:
        print(GREEN + H("הכל נקי! לכל כתובית יש רק גרסה אחת, אין מה למחוק.") + RESET)
        return

    print()
    print(BOLD + H("תצוגה מקדימה - מה יישמר ומה יימחק:") + RESET)
    print("=" * 70)
    # הצגה מקובצת
    shown = {}
    for key, files in groups.items():
        if len(files) < 2:
            continue
        files_sorted = sorted(files, key=lambda x: x[1], reverse=True)
        print(CYAN + H(f"קבוצה: {os.path.basename(files_sorted[0][0])}") + RESET)
        for i, (p, mt) in enumerate(files_sorted):
            if i == 0:
                print(GREEN + H(f"   ✓ נשמר (אחרון): {os.path.basename(p)}  [{fmt_date(mt)}]") + RESET)
            else:
                print(RED + H(f"   ✗ נמחק:          {os.path.basename(p)}  [{fmt_date(mt)}]") + RESET)
        print()

    print("=" * 70)
    print(BOLD + H(f"סה\"כ יימחקו {len(to_delete)} כתוביות ישנות, יישארו {len(kept)}.") + RESET)
    dest = "סל המיחזור" if HAVE_TRASH else "תיקייה בשם '_כתוביות ישנות למחיקה'"
    print(H(f"(המחיקה היא ל{dest} - לא מחיקה סופית)"))
    print()
    try:
        ans = input(H("למחוק? (Enter=כן, כל דבר אחר=ביטול): ")).strip()
    except Exception:
        ans = "x"
    if ans != "":
        print(YELLOW + H("בוטל. לא נמחק כלום.") + RESET)
        return

    deleted = 0
    for p, _ in to_delete:
        try:
            if HAVE_TRASH:
                send2trash(p)
            else:
                trash_dir = os.path.join(os.path.dirname(p), "_כתוביות ישנות למחיקה")
                os.makedirs(trash_dir, exist_ok=True)
                target = os.path.join(trash_dir, os.path.basename(p))
                if os.path.exists(target):
                    target = os.path.join(trash_dir, f"{int(time.time()*1000)}_{os.path.basename(p)}")
                os.replace(p, target)
            deleted += 1
        except Exception as e:
            print(RED + H(f"   לא נמחק: {os.path.basename(p)} ({e})") + RESET)

    print(GREEN + BOLD + H(f"נמחקו {deleted} כתוביות ישנות. נשארו רק האחרונות המסונכרנות.") + RESET)


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as e:
        print(H(f"שגיאה: {e}"))
