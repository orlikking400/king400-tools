# -*- coding: utf-8 -*-
"""
סידור שורת המשימות - king400

מסדר את הסמלים המוצמדים לשורת המשימות של Windows 11 לפי קבוצות
(בינה מלאכותית ליד בינה מלאכותית, דפדפנים ליד דפדפנים וכו').

  python sort_taskbar.py            מציג את הסדר החדש בלבד (לא משנה כלום)
  python sort_taskbar.py --apply    שומר גיבוי, משנה את הסדר ומפעיל מחדש את שורת המשימות
  python sort_taskbar.py --restore  מחזיר את הסדר מהגיבוי האחרון

הסדר נשמר ב-Registry, בערכים Taskband\\Favorites ו-FavoritesResolve.
הכלי רק משנה את הסדר של הפריטים הקיימים: לא מוסיף, לא מוחק ולא משנה אף פריט.
"""
import datetime, os, re, struct, subprocess, sys, time

KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Taskband"
PINNED_DIR = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar")
BACKUP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "king400", "taskbar-backups")

# ---------------------------------------------------------------------------
# הקבוצות, לפי הסדר. בשורת משימות בעברית הסדר מתחיל מימין (ליד כפתור התחל).
# כל קבוצה: (שם, [מילים לזיהוי - בלי הבדל בין אותיות גדולות לקטנות])
# אפשר לערוך את הרשימה הזו בחופשיות.
# ---------------------------------------------------------------------------
GROUPS = [
    ("Windows וקבצים", ["file explorer", "windowsstore", "everything", "treesize", "screensketch", "lightshot"]),
    ("בינה מלאכותית", ["gemini", "openai.", "chatgpt", "claude", "microsoftofficehub", "copilot", "perplexity"]),
    ("דפדפנים", ["microsoft edge", "google chrome", "firefox", "opera", "brave"]),
    ("הודעות ותקשורת", ["whatsapp", "telegram", "outlook", "localsend", "anydesk", "discord"]),
    ("הורדות, ענן ונאס", ["qbittorrent", "nzbget", "sabnzbd", "ngpost", "internet download manager",
                          "filezilla", "megasync", "asustor"]),
    ("וידאו וכתוביות", ["vidcoder", "handbrake", "mkvtoolnix", "mkv extract", "subtitleworkshop",
                        "avermedia", "makemkv", "obs"]),
    ("מוזיקה ושמע", ["mp3tag", "itunes", "צלילים", "magicpods", "avsync"]),
    ("הכלים שלי (king400)", ["king400", "king_password"]),
    ("חומרה ותחזוקה", ["cpu-z", "core temp", "armourycrate", "speedtest", "driver booster", "iobit uninstaller",
                       "hdsentinel", "hard disk sentinel", "crystaldisk"]),
    ("פיתוח", ["idle (python", "python 3", "visual studio", "vscode", "terminal", "powershell"]),
    ("משחקים", ["steam", "ea.lnk", "ubisoft", "epic games", "quiver"]),
]

FRIENDLY = {
    "microsoft.microsoftofficehub": "Copilot (Microsoft 365)",
    "microsoft.windowsstore": "Microsoft Store",
    "microsoft.outlookforwindows": "Outlook",
    "microsoft.screensketch": "כלי החיתוך (Snipping Tool)",
    "openai.codex": "ChatGPT",
    "openai.chatgpt": "ChatGPT",
    "claude": "Claude",
    "5319275a.whatsappdesktop": "WhatsApp",
    "telegrammessengerllp.telegramdesktop": "Telegram",
    "715aleksandrmaslov.magicpods": "MagicPods",
    "b9eced6f.armourycrate": "Armoury Crate",
    "ookla.speedtestbyookla": "Speedtest",
}


# ---------------------------------------------------------------------------
# Reading and writing the two binary values
# ---------------------------------------------------------------------------
def parse_favorites(b):
    """Favorites = 00, then [DWORD size][item], separated by 00, ending with FF."""
    if not b or b[0] != 0x00:
        raise ValueError("Favorites: unexpected header")
    items, i = [], 1
    while True:
        if i + 4 > len(b):
            raise ValueError("Favorites: truncated")
        size = struct.unpack_from("<I", b, i)[0]
        if size == 0 or i + 4 + size >= len(b):
            raise ValueError("Favorites: bad item size")
        items.append(b[i:i + 4 + size])
        i += 4 + size
        if b[i] == 0xFF and i == len(b) - 1:
            return items
        if b[i] != 0x00:
            raise ValueError("Favorites: bad separator")
        i += 1


def build_favorites(items):
    return b"\x00" + b"\x00".join(items) + b"\xff"


def parse_resolve(b):
    """FavoritesResolve = [DWORD size][shell link] one after another, no separators."""
    items, i = [], 0
    while i < len(b):
        if i + 4 > len(b):
            raise ValueError("FavoritesResolve: truncated")
        size = struct.unpack_from("<I", b, i)[0]
        if size == 0 or i + 4 + size > len(b) or b[i + 4:i + 8] != b"\x4c\x00\x00\x00":
            raise ValueError("FavoritesResolve: bad item")
        items.append(b[i:i + 4 + size])
        i += 4 + size
    return items


def item_text(raw):
    t = raw.decode("utf-16-le", "ignore") + " " + raw[1:].decode("utf-16-le", "ignore")
    return (t + " " + raw.decode("latin-1")).lower()


