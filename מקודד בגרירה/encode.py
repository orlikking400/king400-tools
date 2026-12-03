# -*- coding: utf-8 -*-
"""
מקודד בגרירה
------------
גוררים סרט (או כמה, או תיקייה) על encode-drop.bat, בוחרים פרופיל - וזהו.
* כל רצועות הקול והכתוביות נשמרות (עברית, מקור וכו')
* HDR נשמר
* אם יש כרטיס מסך NVIDIA / Intel - משתמש בו (פי 5-10 יותר מהיר)
* הקובץ החדש נשמר ליד המקורי, המקור לא נמחק
"""
import os, re, sys, json, time, shutil, subprocess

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

VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".ts", ".m2ts")

PROFILES = {
    "1": dict(name="4K ל-1080p ב-H.265 (איכות גבוהה, חוסך הרבה מקום)", h=1080, codec="hevc", crf=21),
    "2": dict(name="חיסכון במקום - אותה רזולוציה ב-H.265", h=None, codec="hevc", crf=23),
    "3": dict(name="1080p ב-H.264 - עובד בכל טלוויזיה ומכשיר", h=1080, codec="h264", crf=20, aac=True),
    "4": dict(name="720p קטן לטלפון / טאבלט", h=720, codec="h264", crf=23, aac=True, stereo=True),
}

# ---------- מידע על הקובץ ----------
def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    return json.loads(out or "{}")

def is_hdr(v):
    return v.get("color_transfer") in ("smpte2084", "arib-std-b67") or v.get("color_primaries") == "bt2020"

# ---------- איזה מקודד יש במחשב ----------
def encoder_works(enc):
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=256x256:d=0.2", "-c:v", enc, "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
    except Exception:
        return False

def pick_encoder(codec):
    for hw in ("nvenc", "qsv", "amf"):
        enc = f"{codec}_{hw}"
        if encoder_works(enc):
            return enc
    return "libx265" if codec == "hevc" else "libx264"

