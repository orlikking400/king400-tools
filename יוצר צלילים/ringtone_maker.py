# -*- coding: utf-8 -*-
"""
יוצר צלילים - king400

מדביקים קישור מיוטיוב (או בוחרים קובץ מהמחשב), בוחרים מאיזו שנייה ולכמה זמן,
והכלי מוריד רק את הקטע הזה, חותך, מוסיף כניסה ויציאה רכות, מאזן את העוצמה
ושומר צליל מוכן לטלפון (OGG לאנדרואיד או MP3).

דרישות: Python 3.10+,  pip install yt-dlp,  ffmpeg
"""
import json, os, re, shutil, subprocess, sys, tempfile, threading

OUT_DIR = os.path.join(os.path.expanduser("~"), "Music", "צלילים להתראות")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# ---------------------------------------------------------------------------
# Logic (no GUI) - can be tested on its own
# ---------------------------------------------------------------------------
def parse_time(text):
    """'83', '1:23', '01:02:03', '1:23.5' -> seconds (float)."""
    text = (text or "").strip().replace(",", ".")
    if not text:
        return 0.0
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}(?:\.\d+)?", text):
        raise ValueError(f"זמן לא תקין: {text}")
    secs = 0.0
    for part in text.split(":"):
        secs = secs * 60 + float(part)
    return secs


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s or "").strip().rstrip(".")
    return s[:80] or "צליל"


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip().splitlines()[-1] if (p.stderr or p.stdout).strip() else "שגיאה")
    return p.stdout


def check_tools():
    missing = []
    if not shutil.which("ffmpeg"):
        missing.append("ffmpeg")
    try:
        run([sys.executable, "-m", "yt_dlp", "--version"])
    except Exception:
        missing.append("yt-dlp")
    return missing


def video_title(url):
    try:
        return run([sys.executable, "-m", "yt_dlp", "--no-playlist", "--print", "title", url]).strip().splitlines()[0]
    except Exception:
        return ""


PAD = 2.0  # seconds downloaded before and after the clip, so the cut is exact


def download_section(url, start, length, workdir):
    """Download only the needed part of the audio. Returns (file, offset of the clip inside it)."""
    s = max(0.0, start - PAD)
    e = start + length + PAD
    out_tmpl = os.path.join(workdir, "src.%(ext)s")
    run([sys.executable, "-m", "yt_dlp", "--no-playlist", "-f", "bestaudio/best",
         "--download-sections", f"*{s:.2f}-{e:.2f}", "-o", out_tmpl, url])
    files = [f for f in os.listdir(workdir) if f.startswith("src.")]
    if not files:
        raise RuntimeError("ההורדה לא הצליחה")
    return os.path.join(workdir, files[0]), start - s


def make_clip(src, offset, length, out_path, fade=True, normalize=True):
    filters = []
    if fade:
        fi = min(0.05, length / 4)
        fo = min(0.25, length / 3)
        filters += [f"afade=t=in:st=0:d={fi:.3f}", f"afade=t=out:st={max(0, length - fo):.3f}:d={fo:.3f}"]
    if normalize:
        filters.append("loudnorm=I=-14:TP=-1.5:LRA=11")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-ss", f"{offset:.3f}", "-i", src, "-t", f"{length:.3f}", "-vn", "-ac", "2", "-ar", "44100"]
    if filters:
        cmd += ["-af", ",".join(filters)]
    if out_path.lower().endswith(".ogg"):
        cmd += ["-c:a", "libvorbis", "-q:a", "5"]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    cmd.append(out_path)
    run(cmd)
    return out_path


