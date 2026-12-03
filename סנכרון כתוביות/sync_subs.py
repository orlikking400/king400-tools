# -*- coding: utf-8 -*-
"""
מסנכרן כתוביות לפי הקול של הסרט - אוטומטית
----------------------------------------------
גוררים על sync-drop.bat: סרט, קובץ כתוביות, שניהם, או תיקייה שלמה.
הכלי מאזין לדיבור בסרט, משווה לזמנים של הכתוביות, ומוצא בכמה להזיז
(וגם אם צריך למתוח - למשל כתוביות של גרסה ב-25 פריימים לסרט ב-23.976).
אם הכתוביות כבר מסונכרנות - לא נוגע בהן.
הקובץ המקורי נשמר בצד בשם xxx.orig.srt (אפשר להחזיר).
"""
import os, re, sys, subprocess, shutil

def ensure(mod, pkg):
    try:
        __import__(mod)
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
ensure("numpy", "numpy")
import numpy as np

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    ensure("bidi", "python-bidi")
    from bidi.algorithm import get_display
    _p = print
    def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
except Exception:
    pass

VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".ts")
HZ = 100                       # 10ms לכל נקודה
MAX_SHIFT = 180                # עד 3 דקות הזזה
SCALES = [1.0, 25 / 23.976, 23.976 / 25, 24 / 23.976, 23.976 / 24, 25 / 24, 24 / 25]