def identify(fav, res, lnk_names):
    """Returns (id used for grouping, display name)."""
    text = item_text(res) + " " + item_text(fav)
    best = ""
    for n in lnk_names:
        if n.lower() in text and len(n) > len(best):
            best = n
    if best:
        return best.lower(), best[:-4]
    m = re.search(r"([a-z0-9.]+)_[a-z0-9]{13}!", text) or re.search(r"windowsapps\\([a-z0-9.]+)_\d", text)
    if m:
        pkg = m.group(1)
        return pkg, FRIENDLY.get(pkg, pkg)
    m = re.search(r"([a-z0-9]+_[a-z0-9]{13})!", text)
    if m:
        return m.group(1), m.group(1)
    return "", "(לא מזוהה)"


def group_of(ident):
    """(group number, position of the matching word) - so items inside a group follow the list order."""
    for gi, (_, words) in enumerate(GROUPS):
        for wi, w in enumerate(words):
            if w in ident:
                return gi, wi
    return len(GROUPS), 0


def plan(fav_blob, res_blob, lnk_names):
    favs, ress = parse_favorites(fav_blob), parse_resolve(res_blob)
    if len(favs) != len(ress):
        raise ValueError(f"the two values have a different number of items ({len(favs)} / {len(ress)})")
    entries = []
    for pos, (f, r) in enumerate(zip(favs, ress)):
        ident, name = identify(f, r, lnk_names)
        entries.append({"pos": pos, "fav": f, "res": r, "id": ident, "name": name, "group": group_of(ident)[0], "word": group_of(ident)[1]})
    ordered = sorted(entries, key=lambda e: (e["group"], e["word"], e["pos"]))
    new_fav = build_favorites([e["fav"] for e in ordered])
    new_res = b"".join(e["res"] for e in ordered)
    # Safety checks: same size, same items, and the new values parse back cleanly.
    assert len(new_fav) == len(fav_blob) and len(new_res) == len(res_blob)
    assert sorted(parse_favorites(new_fav)) == sorted(favs)
    assert sorted(parse_resolve(new_res)) == sorted(ress)
    return entries, ordered, new_fav, new_res


def print_plan(ordered):
    print("\nהסדר החדש (מתחיל ליד כפתור התחל):\n")
    last = None
    for e in ordered:
        g = GROUPS[e["group"]][0] if e["group"] < len(GROUPS) else "שונות"
        if g != last:
            print(f"  [{g}]")
            last = g
        print(f"      {e['name']}")


# ---------------------------------------------------------------------------
# Windows side
# ---------------------------------------------------------------------------
def read_values():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
        fav = winreg.QueryValueEx(k, "Favorites")[0]
        res = winreg.QueryValueEx(k, "FavoritesResolve")[0]
    return bytes(fav), bytes(res)


def write_values(fav, res):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
        winreg.SetValueEx(k, "Favorites", 0, winreg.REG_BINARY, fav)
        winreg.SetValueEx(k, "FavoritesResolve", 0, winreg.REG_BINARY, res)
        try:
            ch = winreg.QueryValueEx(k, "FavoritesChanges")[0]
            winreg.SetValueEx(k, "FavoritesChanges", 0, winreg.REG_DWORD, (ch + 1) & 0xFFFFFFFF)
        except OSError:
            pass


def backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    path = os.path.join(BACKUP_DIR, "taskband_" + datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + ".reg")
    subprocess.run(["reg", "export", "HKCU\\" + KEY, path, "/y"], check=True, capture_output=True)
    return path


def stop_explorer():
    subprocess.run(["taskkill", "/f", "/im", "explorer.exe"], capture_output=True)
    time.sleep(1.5)


def start_explorer():
    subprocess.Popen(["explorer.exe"], creationflags=0x00000008)  # DETACHED_PROCESS


def lnk_names():
    try:
        return [n for n in os.listdir(PINNED_DIR) if n.lower().endswith(".lnk")]
    except OSError:
        return []


def main():
    if os.name != "nt":
        print("הכלי עובד ב-Windows בלבד.")
        return
    args = set(sys.argv[1:])

    if "--restore" in args:
        files = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".reg")) if os.path.isdir(BACKUP_DIR) else []
        if not files:
            print("אין גיבוי לשחזור.")
            return
        path = os.path.join(BACKUP_DIR, files[-1])
        print(f"משחזר מ: {path}")
        stop_explorer()
        try:
            subprocess.run(["reg", "import", path], check=True, capture_output=True)
        finally:
            start_explorer()
        print("✓ הסדר הקודם הוחזר.")
        return

    fav, res = read_values()
    try:
        entries, ordered, new_fav, new_res = plan(fav, res, lnk_names())
    except (ValueError, AssertionError) as e:
        print(f"✗ המבנה של הנתונים לא כמו שציפיתי ({e}). לא שיניתי כלום.")
        return
    print_plan(ordered)
    unknown = [e["name"] for e in ordered if e["group"] >= len(GROUPS)]
    if unknown:
        print(f"\n  פריטים שלא שויכו לקבוצה (נשארים בסוף): {len(unknown)}")
    if [e["pos"] for e in ordered] == list(range(len(ordered))):
        print("\n✓ הסמלים כבר מסודרים.")
        return
    if "--apply" not in args:
        print("\nזו רק תצוגה. כדי לסדר באמת: python sort_taskbar.py --apply")
        return

    path = backup()
    print(f"\n✓ גיבוי נשמר: {path}")
    print("מסדר ומפעיל מחדש את שורת המשימות (המסך יהבהב לרגע)...")
    stop_explorer()
    try:
        # Explorer is stopped, so read again right before writing.
        fav2, res2 = read_values()
        if (fav2, res2) != (fav, res):
            entries, ordered, new_fav, new_res = plan(fav2, res2, lnk_names())
        write_values(new_fav, new_res)
    finally:
        start_explorer()
    print("✓ סיום. אם משהו לא נראה טוב: python sort_taskbar.py --restore")


if __name__ == "__main__":
    main()
