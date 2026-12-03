# -*- coding: utf-8 -*-
"""
מכניס כתוביות לתוך MKV + מנקה רצועות מיותרות
------------------------------------------------
גוררים על mkv-drop.bat סרט (הכתוביות ליד הסרט באותו שם יימצאו לבד),
או סרט + קובץ כתוביות, או תיקייה.
* הכתוביות בעברית נכנסות לתוך הקובץ ומופעלות אוטומטית
* מציג את כל רצועות הקול והכתוביות - ואפשר למחוק את מה שלא צריך
* בלי קידוד מחדש: מהיר, אותה איכות בדיוק
"""
import os, re, sys, json, shutil, subprocess, tempfile, time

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

VIDEO = (".mkv", ".mp4", ".avi", ".m4v", ".mov", ".ts")
KEEP_LANGS = {"heb", "he", "eng", "en", "und", ""}      # ברירת מחדל: עברית, אנגלית, לא ידוע
LANG_NAMES = {"heb": "עברית", "he": "עברית", "eng": "אנגלית", "en": "אנגלית", "rus": "רוסית", "ara": "ערבית",
              "fre": "צרפתית", "fra": "צרפתית", "spa": "ספרדית", "ger": "גרמנית", "deu": "גרמנית", "ita": "איטלקית",
              "jpn": "יפנית", "kor": "קוריאנית", "chi": "סינית", "zho": "סינית", "por": "פורטוגזית", "und": "לא ידוע"}

def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    return json.loads(out or "{}")

def lang(s):
    return ((s.get("tags") or {}).get("language") or "").lower()

def describe(s):
    l = lang(s)
    name = LANG_NAMES.get(l, l or "לא ידוע")
    title = (s.get("tags") or {}).get("title") or ""
    extra = []
    if s.get("codec_type") == "audio":
        ch = s.get("channels"); extra.append({1: "מונו", 2: "סטריאו", 6: "5.1", 8: "7.1"}.get(ch, f"{ch}ch"))
    if s.get("disposition", {}).get("default"): extra.append("ברירת מחדל")
    if s.get("disposition", {}).get("forced"): extra.append("forced")
    return f"{name:<8} {s.get('codec_name', '').upper():<8} {' · '.join(extra)}  {title}"

def srt_to_utf8(path):
    """ffmpeg צריך UTF-8 - ממיר עותק זמני אם הקובץ בקידוד הישן"""
    raw = open(path, "rb").read()
    try:
        raw.decode("utf-8"); return path, None
    except UnicodeDecodeError:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".srt")
        tmp.write(raw.decode("cp1255", "replace").encode("utf-8")); tmp.close()
        return tmp.name, tmp.name

def parse_choice(text, n):
    nums = set()
    for part in re.split(r"[,\s]+", text.strip()):
        if re.fullmatch(r"\d+-\d+", part):
            a, b = map(int, part.split("-")); nums |= set(range(a, b + 1))
        elif part.isdigit():
            nums.add(int(part))
    return {x for x in nums if 1 <= x <= n}

