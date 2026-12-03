# -*- coding: utf-8 -*-
"""
כתוביות מכתובית - לסרטים ולסדרות שיש לך במחשב
------------------------------------------------
גוררים סרט / פרק / תיקייה על "ktuvit-drop.bat"
(או לחיצה כפולה על הקובץ הזה וגרירת תיקייה לחלון).
לכל סרט שאין לידו כתוביות - מחפש בכתובית, בוחר את הגרסה הכי מתאימה
לשם הקובץ, ושומר אותה ליד הסרט באותו שם (הנגן טוען אותה לבד).
"""
import os, re, sys, json, time, difflib, subprocess

def ensure(mod, pkg):
    try:
        __import__(mod)
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
ensure("requests", "requests")
ensure("bs4", "beautifulsoup4")
import requests
from bs4 import BeautifulSoup

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    ensure("bidi", "python-bidi")
    from bidi.algorithm import get_display
    _p = print
    def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
    _i = input
    def input(p=""): return _i(get_display(p))
except Exception:
    pass

SITE = "https://www.ktuvit.me/"
VIDEO = (".mkv", ".mp4", ".avi", ".mov", ".wmv", ".m4v", ".ts")
WAIT = 3            # שניות בין בקשות - כדי לא להעמיס על האתר
CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ktuvit_subs.json")

# ---------- פרטי התחברות ----------
HOW_TO = """
צריך פעם אחת את פרטי ההתחברות שלך לכתובית:
 1. פתח את ktuvit.me בדפדפן (Edge או Chrome) והתנתק אם אתה מחובר.
 2. לחץ F12 -> לשונית Network (רשת).
 3. התחבר לאתר עם המייל והסיסמה שלך.
 4. ברשימה ב-Network לחץ על השורה Login.
 5. לחץ על Payload (מטען) - יופיעו Email ו-Password.
 6. העתק את ה-Password משם (זו סיסמה מוצפנת - ארוכה ומוזרה, זה תקין).
"""

def load_login():
    try:
        c = json.load(open(CONFIG, encoding="utf-8"))
        if c.get("email") and c.get("password"):
            return c
    except Exception:
        pass
    print(HOW_TO)
    email = input("המייל שלך בכתובית: ").strip()
    pw = input("ה-Password המוצפן מה-Payload: ").strip().strip('"')
    c = {"email": email, "password": pw}
    json.dump(c, open(CONFIG, "w", encoding="utf-8"))
    return c

def parse_d(r, field, default=None):
    j = r.json()
    d = json.loads(j["d"]) if isinstance(j.get("d"), str) else (j.get("d") or {})
    return d.get(field, default)

