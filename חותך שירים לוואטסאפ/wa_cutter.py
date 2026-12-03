# -*- coding: utf-8 -*-
"""
חותך שירים לוואטסאפ
--------------------
גוררים שיר (או כמה) על wa-drop.bat, ובוחרים:
  1 = צליל להודעות נכנסות במחשב (קטע קצר, מוגדר אוטומטית כצליל ההתראות של Windows)
  2 = קטע לשליחה בוואטסאפ / לסטטוס (עד 30 שניות, MP3)
  3 = הודעה קולית (OGG/Opus - נשמע בוואטסאפ כמו הקלטה)
את נקודת ההתחלה אפשר לכתוב (למשל 1:05), או Enter = הכלי מוצא לבד את הקטע הכי "חזק" בשיר (בדרך כלל הפזמון).
"""
import os, re, sys, time, shutil, subprocess

def ensure(mod, pkg):
    try: __import__(mod)
    except ImportError: subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
ensure("numpy", "numpy")
import numpy as np

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    ensure("bidi", "python-bidi")
    from bidi.algorithm import get_display
except Exception:
    get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

AUDIO = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".wma", ".aac", ".mp4", ".mkv", ".webm")

def duration(f):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                         capture_output=True, text=True).stdout.strip()
    try: return float(out)
    except ValueError: return 0.0

def loudest_start(f, length):
    """מוצא את הקטע באורך length עם האנרגיה הכי גבוהה (בד"כ הפזמון)"""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "1", "-ar", "4000", "-f", "s16le", "-"],
                         stdout=subprocess.PIPE).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if a.size < 4000 * (length + 1):
        return 0.0
    e = (a[: a.size // 400 * 400].reshape(-1, 400) ** 2).mean(axis=1)      # 0.1 שנייה
    w = int(length * 10)
    s = np.convolve(e, np.ones(w), "valid")
    n = len(s)
    lo, hi = int(n * 0.15), int(n * 0.85)                                   # לא מההתחלה/הסוף
    k = lo + int(np.argmax(s[lo:hi])) if hi > lo else int(np.argmax(s))
    return k / 10

def parse_time(t):
    t = t.strip()
    if not t: return None
    if ":" in t:
        m, s = t.split(":", 1)
        return int(m) * 60 + float(s)
    return float(t)

def mmss(x):
    return f"{int(x // 60)}:{int(x % 60):02}"

def cut(src, start, length, kind):
    base = os.path.splitext(src)[0]
    fade = ["-af", f"afade=t=in:d=0.3,afade=t=out:st={max(0, length - 0.6):.2f}:d=0.6"]
    if kind == "1":
        out = base + " - צליל התראה.wav"
        args = ["-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le"]
    elif kind == "3":
        out = base + " - הודעה קולית.ogg"
        args = ["-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-application", "voip"]
    else:
        out = base + " - קטע לוואטסאפ.mp3"
        args = ["-ac", "2", "-c:a", "libmp3lame", "-b:a", "192k"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", src,
           "-vn", "-map_metadata", "-1"] + fade + args + [out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:])
    return out

def set_notification_sound(wav):
    """מגדיר את הקובץ כצליל ההתראות של Windows (גם של וואטסאפ במחשב)"""
    import winreg
    dest_dir = os.path.join(os.environ["USERPROFILE"], "Music", "צלילי התראה")
    os.makedirs(dest_dir, exist_ok=True)
    if os.path.dirname(os.path.abspath(wav)).lower().endswith("media"):
        dest = wav
    else:
        dest = os.path.join(dest_dir, os.path.basename(wav))
        shutil.copy2(wav, dest)
    for ev in ("Notification.Default", "Notification.IM"):
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"AppEvents\Schemes\Apps\.Default\{ev}\.Current")
        winreg.SetValueEx(k, "", 0, winreg.REG_EXPAND_SZ, dest)
        winreg.CloseKey(k)
    k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"AppEvents\Schemes")
    winreg.SetValueEx(k, "", 0, winreg.REG_SZ, ".Current")
    winreg.CloseKey(k)
    return dest

