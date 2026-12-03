# -*- coding: utf-8 -*-
"""ממיר הקלטות / קבצי שמע ל-MP3 איכותי (320).
תומך בכל הפורמטים: AAC, M4A, AMR, WAV, OPUS, OGG, WMA, FLAC, CAF ועוד."""
import os, sys, subprocess, shutil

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
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                        pip_name or mod], check=False)

ensure("bidi", "python-bidi")
try:
    from bidi.algorithm import get_display
    def H(s): return get_display(str(s))
except Exception:
    def H(s): return str(s)

GREEN = "\033[92m"; YELLOW = "\033[93m"; RED = "\033[91m"
CYAN = "\033[96m"; GRAY = "\033[90m"; BOLD = "\033[1m"; RESET = "\033[0m"

IN_EXT = {".m4a", ".aac", ".mp4", ".amr", ".wav", ".opus", ".ogg", ".oga",
          ".wma", ".flac", ".caf", ".aiff", ".aif", ".3gp", ".m4r", ".mka", ".wav"}


def find_ffmpeg():
    for name in ("ffmpeg", "ffmpeg.exe"):
        p = shutil.which(name)
        if p:
            return p
    for c in (r"C:\ffmpeg\bin\ffmpeg.exe",
              os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe")):
        if os.path.exists(c):
            return c
    return None


def collect(args):
    files = []
    for a in args:
        if os.path.isfile(a) and os.path.splitext(a)[1].lower() in IN_EXT:
            files.append(a)
        elif os.path.isdir(a):
            for root, _, names in os.walk(a):
                for n in names:
                    if os.path.splitext(n)[1].lower() in IN_EXT:
                        files.append(os.path.join(root, n))
    return sorted(set(files))


def convert(ffmpeg, src, out):
    # ניסיון ראשון: שמירת תגיות + עטיפה
    base = [ffmpeg, "-y", "-i", src]
    attempts = [
        base + ["-map", "0:a", "-map", "0:v?", "-c:a", "libmp3lame", "-b:a", "320k",
                "-c:v", "copy", "-id3v2_version", "3", "-map_metadata", "0", out],
        base + ["-vn", "-c:a", "libmp3lame", "-b:a", "320k",
                "-id3v2_version", "3", "-map_metadata", "0", out],
    ]
    for cmd in attempts:
        try:
            r = subprocess.run(cmd, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
            if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0:
                return True
        except Exception:
            pass
    return False


def run(args):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print(RED + H("לא נמצא ffmpeg במחשב. צריך להתקין ffmpeg כדי להמיר.") + RESET)
        input(H("לחץ Enter לסגירה..."))
        return

    files = collect(args)
    if not files:
        print(H("לא נמצאו קבצי שמע. גרור תיקייה או קבצי הקלטה על הקובץ."))
        return

    print()
    print(BOLD + H(f"ממיר {len(files)} קבצים ל-MP3 (320)...") + RESET)
    print("=" * 64)
    ok = skip = fail = 0
    for p in files:
        parent = os.path.dirname(p)
        out_dir = os.path.join(parent, "MP3")
        os.makedirs(out_dir, exist_ok=True)
        name = os.path.splitext(os.path.basename(p))[0] + ".mp3"
        out = os.path.join(out_dir, name)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            print(GRAY + H(f"  קיים כבר, מדלג: {name}") + RESET)
            skip += 1
            continue
        if convert(ffmpeg, p, out):
            print(GREEN + H(f"  הומר: {name}") + RESET)
            ok += 1
        else:
            print(RED + H(f"  נכשל: {os.path.basename(p)}") + RESET)
            fail += 1

    print("=" * 64)
    print(BOLD + GREEN + H(f"הומרו {ok} קבצים.") + RESET +
          (GRAY + H(f"  (דילוג: {skip}, נכשלו: {fail})") + RESET if (skip or fail) else ""))
    print(H("הקבצים נשמרו בתת-תיקייה בשם MP3 ליד הקבצים המקוריים."))


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as e:
        print(H(f"שגיאה: {e}"))
