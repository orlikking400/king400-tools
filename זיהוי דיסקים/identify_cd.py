# -*- coding: utf-8 -*-
"""
זיהוי דיסקים - king400

מכניסים דיסק לצורב, והכלי מזהה את האלבום ואת שמות השירים (עדיפות לעברית).
מקורות: MusicBrainz ו-GnuDB (המאגר שהחליף את FreeDB / CDDB).

הפעלה:
  python identify_cd.py              מחכה לדיסקים: כל דיסק שנכנס מזוהה אוטומטית
  python identify_cd.py "תיקייה"     משנה שמות ומתייג שירים שכבר הועתקו מהדיסק (רצועה 1, 2...)
                                     לפי הדיסק האחרון שזוהה
  python identify_cd.py --once       מזהה את הדיסק שבצורב ויוצא

בלי ספריות חיצוניות לזיהוי. לתיוג קבצים צריך: pip install mutagen
"""
import base64, ctypes, hashlib, json, os, re, sys, time, unicodedata
import urllib.parse, urllib.request
from ctypes import wintypes

APP = "king400-cd-identify/1.0 ( https://github.com/orlikking400/king400-tools )"
HEB = re.compile(r"[֐-׿]")
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "king400")
LAST_FILE = os.path.join(DATA_DIR, "cd-last.json")
OUT_DIR = os.path.join(os.path.expanduser("~"), "Music", "דיסקים שזוהו")
AUDIO_EXT = {".mp3", ".flac", ".m4a", ".wma", ".wav", ".ogg", ".opus", ".aac"}

if os.name == "nt":
    os.system("")  # enable ANSI colours in the Windows console
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

G, Y, R, C, D, X = "\033[92m", "\033[93m", "\033[91m", "\033[96m", "\033[90m", "\033[0m"


def heb_print(s=""):
    print(s, flush=True)


# --------------------------------------------------------------------------
# Reading the CD table of contents (Windows)
# --------------------------------------------------------------------------
class TRACK_DATA(ctypes.Structure):
    _fields_ = [("Reserved", ctypes.c_ubyte), ("ControlAdr", ctypes.c_ubyte),
                ("TrackNumber", ctypes.c_ubyte), ("Reserved1", ctypes.c_ubyte),
                ("Address", ctypes.c_ubyte * 4)]


class CDROM_TOC(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ubyte * 2), ("FirstTrack", ctypes.c_ubyte),
                ("LastTrack", ctypes.c_ubyte), ("TrackData", TRACK_DATA * 100)]


IOCTL_CDROM_READ_TOC = 0x00024000
GENERIC_READ = 0x80000000
FILE_SHARE_READ, FILE_SHARE_WRITE = 1, 2
OPEN_EXISTING = 3
DRIVE_CDROM = 5


def cd_drives():
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    out = []
    for i in range(26):
        if mask & (1 << i):
            letter = chr(65 + i)
            if k32.GetDriveTypeW(f"{letter}:\\") == DRIVE_CDROM:
                out.append(letter)
    return out


def read_toc(letter):
    """Returns a dict with the audio session TOC, or None if there is no audio disc."""
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    h = k32.CreateFileW(f"\\\\.\\{letter}:", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                        None, OPEN_EXISTING, 0, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        toc = CDROM_TOC()
        ret = wintypes.DWORD()
        ok = k32.DeviceIoControl(wintypes.HANDLE(h), IOCTL_CDROM_READ_TOC, None, 0,
                                 ctypes.byref(toc), ctypes.sizeof(toc), ctypes.byref(ret), None)
        if not ok:
            return None
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))

    first, last = toc.FirstTrack, toc.LastTrack
    tracks = []  # (number, offset_frames, is_data)
    for i in range(last - first + 2):  # +1 for the lead-out entry (track 0xAA)
        td = toc.TrackData[i]
        a = td.Address
        frames = a[1] * 60 * 75 + a[2] * 75 + a[3]
        tracks.append((td.TrackNumber, frames, bool(td.ControlAdr & 0x04)))
    return toc_from_tracks(first, tracks)


