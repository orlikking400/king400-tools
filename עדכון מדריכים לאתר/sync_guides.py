# -*- coding: utf-8 -*-
"""
עדכון מדריכים לאתר - king400

כל קובץ PDF שמכניסים לתיקייה "מדריכים" בשולחן העבודה עולה לבד לאזור "מדריכים"
באתר orlikking400.github.io: עם תמונה של העמוד הראשון, כותרת, תיאור ומספר עמודים.
קובץ שעודכן בתיקייה מתעדכן גם באתר.

  python sync_guides.py           בודק פעם אחת ומעלה מה שחדש
  python sync_guides.py --watch   רץ ברקע ובודק כל דקה (להפעלה אוטומטית עם Windows)

דרישות: Python 3.10+, Git for Windows, pip install pymupdf
"""
import datetime, hashlib, json, os, re, shutil, subprocess, sys, time

REPO_URL = "https://github.com/orlikking400/orlikking400.github.io"
SITE = "https://orlikking400.github.io/#guides"
DATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "king400")
REPO = os.path.join(DATA, "site-repo")
LOG = os.path.join(DATA, "sync_guides.log")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
QUIET = "--watch" in sys.argv


def desktop_dir():
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


GUIDES_DIR = os.environ.get("KING400_GUIDES_DIR") or os.path.join(desktop_dir(), "מדריכים")


def log(msg):
    line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    if not QUIET:
        try:
            print(msg, flush=True)
        except Exception:
            pass
    os.makedirs(DATA, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def git(*args, check=True):
    p = subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=NO_WINDOW)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip()


