# -*- coding: utf-8 -*-
"""
בודק omgwtfnzbs תוך כדי גלישה בטראקר
---------------------------------------
מפעילים פעם אחת, והחלון הקטן נשאר צף בפינה.
בטראקר (הביטס / IPTorrents / כל אתר): מסמנים את שם הסרט/הסדרה ומעתיקים (Ctrl+C).
החלון בודק מיד ב-omgwtfnzbs ומראה:
  🟢 קיים ופעיל   🟡 קיים אבל ישן   🔴 לא נמצא
לא צריך לגרור כלום.
"""
import os, re, sys, ssl, json, threading, urllib.parse, urllib.request

if os.name == "nt":
    os.system("chcp 65001 >nul")

def ensure(mod, pkg):
    try: __import__(mod)
    except ImportError:
        import subprocess; subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
ensure("PIL", "pillow")
ensure("certifi", "certifi")
import certifi
SSLCTX = ssl.create_default_context(cafile=certifi.where())
SSLCTX_OFF = ssl.create_default_context(); SSLCTX_OFF.check_hostname = False; SSLCTX_OFF.verify_mode = ssl.CERT_NONE

import tkinter as tk
from tkinter import simpledialog
from PIL import Image, ImageDraw, ImageFont, ImageTk, features
try:
    from bidi.algorithm import get_display
except Exception:
    ensure("bidi", "python-bidi")
    from bidi.algorithm import get_display

CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "omg_check.json")
HOSTS = ["https://api.omgwtfnzbs.me/json/", "https://api.omgwtfnzbs.org/json/"]
STATE = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "omg_watch_pos.json")

def load_cfg():
    try: return json.load(open(CONFIG, encoding="utf-8"))
    except Exception: return {}

def save_cfg(c):
    json.dump(c, open(CONFIG, "w", encoding="utf-8"))

def clean_term(text):
    t = text.strip().strip('"').splitlines()[0] if text else ""
    t = re.sub(r"-[A-Za-z0-9]+$", " ", t)
    t = re.sub(r"[._]+", " ", t)
    t = re.split(r"(?i)\b(1080p|2160p|720p|480p|x264|x265|h ?26[45]|hevc|web ?dl|webrip|bluray|blu ray|"
                 r"bdrip|remux|hdtv|dsnp|amzn|nf|dd[p+]?5 ?1|atmos|dts|hdr|dv|hebdub|hebsub|proper|repack|"
                 r"internal|multi|complete)\b", t)[0]
    return re.sub(r"\s+", " ", t).strip(" -")

def age_days(row):
    for k in ("usenetage", "age"):
        v = row.get(k)
        if v is None: continue
        m = re.search(r"\d+", str(v))
        if m:
            d = int(m.group())
            if "year" in str(v).lower(): d *= 365
            elif "month" in str(v).lower(): d *= 30
            return d
    return None

def _fetch(url, ctx):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

def search(term, user, api):
    q = urllib.parse.urlencode({"search": term, "user": user, "api": api})
    last = None
    for host in HOSTS:
        for ctx in (SSLCTX, SSLCTX_OFF):          # קודם עם אימות, ואם נכשל - בלי (שרת עם תעודה בעייתית)
            try:
                data = _fetch(host + "?" + q, ctx)
                if isinstance(data, dict):
                    if data.get("notice") or data.get("error"):
                        raise RuntimeError(data.get("notice") or data.get("error"))
                    return []
                return data
            except RuntimeError:
                raise
            except Exception as e:
                last = e
    raise last if last else RuntimeError("no response")

# ---------- ציור עברית ----------
RAQM = features.check("raqm")
def font(px):
    eng = ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC
    for f in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, px, layout_engine=eng)
    return ImageFont.load_default()

def text_img(lines, w=320):
    h = 20 + len(lines) * 26
    im = Image.new("RGB", (w, h), "#1e2430"); d = ImageDraw.Draw(im)
    y = 12
    for txt, color, size in lines:
        f = font(size)
        s = txt if RAQM else get_display(txt)
        if RAQM:
            d.text((w - 14, y), txt, font=f, fill=color, direction="rtl", anchor="ra")
        else:
            d.text((w - 14, y), s, font=f, fill=color, anchor="ra")
        y += 26
    return ImageTk.PhotoImage(im)