def toc_from_tracks(first, tracks):
    """tracks = list of (number, offset, is_data) including the lead-out (number 0xAA) last."""
    leadout_full = tracks[-1][1]
    real = tracks[:-1]
    # For the CDDB id, all tracks (audio + data) and the real lead-out are used.
    all_offsets = [t[1] for t in real]
    audio = [t for t in real if not t[2]]
    if not audio:
        return None
    # Enhanced CD (audio + data track at the end): MusicBrainz ends the audio
    # session 11400 frames before the data track starts.
    if real[-1][2] and len(audio) < len(real):
        leadout_audio = real[len(audio)][1] - 11400
    else:
        leadout_audio = leadout_full
    return {
        "first": audio[0][0],
        "last": audio[-1][0],
        "offsets": [t[1] for t in audio],
        "leadout": leadout_audio,
        "all_offsets": all_offsets,
        "leadout_full": leadout_full,
    }


# --------------------------------------------------------------------------
# Disc IDs
# --------------------------------------------------------------------------
def musicbrainz_id(toc):
    s = "%02X%02X" % (toc["first"], toc["last"])
    offs = [toc["leadout"]] + toc["offsets"]
    offs += [0] * (100 - len(offs))
    s += "".join("%08X" % o for o in offs)
    b = base64.b64encode(hashlib.sha1(s.encode("ascii")).digest()).decode("ascii")
    return b.replace("+", ".").replace("/", "_").replace("=", "-")


def mb_toc_string(toc):
    return " ".join(str(x) for x in [toc["first"], toc["last"], toc["leadout"]] + toc["offsets"])


