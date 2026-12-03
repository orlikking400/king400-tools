# -*- coding: utf-8 -*-
"""מוצא עטיפות אלבום (קדמית + אחורית) עם התאמה חכמה.
מקורות: Deezer, iTunes (קדמי), Cover Art Archive (קדמי + אחורי).
מזהה אמן/אלבום מהתגיות או משם התיקייה, בוחר את ההתאמה הקרובה ביותר,
מוריד עטיפות, שומר בתיקייה ומטביע את הקדמית בשירים."""
import os, sys, json, time, difflib, urllib.request, urllib.parse, re

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

if os.name == "nt":
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleMode(k.GetStdHandle(-11), 7)
    except Exception:
        pass

def ensure(mod, pip_name=None):
    try:
        __import__(mod)
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                        pip_name or mod], check=False)

ensure("mutagen")
ensure("bidi", "python-bidi")

try:
    from bidi.algorithm import get_display
    def H(s): return get_display(str(s))
except Exception:
    def H(s): return str(s)

from mutagen import File as MFile

GREEN = "\033[92m"; YELLOW = "\033[93m"; RED = "\033[91m"
CYAN = "\033[96m"; GRAY = "\033[90m"; BOLD = "\033[1m"; RESET = "\033[0m"

AUDIO_EXT = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".wma", ".aac", ".mp4"}
UA = {"User-Agent": "MediaTools-CoverFinder/2.0 ( personal use )"}
ACCEPT = 0.52  # סף התאמה


def http_json(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def http_bytes(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"[\(\[].*?[\)\]]", " ", s)
    s = re.sub(r"\b(disc|cd|part|vol|volume|דיסק|חלק|אלבום)\s*\d*\b", " ", s)
    s = re.sub(r"\b(19|20)\d{2}\b", " ", s)
    s = re.sub(r"[^\w֐-׿]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def match_score(want_album, want_artist, cand_title, cand_artist):
    a = difflib.SequenceMatcher(None, norm(want_album), norm(cand_title)).ratio()
    if want_artist and cand_artist:
        b = difflib.SequenceMatcher(None, norm(want_artist), norm(cand_artist)).ratio()
        # בונוס אם שם האמן מוכל
        if norm(want_artist) and norm(want_artist) in norm(cand_artist):
            b = max(b, 0.9)
        return 0.65 * a + 0.35 * b
    return a


def read_tags(path):
    try:
        f = MFile(path, easy=True)
        if not f:
            return None, None
        album = (f.get("album") or [None])[0]
        artist = (f.get("albumartist") or f.get("artist") or [None])[0]
        return artist, album
    except Exception:
        return None, None


def parse_folder(name):
    m = re.split(r"\s*[-–—]\s*", name, maxsplit=1)
    if len(m) == 2 and m[0].strip() and m[1].strip():
        return m[0].strip(), m[1].strip()
    return None, name.strip()


def album_folders(root):
    found = []
    for cur, _, names in os.walk(root):
        if any(os.path.splitext(n)[1].lower() in AUDIO_EXT for n in names):
            found.append(cur)
    return found


# ---------- מקורות קדמי ----------
def deezer_candidates(query):
    try:
        url = "https://api.deezer.com/search/album?" + urllib.parse.urlencode(
            {"q": query, "limit": 15})
        data = http_json(url)
    except Exception:
        return []
    out = []
    for d in data.get("data", []):
        out.append((d.get("title"), (d.get("artist") or {}).get("name"),
                    d.get("cover_xl") or d.get("cover_big")))
    return out


def itunes_candidates(query):
    out = []
    for ctry in ("IL", "US"):
        try:
            url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
                {"term": query, "entity": "album", "limit": 10, "country": ctry})
            data = http_json(url)
        except Exception:
            continue
        for d in data.get("results", []):
            a100 = d.get("artworkUrl100", "")
            hi = re.sub(r"/\d+x\d+bb", "/1200x1200bb", a100) if a100 else ""
            out.append((d.get("collectionName"), d.get("artistName"), hi or a100))
    return out


def best_front(artist, album):
    queries = []
    if artist:
        queries += [f"{artist} {album}", f'artist:"{artist}" album:"{album}"']
    queries += [album]
    best = None  # (score, title, artist, url, source)
    for q in queries:
        for src_name, fn in (("Deezer", deezer_candidates), ("iTunes", itunes_candidates)):
            for title, cart, url in fn(q):
                if not url:
                    continue
                sc = match_score(album, artist, title, cart)
                if best is None or sc > best[0]:
                    best = (sc, title, cart, url, src_name)
        if best and best[0] >= 0.75:
            break
    return best


# ---------- עטיפה אחורית: Cover Art Archive ----------
def mb_releases(artist, album):
    parts = []
    if artist:
        parts.append(f'artist:"{artist}"')
    if album:
        parts.append(f'release:"{album}"')
    query = " AND ".join(parts) if parts else (album or "")
    try:
        url = "https://musicbrainz.org/ws/2/release/?" + urllib.parse.urlencode(
            {"query": query, "fmt": "json", "limit": 8})
        data = http_json(url)
        time.sleep(1.1)
        return [r["id"] for r in data.get("releases", []) if r.get("id")]
    except Exception:
        return []


def caa_back(mbid):
    try:
        data = http_json(f"https://coverartarchive.org/release/{mbid}")
    except Exception:
        return None
    for img in data.get("images", []):
        types = [t.lower() for t in img.get("types", [])]
        if img.get("back") or "back" in types:
            thumbs = img.get("thumbnails", {}) or {}
            url = thumbs.get("1200") or thumbs.get("large") or thumbs.get("500") or img.get("image")
            if url:
                try:
                    return http_bytes(url)
                except Exception:
                    return None
    return None


def find_back(artist, album):
    for mbid in mb_releases(artist, album):
        b = caa_back(mbid)
        if b:
            return b
    return None


# ---------- הטבעה ----------
def embed_front(path, img):
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".mp3":
            from mutagen.id3 import ID3, APIC
            try:
                tags = ID3(path)
            except Exception:
                tags = ID3()
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=img))
            tags.save(path)
        elif ext in (".m4a", ".mp4", ".aac"):
            from mutagen.mp4 import MP4, MP4Cover
            a = MP4(path)
            a["covr"] = [MP4Cover(img, imageformat=MP4Cover.FORMAT_JPEG)]
            a.save()
        elif ext == ".flac":
            from mutagen.flac import FLAC, Picture
            a = FLAC(path)
            pic = Picture(); pic.type = 3; pic.mime = "image/jpeg"; pic.data = img
            a.clear_pictures(); a.add_picture(pic); a.save()
        else:
            return False
        return True
    except Exception as e:
        print(RED + H(f"     נכשל: {os.path.basename(path)} ({e})") + RESET)
        return False