class Ktuvit:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": "Mozilla/5.0", "Content-Type": "application/json",
                               "Accept-Language": "he,en;q=0.8"})
        self.last = 0

    def _wait(self):
        dt = time.time() - self.last
        if dt < WAIT:
            time.sleep(WAIT - dt)
        self.last = time.time()

    def login(self, c):
        self._wait()
        r = self.s.post(SITE + "Services/MembershipService.svc/Login",
                        json={"request": {"Email": c["email"], "Password": c["password"]}},
                        allow_redirects=False, timeout=15)
        ok = False
        try:
            ok = parse_d(r, "IsSuccess", False)
        except Exception:
            pass
        if not ok:
            return False
        m = re.search(r"Login=([^;]+)", r.headers.get("set-cookie", ""))
        if m:
            self.s.cookies.set("Login", m.group(1), domain="www.ktuvit.me")
        return True

    def search(self, title, year="", series=False):
        q = {"FilmName": title, "Actors": [], "Studios": [], "Directors": [], "Genres": [],
             "Countries": [], "Languages": [], "Year": year or "", "Rating": [], "Page": 1,
             "SearchType": "1" if series else "0", "WithSubsOnly": False}
        self._wait()
        r = self.s.post(SITE + "Services/ContentProvider.svc/SearchPage_search", json={"request": q}, timeout=15)
        films = parse_d(r, "Films", []) if r.content else []
        if not films and year:                       # לפעמים אין שנה באתר
            return self.search(title, "", series)
        return films

    def movie_subs(self, film_id):
        self._wait()
        r = self.s.get(SITE + "MovieInfo.aspx?ID=" + film_id, timeout=15)
        html = BeautifulSoup(r.content, "html.parser")
        out = []
        for row in html.select("table#subtitlesList tbody > tr"):
            td = row.find_all("td")
            if len(td) > 5:
                a = td[5].find("a", attrs={"data-subtitle-id": True})
                if a:
                    out.append((td[0].get_text().strip().split("\n")[0], a["data-subtitle-id"]))
        return out

    def episode_subs(self, series_id, season, episode):
        self._wait()
        r = self.s.get(SITE + f"Services/GetModuleAjax.ashx?moduleName=SubtitlesList&SeriesID={series_id}"
                              f"&Season={season}&Episode={episode}", timeout=15)
        if len(r.content) < 10:
            return []
        out = []
        for row in BeautifulSoup(r.content, "html.parser")("tr"):
            td = row.find_all("td")
            if len(td) > 5:
                i = td[5].find("input", attrs={"data-sub-id": True})
                if i:
                    out.append((td[0].get_text().strip().split("\n")[0], i["data-sub-id"]))
        return out

    def download(self, film_id, sub_id):
        """מבקש מזהה הורדה ומוריד מיד (המזהה פג מהר). עד 3 ניסיונות."""
        for attempt in range(3):
            self._wait()
            r = self.s.post(SITE + "Services/ContentProvider.svc/RequestSubtitleDownload",
                            json={"request": {"FilmID": film_id, "SubtitleID": sub_id, "FontSize": 0,
                                              "FontColor": "", "PredefinedLayout": -1}}, timeout=15)
            ident = parse_d(r, "DownloadIdentifier")
            if not ident:
                continue
            # בלי המתנה כאן - ההורדה חייבת לבוא מיד אחרי קבלת המזהה
            r = self.s.get(SITE + "Services/DownloadFile.ashx?DownloadIdentifier=" + ident,
                           headers={"Content-Type": None}, timeout=30)
            self.last = time.time()
            if r.content and b"-->" in r.content:      # קובץ כתוביות אמיתי
                return r.content
            time.sleep(2)
        return None

# ---------- זיהוי שם הסרט מתוך שם הקובץ ----------
def parse_name(path):
    """מחזיר (שם באנגלית, שנה, עונה, פרק, שם הגרסה)"""
    base = os.path.splitext(os.path.basename(path))[0]
    if " - " in base:                    # "שם בעברית - Name.2024.1080p..." (אחרי שינוי שמות)
        base = base.split(" - ")[-1]
    rel = base
    m = re.search(r"[. _-][Ss](\d{1,2})[Ee](\d{1,3})", base)
    season = episode = None
    if m:
        season, episode = int(m.group(1)), int(m.group(2))
        title = base[:m.start()]
    else:
        title = base
    y = re.search(r"[.( _-]((?:19|20)\d{2})(?=[.) _-]|$)", title)
    year = y.group(1) if y else ""
    if y:
        title = title[:y.start()]
    title = re.sub(r"[._]+", " ", title)
    title = re.sub(r"\s*\b(1080p|720p|2160p|4k|web|bluray|hebdub|hebsub)\b.*$", "", title, flags=re.I)
    return title.strip(" -"), year, season, episode, rel

def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

def pick_film(films, title, year):
    best, score = None, 0
    for f in films:
        names = [f.get("EngName", ""), f.get("HebName", ""), f.get("Name", "")]
        sc = max(difflib.SequenceMatcher(None, norm(title), norm(n)).ratio() for n in names)
        fy = str(f.get("ReleaseYear") or "")
        if year and fy:
            sc += 0.2 if fy == year else (0.05 if abs(int(fy) - int(year)) == 1 else -0.3)
        if sc > score:
            best, score = f, sc
    return best if score >= 0.7 else None