def ensure_repo():
    if not shutil.which("git"):
        raise RuntimeError("Git is not installed. Run 'התקנה ראשונה.bat' first.")
    if not os.path.isdir(os.path.join(REPO, ".git")):
        log("מוריד את האתר בפעם הראשונה...")
        os.makedirs(DATA, exist_ok=True)
        p = subprocess.run(["git", "clone", "--depth", "1", REPO_URL, REPO], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        if p.returncode != 0:
            raise RuntimeError("git clone: " + (p.stderr or p.stdout).strip())
    if not git("config", "user.name", check=False):
        git("config", "user.name", "king400")
        git("config", "user.email", "orlikking400@users.noreply.github.com")
    git("fetch", "--depth", "1", "origin", "main")
    git("reset", "--hard", "origin/main")


# ---------------------------------------------------------------------------
# Reading a PDF
# ---------------------------------------------------------------------------
BIDI = re.compile(r"[‎‏‪-‮⁦-⁩]")


def clean(s):
    return re.sub(r"\s+", " ", BIDI.sub("", s or "")).strip()


def strip_guide_word(s):
    s = clean(s)
    s = re.sub(r"^מדריך\s*[:\-–_]?\s*", "", s)
    return s.strip(" :-–_") or s


def pdf_info(path, thumb_out):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    with fitz.open(path) as doc:
        pages = doc.page_count
        meta_title = clean((doc.metadata or {}).get("title", ""))
        page = doc[0]
        pix = page.get_pixmap(dpi=70)
        pix.save(thumb_out, jpg_quality=82)
        lines = [clean(l) for l in page.get_text("text").splitlines()]
    lines = [l for l in lines if l and not re.fullmatch(r"[\W\d_]+", l)]
    stem = os.path.splitext(os.path.basename(path))[0]
    bad_meta = not meta_title or meta_title.lower().endswith((".html", ".htm", ".docx")) or meta_title.lower() in ("untitled", "guide")
    title = strip_guide_word(meta_title if not bad_meta else re.sub(r"[_]+", " ", stem))
    title = title.replace(" - ", " · ") if bad_meta else title
    desc = ""
    for l in lines[1:12]:
        # Lines that mix Hebrew with English or numbers often come out of a PDF in the wrong order,
        # so only a pure Hebrew line is used as the description.
        if (len(l) >= 30 and not re.search(r"[A-Za-z0-9]", l) and not l.startswith(("תוכן", "שלב"))
                and strip_guide_word(l) != title):
            desc = l
            break
    if len(desc) > 170:
        desc = desc[:167].rsplit(" ", 1)[0] + "…"
    text = " ".join(lines).lower() + " " + title.lower()
    cat = "Android" if re.search(r"android|אנדרואיד|טלפון|פיקסל|pixel|shizuku|apk|וואטסאפ", text) else "Windows 11"
    return {"pages": pages, "title": title, "desc": desc, "cat": cat}


def slug_for(name, taken):
    stem = os.path.splitext(name)[0].lower()
    words = re.findall(r"[a-z0-9]+", stem)
    base = "-".join(words)[:50].strip("-")
    if len(base) < 3:
        base = "guide-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


# ---------------------------------------------------------------------------
def pending(pdfs):
    try:
        with open(os.path.join(REPO, "guides", "guides.json"), encoding="utf-8") as f:
            known = {g.get("src", "").lower(): g.get("updated", 0) for g in json.load(f)}
    except (OSError, ValueError):
        return True
    now = time.time()
    for name in pdfs:
        m = os.path.getmtime(os.path.join(GUIDES_DIR, name))
        if now - m >= 30 and m > known.get(name.lower(), -1) + 2:
            return True
    return False


def sync_once():
    if not os.path.isdir(GUIDES_DIR):
        os.makedirs(GUIDES_DIR, exist_ok=True)
        log(f"נוצרה התיקייה {GUIDES_DIR}. שים בה קובצי PDF של מדריכים.")
        return 0
    pdfs = sorted(f for f in os.listdir(GUIDES_DIR) if f.lower().endswith(".pdf"))
    if QUIET and os.path.isfile(os.path.join(REPO, "guides", "guides.json")) and not pending(pdfs):
        return 0  # nothing new - don't touch the network
    ensure_repo()
    gdir = os.path.join(REPO, "guides")
    os.makedirs(gdir, exist_ok=True)
    jpath = os.path.join(gdir, "guides.json")
    try:
        with open(jpath, encoding="utf-8") as f:
            guides = json.load(f)
    except (OSError, ValueError):
        guides = []
    by_src = {g.get("src", "").lower(): g for g in guides}
    taken = {g["id"] for g in guides}
    changed = []
    now = time.time()
    for name in pdfs:
        src = os.path.join(GUIDES_DIR, name)
        mtime = os.path.getmtime(src)
        if now - mtime < 30:
            continue  # still being written / synced - next round
        g = by_src.get(name.lower())
        if g and mtime <= g.get("updated", 0) + 2:
            continue
        gid = g["id"] if g else slug_for(name, taken)
        taken.add(gid)
        shutil.copy2(src, os.path.join(gdir, gid + ".pdf"))
        try:
            info = pdf_info(src, os.path.join(gdir, gid + ".jpg"))
        except Exception as e:
            log(f"✗ לא הצלחתי לקרוא את {name}: {e}")
            continue
        if g:
            g.update(pages=info["pages"], updated=int(mtime))
            log(f"↻ עודכן: {name}")
            changed.append(f"Update guide: {g['t'].get('en') or gid}")
        else:
            g = {"id": gid, "src": name, "t": {"he": info["title"], "en": info["title"]},
                 "d": {"he": info["desc"], "en": info["desc"]}, "cat": info["cat"],
                 "pages": info["pages"], "updated": int(mtime)}
            guides.append(g)
            by_src[name.lower()] = g
            log(f"+ נוסף: {name}  →  {info['title']}")
            changed.append(f"Add guide: {gid}")
    if not changed:
        if not QUIET:
            log("אין מדריכים חדשים. הכול כבר באתר.")
        return 0
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(guides, f, ensure_ascii=False, indent=1)
    git("add", "guides")
    msg = changed[0] if len(changed) == 1 else f"Update guides ({len(changed)} files)"
    git("commit", "-m", msg + "\n\n" + "\n".join(changed))
    git("push", "origin", "HEAD:main")
    log(f"✓ עלה לאתר ({len(changed)}). יופיע תוך כמה דקות ב-{SITE}")
    return len(changed)


def main():
    if "--watch" in sys.argv:
        log("מצב רקע: בודק את תיקיית המדריכים כל דקה.")
        while True:
            try:
                sync_once()
            except Exception as e:
                log(f"✗ {e}")
            time.sleep(60)
    try:
        sync_once()
    except Exception as e:
        log(f"✗ {e}")


if __name__ == "__main__":
    main()