def process(folder):
    songs = [os.path.join(folder, n) for n in sorted(os.listdir(folder))
             if os.path.splitext(n)[1].lower() in AUDIO_EXT
             and os.path.isfile(os.path.join(folder, n))]
    if not songs:
        return
    artist, album = None, None
    for s in songs:
        artist, album = read_tags(s)
        if album:
            break
    # גיבוי משם התיקייה
    f_artist, f_album = parse_folder(os.path.basename(folder))
    if not artist:
        artist = f_artist
    if not album:
        album = f_album

    print()
    print(BOLD + H(f"אלבום: {album}" + (f"  |  אמן: {artist}" if artist else "")) + RESET)

    best = best_front(artist, album)
    front = None
    if best:
        sc, title, cart, url, src = best
        tag = "✓" if sc >= ACCEPT else "?"
        col = CYAN if sc >= ACCEPT else YELLOW
        print(col + H(f"   {tag} {src}: {cart} - {title}  (התאמה {int(sc*100)}%)") + RESET)
        if sc >= ACCEPT:
            try:
                front = http_bytes(url)
            except Exception:
                front = None

    back = find_back(artist, album)

    if not front and not back:
        print(RED + H("   לא נמצאה עטיפה מתאימה.") + RESET)
        print(YELLOW + H("   שים ידנית cover.jpg (ו-back.jpg) בתיקייה.") + RESET)
        return

    if front:
        with open(os.path.join(folder, "cover.jpg"), "wb") as f:
            f.write(front)
        print(GREEN + H(f"   נשמרה עטיפה קדמית: cover.jpg ({len(front)//1024}KB)") + RESET)
    if back:
        with open(os.path.join(folder, "back.jpg"), "wb") as f:
            f.write(back)
        print(GREEN + H(f"   נשמרה עטיפה אחורית: back.jpg ({len(back)//1024}KB)") + RESET)
    else:
        print(GRAY + H("   (לא נמצאה עטיפה אחורית)") + RESET)

    if front:
        try:
            ans = input(H("   להטביע את הקדמית בכל השירים? (Enter=כן, s=רק לשמור): ")).strip().lower()
        except Exception:
            ans = ""
        if ans != "s":
            ok = sum(1 for s in songs if embed_front(s, front))
            print(GREEN + H(f"   הוטבעה עטיפה ב-{ok} שירים.") + RESET)


def run(args):
    targets = sorted(set(sum([album_folders(a) for a in args if os.path.isdir(a)], [])))
    if not targets:
        print(H("גרור תיקיית אלבום (או תיקיית-על עם כמה אלבומים) על הקובץ."))
        return
    print(BOLD + H(f"נמצאו {len(targets)} אלבומים לעיבוד.") + RESET)
    for t in targets:
        try:
            process(t)
        except Exception as e:
            print(RED + H(f"שגיאה בתיקייה {t}: {e}") + RESET)
    print()
    print(BOLD + GREEN + H("סיימתי!") + RESET)


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as e:
        print(H(f"שגיאה: {e}"))
        import traceback; traceback.print_exc()
