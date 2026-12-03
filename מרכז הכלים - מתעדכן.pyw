# -*- coding: utf-8 -*-
"""
מרכז הכלים - תפריט שמתעדכן לבד
--------------------------------
שמים את הקובץ בתיקייה "הכלים שלי". הוא מציג כפתור לכל כלי שיש בתיקיות שם.
כלי חדש שמוסיפים לתיקייה מופיע לבד (או בלחיצה על "רענון").
לחיצה שמאלית = הפעלה.  לחיצה ימנית = פתיחת התיקייה של הכלי.
"""
import os, re, sys, subprocess, glob

HERE = os.path.dirname(os.path.abspath(__file__))

def ensure(mod, pkg):
    try:
        __import__(mod)
    except ImportError:
        flags = 0x08000000 if os.name == "nt" else 0   # בלי חלון שחור
        subprocess.call([sys.executable.replace("pythonw", "python"), "-m", "pip", "install", "-q", pkg],
                        creationflags=flags)

ensure("PIL", "pillow")
ensure("bidi", "python-bidi")

import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import Image, ImageDraw, ImageFont, ImageTk, features
try:
    from bidi.algorithm import get_display
except Exception:
    get_display = lambda s: s[::-1]

# ---------- מה לא להציג ----------
SKIP_EXE = re.compile(r"(ffmpeg|ffprobe|unins|crashpad|helper|update|setup|vc_redist|elevate|notification)", re.I)
VIDEO = (("סרטים", "*.mkv *.mp4 *.avi *.mov *.wmv *.ts *.m4v"), ("הכול", "*.*"))
SUBS = (("כתוביות", "*.srt"), ("הכול", "*.*"))

def version_of(name):
    m = re.search(r"v\s*(\d+(?:\.\d+)*)", name, re.I) or re.search(r"(\d+(?:\.\d+)+)", name)
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()

def base_name(name):
    b = os.path.splitext(name)[0]
    b = re.sub(r"[\s_-]*v\s*\d+(\.\d+)*$", "", b, flags=re.I)
    b = re.sub(r"[\s_-]*\d+(\.\d+)+$", "", b)
    return b.strip(" -_") or os.path.splitext(name)[0]

def find_tools():
    """מחזיר רשימה של (שם, סוג, נתיב, תיקייה)"""
    tools = []
    for f in sorted(os.listdir(HERE)):
        p = os.path.join(HERE, f)
        if os.path.isfile(p) and f.lower().endswith((".html", ".htm")):
            tools.append((os.path.splitext(f)[0], "open", p, HERE))
    for d in sorted(os.listdir(HERE)):
        folder = os.path.join(HERE, d)
        if not os.path.isdir(folder) or d.startswith("."):
            continue
        found = []
        # 1. קבצי גרירה (xxx-drop.bat) - כלי שעובד על קבצים
        for b in glob.glob(os.path.join(folder, "*drop*.bat")):
            low = os.path.basename(b).lower()
            kind = "drop_subs" if ("credit" in low or "srt" in low or "sub" in low and "burn" not in low) else "drop_video"
            found.append((d, kind, b, folder))
        if not found:
            # 2. תוכנות exe (עד 3 רמות פנימה) - הגרסה הכי חדשה מכל תוכנה
            exes = []
            for depth in range(4):
                pat = os.path.join(folder, *(["*"] * depth), "*.exe")
                exes += [(depth, e) for e in glob.glob(pat) if not SKIP_EXE.search(os.path.basename(e))]
            if exes:
                mind = min(x[0] for x in exes)
                groups = {}
                for depth, e in exes:
                    if depth != mind:
                        continue
                    groups.setdefault(base_name(os.path.basename(e)), []).append(e)
                for bname, lst in groups.items():
                    best = max(lst, key=lambda e: (version_of(os.path.basename(e)), os.path.getmtime(e)))
                    label = d if len(groups) == 1 else bname
                    found.append((label, "run", best, folder))
        if not found:
            # 3. bat / html / py
            for ext, kind in (("*.bat", "console"), ("*.html", "open"), ("*.pyw", "open"), ("*.py", "python")):
                lst = glob.glob(os.path.join(folder, ext))
                if lst:
                    found.append((d, kind, max(lst, key=os.path.getmtime), folder))
                    break
        if not found and glob.glob(os.path.join(folder, "*.apk")):
            found.append((d if "טלפון" in d else d + " (לטלפון)", "folder", folder, folder))
        tools += found
    return tools

# ---------- הפעלה ----------
NEW_CONSOLE = 0x00000010

