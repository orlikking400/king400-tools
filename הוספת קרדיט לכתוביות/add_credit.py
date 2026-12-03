# -*- coding: utf-8 -*-
"""
מוסיף קרדיט לקובץ כתוביות (SRT)
גוררים קובץ כתוביות אחד או כמה על add-credit-drop.bat
הקרדיט נכנס בהתחלה (אם יש מקום לפני הדיאלוג הראשון) וגם בסוף.
"""
import os, re, sys

# ===== אפשר לשנות כאן =====
CREDIT = 'קודד ע"י המלך king400'
AT_START = True      # קרדיט בהתחלה
AT_END = True        # קרדיט בסוף
START_SECONDS = 10   # כמה שניות הקרדיט מופיע בהתחלה
END_SECONDS = 20     # כמה שניות הקרדיט מופיע בסוף
# ===========================

def read(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "cp1255"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")

def t2s(t):
    h, m, s = t.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)

def s2t(x):
    ms = int(round(max(0, x) * 1000))
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def parse(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        lines = block.split("\n")
        for i, l in enumerate(lines):
            m = re.match(r"\s*(\d+:\d+:\d+[,.]\d+)\s*-->\s*(\d+:\d+:\d+[,.]\d+)", l)
            if m:
                cues.append([t2s(m.group(1)), t2s(m.group(2)), "\n".join(lines[i + 1:]).strip()])
                break
    return cues

def add(path):
    cues = parse(read(path))
    if not cues:
        print("  לא נמצאו כתוביות בקובץ - מדלג.")
        return
    cues = [c for c in cues if CREDIT not in c[2]]   # לא מוסיפים פעמיים
    added = []
    if AT_START:
        first = cues[0][0]
        start, end = 0.5, 0.5 + START_SECONDS
        # אם הדיאלוג מתחיל לפני שהקרדיט נגמר - הקרדיט עולה לראש המסך כדי לא להסתיר
        text = CREDIT if first >= end else "{\\an8}" + CREDIT
        cues.insert(0, [start, end, text])
        added.append("בהתחלה")
    if AT_END:
        last = max(c[1] for c in cues)
        cues.append([last + 1, last + 1 + END_SECONDS, CREDIT])
        added.append("בסוף")
    cues.sort(key=lambda c: c[0])
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        for i, (a, b, t) in enumerate(cues, 1):
            f.write(f"{i}\n{s2t(a)} --> {s2t(b)}\n{t}\n\n")
    print("  נוסף קרדיט " + " ו".join(added) + ".")

if __name__ == "__main__":
    files = [p for p in sys.argv[1:] if p.lower().endswith(".srt")]
    if not files:
        print("גרור קובץ כתוביות (.srt) על add-credit-drop.bat")
    for p in files:
        print(os.path.basename(p))
        add(p)