def cddb_id(toc):
    offs = toc["all_offsets"]

    def digit_sum(n):
        return sum(int(c) for c in str(n))

    n = sum(digit_sum(o // 75) for o in offs)
    t = toc["leadout_full"] // 75 - offs[0] // 75
    return "%08x" % (((n % 255) << 24) | (t << 8) | len(offs))


def track_lengths(toc):
    ends = toc["offsets"][1:] + [toc["leadout"]]
    return [round((e - s) / 75) for s, e in zip(toc["offsets"], ends)]


# --------------------------------------------------------------------------
# Online lookups
# --------------------------------------------------------------------------
def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": APP, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fix_mojibake(s):
    """Old CDDB entries are often Windows-1255 Hebrew read as Latin-1. Repair them."""
    if not s or HEB.search(s):
        return s
    if re.search(r"[À-ÿ]", s):
        try:
            t = s.encode("latin-1").decode("cp1255")
            if HEB.search(t):
                return t
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return s


def lookup_musicbrainz(toc):
    disc_id = musicbrainz_id(toc)
    url = ("https://musicbrainz.org/ws/2/discid/" + urllib.parse.quote(disc_id) +
           "?inc=recordings+artist-credits&fmt=json&toc=" + urllib.parse.quote(mb_toc_string(toc)))
    try:
        data = json.loads(http_get(url).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return []
        raise
    ntracks = len(toc["offsets"])
    results = []

    def credit(ac):
        return "".join(a.get("name", "") + a.get("joinphrase", "") for a in (ac or []))

    if "releases" in data:
        for rel in data["releases"]:
            album_artist = credit(rel.get("artist-credit"))
            medium = None
            for m in rel.get("media", []):
                if any(d.get("id") == disc_id for d in m.get("discs", [])):
                    medium = m
                    break
            if medium is None:
                cands = [m for m in rel.get("media", []) if m.get("track-count") == ntracks]
                medium = cands[0] if cands else None
            if not medium:
                continue
            tracks = []
            for t in medium.get("tracks", []):
                tracks.append({"title": t.get("title") or t.get("recording", {}).get("title", ""),
                               "artist": credit(t.get("artist-credit")) or album_artist})
            results.append({
                "source": "MusicBrainz", "album": rel.get("title", ""), "artist": album_artist,
                "year": (rel.get("date") or "")[:4], "country": rel.get("country") or "",
                "disc": medium.get("position"), "discs": len(rel.get("media", [])),
                "tracks": tracks, "url": "https://musicbrainz.org/release/" + rel.get("id", ""),
            })
    elif "tracks" in data:  # CD stub (added by users without a full release)
        results.append({
            "source": "MusicBrainz (stub)", "album": data.get("title", ""), "artist": data.get("artist", ""),
            "year": "", "country": "", "disc": None, "discs": 1,
            "tracks": [{"title": t.get("title", ""), "artist": t.get("artist") or data.get("artist", "")}
                       for t in data["tracks"]], "url": "",
        })
    return results


GNUDB = "https://gnudb.gnudb.org/~cddb/cddb.cgi"
HELLO = "king400+localhost+king400-cd+1.0"


def gnudb_cmd(cmd):
    url = f"{GNUDB}?cmd={cmd}&hello={HELLO}&proto=6"
    raw = http_get(url)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1255", errors="replace")


def lookup_gnudb(toc):
    offs = toc["all_offsets"]
    secs = toc["leadout_full"] // 75
    q = "cddb+query+" + cddb_id(toc) + "+" + str(len(offs)) + "+" + "+".join(map(str, offs)) + "+" + str(secs)
    resp = gnudb_cmd(q).splitlines()
    if not resp:
        return []
    code = resp[0][:3]
    matches = []
    if code == "200":
        parts = resp[0].split(" ", 3)
        matches.append((parts[1], parts[2]))
    elif code in ("210", "211"):
        for line in resp[1:]:
            if line.strip() == ".":
                break
            parts = line.split(" ", 2)
            if len(parts) >= 2:
                matches.append((parts[0], parts[1]))
    results = []
    for categ, did in matches[:6]:
        text = gnudb_cmd(f"cddb+read+{categ}+{did}")
        fields = {}
        for line in text.splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                fields[k] = fields.get(k, "") + v
        dtitle = fix_mojibake(fields.get("DTITLE", ""))
        artist, _, album = dtitle.partition(" / ")
        if not album:
            album, artist = artist, ""
        tracks = []
        for i in range(len(offs)):
            title = fix_mojibake(fields.get(f"TTITLE{i}", ""))
            t_artist = artist
            if " / " in title and artist.lower() in ("various", "various artists", "שונים", "אמנים שונים"):
                t_artist, _, title = title.partition(" / ")
            tracks.append({"title": title, "artist": t_artist})
        # Drop data tracks so the list lines up with the audio tracks.
        tracks = tracks[:len(toc["offsets"])]
        results.append({
            "source": "GnuDB", "album": album.strip(), "artist": artist.strip(),
            "year": fields.get("DYEAR", "").strip(), "country": "", "disc": None, "discs": 1,
            "tracks": tracks, "url": f"https://gnudb.org/cd/{categ[:2]}{did}",
        })
    return results


def hebrew_score(r):
    texts = [r["album"], r["artist"]] + [t["title"] for t in r["tracks"]]
    heb = sum(1 for s in texts if HEB.search(s or ""))
    named = sum(1 for t in r["tracks"] if t["title"] and not re.fullmatch(r"(track|רצועה)\s*\d+", t["title"], re.I))
    return (heb, named, r["source"].startswith("MusicBrainz"))


def identify(toc):
    found, errors = [], []
    for name, fn in (("MusicBrainz", lookup_musicbrainz), ("GnuDB", lookup_gnudb)):
        try:
            found += fn(toc)
        except Exception as e:  # network problems etc.
            errors.append(f"{name}: {e}")
        if name == "MusicBrainz":
            time.sleep(1)  # MusicBrainz asks for at most one request per second
    unique, keys = [], set()
    for r in found:
        k = (r["artist"], r["album"], tuple(t["title"] for t in r["tracks"]))
        if k not in keys:
            keys.add(k)
            unique.append(r)
    unique.sort(key=hebrew_score, reverse=True)
    return unique, errors


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
def fmt_len(s):
    return f"{s // 60}:{s % 60:02d}"


def show(r, lengths):
    heb_print(f"\n{G}💿  {r['artist']}  —  {r['album']}{X}" + (f"  ({r['year']})" if r["year"] else ""))
    if r.get("discs", 1) > 1 and r.get("disc"):
        heb_print(f"{D}   דיסק {r['disc']} מתוך {r['discs']}{X}")
    heb_print(f"{D}   מקור: {r['source']}{X}")
    for i, t in enumerate(r["tracks"], 1):
        ln = fmt_len(lengths[i - 1]) if i - 1 < len(lengths) else ""
        art = f"{D}  · {t['artist']}{X}" if t["artist"] and t["artist"] != r["artist"] else ""
        heb_print(f"  {i:2}. {t['title']}{art}  {D}{ln}{X}")


def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s or "").strip().rstrip(".")
    return s or "ללא שם"


def save(r, toc):
    os.makedirs(DATA_DIR, exist_ok=True)
    data = dict(r, mb_id=musicbrainz_id(toc), cddb_id=cddb_id(toc), lengths=track_lengths(toc))
    with open(LAST_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.makedirs(OUT_DIR, exist_ok=True)
    name = safe_name(f"{r['artist']} - {r['album']}")
    if r.get("discs", 1) > 1 and r.get("disc"):
        name += f" (דיסק {r['disc']})"
    path = os.path.join(OUT_DIR, name + ".txt")
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(f"{r['artist']} - {r['album']}" + (f" ({r['year']})" if r["year"] else "") + "\n\n")
        for i, t in enumerate(r["tracks"], 1):
            extra = f" - {t['artist']}" if t["artist"] and t["artist"] != r["artist"] else ""
            f.write(f"{i:02d}. {t['title']}{extra}\n")
        f.write(f"\nמקור: {r['source']} {r.get('url', '')}\n")
    return path


def choose(results):
    if len(results) == 1:
        return results[0]
    heb_print(f"\n{C}נמצאו {len(results)} התאמות:{X}")
    for i, r in enumerate(results, 1):
        heb = "עברית" if hebrew_score(r)[0] else "לועזית"
        heb_print(f"  {i}. {r['artist']} — {r['album']}  {D}[{r['source']} · {heb}]{X}")
    try:
        ans = input(f"איזו להציג? (Enter = 1): ").strip()
    except EOFError:
        ans = ""
    if ans.isdigit() and 1 <= int(ans) <= len(results):
        return results[int(ans) - 1]
    return results[0]


def handle_disc(letter, toc):
    lengths = track_lengths(toc)
    total = (toc["leadout"] - toc["offsets"][0]) // 75
    heb_print(f"\n{C}דיסק חדש בכונן {letter}:  {len(toc['offsets'])} רצועות · {fmt_len(total)} דקות{X}")
    heb_print(f"{D}MusicBrainz ID: {musicbrainz_id(toc)}   ·   CDDB: {cddb_id(toc)}{X}")
    heb_print("מחפש ב-MusicBrainz וב-GnuDB...")
    results, errors = identify(toc)
    for e in errors:
        heb_print(f"{Y}⚠ {e}{X}")
    if not results:
        heb_print(f"{R}✗ הדיסק לא נמצא במאגרים.{X}")
        heb_print("  אפשר להוסיף אותו ל-MusicBrainz (חינם) כדי שבפעם הבאה יזוהה:")
        heb_print(f"  https://musicbrainz.org/cdtoc/attach?toc={urllib.parse.quote(mb_toc_string(toc))}")
        return
    r = choose(results)
    show(r, lengths)
    if not hebrew_score(r)[0]:
        heb_print(f"\n{Y}השמות במאגר לא בעברית. אם יש לדיסק שמות בעברית, אפשר לתקן אותם ב-MusicBrainz.{X}")
    path = save(r, toc)
    heb_print(f"\n{G}✓ נשמר: {path}{X}")
    try:
        os.startfile(path)  # Notepad shows the Hebrew names correctly (the console shows them reversed)
    except Exception:
        pass
    heb_print(f"{D}  כדי לתת שמות לשירים שהעתקת מהדיסק: גוררים את התיקייה שלהם על cd-drop.bat{X}")


# --------------------------------------------------------------------------
# Tag / rename ripped files
# --------------------------------------------------------------------------
def track_no(name):
    m = re.search(r"(?:רצועה|track)\s*0*(\d+)", name, re.I) or re.match(r"\s*0*(\d+)", name)
    return int(m.group(1)) if m else None


def tag_file(path, r, idx, total):
    try:
        import mutagen
    except ImportError:
        return "לא תויג (חסר mutagen: pip install mutagen)"
    t = r["tracks"][idx - 1]
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".wma":
            from mutagen.asf import ASF
            a = ASF(path)
            a["Title"], a["Author"] = [t["title"]], [t["artist"] or r["artist"]]
            a["WM/AlbumTitle"], a["WM/AlbumArtist"] = [r["album"]], [r["artist"]]
            a["WM/TrackNumber"] = [str(idx)]
            if r["year"]:
                a["WM/Year"] = [r["year"]]
            a.save()
            return ""
        if ext == ".wav":
            return ""
        a = mutagen.File(path, easy=True)
        if a is None:
            return "לא תויג (סוג קובץ לא נתמך)"
        if a.tags is None:
            a.add_tags()
        a["title"], a["artist"], a["album"] = t["title"], t["artist"] or r["artist"], r["album"]
        a["albumartist"] = r["artist"]
        a["tracknumber"] = f"{idx}/{total}"
        if r["year"]:
            a["date"] = r["year"]
        a.save()
        return ""
    except Exception as e:
        return f"לא תויג ({e})"


def tag_folder(folder):
    if not os.path.exists(LAST_FILE):
        heb_print(f"{R}עדיין לא זוהה דיסק. קודם מכניסים את הדיסק ומריצים את הכלי בלי גרירה.{X}")
        return
    with open(LAST_FILE, encoding="utf-8") as f:
        r = json.load(f)
    files = [os.path.join(folder, n) for n in os.listdir(folder)
             if os.path.splitext(n)[1].lower() in AUDIO_EXT]
    numbered = sorted(((track_no(os.path.basename(p)), p) for p in files), key=lambda x: (x[0] is None, x[0] or 0, x[1]))
    if not numbered:
        heb_print(f"{R}אין קובצי שמע בתיקייה.{X}")
        return
    total = len(r["tracks"])
    heb_print(f"\n{C}הדיסק האחרון שזוהה: {r['artist']} — {r['album']}  ({total} שירים){X}")
    heb_print(f"בתיקייה: {len(numbered)} קבצים\n")
    if len(numbered) != total:
        heb_print(f"{Y}⚠ מספר הקבצים ({len(numbered)}) שונה ממספר השירים בדיסק ({total}).{X}")
    plan = []
    for pos, (num, p) in enumerate(numbered, 1):
        idx = num if num and 1 <= num <= total else pos
        if idx > total:
            continue
        ext = os.path.splitext(p)[1]
        new = os.path.join(folder, safe_name(f"{idx:02d} - {r['tracks'][idx - 1]['title']}") + ext)
        plan.append((p, new, idx))
        heb_print(f"  {os.path.basename(p)}  →  {os.path.basename(new)}")
    try:
        ok = input("\nלשנות שמות ולתייג? (כ/ל): ").strip().lower() in ("כ", "y", "yes", "כן", "")
    except EOFError:
        ok = False
    if not ok:
        heb_print("בוטל. לא שונה כלום.")
        return
    for old, new, idx in plan:
        msg = tag_file(old, r, idx, total)
        if os.path.abspath(old) != os.path.abspath(new):
            if os.path.exists(new):
                msg = (msg + " · " if msg else "") + "קיים כבר קובץ בשם הזה"
            else:
                os.rename(old, new)
        heb_print(f"  {G}✓{X} {os.path.basename(new)}" + (f"  {Y}{msg}{X}" if msg else ""))
    heb_print(f"\n{G}✓ סיום.{X}")


# --------------------------------------------------------------------------
def watch(once=False):
    if os.name != "nt":
        heb_print("הכלי עובד ב-Windows בלבד.")
        return
    drives = cd_drives()
    if not drives:
        heb_print(f"{R}לא נמצא צורב / כונן תקליטורים במחשב.{X}")
        return
    heb_print(f"{C}זיהוי דיסקים · king400{X}")
    heb_print(f"כוננים: {', '.join(d + ':' for d in drives)}")
    seen = {}
    if not once:
        heb_print(f"{D}מחכה לדיסק... (כל דיסק שתכניס יזוהה לבד · לסגירה: Ctrl+C){X}")
    try:
        while True:
            for d in drives:
                toc = read_toc(d)
                key = musicbrainz_id(toc) if toc else None
                if key and seen.get(d) != key:
                    seen[d] = key
                    handle_disc(d, toc)
                    if once:
                        return
                    heb_print(f"\n{D}מחכה לדיסק הבא...{X}")
                elif not key:
                    seen[d] = None
            if once:
                heb_print(f"{R}אין דיסק שמע בצורב.{X}")
                return
            time.sleep(2)
    except KeyboardInterrupt:
        heb_print("\nלהתראות.")


def main():
    args = [a for a in sys.argv[1:] if a.strip()]
    if args and args[0] != "--once":
        for a in args:
            folder = a if os.path.isdir(a) else os.path.dirname(a)
            tag_folder(folder)
        return
    watch(once=bool(args))


if __name__ == "__main__":
    main()