def launch(tool):
    name, kind, path, folder = tool
    try:
        if kind == "run":
            subprocess.Popen([path], cwd=os.path.dirname(path))
        elif kind == "open" or kind == "folder":
            os.startfile(path)
        elif kind == "console":
            subprocess.Popen(["cmd", "/c", path], cwd=folder, creationflags=NEW_CONSOLE)
        elif kind == "python":
            subprocess.Popen([sys.executable.replace("pythonw", "python"), path], cwd=folder, creationflags=NEW_CONSOLE)
        elif kind in ("drop_video", "drop_subs"):
            types = VIDEO if kind == "drop_video" else SUBS
            files = filedialog.askopenfilenames(title=name, filetypes=types)
            if files:
                subprocess.Popen(["cmd", "/c", path, *files], cwd=folder, creationflags=NEW_CONSOLE)
    except Exception as e:
        messagebox.showerror("שגיאה", f"{name}\n{e}")

# ---------- ציור כפתורים עם עברית תקינה ----------
FONTS = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
RAQM = features.check("raqm") and os.environ.get("NO_RAQM") is None

def font(px):
    eng = ImageFont.Layout.RAQM if RAQM else ImageFont.Layout.BASIC
    for f in FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, px, layout_engine=eng)
    return ImageFont.load_default()

HINT_RUN = {"run": "", "open": "", "console": "", "python": ""}
HINT = {"drop_video": "לחיצה = בחירת סרט", "drop_subs": "לחיצה = בחירת קובץ כתוביות", "folder": "פותח את התיקייה"}

def draw_text(d, xy, text, f, fill, anchor="ra"):
    if RAQM:
        d.text(xy, text, font=f, fill=fill, direction="rtl", anchor=anchor)
    else:
        d.text(xy, get_display(text), font=f, fill=fill, anchor=anchor)

def button_image(text, hint, w, h, bg, fg="white"):
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    f, fs = font(17), font(12)
    if hint:
        draw_text(d, (w - 14, 9), text, f, fg)
        draw_text(d, (w - 14, 34), hint, fs, "#cfd8e3")
    else:
        draw_text(d, (w - 14, h // 2), text, f, fg, anchor="rm")
    return ImageTk.PhotoImage(im)

# ---------- חלון ----------
BG, CARD, HOVER, ACCENT = "#1e2430", "#2d3646", "#3d4a60", "#7c4dff"

class App:
    def __init__(self, root):
        self.root = root
        root.title("מרכז הכלים")
        root.configure(bg=BG)
        root.resizable(False, False)
        self.imgs = []
        self.frame = None
        self.build()

    def build(self):
        if self.frame:
            self.frame.destroy()
        self.imgs.clear()
        self.frame = tk.Frame(self.root, bg=BG, padx=14, pady=12)
        self.frame.pack()
        tools = find_tools()
        W, H, cols = 300, 56, 2

        head = button_image("מרכז הכלים", f"{len(tools)} כלים  ·  לחיצה ימנית = פתיחת התיקייה", W * cols + 10, 58, BG)
        self.imgs.append(head)
        tk.Label(self.frame, image=head, bg=BG, bd=0).grid(row=0, column=0, columnspan=cols, pady=(0, 8))

        for i, t in enumerate(tools):
            name, kind = t[0], t[1]
            r, c = divmod(i, cols)
            c = cols - 1 - c                       # מימין לשמאל
            normal = button_image(name, HINT.get(kind, ""), W, H, CARD)
            hover = button_image(name, HINT.get(kind, ""), W, H, HOVER)
            self.imgs += [normal, hover]
            b = tk.Label(self.frame, image=normal, bg=BG, bd=0, cursor="hand2")
            b.grid(row=r + 1, column=c, padx=5, pady=5)
            b.bind("<Button-1>", lambda e, t=t: launch(t))
            b.bind("<Button-3>", lambda e, t=t: os.startfile(t[3]))
            b.bind("<Enter>", lambda e, b=b, im=hover: b.configure(image=im))
            b.bind("<Leave>", lambda e, b=b, im=normal: b.configure(image=im))

        rows = (len(tools) + cols - 1) // cols
        ref = button_image("רענון", "", 140, 38, ACCENT)
        self.imgs.append(ref)
        rb = tk.Label(self.frame, image=ref, bg=BG, bd=0, cursor="hand2")
        rb.grid(row=rows + 1, column=0, columnspan=cols, pady=(10, 0))
        rb.bind("<Button-1>", lambda e: self.build())

if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
