# -*- coding: utf-8 -*-
"""
Torrent & RAR Cleaner - king400

Tab 1 - qBittorrent: lists finished torrents (the "blue" ones: completed / seeding / stopped
        after completion) and removes the ones you pick - either from the list only (files stay)
        or together with their files.
Tab 2 - RAR cleanup: scans folders for RAR archive sets (.rar, .partNN.rar, .r00 ...) and deletes
        the ones you pick. "Smart" mode only offers sets whose content was already extracted.

Nothing is deleted without a preview and a confirmation. Requires Python 3.10+.
Optional: pip install rarfile send2trash  (better extraction check / Recycle Bin support)
"""
import http.cookiejar, json, os, re, shutil, threading, urllib.parse, urllib.request
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

CFG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "king400", "cleanup_tool.json")
MEDIA_MIN = 20 * 1024 * 1024  # an extracted file bigger than this next to the RAR counts as "extracted"
DONE_STATES = {"uploading", "stalledUP", "pausedUP", "stoppedUP", "queuedUP", "forcedUP", "checkingUP"}


def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f} {u}" if u != "B" else f"{n} B"
        n /= 1024


def load_cfg():
    try:
        with open(CFG, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(d):
    os.makedirs(os.path.dirname(CFG), exist_ok=True)
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# qBittorrent Web API
# ---------------------------------------------------------------------------
class QB:
    def __init__(self, url, user, pw):
        self.url = url.rstrip("/")
        self.user, self.pw = user, pw
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def _req(self, path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(self.url + path, data=body, headers={"Referer": self.url})
        with self.op.open(req, timeout=15) as r:
            return r.read().decode("utf-8", "replace")

    def login(self):
        try:
            self._req("/api/v2/app/version")  # works without a password when "bypass for localhost" is on
            return
        except Exception:
            pass
        if not self.pw:
            raise RuntimeError("qBittorrent asks for a password. Type the Web UI password, or in qBittorrent tick "
                               "Tools > Options > Web UI > 'Bypass authentication for clients on localhost'.")
        if self.user:
            r = self._req("/api/v2/auth/login", {"username": self.user, "password": self.pw})
            if "Ok" not in r:
                raise RuntimeError("Login failed - wrong user name or password (the ones from qBittorrent > Options > Web UI)")
        self._req("/api/v2/app/version")  # raises if not authorized

    def torrents(self):
        return json.loads(self._req("/api/v2/torrents/info"))

    def delete(self, hashes, delete_files):
        self._req("/api/v2/torrents/delete", {"hashes": "|".join(hashes), "deleteFiles": "true" if delete_files else "false"})


# ---------------------------------------------------------------------------
# RAR sets
# ---------------------------------------------------------------------------
RX_PART = re.compile(r"^(?P<base>.+)\.part(?P<n>\d+)\.rar$", re.I)
RX_RNN = re.compile(r"^(?P<base>.+)\.[rs](?P<n>\d{2,3})$", re.I)
RX_RAR = re.compile(r"^(?P<base>.+)\.rar$", re.I)
EXTRA_EXT = {".sfv", ".par2", ".nzb"}


def group_rar_sets(folder, files):
    """files: names in one folder -> {base: {"main": name, "vols": [names]}}"""
    sets = {}
    for n in files:
        m = RX_PART.match(n)
        if m:
            s = sets.setdefault(m["base"].lower(), {"base": m["base"], "main": None, "vols": []})
            s["vols"].append(n)
            if int(m["n"]) == 1:
                s["main"] = n
            continue
        m = RX_RNN.match(n)
        if m:
            sets.setdefault(m["base"].lower(), {"base": m["base"], "main": None, "vols": []})["vols"].append(n)
            continue
        m = RX_RAR.match(n)
        if m:
            s = sets.setdefault(m["base"].lower(), {"base": m["base"], "main": None, "vols": []})
            s["vols"].append(n)
            s["main"] = s["main"] or n
    for s in sets.values():
        if not s["main"]:
            s["main"] = sorted(s["vols"])[0]
        s["extras"] = [n for n in files if os.path.splitext(n)[1].lower() in EXTRA_EXT
                       and (n.lower().startswith(s["base"].lower()) or len(sets) == 1)]
    return list(sets.values())


def inner_names(path):
    """Names stored inside the archive, using rarfile if it is installed (reading the list needs no unrar)."""
    try:
        import rarfile
        with rarfile.RarFile(path) as rf:
            return [(i.filename, i.file_size) for i in rf.infolist() if not i.is_dir()]
    except Exception:
        return None


def extracted_status(folder, s, all_files):
    """('yes'|'no'|'maybe', reason)"""
    inner = inner_names(os.path.join(folder, s["main"]))
    if inner:
        found = 0
        for name, size in inner:
            for root in (folder, os.path.dirname(folder)):
                p = os.path.join(root, name.replace("/", os.sep).replace("\\", os.sep))
                p2 = os.path.join(root, os.path.basename(name))
                for cand in (p, p2):
                    if os.path.isfile(cand) and (not size or os.path.getsize(cand) == size):
                        found += 1
                        break
                else:
                    continue
                break
        if found == len(inner):
            return "yes", "all files from the archive exist"
        if found:
            return "maybe", f"{found}/{len(inner)} files from the archive exist"
        return "no", "content not found"
    # Fallback: a big non-archive file in the same folder
    archive_like = re.compile(r"\.(rar|r\d{2,3}|s\d{2,3}|zip|7z|sfv|par2|nfo|nzb|txt|jpg|png)$", re.I)
    for n in all_files:
        p = os.path.join(folder, n)
        if not archive_like.search(n) and os.path.isfile(p) and os.path.getsize(p) >= MEDIA_MIN:
            return "yes", f"big file next to it: {n}"
    return "no", "no extracted file found"


def scan_rars(roots, recursive=True):
    out = []
    for root in roots:
        walker = os.walk(root) if recursive else [(root, [], os.listdir(root))]
        for folder, _dirs, files in walker:
            if not any(RX_RAR.match(f) or RX_RNN.match(f) for f in files):
                continue
            for s in group_rar_sets(folder, files):
                paths = [os.path.join(folder, n) for n in s["vols"] + s["extras"]]
                size = sum(os.path.getsize(p) for p in paths if os.path.isfile(p))
                st, why = extracted_status(folder, s, files)
                out.append({"folder": folder, "name": s["main"], "paths": paths, "size": size,
                            "count": len(s["vols"]), "status": st, "why": why})
    return out


def is_network(p):
    if p.startswith("\\\\"):
        return True
    try:
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(os.path.splitdrive(p)[0] + "\\") == 4  # DRIVE_REMOTE
    except Exception:
        return False


def delete_paths(paths, to_bin):
    errors = []
    send2trash = None
    if to_bin:
        try:
            from send2trash import send2trash
        except ImportError:
            raise RuntimeError("Recycle Bin mode needs: pip install send2trash")
    for p in paths:
        try:
            if to_bin:
                send2trash(p)
            elif os.path.isdir(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
        except Exception as e:
            errors.append(f"{p}: {e}")
    return errors


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Torrent & RAR Cleaner · king400")
        self.geometry("1100x700")
        self.minsize(900, 560)
        self.cfg = load_cfg()
        self.qb = None
        self.torrents = []
        self.rar_items = []
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Treeview", rowheight=24)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.t1 = ttk.Frame(nb, padding=10)
        self.t2 = ttk.Frame(nb, padding=10)
        nb.add(self.t1, text="  qBittorrent  ")
        nb.add(self.t2, text="  RAR cleanup  ")
        self.status = tk.StringVar(value="Ready.")
        ttk.Label(self, textvariable=self.status, anchor="w", padding=(12, 0, 12, 8)).pack(fill="x")
        self.build_qb()
        self.build_rar()

    # ---------------- tab 1
    def build_qb(self):
        f = self.t1
        top = ttk.Frame(f)
        top.pack(fill="x")
        self.url = tk.StringVar(value=self.cfg.get("url", "http://localhost:8080"))
        self.user = tk.StringVar(value=self.cfg.get("user", "admin"))
        self.pw = tk.StringVar(value="")
        for lbl, var, w, show in (("Web UI address", self.url, 26, None), ("User", self.user, 12, None), ("Password", self.pw, 14, "•")):
            ttk.Label(top, text=lbl).pack(side="left", padx=(0, 4))
            ttk.Entry(top, textvariable=var, width=w, show=show or "").pack(side="left", padx=(0, 12))
        ttk.Button(top, text="Connect / Refresh", command=self.qb_load).pack(side="left")

        flt = ttk.Frame(f)
        flt.pack(fill="x", pady=(10, 4))
        ttk.Label(flt, text="Show:").pack(side="left")
        self.qfilter = tk.StringVar(value="done")
        for txt, val in (("Finished (blue) - all", "done"), ("Seeding now", "seeding"), ("Stopped after finishing", "stopped"),
                         ("Everything", "all")):
            ttk.Radiobutton(flt, text=txt, value=val, variable=self.qfilter, command=self.qb_fill).pack(side="left", padx=6)
        ttk.Label(flt, text="   Min ratio:").pack(side="left")
        self.minratio = tk.StringVar(value="0")
        e = ttk.Entry(flt, textvariable=self.minratio, width=5)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda _e: self.qb_fill())

        cols = ("name", "size", "state", "ratio", "done", "path")
        wrap = ttk.Frame(f)
        wrap.pack(fill="both", expand=True)
        self.qtree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
        for c, w, t in (("name", 420, "Name"), ("size", 90, "Size"), ("state", 110, "State"), ("ratio", 60, "Ratio"),
                        ("done", 130, "Finished on"), ("path", 260, "Save path")):
            self.qtree.heading(c, text=t, command=lambda c=c: self.sort(self.qtree, c))
            self.qtree.column(c, width=w, anchor="w" if c in ("name", "path") else "center")
        self.qtree.tag_configure("blue", foreground="#1a5fb4")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.qtree.yview)
        self.qtree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.qtree.pack(side="left", fill="both", expand=True)
        self.qtree.bind("<<TreeviewSelect>>", lambda _e: self.qb_sel_info())

        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(8, 0))
        ttk.Button(bot, text="Select all", command=lambda: self.qtree.selection_set(self.qtree.get_children())).pack(side="left")
        ttk.Button(bot, text="Select none", command=lambda: self.qtree.selection_remove(self.qtree.selection())).pack(side="left", padx=6)
        self.qmode = tk.StringVar(value="keep")  # always start in the safe mode
        ttk.Radiobutton(bot, text="Remove from list only (keep files)", value="keep", variable=self.qmode).pack(side="left", padx=(20, 6))
        ttk.Radiobutton(bot, text="Remove + delete files", value="files", variable=self.qmode).pack(side="left")
        self.qinfo = tk.StringVar()
        ttk.Label(bot, textvariable=self.qinfo).pack(side="left", padx=16)
        ttk.Button(bot, text="Remove selected", command=self.qb_delete).pack(side="right")

    def qb_load(self):
        self.cfg.update(url=self.url.get().strip(), user=self.user.get().strip())
        save_cfg(self.cfg)
        self.status.set("Connecting to qBittorrent...")

        def work():
            try:
                self.qb = QB(self.url.get().strip(), self.user.get().strip(), self.pw.get())
                self.qb.login()
                self.torrents = self.qb.torrents()
                self.after(0, self.qb_fill)
                self.after(0, lambda: self.status.set(f"Connected. {len(self.torrents)} torrents in qBittorrent."))
            except Exception as e:
                msg = str(e)
                if "refused" in msg.lower() or "10061" in msg or "timed out" in msg.lower():
                    msg = ("Can't reach qBittorrent. In qBittorrent: Tools > Options > Web UI > tick 'Web User Interface', "
                           "port 8080. Tip: tick 'Bypass authentication for clients on localhost'.")
                self.after(0, lambda: self.status.set("✗ " + msg))
        threading.Thread(target=work, daemon=True).start()

    def qb_fill(self):
        self.qtree.delete(*self.qtree.get_children())
        mode = self.qfilter.get()
        try:
            mr = float(self.minratio.get() or 0)
        except ValueError:
            mr = 0
        import datetime
        for t in sorted(self.torrents, key=lambda t: t.get("completion_on", 0)):
            st = t.get("state", "")
            done = st in DONE_STATES or t.get("progress", 0) >= 1
            if mode == "done" and not done:
                continue
            if mode == "seeding" and st not in ("uploading", "stalledUP", "forcedUP", "queuedUP"):
                continue
            if mode == "stopped" and st not in ("pausedUP", "stoppedUP"):
                continue
            if t.get("ratio", 0) < mr:
                continue
            co = t.get("completion_on", 0)
            when = datetime.datetime.fromtimestamp(co).strftime("%Y-%m-%d %H:%M") if co and co > 0 else ""
            self.qtree.insert("", "end", iid=t["hash"], tags=("blue",) if done else (),
                              values=(t["name"], human(t.get("size", 0)), st, f"{t.get('ratio', 0):.2f}", when, t.get("save_path", "")))
        self.qb_sel_info()

    def qb_sel_info(self):
        sel = self.qtree.selection()
        size = sum(next((t.get("size", 0) for t in self.torrents if t["hash"] == h), 0) for h in sel)
        self.qinfo.set(f"Selected: {len(sel)} · {human(size)}" if sel else f"{len(self.qtree.get_children())} shown")

    def qb_delete(self):
        sel = list(self.qtree.selection())
        if not sel:
            return messagebox.showinfo("Nothing selected", "Select torrents in the list first.")
        files = self.qmode.get() == "files"
        self.cfg["qmode"] = self.qmode.get()
        save_cfg(self.cfg)
        size = sum(next((t.get("size", 0) for t in self.torrents if t["hash"] == h), 0) for h in sel)
        msg = (f"Remove {len(sel)} torrents from qBittorrent?\n\n" +
               (f"⚠ Their files ({human(size)}) will be DELETED from disk.\nThis can't be undone."
                if files else "The downloaded files stay where they are."))
        if not messagebox.askyesno("Confirm", msg, icon="warning" if files else "question"):
            return
        try:
            for i in range(0, len(sel), 50):
                self.qb.delete(sel[i:i + 50], files)
            self.status.set(f"✓ Removed {len(sel)} torrents" + (" and their files." if files else " (files kept)."))
            self.torrents = self.qb.torrents()
            self.qb_fill()
        except Exception as e:
            self.status.set(f"✗ {e}")

    # ---------------- tab 2
    def build_rar(self):
        f = self.t2
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="Folders to scan:").pack(side="left")
        self.folders = tk.Listbox(top, height=3, width=70)
        self.folders.pack(side="left", padx=6)
        for p in self.cfg.get("folders", []):
            self.folders.insert("end", p)
        b = ttk.Frame(top)
        b.pack(side="left")
        ttk.Button(b, text="Add folder…", command=self.add_folder).pack(fill="x")
        ttk.Button(b, text="Remove", command=self.rm_folder).pack(fill="x", pady=2)
        ttk.Button(b, text="Use qBittorrent paths", command=self.qb_paths).pack(fill="x")

        opt = ttk.Frame(f)
        opt.pack(fill="x", pady=(10, 4))
        self.smart = tk.StringVar(value=self.cfg.get("rmode", "smart"))
        ttk.Radiobutton(opt, text="Smart - only archives that were already extracted", value="smart", variable=self.smart, command=self.rar_fill).pack(side="left")
        ttk.Radiobutton(opt, text="All RAR archives", value="all", variable=self.smart, command=self.rar_fill).pack(side="left", padx=12)
        self.recursive = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Include subfolders", variable=self.recursive).pack(side="left", padx=12)
        self.protect = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Skip folders of torrents that are still in qBittorrent", variable=self.protect, command=self.rar_fill).pack(side="left", padx=12)
        ttk.Button(opt, text="Scan", command=self.rar_scan).pack(side="right")

        cols = ("name", "parts", "size", "status", "folder")
        wrap = ttk.Frame(f)
        wrap.pack(fill="both", expand=True)
        self.rtree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="extended")
        for c, w, t in (("name", 330, "Archive"), ("parts", 60, "Parts"), ("size", 90, "Size"), ("status", 260, "Extracted?"), ("folder", 330, "Folder")):
            self.rtree.heading(c, text=t, command=lambda c=c: self.sort(self.rtree, c))
            self.rtree.column(c, width=w, anchor="w" if c in ("name", "folder", "status") else "center")
        self.rtree.tag_configure("yes", foreground="#0a7d33")
        self.rtree.tag_configure("maybe", foreground="#b26a00")
        self.rtree.tag_configure("no", foreground="#b00020")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.rtree.yview)
        self.rtree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.rtree.pack(side="left", fill="both", expand=True)
        self.rtree.bind("<<TreeviewSelect>>", lambda _e: self.rar_sel_info())

        bot = ttk.Frame(f)
        bot.pack(fill="x", pady=(8, 0))
        ttk.Button(bot, text="Select all", command=lambda: self.rtree.selection_set(self.rtree.get_children())).pack(side="left")
        ttk.Button(bot, text="Select none", command=lambda: self.rtree.selection_remove(self.rtree.selection())).pack(side="left", padx=6)
        self.bin = tk.StringVar(value=self.cfg.get("bin", "bin"))
        ttk.Radiobutton(bot, text="Move to Recycle Bin", value="bin", variable=self.bin).pack(side="left", padx=(20, 6))
        ttk.Radiobutton(bot, text="Delete permanently", value="perm", variable=self.bin).pack(side="left")
        self.rinfo = tk.StringVar()
        ttk.Label(bot, textvariable=self.rinfo).pack(side="left", padx=16)
        ttk.Button(bot, text="Delete selected", command=self.rar_delete).pack(side="right")

    def add_folder(self):
        p = filedialog.askdirectory()
        if p:
            self.folders.insert("end", os.path.normpath(p))
            self.save_folders()

    def rm_folder(self):
        for i in reversed(self.folders.curselection()):
            self.folders.delete(i)
        self.save_folders()

    def qb_paths(self):
        if not self.torrents:
            return messagebox.showinfo("qBittorrent", "Connect to qBittorrent in the first tab first.")
        have = set(self.folders.get(0, "end"))
        for p in sorted({os.path.normpath(t["save_path"]) for t in self.torrents if t.get("save_path")}):
            if p not in have and os.path.isdir(p):
                self.folders.insert("end", p)
        self.save_folders()

    def save_folders(self):
        self.cfg["folders"] = list(self.folders.get(0, "end"))
        save_cfg(self.cfg)

    def rar_scan(self):
        roots = [p for p in self.folders.get(0, "end") if os.path.isdir(p)]
        if not roots:
            return messagebox.showinfo("No folders", "Add at least one folder to scan.")
        self.status.set("Scanning for RAR archives...")

        def work():
            try:
                items = scan_rars(roots, self.recursive.get())
                self.after(0, lambda: self._rar_done(items))
            except Exception as e:
                self.after(0, lambda: self.status.set(f"✗ {e}"))
        threading.Thread(target=work, daemon=True).start()

    def _rar_done(self, items):
        self.rar_items = items
        self.rar_fill()
        self.status.set(f"Found {len(items)} RAR sets · {human(sum(i['size'] for i in items))}")

    def protected_dirs(self):
        if not (self.protect.get() and self.torrents):
            return []
        return [os.path.normcase(os.path.normpath(t.get("content_path") or os.path.join(t.get("save_path", ""), t["name"])))
                for t in self.torrents]

    def rar_fill(self):
        self.cfg["rmode"] = self.smart.get()
        save_cfg(self.cfg)
        self.rtree.delete(*self.rtree.get_children())
        prot = self.protected_dirs()
        for i, it in enumerate(self.rar_items):
            if self.smart.get() == "smart" and it["status"] != "yes":
                continue
            folder_n = os.path.normcase(os.path.normpath(it["folder"]))
            if any(folder_n == p or folder_n.startswith(p + os.sep) for p in prot):
                continue
            if any(os.path.normcase(os.path.normpath(x)) in prot for x in it["paths"]):
                continue
            label = {"yes": "✓ Yes", "maybe": "? Partly", "no": "✗ Not found"}[it["status"]] + f" - {it['why']}"
            self.rtree.insert("", "end", iid=str(i), tags=(it["status"],),
                              values=(it["name"], it["count"], human(it["size"]), label, it["folder"]))
        self.rar_sel_info()

    def rar_sel_info(self):
        sel = self.rtree.selection()
        size = sum(self.rar_items[int(i)]["size"] for i in sel)
        shown = self.rtree.get_children()
        self.rinfo.set(f"Selected: {len(sel)} · {human(size)}" if sel else
                       f"{len(shown)} shown · {human(sum(self.rar_items[int(i)]['size'] for i in shown))}")

    def rar_delete(self):
        sel = list(self.rtree.selection())
        if not sel:
            return messagebox.showinfo("Nothing selected", "Select archives in the list first.")
        to_bin = self.bin.get() == "bin"
        self.cfg["bin"] = self.bin.get()
        save_cfg(self.cfg)
        items = [self.rar_items[int(i)] for i in sel]
        paths = [p for it in items for p in it["paths"]]
        size = sum(it["size"] for it in items)
        not_done = sum(1 for it in items if it["status"] != "yes")
        net = any(is_network(p) for p in paths)
        msg = f"Delete {len(items)} RAR sets ({len(paths)} files, {human(size)})?\n\n"
        msg += "They go to the Recycle Bin." if to_bin else "⚠ They are deleted permanently."
        if to_bin and net:
            msg += "\nNote: files on network drives (NAS) usually skip the Recycle Bin."
        if not_done:
            msg += f"\n\n⚠ {not_done} of them were NOT confirmed as extracted."
        if not messagebox.askyesno("Confirm", msg, icon="warning"):
            return
        try:
            errs = delete_paths(paths, to_bin)
        except RuntimeError as e:
            return self.status.set(f"✗ {e}")
        done_ids = set(sel)
        self.rar_items = [it for i, it in enumerate(self.rar_items) if str(i) not in done_ids]
        self.rar_fill()
        self.status.set(f"✓ Deleted {len(paths) - len(errs)} files · freed about {human(size)}" + (f" · {len(errs)} errors" if errs else ""))
        if errs:
            messagebox.showwarning("Some files were not deleted", "\n".join(errs[:20]))

    # ---------------- helpers
    def sort(self, tree, col):
        rows = [(tree.set(k, col), k) for k in tree.get_children("")]
        def key(v):
            s = v[0]
            m = re.match(r"([\d.]+) (B|KB|MB|GB|TB)$", s)
            if m:
                return float(m[1]) * 1024 ** ("B KB MB GB TB".split().index(m[2]))
            try:
                return float(s)
            except ValueError:
                return s.lower()
        rev = getattr(tree, "_rev", {}).get(col, False)
        rows.sort(key=key, reverse=not rev)
        for i, (_v, k) in enumerate(rows):
            tree.move(k, "", i)
        tree._rev = {col: not rev}


if __name__ == "__main__":
    App().mainloop()