class App:
    def __init__(self, root):
        self.root = root
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            p = json.load(open(STATE)); root.geometry(f"+{p['x']}+{p['y']}")
        except Exception:
            root.geometry("+40+40")
        self.lbl = tk.Label(root, bd=0)
        self.lbl.pack()
        self.imgs = []
        self.last_clip = ""
        self.show([("omgwtfnzbs - מוכן", "#9fb0c3", 15),
                   ("העתק שם סרט מהטראקר (Ctrl+C)", "#6b7a8d", 12)])
        # גרירה להזזה, קליק ימני ליציאה
        for w in (root, self.lbl):
            w.bind("<Button-1>", self.press); w.bind("<B1-Motion>", self.drag)
            w.bind("<ButtonRelease-1>", self.save_pos); w.bind("<Button-3>", lambda e: self.quit())
        self.cfg = load_cfg()
        if not self.cfg.get("user") or not self.cfg.get("api"):
            self.cfg["user"] = simpledialog.askstring("omgwtfnzbs", "שם משתמש ב-omgwtfnzbs:") or ""
            self.cfg["api"] = simpledialog.askstring("omgwtfnzbs", "מפתח API:") or ""
            save_cfg(self.cfg)
        self.poll()

    def show(self, lines):
        img = text_img(lines); self.imgs = [img]; self.lbl.configure(image=img)

    def press(self, e): self._x, self._y = e.x, e.y
    def drag(self, e):
        self.root.geometry(f"+{self.root.winfo_x() + e.x - self._x}+{self.root.winfo_y() + e.y - self._y}")
    def save_pos(self, e):
        try: json.dump({"x": self.root.winfo_x(), "y": self.root.winfo_y()}, open(STATE, "w"))
        except Exception: pass
    def quit(self): self.root.destroy()

    def poll(self):
        try:
            clip = self.root.clipboard_get()
        except Exception:
            clip = ""
        if clip and clip != self.last_clip and 2 < len(clip) < 160 \
                and clip.strip() != self.cfg.get("api") and clip.strip() != self.cfg.get("user"):
            self.last_clip = clip
            term = clean_term(clip)
            if term and re.search(r"[A-Za-z]", term):
                self.show([(term[:34], "#ffffff", 14), ("בודק ב-omgwtfnzbs...", "#9fb0c3", 12)])
                threading.Thread(target=self.check, args=(term,), daemon=True).start()
        self.root.after(800, self.poll)

    def check(self, term):
        try:
            rows = search(term, self.cfg["user"], self.cfg["api"])
        except Exception as e:
            self.root.after(0, self.show, [(term[:34], "#ffffff", 14), (f"שגיאה: {str(e)[:30]}", "#e5737b", 12)])
            return
        if not rows:
            lines = [(term[:34], "#ffffff", 14), ("🔴 לא נמצא ב-omgwtfnzbs", "#e5737b", 13)]
        else:
            newest = min([d for d in (age_days(r) for r in rows) if d is not None], default=None)
            if newest is None:
                lines = [(term[:34], "#ffffff", 14), (f"🟢 קיים · {len(rows)} תוצאות", "#6ee7a0", 13)]
            elif newest < 1500:
                lines = [(term[:34], "#ffffff", 14),
                         (f"🟢 קיים ופעיל · {len(rows)} · הכי חדש {newest} ימים", "#6ee7a0", 12)]
            elif newest < 3000:
                lines = [(term[:34], "#ffffff", 14),
                         (f"🟡 קיים · ישן ({newest} ימים) · אולי חסר", "#f0c850", 12)]
            else:
                lines = [(term[:34], "#ffffff", 14),
                         (f"🟡 ישן מאוד ({newest} ימים)", "#f0c850", 12)]
        self.root.after(0, self.show, lines)

if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
