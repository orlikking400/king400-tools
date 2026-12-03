#!/usr/bin/env python3
"""
burnsub.py - חילוץ כתוביות צרובות מסרט לקובץ SRT נקי.

גוררים סרט על burnsub-drop.bat, או:
    python burnsub.py movie.mkv

מה הוא עושה:
  1. סורק את תחתית המסך ומזהה כתוביות (OCR בעברית)
  2. סורק שוב, ברגישות גבוהה יותר, קטעים שבהם לא נמצאו כתוביות
  3. מנקה: פרסומות, כתוביות סיום, ג'יבריש, סימנים מיותרים, שגיאות OCR נפוצות
  4. מתקן זמנים ושומר SRT ליד הסרט

דרישות: ffmpeg, tesseract עם עברית, pip install opencv-python numpy pytesseract
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import pytesseract

if not shutil.which("tesseract"):
    for _p in [r"C:\Program Files\Tesseract-OCR\tesseract.exe",
               r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
               os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe")]:
        if os.path.exists(_p):
            pytesseract.pytesseract.tesseract_cmd = _p
            break

HEB = "\u05d0-\u05ea"

# הגדרות לסריקה רגילה ולסריקה רגישה (מעבר שני על קטעים חסרים)
NORMAL = dict(region=0.25, thresh=200, colors=("white",), ring=0.6, conf=55)
SENSITIVE = dict(region=0.38, thresh=165, colors=("white", "yellow"), ring=0.4, conf=45)


# ================= וידאו =================

def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    return int(s["width"]), int(s["height"]), float(d["format"].get("duration", 0) or 0)


def frames(path, fps, top, rh, width, start=0.0, end=None):
    vf = f"crop={width}:{rh}:0:{top},fps={fps}"
    cmd = ["ffmpeg", "-v", "error"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", path]
    if end:
        cmd += ["-t", f"{end - start:.3f}"]
    cmd += ["-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    size = width * rh * 3
    i = 0
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield start + i / fps, np.frombuffer(buf, np.uint8).reshape(rh, width, 3)
            i += 1
    finally:
        p.stdout.close()
        p.wait()


# ================= זיהוי טקסט בתמונה =================

def text_mask(bgr, thresh, color, ring_min):
    b, g, r = (bgr[..., i].astype(np.int16) for i in range(3))
    if color == "yellow":
        bright = (np.minimum(r, g) >= thresh) & (b <= 150)
    else:
        bright = np.minimum(np.minimum(r, g), b) >= thresh
    bright = bright.astype(np.uint8) * 255
    dark = (np.maximum(np.maximum(r, g), b) <= 110).astype(np.uint8) * 255
    dark_near = cv2.dilate(dark, np.ones((3, 3), np.uint8))

    n, lab, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
    if n <= 1:
        return np.zeros_like(bright)
    ring = (cv2.dilate(bright, np.ones((3, 3), np.uint8)) > 0) & (bright == 0)
    lab_d = cv2.dilate(lab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32)
    ring_lab = lab_d[ring]
    tot = np.bincount(ring_lab, minlength=n)
    drk = np.bincount(ring_lab, weights=(dark_near[ring] > 0), minlength=n)
    ratio = drk / np.maximum(tot, 1)
    h = bright.shape[0]
    areas = stats[:, cv2.CC_STAT_AREA]
    keep = (ratio >= ring_min) & (stats[:, cv2.CC_STAT_HEIGHT] < h * 0.5) & (areas >= 4)
    keep[0] = False
    if keep.sum() >= 3:
        big = areas[keep][areas[keep] >= np.percentile(areas[keep], 50)]
        keep &= areas >= np.median(big) * 0.08
    mask = (keep[lab] * 255).astype(np.uint8)

    hs = stats[:, cv2.CC_STAT_HEIGHT][keep]
    letter_h = int(np.median(hs)) if len(hs) else max(8, int(h * 0.1))
    kw = max(9, letter_h * 2)
    lines = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, kw), np.uint8))
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(lines, 8)
    ok = np.zeros(n2, bool)
    for i in range(1, n2):
        x, y, bw, bh, _a = st2[i]
        ink = int((mask[y:y + bh, x:x + bw] > 0).sum())
        ok[i] = bw >= bh * 0.8 and bh >= letter_h * 0.6 and ink >= 60   # 0.8: גם מילה קצרה כמו "כן"
    return np.where(ok[lab2], mask, 0).astype(np.uint8)


def best_mask(bgr, cfg):
    best = None
    for c in cfg["colors"]:
        m = text_mask(bgr, cfg["thresh"], c, cfg["ring"])
        if best is None or m.mean() > best.mean():
            best = m
    return best


def ocr(mask, lang, min_conf):
    best, best_conf = "", -1
    for l in lang.split("+"):
        text, conf = _ocr_one(mask, l, min_conf)
        if text and conf > best_conf:
            best, best_conf = text, conf
    return best


def _ocr_one(mask, lang, min_conf):
    img = 255 - mask
    img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    img = cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    data = pytesseract.image_to_data(img, lang=lang, config="--psm 6",
                                     output_type=pytesseract.Output.DICT)
    lines = {}
    for txt, conf, blk, par, ln in zip(data["text"], data["conf"], data["block_num"],
                                        data["par_num"], data["line_num"]):
        txt = txt.strip()
        if txt and float(conf) >= 0:
            lines.setdefault((blk, par, ln), []).append((txt, float(conf)))
    out, confs = [], []
    for words in lines.values():
        mean = float(np.mean([c for _, c in words]))
        good = [w for w, c in words if c >= 15]
        if not good or mean < min_conf:
            continue
        line = " ".join(good)
        chars = re.sub(r"\s", "", line)
        letters = re.findall(rf"[A-Za-z{HEB}]", line)
        if len(letters) >= 2 and len(letters) >= 0.6 * len(chars):
            out.append(line)
            confs.append(mean)
    return "\n".join(out), (float(np.mean(confs)) if confs else -1)


def similar(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


# ================= סריקה =================

def scan(video, w, h, dur, cfg, lang, fps, start, end, progress):
    rh = int(h * cfg["region"]) // 2 * 2
    top = h - rh
    step = 1 / fps
    cues, cur = [], None
    last_mask, last_text = None, ""

    def close():
        nonlocal cur
        if cur and cur[1] - cur[0] >= 0.4:
            if cues and similar(cues[-1][2], cur[2]) > 0.85 and cur[0] - cues[-1][1] <= 0.6:
                cues[-1] = (cues[-1][0], cur[1], max(cues[-1][2], cur[2], key=len))
            else:
                cues.append((cur[0], cur[1], cur[2]))
        cur = None

    for t, img in frames(video, fps, top, rh, w, start, end):
        progress(t)
        mask = best_mask(img, cfg)
        if mask.mean() / 255 < 0.0003:   # נמוך: גם מילה קצרה אחת נחשבת
            close()
            last_mask, last_text = None, ""
            continue
        if last_mask is not None and np.mean(cv2.absdiff(mask, last_mask)) / 255 < 0.01:
            text = last_text
        else:
            text = ocr(mask, lang, cfg["conf"])
        last_mask, last_text = mask, text
        if not text:
            close()
            continue
        if cur and similar(cur[2], text) >= 0.75:
            cur[1] = t + step
            if len(text) > len(cur[2]):
                cur[2] = text
        else:
            close()
            cur = [t, t + step, text]
    close()
    return cues


# ================= ניקוי =================

ADS = ["צפייה והורדת", "כנסו אלינו", "להוריד ולצפות", "קודד בלעדית", "תורגם ע", "סונכרן ע",
       "www", ".com", ".club", ".co.il", "באתר", "בלעדי ל", "תכנים באיכות"]

# קרדיטים ופרסומות - נמחקים בכל מקום בסרט
CREDIT_ALWAYS = re.compile(
    r"(www\.|https?:|\.com\b|\.co\.il\b|\.net\b|\.org\b|\.club\b|\.tv\b|\.me\b|\.io\b|\.info\b"
    r"|צפי[י]?ה והורדת|להוריד ולצפות|כנסו אלינו|היכנסו|הכנסו לאתר|באתר שלנו|לאתר שלנו|הצטרפו|עקבו אחרינו"
    r"|בקרו אותנו|תכנים באיכות|קודד בלעדית|בלעדי ל|צפי[י]?ה (מהנה|נעימה)|תה?נו מהצפי"
    r"|טלגרם|telegram|פייסבוק|facebook|אינסטגרם|instagram|דיסקורד|discord|וואטסאפ|whatsapp|טיקטוק|tiktok"
    r"|subtitles?\s+by|subs?\s+by|translated\s+by|synced?\s+by|ripped\s+by|encoded\s+by|opensubtitles"
    r"|addic7ed|subscene|yify|rarbg|ktuvit|wizdom|torec|subcenter|סאב\s*סנטר|screwzira|מורידים|moridim)", re.I)
# קרדיטים של תרגום/סנכרון - רק בהתחלה ובסוף הסרט (באמצע זה יכול להיות דיאלוג רגיל)
CREDIT_EDGE = re.compile(
    r"(תורגם|תרגום|תירגם|תרגמה|תרגמו|מתרגם|סונכרן|סנכרון|סינכרון|סנכרן|תוזמן|תזמון|הגהה|עריכה לשונית"
    r"|נערך ע|קודד|קידוד|הועלה ע|ריפ ע|על ידי|ע\"י|באדיבות|בהשתתפות|בימוי|במאי|מפיק|הפקה|תסריט|צילום|ליהוק|עריכה|מוזיקה"
    r"|ה?כתוביות|הסרט הוקדש)", re.I)

def is_credit(text, a, dur):
    if CREDIT_ALWAYS.search(text):
        return True
    edge = (a < 180) or (dur and a > dur * 0.85)   # 3 הדקות הראשונות או 15% האחרונים
    if not edge:
        return False
    for line in text.split("\n"):
        line = line.strip(" -")
        m = CREDIT_EDGE.search(line)
        # רק בצורה של קרדיט: "תרגום: ..." / "תורגם ע\"י ..." / שורה שמתחילה במילה
        if m and (m.start() == 0 or re.search(r":|ע\"י|על ידי", line)):
            return True
    return False

# שגיאות OCR נפוצות בעברית (ך שנקרא ר, ן שנקרא ו וכו')
WORDS = {
    "לר": "לך", "שלר": "שלך", "אותר": "אותך", "איתר": "איתך", "אליר": "אליך", "עליר": "עליך",
    "בשבילר": "בשבילך", "ממר": "ממך", "בלעדיר": "בלעדיך", "מאחוריר": "מאחוריך", "לפניר": "לפניך",
    "עצמר": "עצמך", "עצמךר": "עצמך", "איר": "איך", "אירך": "איך", "נלר": "נלך", "אלר": "אלך", "אלרך": "אלך",
    "הולר": "הולך", "תלר": "תלך", "צריר": "צריך", "צרירך": "צריך", "צריכלה": "צריכה", "ברוךר": "ברוך",
    "הדררךר": "הדרך", "דרר": "דרך", "לךר": "לך", "כךר": "כך", "אותךר": "אותך", "שלךר": "שלך",
    "נכוו": "נכון", "מביו": "מבין", "מתכווו": "מתכוון", "הרימוו": "הרימון", "כו": "כן",
    "המדדיין": "המזדיין", "המדדיינים": "המזדיינים", "מדדיין": "מזדיין", "חוא": "הוא",
    "אתחי": "אחי", "אח'י": "אחי", "אח'": "אחי", "את'": "אחי", "קא": "לא",
    "נגגמר": "נגמר", "חושביפישאתם": "חושבים שאתם",
    "שלומר": "שלומך", "נלרך": "נלך", "תלרך": "תלך", "נפגשנול": "נפגשנו?", "ברורל": "ברור?", "מזלל": "מזל?", "כד": "כדי", "הדררך": "הדרך",
}
FINAL = str.maketrans({"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"})


def fix_word(w):
    core = re.match(rf"^([\"(]*)(.*?)([.,!?:;\")…]*)$", w)
    pre, word, post = core.groups()
    if word in WORDS:
        word = WORDS[word]
    elif len(word) >= 3 and word.endswith("הי") and word not in ("מהי", "זוהי", "אלוהי", "תהי") \
            and not post.startswith("!"):
        word, post = word[:-1], "!" + post                      # "!" שנקרא כ-י: זהי -> זה!
    elif re.fullmatch(rf"[{HEB}]{{2,}}", word) and word[-1] in "כמנפצ":
        word = word[:-1] + word[-1].translate(FINAL)         # אות סופית
    return pre + word + post


def clean_line(line):
    line = line.replace("\u200e", "").replace("\u200f", "")
    line = re.sub(r"[\u0591-\u05C7]", "", line)                 # ניקוד מדומה
    line = re.sub(r"[|\[\]{}=<>_~^*#@$%&\\/]", " ", line)        # סימנים שלא מופיעים בכתוביות
    if line.count("(") != line.count(")"):
        line = line.replace("(", " ").replace(")", " ")
    line = re.sub(r"\(\s*\)", " ", line)
    line = re.sub(r"\s+", " ", line).strip()
    # פיסוק שקפץ לתחילת המשפט (בעיה מוכרת בעברית) - חוזר לסוף
    m = re.match(rf"^([?!.,:…]+)\s*(?=[{HEB}])(.*)$", line)
    if m:
        line = m.group(2).rstrip() + m.group(1)[::-1]
    # גרש שה-OCR הוסיף
    line = re.sub(rf"(?<![{HEB}])(אח'י|אח'|את')(?=[\s.,!?]|$)", "אחי", line)
    line = re.sub(rf"([{HEB}])'\1", r"\1", line)                         # בעצמי'י
    line = re.sub(rf"(?<=[{HEB}])ות'(?=[\s.,!?]|$)", "ות!", line)          # מהחלונות' -> מהחלונות!
    line = re.sub(rf"(?<=[{HEB}][{HEB}])([תמד])'(?=[\s.,!?]|$)", r"\1י", line)  # הבנת' -> הבנתי
    line = re.sub(rf"(?<=[{HEB}][{HEB}])'$", "!", line)                    # קדימה' -> קדימה!
    line = re.sub(rf"(?<=[{HEB}][{HEB}])'(?=[\s.,!?])", "", line)
    line = re.sub(rf"([ךםןףץ])[ורי](?=[\s.,!?]|$)", r"\1", line)          # עדייןו -> עדיין
    # פיסוק
    line = re.sub(r"\s+([.,!?:])", r"\1", line)                            # רווח לפני פיסוק
    line = re.sub(r"([!?])(?=[^\s!?.\"'])", r"\1 ", line)                  # כן!ואני -> כן! ואני
    line = re.sub(r",\s*\.|\.\s*,", ",", line)                              # ",." -> ","
    line = re.sub(r"\.\s\.(\s\.)?", "...", line)                            # ". ." -> "..."
    line = re.sub(r"(?<!\.)\.\.(?!\.)", "...", line)                         # ".." -> "..."
    line = re.sub(r"\?\s*ל\??(?=\s|$)", "?", line)                          # ?ל -> ?
    line = re.sub(r'^"\s+', '"', line)
    line = re.sub(r'\s+"$', '"', line)
    line = re.sub(r'\s+"(?=[\s.,!?]|$)', '"', line)
    if line.count('"') == 1:
        line = line.replace('"', "")
    line = re.sub(rf"(?:(?<=\s)|^)([הלבמוכש])(\d)", r"\1-\2", line)    # ה152 -> ה-152
    words = []
    for i, w in enumerate(line.split()):
        last = i == len(line.split()) - 1
        # "?" שנקרא כ-ל בסוף המשפט: חשופיםל -> חשופים?
        if last and len(w) >= 3 and w.endswith("ל") and (w[-2] in "ךםןףץ" or w[:-1] in WORDS):
            w = w[:-1] + "?"
        words.append(fix_word(w))
    # מילה בודדת של אות אחת בסוף/תחילת שורה = בדרך כלל רעש
    while len(words) > 1 and re.fullmatch(rf"[{HEB}A-Za-z0-9]", words[-1]):
        words.pop()
    while len(words) > 1 and re.fullmatch(rf"[{HEB}A-Za-z0-9]", words[0]):
        words.pop(0)
    line = " ".join(words).strip(" ")
    return line.strip()


def line_ok(line, lang):
    letters = re.findall(rf"[A-Za-z{HEB}]", line)
    if len(letters) < 2:
        return False
    if "eng" not in lang:
        heb = len(re.findall(rf"[{HEB}]", line))
        if heb < 0.7 * len(letters):                               # אנגלית = כתוביות סיום
            return False
    junk = len(re.findall(rf"[^\s{HEB}A-Za-z0-9.,!?'\"\-…:()]", line))
    if junk > 2:
        return False
    if re.search(r"(^|[\s\"'(\-])[ךםןףץ]", line):
        return False                                               # מילה שמתחילה באות סופית = רעש
    for w in line.split():
        w = w.strip(".,!?\"'")
        if re.search(r"\d", w) and re.search(rf"[{HEB}]", w) and not re.fullmatch(rf"[הלבמוכש]-?\d+", w):
            return False                                           # ספרות בתוך מילים = ג'יבריש
    heb_letters = re.findall(rf"[{HEB}]", line)
    rare = sum(1 for c in heb_letters if c in "סטץףצקג")
    if len(heb_letters) >= 8 and rare / len(heb_letters) > 0.55:
        return False                                               # אותיות נדירות מדי = ג'יבריש
    # ג'יבריש: הרבה מילים של אות אחת או שתיים
    ws = line.split()
    short = sum(1 for w in ws if len(re.sub(r"\W", "", w)) <= 1)
    return not (len(ws) >= 3 and short / len(ws) > 0.5)


def clean(cues, dur, lang):
    out = []
    ad_end_cut = None
    for a, b, text in cues:
        if any(k in text for k in ADS) or is_credit(text, a, dur):
            if dur and a > dur * 0.85:
                ad_end_cut = a                   # קרדיט/פרסומת בסוף = מכאן כתוביות הסיום
            continue
        lines = [clean_line(l) for l in text.split("\n")]
        lines = [l for l in lines if l and line_ok(l, lang)]
        # שורה שכבר הופיעה בכתובית הקודמת (כפילות שה-OCR תפס במעבר בין כתוביות)
        if out:
            prev = out[-1][2].split("\n")
            if len(lines) > 1:
                lines = [l for l in lines if not any(similar(l, p) > 0.85 for p in prev)] or lines
        if not lines:
            continue
        text = "\n".join(lines)
        if out and similar(out[-1][2], text) > 0.85 and a - out[-1][1] <= 1.0:
            out[-1] = (out[-1][0], b, max(out[-1][2], text, key=len))
            continue
        out.append((a, b, text))
    if ad_end_cut is not None:
        out = [c for c in out if c[0] < ad_end_cut]
    # שורה שחוזרת בכתובית הבאה (הכתובית הבאה כבר התחילה להופיע)
    for i in range(len(out) - 1):
        a, b, t = out[i]
        ls = t.split("\n")
        nxt = out[i + 1][2].split("\n")
        if len(ls) > 1:
            keep = [l for l in ls if not any(similar(l, n) > 0.85 for n in nxt)]
            if keep:
                out[i] = (a, b, "\n".join(keep))
    return out


def fix_timing(cues, step, offset):
    """הכתובית מזוהה עד step אחרי שהופיעה - מקדימים בחצי צעד, ומונעים חפיפות."""
    res = []
    for i, (a, b, t) in enumerate(cues):
        a = max(0.0, a - step / 2 + offset)
        b = max(a + 0.5, b - step / 2 + offset)
        if res and a < res[-1][1]:
            res[-1] = (res[-1][0], max(res[-1][0] + 0.3, a - 0.02), res[-1][2])
        res.append((a, b, t))
    # השהיה קטנה בסוף + מספיק זמן לקרוא, בלי לעלות על הכתובית הבאה
    out = []
    for i, (a, b, t) in enumerate(res):
        chars = len(re.sub(r"\s", "", t))
        nb = max(b + 0.4, a + min(6.0, max(1.2, chars / 15 + 0.5)))
        if i + 1 < len(res):
            nb = min(nb, res[i + 1][0] - 0.08)
        out.append((a, max(b, nb), t))
    return out


# ================= SRT =================

def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        for i, (a, b, txt) in enumerate(cues, 1):
            f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")


# ================= ראשי =================

def run(args):
    w, h, dur = probe(args.video)
    t0 = time.time()
    total = (args.end or dur) - (args.start or 0)

    def progress_for(label, done_before, part):
        state = {"last": 0}

        def p(t):
            now = time.time()
            if now - state["last"] < 1:
                return
            state["last"] = now
            pct = min(100, 100 * (done_before + (t - part[0])) / max(total * 2, 1))
            print(f"\r  {label}  {pct:5.1f}%   ({now - t0:.0f}s)   ", end="", flush=True)
        return p

    print("Pass 1/2: scanning subtitles...")
    s0 = args.start or 0.0
    e0 = args.end or dur or None
    cues = scan(args.video, w, h, dur, NORMAL, args.lang, args.fps, s0, e0,
                progress_for("pass 1", 0, (s0, e0)))
    print()

    # מעבר 2: קטעים ארוכים בלי כתוביות נסרקים שוב ברגישות גבוהה
    gaps, prev = [], s0
    for a, b, _ in cues + [((e0 or prev), None, None)]:
        if a - prev >= 1.2:          # גם רווחים קצרים: שורה שהמעבר הראשון פספס יכולה להיות שם
            gaps.append((prev + 0.1, a - 0.1))
        prev = b if b is not None else prev
    gap_total = sum(g[1] - g[0] for g in gaps)
    print(f"Pass 2/2: rescanning {len(gaps)} empty stretches ({gap_total / 60:.0f} min)...")
    found = []
    done = total
    for g in gaps:
        found += scan(args.video, w, h, dur, SENSITIVE, args.lang, args.fps, g[0], g[1],
                      progress_for("pass 2", done, g))
        done += g[1] - g[0]
    print()
    raw = sorted(cues + found)

    final = clean(raw, dur, args.lang)
    final = fix_timing(final, 1 / args.fps, args.offset)

    out = args.output or os.path.splitext(args.video)[0] + ".srt"
    write_srt(final, out)
    write_gap_report(final, s0, e0 or (final[-1][1] if final else 0), args.gap,
                     os.path.splitext(out)[0] + "_gaps.txt")
    if args.keep_raw:
        write_srt(raw, os.path.splitext(out)[0] + ".raw.srt")
    print(f"Done: {len(final)} subtitles  (pass 2 added {len(found)})  in {time.time() - t0:.0f}s")
    print(f"Saved: {out}")


def mmss(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02}:{t % 60:02}" if t >= 3600 else f"{t // 60}:{t % 60:02}"


def write_gap_report(cues, start, end, min_gap, path):
    """דוח: קטעים ארוכים בלי כתוביות - שם כדאי לבדוק אם חסר משהו."""
    gaps, prev = [], start
    for a, b, _ in cues:
        if a - prev >= min_gap:
            gaps.append((prev, a))
        prev = b
    # אחרי הכתובית האחרונה (כתוביות סיום) לא נבדק
    gaps.sort(key=lambda g: g[1] - g[0], reverse=True)
    lines = [
        "קטעים ארוכים בלי כתוביות",
        f"(כל קטע של {min_gap:.0f} שניות או יותר. מסודר מהארוך לקצר)",
        "",
        "אם בקטע כזה מדברים בסרט - כנראה חסרה שם כתובית.",
        "אם זה קטע אקשן / מוזיקה / שקט - הכל בסדר.",
        "",
    ]
    for a, b in gaps:
        lines.append(f"{mmss(a):>8}  עד  {mmss(b):>8}    ({b - a:.0f} שניות)")
    if not gaps:
        lines.append("אין קטעים ארוכים בלי כתוביות.")
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Gap report: {len(gaps)} stretches of {min_gap:.0f}s+ without subtitles")
    for a, b in gaps[:10]:
        print(f"   {mmss(a):>8} - {mmss(b):<8} ({b - a:.0f}s)")
    if len(gaps) > 10:
        print(f"   ...and {len(gaps) - 10} more")
    print(f"Saved: {path}")


def preview(args):
    w, h, _ = probe(args.video)
    frame = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(args.preview), "-i", args.video, "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    img = np.frombuffer(frame, np.uint8).reshape(h, w, 3).copy()
    rows = [img]
    for cfg in (NORMAL, SENSITIVE):
        rh = int(h * cfg["region"]) // 2 * 2
        mask = best_mask(img[h - rh:].copy(), cfg)
        rows.append(cv2.cvtColor(mask, cv2.COLOR_GRAY2BGR))
        print("OCR:", ocr(mask, args.lang, cfg["conf"]) or "(none)")
    name = os.path.splitext(args.video)[0] + "_preview.png"
    cv2.imwrite(name, np.vstack(rows))
    print("Saved:", name)


def main():
    ap = argparse.ArgumentParser(description="Extract burned-in subtitles to a clean SRT")
    ap.add_argument("video")
    ap.add_argument("-o", "--output")
    ap.add_argument("--lang", default="heb", help="heb / heb+eng")
    ap.add_argument("--fps", type=float, default=5)
    ap.add_argument("--offset", type=float, default=0.0,
                    help="seconds to shift all subtitles (negative = earlier)")
    ap.add_argument("--start", type=float)
    ap.add_argument("--end", type=float)
    ap.add_argument("--gap", type=float, default=20,
                    help="report stretches without subtitles longer than this (seconds)")
    ap.add_argument("--keep-raw", action="store_true", help="also save the uncleaned version")
    ap.add_argument("--preview", type=float, metavar="SEC")
    args = ap.parse_args()
    if args.preview is not None:
        preview(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