def add_to_windows_list(src):
    """ממיר ל-WAV ומעתיק ל-C:\\Windows\\Media - כך הוא מופיע ברשימת הצלילים של Windows"""
    import ctypes, tempfile
    name = os.path.splitext(os.path.basename(src))[0] + ".wav"
    tmp = os.path.join(tempfile.gettempdir(), name)
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-t", "15", "-ac", "2", "-ar", "44100",
                        "-c:a", "pcm_s16le", tmp], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-300:])
    media = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Media")
    ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f'/c copy /y "{tmp}" "{media}\\"', None, 0)
    for _ in range(30):
        if os.path.exists(os.path.join(media, name)):
            break
        time.sleep(0.5)
    return os.path.join(media, name)

def restore_default():
    import winreg
    for ev in ("Notification.Default", "Notification.IM"):
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"AppEvents\Schemes\Apps\.Default\{ev}\.Current")
        winreg.SetValueEx(k, "", 0, winreg.REG_EXPAND_SZ, r"%SystemRoot%\media\Windows Notify System Generic.wav")
        winreg.CloseKey(k)

if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        print("צריך ffmpeg. התקנה: winget install ffmpeg"); input(); sys.exit()
    files = [a.strip('"') for a in sys.argv[1:] if a.lower().strip('"').endswith(AUDIO)]
    print("=========== חותך שירים לוואטסאפ ===========")
    if not files:
        print(" 9 - להחזיר את צליל ההתראות הרגיל של Windows")
        line = input("גרור לכאן שיר ולחץ Enter (או 9): ").strip()
        if line == "9":
            restore_default(); print("✓ הצליל הרגיל הוחזר."); input(); sys.exit()
        files = [x.strip('"') for x in (re.findall(r'"[^"]+"', line) or [line]) if x.strip('"').lower().endswith(AUDIO)]
    if not files:
        print("לא נמצא שיר."); input(); sys.exit()
    print("\nמה להכין?")
    print(" 1 - צליל להודעות נכנסות במחשב (4 שניות)")
    print(" 2 - קטע לשליחה / לסטטוס בוואטסאפ (30 שניות, MP3)")
    print(" 3 - הודעה קולית (30 שניות, נשמע כמו הקלטה)")
    print(" 4 - יש לי כבר קטע מוכן: להוסיף אותו לרשימת הצלילים של Windows ולהגדיר להודעות")
    kind = input("בחר ולחץ Enter (ברירת מחדל 2): ").strip() or "2"
    if kind == "4":
        for f in files:
            try:
                dest = add_to_windows_list(f)
                if os.path.exists(dest):
                    set_notification_sound(dest)
                    print(f"✓ {os.path.basename(dest)} נוסף לרשימת הצלילים והוגדר להודעות")
                    try:
                        import winsound; winsound.PlaySound(dest, winsound.SND_FILENAME)
                    except Exception:
                        pass
                else:
                    print("✗ לא הצלחתי להעתיק (צריך לאשר בחלון של Windows)")
            except Exception as e:
                print(f"✗ נכשל: {e}")
        input("\nסיום. לחץ Enter לסגירה"); sys.exit()
    default_len = {"1": 4, "2": 30, "3": 30}.get(kind, 30)
    l = input(f"אורך בשניות (Enter = {default_len}): ").strip()
    length = float(l) if l.replace(".", "").isdigit() else default_len
    if kind == "2": length = min(length, 30)          # מגבלת סטטוס
    for f in files:
        print(f"\n▶ {os.path.basename(f)}  ({mmss(duration(f))})")
        s = input("  מאיפה להתחיל? (למשל 1:05) / Enter = הכלי מוצא את הפזמון: ")
        try:
            start = parse_time(s)
        except ValueError:
            start = None
        if start is None:
            start = loudest_start(f, length)
            print(f"  נבחר הקטע מ-{mmss(start)} עד {mmss(start + length)}")
        try:
            out = cut(f, start, length, kind)
            print(f"  ✓ נשמר: {os.path.basename(out)}")
            if kind == "1" and os.name == "nt":
                dest = set_notification_sound(out)
                print("  ✓ הוגדר כצליל ההתראות (וואטסאפ במחשב וכל שאר ההתראות)")
                print("    כדי להחזיר את הצליל הרגיל: להריץ את הכלי בלי שיר ולבחור 9")
                if os.name == "nt":
                    try:
                        import winsound; winsound.PlaySound(dest, winsound.SND_FILENAME)
                    except Exception:
                        pass
        except Exception as e:
            print(f"  ✗ נכשל: {e}")
    input("\nסיום. לחץ Enter לסגירה")