def process(video, srt):
    info = probe(video)
    streams = info.get("streams", [])
    dur = float(info.get("format", {}).get("duration") or 0)
    aud = [s for s in streams if s.get("codec_type") == "audio"]
    sub = [s for s in streams if s.get("codec_type") == "subtitle"]
    rows = [("קול", s) for s in aud] + [("כתוביות", s) for s in sub]

    print(f"\n▶ {os.path.basename(video)}")
    if srt:
        print(f"   כתוביות להכנסה: {os.path.basename(srt)}")
    print("\n   הרצועות בקובץ (✓ = נשמרת):")
    keep = []
    first_audio = aud[0] if aud else None
    for i, (kind, s) in enumerate(rows, 1):
        k = lang(s) in KEEP_LANGS or s is first_audio            # הקול המקורי תמיד נשמר
        if kind == "כתוביות" and srt and lang(s) in ("heb", "he"):
            k = False                                            # מחליפים את העברית הישנה בחדשה
        keep.append(k)
        print(f"   {i:>2}. {'✓' if k else '✗'} {kind:<7} {describe(s)}")
    print("\n   Enter = להשאיר כמו שמסומן")
    print("   או לכתוב מספרים להחליף סימון (למשל: 3 5 או 4-7)")
    ans = input("   > ").strip()
    for x in parse_choice(ans, len(rows)):
        keep[x - 1] = not keep[x - 1]
    if not any(k for (kind, s), k in zip(rows, keep) if kind == "קול") and aud:
        print("   אי אפשר למחוק את כל הקול - משאיר את הראשון."); keep[0] = True

    srt_in, tmp = (srt_to_utf8(srt) if srt else (None, None))
    out = os.path.splitext(video)[0] + ".new.mkv"
    cmd = ["ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", video]
    if srt_in:
        cmd += ["-i", srt_in]
    cmd += ["-map", "0:v"]
    kept_subs = 0
    for (kind, s), k in zip(rows, keep):
        if k:
            cmd += ["-map", f"0:{s['index']}"]
            if kind == "כתוביות": kept_subs += 1
    if srt_in:
        cmd += ["-map", "1:0"]
    cmd += ["-map_chapters", "0", "-c", "copy", "-disposition:v:0", "default"]
    # רק הכתוביות העבריות החדשות ברירת מחדל
    n_sub = kept_subs + (1 if srt_in else 0)
    for j in range(n_sub):
        cmd += [f"-disposition:s:{j}", "0"]
    if srt_in:
        j = n_sub - 1
        cmd += ["-c:s:%d" % j, "srt", f"-metadata:s:s:{j}", "language=heb", f"-metadata:s:s:{j}", "title=עברית",
                f"-disposition:s:{j}", "default"]
    cmd += [out]

    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        m = re.match(r"out_time_(?:ms|us)=(\d+)", line)
        if m and dur:
            pct = min(99.9, int(m.group(1)) / 1e6 / dur * 100); full = int(pct / 4)
            sys.stdout.write(f"\r   [{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%"); sys.stdout.flush()
    err = p.stderr.read(); p.wait()
    if tmp:
        os.remove(tmp)
    if p.returncode != 0 or not os.path.exists(out):
        print("\n   ✗ נכשל: " + err.strip()[-300:])
        try: os.remove(out)
        except Exception: pass
        return
    _p(f"\r   [{'█' * 25}] 100.0%")
    a, b = os.path.getsize(video), os.path.getsize(out)
    print(f"   ✓ מוכן: {b / 1e9:.2f} GB (היה {a / 1e9:.2f} GB)")
    ans = input("   להחליף את הקובץ המקורי בחדש? (כ = כן / Enter = לשמור את שניהם): ").strip()
    if ans in ("כ", "כן", "y", "Y"):
        final = os.path.splitext(video)[0] + ".mkv"
        os.remove(video)
        os.replace(out, final)
        print(f"   ✓ הוחלף: {os.path.basename(final)}")
        if srt:
            print("   (קובץ ה-srt נשאר ליד הסרט - אפשר למחוק אותו)")
    else:
        print(f"   נשמר בנפרד: {os.path.basename(out)}")

def pairs_from(args):
    vids, srts = [], []
    for a in args:
        a = a.strip('"')
        if os.path.isdir(a):
            for root, _, fs in os.walk(a):
                for f in sorted(fs):
                    full = os.path.join(root, f)
                    if f.lower().endswith(VIDEO) and not f.lower().endswith(".new.mkv"): vids.append(full)
                    elif f.lower().endswith(".srt") and not f.lower().endswith(".orig.srt"): srts.append(full)
        elif a.lower().endswith(VIDEO): vids.append(a)
        elif a.lower().endswith(".srt"): srts.append(a)
    out = []
    for v in vids:
        b = os.path.splitext(v)[0]
        c = [s for s in srts if os.path.splitext(s)[0].startswith(b)] or \
            [b + e for e in (".srt", ".he.srt", ".heb.srt") if os.path.exists(b + e)]
        if not c and len(vids) == 1 and len(srts) == 1:
            c = srts
        out.append((v, c[0] if c else None))
    return out

if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        print("צריך ffmpeg. התקנה: winget install ffmpeg"); input(); sys.exit()
    args = sys.argv[1:]
    if not args:
        line = input("גרור לכאן סרט / תיקייה ולחץ Enter: ").strip()
        args = re.findall(r'"[^"]+"', line) or ([line] if line else [])
    for v, s in pairs_from(args):
        try:
            process(v, s)
        except Exception as e:
            print(f"   שגיאה: {e}")
    input("\nסיום. לחץ Enter לסגירה")