def create(source, start, length, name, fmt="ogg", fade=True, normalize=True, out_dir=OUT_DIR, log=print):
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, safe_name(name) + "." + fmt)
    n = 2
    while os.path.exists(out_path):
        out_path = os.path.join(out_dir, f"{safe_name(name)} ({n}).{fmt}")
        n += 1
    with tempfile.TemporaryDirectory() as wd:
        if os.path.isfile(source):
            log("חותך מהקובץ...")
            src, offset = source, start
        else:
            log("מוריד רק את הקטע הנדרש...")
            src, offset = download_section(source, start, length, wd)
            log("חותך ומאזן עוצמה...")
        make_clip(src, offset, length, out_path, fade, normalize)
    return out_path


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("יוצר צלילים · king400")
    root.geometry("620x470")
    root.resizable(False, False)
    F = ("Segoe UI", 11)
    BIG = ("Segoe UI", 15, "bold")

    frm = tk.Frame(root, padx=18, pady=14)
    frm.pack(fill="both", expand=True)

    def label(text, row, **kw):
        tk.Label(frm, text=text, font=F, anchor="e").grid(row=row, column=1, sticky="e", pady=6, **kw)

    tk.Label(frm, text="יוצר צלילים להתראות", font=BIG).grid(row=0, column=0, columnspan=2, sticky="e", pady=(0, 10))

    label("קישור מיוטיוב או קובץ:", 1)
    src_var = tk.StringVar()
    src_row = tk.Frame(frm)
    src_row.grid(row=1, column=0, sticky="we")
    tk.Entry(src_row, textvariable=src_var, font=F, width=38).pack(side="right")

    def browse():
        p = filedialog.askopenfilename(filetypes=[("מדיה", "*.mp3 *.mp4 *.mkv *.m4a *.wav *.flac *.ogg *.webm *.avi"), ("הכול", "*.*")])
        if p:
            src_var.set(p)
            if not name_var.get():
                name_var.set(os.path.splitext(os.path.basename(p))[0])
    tk.Button(src_row, text="…", command=browse, width=3).pack(side="right", padx=4)

    label("מתחיל בשנייה (למשל 1:23):", 2)
    start_var = tk.StringVar(value="0:00")
    tk.Entry(frm, textvariable=start_var, font=F, width=12, justify="center").grid(row=2, column=0, sticky="e")

    label("אורך (שניות):", 3)
    len_var = tk.DoubleVar(value=3.0)
    len_row = tk.Frame(frm)
    len_row.grid(row=3, column=0, sticky="e")
    len_lbl = tk.Label(len_row, text="3.0", font=F, width=5)
    len_lbl.pack(side="left")
    tk.Scale(len_row, from_=0.5, to=30, resolution=0.5, orient="horizontal", length=260, showvalue=False,
             variable=len_var, command=lambda v: len_lbl.config(text=f"{float(v):.1f}")).pack(side="left")

    label("שם הצליל:", 4)
    name_var = tk.StringVar()
    tk.Entry(frm, textvariable=name_var, font=F, width=30, justify="right").grid(row=4, column=0, sticky="e")

    label("פורמט:", 5)
    fmt_var = tk.StringVar(value="ogg")
    fmt_row = tk.Frame(frm)
    fmt_row.grid(row=5, column=0, sticky="e")
    tk.Radiobutton(fmt_row, text="MP3 (אייפון / כללי)", variable=fmt_var, value="mp3", font=F).pack(side="left")
    tk.Radiobutton(fmt_row, text="OGG (אנדרואיד)", variable=fmt_var, value="ogg", font=F).pack(side="left")

    fade_var, norm_var = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
    opt_row = tk.Frame(frm)
    opt_row.grid(row=6, column=0, columnspan=2, sticky="e", pady=4)
    tk.Checkbutton(opt_row, text="איזון עוצמה", variable=norm_var, font=F).pack(side="left", padx=8)
    tk.Checkbutton(opt_row, text="כניסה ויציאה רכות", variable=fade_var, font=F).pack(side="left")

    status = tk.Label(frm, text="", font=F, fg="#555", anchor="e", justify="right", wraplength=560)
    status.grid(row=8, column=0, columnspan=2, sticky="e", pady=(10, 0))

    last = {"path": None}
    btn_row = tk.Frame(frm)
    btn_row.grid(row=7, column=0, columnspan=2, sticky="e", pady=(14, 0))

    def set_status(text, color="#555"):
        root.after(0, lambda: status.config(text=text, fg=color))

    def work():
        try:
            src = src_var.get().strip()
            if not src:
                raise ValueError("צריך להדביק קישור או לבחור קובץ")
            start = parse_time(start_var.get())
            length = float(len_var.get())
            name = name_var.get().strip()
            if not name and not os.path.isfile(src):
                set_status("מביא את שם הסרטון...")
                name = video_title(src) or "צליל"
            path = create(src, start, length, name or "צליל", fmt_var.get(), fade_var.get(), norm_var.get(),
                          log=lambda m: set_status(m))
            last["path"] = path
            set_status(f"✓ נשמר: {path}", "#0a7d33")
            root.after(0, lambda: (play_btn.config(state="normal"), make_btn.config(state="normal")))
            try:
                os.startfile(path)
            except Exception:
                pass
        except Exception as e:
            set_status(f"✗ {e}", "#b00020")
            root.after(0, lambda: make_btn.config(state="normal"))

    def start_work():
        make_btn.config(state="disabled")
        threading.Thread(target=work, daemon=True).start()

    make_btn = tk.Button(btn_row, text="צור צליל", font=("Segoe UI", 12, "bold"), bg="#1a4fa0", fg="white",
                         padx=18, command=start_work)
    make_btn.pack(side="right")
    play_btn = tk.Button(btn_row, text="▶ השמע שוב", font=F, state="disabled",
                         command=lambda: last["path"] and os.startfile(last["path"]))
    play_btn.pack(side="right", padx=8)
    tk.Button(btn_row, text="פתח את תיקיית הצלילים", font=F,
              command=lambda: (os.makedirs(OUT_DIR, exist_ok=True), os.startfile(OUT_DIR))).pack(side="right")

    missing = check_tools()
    if missing:
        set_status("חסר: " + ", ".join(missing) + " - הרץ קודם את 'התקנה ראשונה.bat'", "#b00020")
        make_btn.config(state="disabled")

    root.mainloop()


def cli(args):
    # python ringtone_maker.py URL START LENGTH [NAME] [ogg|mp3]
    src, start, length = args[0], parse_time(args[1]), float(args[2])
    name = args[3] if len(args) > 3 else (video_title(src) if not os.path.isfile(src) else os.path.splitext(os.path.basename(src))[0])
    fmt = args[4] if len(args) > 4 else "ogg"
    print(create(src, start, length, name or "צליל", fmt))


if __name__ == "__main__":
    if len(sys.argv) >= 4:
        cli(sys.argv[1:])
    else:
        gui()