def video_args(enc, crf, hdr, ten_bit):
    if enc.startswith("lib"):
        a = ["-c:v", enc, "-crf", str(crf), "-preset", "medium"]
        if enc == "libx265":
            a += ["-pix_fmt", "yuv420p10le" if (hdr or ten_bit) else "yuv420p"]
            if hdr:
                a += ["-x265-params", "hdr-opt=1:repeat-headers=1:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc"]
        else:
            a += ["-pix_fmt", "yuv420p"]
        return a
    if enc.endswith("nvenc"):
        a = ["-c:v", enc, "-preset", "p5", "-rc", "vbr", "-cq", str(crf + 2), "-b:v", "0"]
    elif enc.endswith("qsv"):
        a = ["-c:v", enc, "-global_quality", str(crf + 2), "-preset", "slow"]
    else:  # amf
        a = ["-c:v", enc, "-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf + 2)]
    if enc.startswith("hevc"):
        a += ["-profile:v", "main10", "-pix_fmt", "p010le"] if (hdr or ten_bit) else ["-pix_fmt", "yuv420p"]
    else:
        a += ["-pix_fmt", "yuv420p"]
    return a

# ---------- שם הקובץ החדש ----------
def out_name(src, prof, enc_codec):
    d, b = os.path.dirname(src), os.path.splitext(os.path.basename(src))[0]
    n = b
    if prof["h"]:
        n = re.sub(r"(?i)2160p|1080p|720p|4k|uhd", f"{prof['h']}p", n, count=1) if re.search(r"(?i)2160p|1080p|720p|4k", n) else n + f" {prof['h']}p"
    if prof["h"] and prof["h"] < 2160:
        n = re.sub(r"(?i)[ ._-]?(UHD)(?=[ ._-]|$)", "", n)
    tag = "x265" if enc_codec == "hevc" else "x264"
    n = re.sub(r"(?i)\b(x264|x265|h\.?264|h\.?265|hevc|avc)\b", tag, n, count=1) if re.search(r"(?i)\b(x264|x265|h\.?264|h\.?265|hevc|avc)\b", n) else n + f" {tag}"
    if n == b:
        n += " (קודד)"
    out = os.path.join(d, n + ".mkv")
    k = 2
    while os.path.exists(out):
        out = os.path.join(d, f"{n} ({k}).mkv"); k += 1
    return out

def hms(s):
    s = int(max(0, s)); return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"

def bar(pct, extra=""):
    full = int(pct / 4)
    sys.stdout.write(f"\r   [{'█' * full}{'░' * (25 - full)}] {pct:5.1f}%  {get_display(extra)}     ")
    sys.stdout.flush()

# ---------- קידוד ----------
def encode(src, prof, enc):
    info = probe(src)
    vs = [s for s in info.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1]
    if not vs:
        print("   אין וידאו בקובץ - מדלג."); return
    v = vs[0]
    dur = float(info.get("format", {}).get("duration") or 0)
    hdr = is_hdr(v)
    ten = "10" in (v.get("pix_fmt") or "")
    h = int(v.get("height") or 0)
    codec = "hevc" if prof["codec"] == "hevc" else "h264"
    if codec == "h264" and hdr:
        print("   שים לב: הסרט HDR - ב-H.264 הצבעים יוצאו קצת דהויים. עדיף פרופיל 1 או 2.")
    out = out_name(src, prof, codec)

    vf = []
    if prof["h"] and h > prof["h"]:
        vf.append(f"scale=-2:{prof['h']}:flags=lanczos")
    cmd = ["ffmpeg", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i", src,
           "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?", "-map_chapters", "0"]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += video_args(enc, prof["crf"], hdr, ten)
    if hdr:
        cmd += ["-color_primaries", "bt2020", "-color_trc", v.get("color_transfer", "smpte2084"), "-colorspace", "bt2020nc"]
    if prof.get("aac"):
        cmd += ["-c:a", "aac", "-b:a", "192k" if not prof.get("stereo") else "128k"]
        if prof.get("stereo"):
            cmd += ["-ac", "2"]
    else:
        cmd += ["-c:a", "copy"]
    cmd += ["-c:s", "copy", "-max_muxing_queue_size", "4096", out]

    before = os.path.getsize(src)
    print(f"   {h}p {'HDR ' if hdr else ''}→ {prof['h'] or h}p {codec.upper()}   מקודד: {enc}")
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        m = re.match(r"out_time_(?:ms|us)=(\d+)", line)
        if m and dur:
            done = int(m.group(1)) / 1e6
            pct = min(99.9, done / dur * 100)
            el = time.time() - t0
            eta = el / max(done, 1) * (dur - done)
            bar(pct, f"נשאר בערך {hms(eta)}")
    err = p.stderr.read()
    p.wait()
    if p.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 1000:
        print("\n   ✗ הקידוד נכשל:")
        print("   " + err.strip()[-400:])
        try: os.remove(out)
        except Exception: pass
        return
    bar(100, f"זמן: {hms(time.time() - t0)}"); _p()
    after = os.path.getsize(out)
    print(f"   ✓ נשמר: {os.path.basename(out)}")
    print(f"   גודל: {before / 1e9:.2f} GB → {after / 1e9:.2f} GB  (חסכת {100 - after / before * 100:.0f}%)")

# ---------- ראשי ----------
def collect(paths):
    out = []
    for p in paths:
        p = p.strip().strip('"')
        if os.path.isdir(p):
            for root, _, fs in os.walk(p):
                out += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(VIDEO)]
        elif p.lower().endswith(VIDEO):
            out.append(p)
    return out

if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        print("צריך ffmpeg. התקנה: winget install ffmpeg"); input(); sys.exit()
    args = sys.argv[1:]
    if not args:
        line = input("גרור לכאן סרט או תיקייה ולחץ Enter: ").strip()
        args = re.findall(r'"[^"]+"', line) or ([line] if line else [])
    files = collect(args)
    if not files:
        print("לא נמצאו סרטים."); input(); sys.exit()
    print(f"\nנמצאו {len(files)} סרטים.\n")
    print("בחר פרופיל:")
    for k, v in PROFILES.items():
        print(f"  {k} - {v['name']}")
    c = input("\nמספר ולחץ Enter (ברירת מחדל 1): ").strip() or "1"
    prof = PROFILES.get(c, PROFILES["1"])
    print("\nבודק איזה כרטיס מסך יש...")
    enc = pick_encoder("hevc" if prof["codec"] == "hevc" else "h264")
    print("   " + ({"nvenc": "NVIDIA - מהיר", "qsv": "Intel - מהיר", "amf": "AMD - מהיר"}.get(enc.split("_")[-1], "מעבד (CPU) - איטי יותר, איכות מצוינת")))
    for i, f in enumerate(files, 1):
        print(f"\n▶ ({i}/{len(files)}) {os.path.basename(f)}")
        try:
            encode(f, prof, enc)
        except Exception as e:
            print(f"   שגיאה: {e}")
    input("\nסיום. לחץ Enter לסגירה")