def pick_release(subs, rel):
    """הגרסה שהכי מתאימה לשם הקובץ (קבוצה, מקור, רזולוציה)"""
    r = norm(rel)
    grp = norm(re.split(r"[-]", rel)[-1]) if "-" in rel else ""
    def sc(name):
        n = norm(name)
        s = difflib.SequenceMatcher(None, r, n).ratio()
        if grp and grp in n.split():
            s += 0.5
        for k in ("2160p", "1080p", "720p", "bluray", "web dl", "webrip", "amzn", "nf"):
            if k in r and k in n:
                s += 0.05
        return s
    return max(subs, key=lambda x: sc(x[0])) if subs else None

def to_utf8(data):
    for enc in ("utf-8-sig", "cp1255"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", "replace")

# ---------- ראשי ----------
def collect(paths):
    vids = []
    for p in paths:
        p = p.strip().strip('"')
        if os.path.isfile(p) and p.lower().endswith(VIDEO):
            vids.append(p)
        elif os.path.isdir(p):
            for root, _, fs in os.walk(p):
                vids += [os.path.join(root, f) for f in sorted(fs) if f.lower().endswith(VIDEO)]
    return vids

def has_subs(v):
    b = os.path.splitext(v)[0]
    for e in (".srt", ".he.srt", ".heb.srt"):
        p = b + e
        if os.path.exists(p):
            try:
                if os.path.getsize(p) > 200 and b"-->" in open(p, "rb").read(5000):
                    return True
                os.remove(p)            # קובץ שגוי מניסיון קודם (הודעת שגיאה במקום כתוביות)
            except Exception:
                return True
    return False

def run(paths):
    vids = [v for v in collect(paths)]
    todo = [v for v in vids if not has_subs(v)]
    print(f"נמצאו {len(vids)} סרטים/פרקים, ל-{len(todo)} מהם אין כתוביות.")
    if not todo:
        return
    k = Ktuvit()
    c = load_login()
    if not k.login(c):
        print("ההתחברות לכתובית נכשלה. מוחק את הפרטים - הרץ שוב והזן אותם מחדש.")
        try: os.remove(CONFIG)
        except Exception: pass
        return
    print("מחובר לכתובית.\n")
    found = miss = 0
    cache = {}
    for v in todo:
        title, year, season, episode, rel = parse_name(v)
        series = season is not None
        label = f"{title} {year}" + (f" S{season:02}E{episode:02}" if series else "")
        print(f"• {label}")
        try:
            key = (title.lower(), year, series)
            if key not in cache:
                cache[key] = pick_film(k.search(title, year, series), title, year)
            film = cache[key]
            if not film:
                print("   לא נמצא בכתובית"); miss += 1; continue
            subs = k.episode_subs(film["ID"], season, episode) if series else k.movie_subs(film["ID"])
            best = pick_release(subs, rel)
            if not best:
                print("   אין כתוביות בעברית לסרט הזה עדיין"); miss += 1; continue
            data = k.download(film["ID"], best[1])
            if not data:
                print("   ההורדה נכשלה"); miss += 1; continue
            out = os.path.splitext(v)[0] + ".srt"
            with open(out, "w", encoding="utf-8-sig", newline="") as f:
                f.write(to_utf8(data))
            print(f"   נשמר ✓  (גרסה: {best[0]})")
            found += 1
        except Exception as e:
            print(f"   שגיאה: {e}"); miss += 1
    print(f"\nסיום: {found} כתוביות נשמרו, {miss} לא נמצאו.")

if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        line = input("גרור לכאן תיקייה או סרט ולחץ Enter: ").strip()
        args = re.findall(r'"[^"]+"|\S.*', line) if line else []
    if args:
        run(args)
    input("\nלחץ Enter לסגירה")