# ---------- כתוביות ----------
def read_srt(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1255"):
        try:
            text = raw.decode(enc); break
        except UnicodeDecodeError:
            pass
    else:
        text = raw.decode("utf-8", "replace")
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        lines = block.split("\n")
        for i, l in enumerate(lines):
            m = re.match(r"\s*(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", l)
            if m:
                g = [int(x) for x in m.groups()]
                a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                cues.append([a, b, "\n".join(lines[i + 1:]).strip()])
                break
    return cues

def fmt(x):
    ms = int(round(max(0, x) * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

def write_srt(path, cues):
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        for i, (a, b, t) in enumerate(cues, 1):
            f.write(f"{i}\n{fmt(a)} --> {fmt(b)}\n{t}\n\n")

# ---------- זמן תצוגה ----------
MIN_SHOW = 2.0        # זמן תצוגה מינימלי (שניות) - גם בדיאלוג מהיר
LINGER = 6.0          # זמן תצוגה רצוי אחרי הדיבור, אם יש מקום עד הכתובית הבאה
def _need(t):
    chars = len(re.sub(r"<[^>]+>|\{[^}]+\}|\s", "", t))
    return min(11.0, max(MIN_SHOW, chars / 9 + 1.0))     # זמן קריאה לפי אורך הטקסט

GAP = 0.08

def extend_display(cues):
    """מאריך את זמן התצוגה בלי לזוז מהסנכרון:
    תחילת כל כתובית נשארת בדיוק כמו שהיא (על הדיבור), ורק הסוף מוארך -
    עד הכתובית הבאה. ככה אין הצטברות ואין התרחקות מהדיבור."""
    out, changed = [], 0
    n = len(cues)
    for i, (a, b, t) in enumerate(cues):
        want_end = max(b + LINGER, a + _need(t))         # רוצים הרבה זמן על המסך
        if i + 1 < n:
            want_end = min(want_end, cues[i + 1][0] - GAP)   # אבל אף פעם לא לדרוך על הבאה
        end = max(want_end, b, a + 0.3)
        if abs(end - b) > 0.01:
            changed += 1
        out.append([a, end, t])                          # a לא זז - הסנכרון נשמר
    return out, changed

# ---------- קול ----------
def duration(video):
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", video], capture_output=True, text=True).stdout
        return float(out.strip())
    except Exception:
        return 0.0

def bar(pct, label):
    pct = max(0, min(100, pct))
    full = int(pct / 4)
    line = f"[{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%"
    sys.stdout.write("\r   " + line + "  " + (get_display(label) if 'get_display' in globals() else label) + "   ")
    sys.stdout.flush()

def speech_signal(video):
    """מוציא את הקול, מסנן לתדרי דיבור ומחזיר 1 איפה שכנראה מדברים (כל 10ms)"""
    import threading
    total = duration(video)
    cmd = ["ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:2", "-i", video, "-map", "0:a:0",
           "-vn", "-sn", "-dn", "-ac", "1", "-ar", "8000",
           "-af", "highpass=f=250,lowpass=f=3400", "-f", "s16le", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    chunks = []
    def reader():
        while True:
            b = proc.stdout.read(1 << 20)
            if not b:
                break
            chunks.append(b)
    th = threading.Thread(target=reader, daemon=True); th.start()
    for line in iter(proc.stderr.readline, b""):
        m = re.match(rb"out_time_(?:ms|us)=(\d+)", line)
        if m and total:
            bar(int(m.group(1)) / 1e6 / total * 100, "שלב 1 מתוך 2: מאזין לקול של הסרט")
    proc.wait(); th.join()
    if total:
        bar(100, "שלב 1 מתוך 2: מאזין לקול של הסרט")
    print()
    raw = b"".join(chunks)
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if a.size < 8000:
        return None
    n = 8000 // HZ
    a = a[: a.size // n * n].reshape(-1, n)
    db = 10 * np.log10((a ** 2).mean(axis=1) + 1e-6)
    # סף: יחסי לרעש הרקע של הסרט (שקט עד רועש)
    lo, hi = np.percentile(db, 20), np.percentile(db, 97)
    v = (db > lo + 0.45 * (hi - lo)).astype(np.float32)
    # להחליק: לסגור חורים קטנים בין מילים
    k = np.ones(15, dtype=np.float32)
    v = (np.convolve(v, k, "same") >= 4).astype(np.float32)
    return v

def subs_signal(cues, length, scale=1.0):
    s = np.zeros(length, dtype=np.float32)
    for a, b, _ in cues:
        i, j = int(a * scale * HZ), int(b * scale * HZ)
        if i < length:
            s[max(0, i):min(length, j)] = 1
    return s

def best_offset(v, s):
    """מתאם (FFT) - מחזיר (הזזה בשניות, ציון)"""
    n = 1
    while n < len(v) + len(s):
        n *= 2
    x, y = v - v.mean(), s - s.mean()
    c = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
    lim = MAX_SHIFT * HZ
    cand = np.concatenate([c[: lim + 1], c[-lim:]])
    lags = np.concatenate([np.arange(0, lim + 1), np.arange(-lim, 0)])
    k = int(np.argmax(cand))
    return lags[k] / HZ, float(cand[k])

def overlap(v, s):
    """כמה מזמן הכתוביות נופל על דיבור (0-100%)"""
    m = min(len(v), len(s))
    return 100 * float((v[:m] * s[:m]).sum()) / max(1.0, float(s[:m].sum()))

# ---------- סנכרון ----------
def _save_subs(video, srt, new, dest):
    if dest:
        m = re.search(r"(?i)[ ._-]s(\d{1,2})[ ._-]?e\d{1,3}", " " + os.path.basename(video))
        folder = f"עונה {int(m.group(1))}" if m else "סרטים"
        sub = os.path.join(dest, folder)
        os.makedirs(sub, exist_ok=True)
        write_srt(os.path.join(sub, os.path.basename(srt)), new)
    else:
        orig = os.path.splitext(srt)[0] + ".orig.srt"
        if not os.path.exists(orig):
            shutil.copy2(srt, orig)
        write_srt(srt, new)

def sync(video, srt, dest=None, nosync=False, shift=None):
    print(f"\n▶ {os.path.basename(video)}")
    mins = duration(video) / 60
    if mins:
        print(f"   אורך הסרט: {mins:.0f} דקות. בקובץ גדול (4K) שלב 1 יכול לקחת כמה דקות.")
    cues = read_srt(srt)
    if not cues:
        print("   אין כתוביות בקובץ."); return
    if shift is not None:
        new = [[max(0, a + shift), max(0.05, b + shift), t] for a, b, t in cues if b + shift > 0]
        new, _ = extend_display(new)
        _save_subs(video, srt, new, dest)
        word = "הוקדמו" if shift < 0 else "אוחרו"
        print(f"   ✓ הכתוביות {word} ב-{abs(shift):.2f} שניות")
        return
    if nosync:
        new = [[max(0, a), max(0.05, b), t] for a, b, t in cues if b > 0]
        new, longer = extend_display(new)
        if not longer:
            print("   אין מה להאריך."); return
        _save_subs(video, srt, new, dest)
        print(f"   ✓ {longer} כתוביות הוארכו על המסך (בלי לגעת בסנכרון)")
        return
    v = speech_signal(video)
    if v is None:
        print("   לא הצלחתי לקרוא את הקול מהסרט (צריך ffmpeg)."); return
    L = max(len(v), int(cues[-1][1] * 1.1 * HZ) + 1)
    vv = np.zeros(L, dtype=np.float32); vv[:len(v)] = v

    before = overlap(vv, subs_signal(cues, L))
    best = None
    for i, sc in enumerate(SCALES):
        bar(i / len(SCALES) * 100, "שלב 2 מתוך 2: מחפש את הסנכרון הנכון")
        off, score = best_offset(vv, subs_signal(cues, L, sc))
        if best is None or score > best[2] * 1.02:   # מעדיפים בלי מתיחה אם זה כמעט שווה
            best = (sc, off, score)
    bar(100, "שלב 2 מתוך 2: מחפש את הסנכרון הנכון"); print()
    sc, off, _ = best
    new = [[a * sc + off, b * sc + off, t] for a, b, t in cues]
    after = overlap(vv, subs_signal(new, L))

    print(f"   התאמה לדיבור לפני: {before:.0f}%   אחרי: {after:.0f}%")
    synced = False
    if abs(off) < 0.15 and sc == 1.0:
        print("   ✓ הכתוביות כבר מסונכרנות.")
        new = cues
    elif after < before + 3:
        print("   לא נמצא סנכרון טוב יותר - הזמנים נשארו כמו שהם.")
        print("   (ייתכן שהכתוביות שייכות לגרסה אחרת עם קטעים חתוכים)")
        new = cues
    else:
        synced = True
    new = [[max(0, a), max(0.05, b), t] for a, b, t in new if b > 0]
    new, longer = extend_display(new)
    if not synced and not longer:
        return
    _save_subs(video, srt, new, dest)
    if synced:
        stretch = "" if sc == 1.0 else f", מתיחה x{sc:.4f}"
        side = "מוקדם יותר" if off < 0 else "מאוחר יותר"
        print(f"   ✓ סונכרן: הוזז {abs(off):.2f} שניות {side}{stretch}")
    if longer:
        print(f"   ✓ {longer} כתוביות הוארכו קצת כדי שלא ייעלמו מהר מדי")
    if dest:
        print(f"   ✓ נשמר ב: {out}")
    else:
        print(f"   המקור נשמר ב: {os.path.basename(orig)}")

# ---------- קבצים ----------
def find_pairs(paths):
    vids, srts = [], []
    for p in paths:
        p = p.strip().strip('"')
        if os.path.isdir(p):
            for root, _, fs in os.walk(p):
                for f in fs:
                    full = os.path.join(root, f)
                    if f.lower().endswith(VIDEO): vids.append(full)
                    elif f.lower().endswith(".srt") and not f.lower().endswith(".orig.srt"): srts.append(full)
        elif p.lower().endswith(VIDEO): vids.append(p)
        elif p.lower().endswith(".srt"): srts.append(p)
    pairs = []
    for v in vids:
        b = os.path.splitext(v)[0]
        cand = [s for s in srts if s.startswith(b)] or \
               [b + e for e in (".srt", ".he.srt", ".heb.srt") if os.path.exists(b + e)]
        if not cand and len(vids) == 1 and len(srts) == 1:
            cand = srts                                  # גררו סרט + כתוביות עם שמות שונים
        if cand:
            pairs.append((v, cand[0]))
        else:
            print(f"אין כתוביות ליד: {os.path.basename(v)}")
    for s in srts:                                       # גררו רק כתוביות - מחפשים את הסרט
        if any(s == p[1] for p in pairs):
            continue
        d, b = os.path.dirname(s), os.path.basename(s).split(".")[0]
        vs = [os.path.join(d, f) for f in os.listdir(d or ".") if f.lower().endswith(VIDEO)]
        m = [x for x in vs if os.path.splitext(s)[0].startswith(os.path.splitext(x)[0])] or (vs if len(vs) == 1 else [])
        if m:
            pairs.append((m[0], s))
        else:
            print(f"לא מצאתי את הסרט של: {os.path.basename(s)}")
    return pairs

if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        print("צריך ffmpeg. התקנה: winget install ffmpeg"); input(); sys.exit()
    args = sys.argv[1:]
    inplace = "--inplace" in args                 # מצב: לשמור ליד כל סרט, בלי לשאול
    nosync = "--nosync" in args                   # מצב: רק להאריך זמן, בלי לסנכרן
    manual = "--shift" in args                     # מצב: הזזה ידנית לפי מספר שניות
    args = [a for a in args if a not in ("--inplace", "--nosync", "--shift")]
    if not args:
        line = input("גרור לכאן סרט / כתוביות / תיקייה ולחץ Enter: ").strip()
        args = re.findall(r'"[^"]+"', line) or ([line] if line else [])
    pairs = find_pairs(args)
    dest = None
    shift = None
    if manual:
        print("\nהכתוביות מאחרות או מקדימות?")
        print("  אם הן מופיעות אחרי שמדברים - כמה שניות הן מאחרות? (אני אקדים אותן)")
        print("  דוגמה: 2  (מאחרות ב-2 שניות)   |   -2  (מקדימות ב-2 שניות)")
        try:
            val = float(input("  מספר שניות: ").strip().replace(",", "."))
        except ValueError:
            print("  לא הבנתי מספר."); input(); sys.exit()
        shift = -val                               # מאחרות -> מקדימים (מחסירים זמן)
        inplace = True
    if nosync:
        inplace = True
    if pairs and inplace:
        print("\nשומר את הכתוביות המסונכרנות ליד כל סרט (המקור נשמר בשם .orig.srt).")
    elif pairs:
        print("\nאיפה לשמור את הכתוביות המסונכרנות?")
        print("  Enter = ליד כל סרט (המקור נשמר בשם .orig.srt)")
        print("  או גרור/הדבק כאן תיקייה - והכול יישמר שם, תיקייה נפרדת לכל סרט")
        ans = input("  > ").strip().strip('"')
        if ans:
            if not os.path.isdir(ans):
                try: os.makedirs(ans, exist_ok=True)
                except Exception: pass
            if os.path.isdir(ans):
                dest = ans
                print(f"  ✓ יישמר בתוך: {dest}")
            else:
                print("  התיקייה לא נמצאה - אשמור ליד כל סרט.")
    for v, s in pairs:
        try:
            sync(v, s, dest, nosync, shift)
        except Exception as e:
            print(f"   שגיאה: {e}")
    input("\nסיום. לחץ Enter לסגירה")
