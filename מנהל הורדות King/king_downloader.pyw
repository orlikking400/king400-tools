# -*- coding: utf-8 -*-
"""
מנהל הורדות King - הורדה ישירה בכמה חיבורים במקביל (כמו IDM)
------------------------------------------------------------------
* מחלק כל קובץ לחלקים ומוריד אותם במקביל. כשחלק מסתיים, הוא עוזר לחלק הכי איטי.
* הורדה שנעצרה ממשיכה מאיפה שעצרה, גם אחרי כיבוי המחשב.
* תור הורדות, שמירה לכל תיקייה (גם ל-NAS), תוסף ל-Edge שתופס קישורים.
* בלי התקנות: רק Python. החלון נפתח ב-Edge כחלון אפליקציה.

הפעלה:  pythonw king_downloader.pyw            (פותח את החלון)
        pythonw king_downloader.pyw --background (רק ברקע, בשביל התוסף)
"""
import json, os, re, sys, time, threading, uuid, shutil, subprocess, socket, webbrowser, base64, struct
import urllib.request, urllib.parse, urllib.error, http.client
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from email.message import Message

APP = "king-downloader"
VERSION = "1.5"
PORT = 9614
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "KingDownloader")
STATE_FILE = os.path.join(DATA_DIR, "downloads.json")
PART_EXT = ".kdl"
CHUNK = 1024 * 1024
MIN_SPLIT = 2 * 1024 * 1024          # לא מפצלים חלק שנשארו בו פחות מ-2MB
UA_DEFAULT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0")

DEFAULT_SETTINGS = {
    "folder": os.path.join(os.path.expanduser("~"), "Downloads"),
    "connections": 8,
    "parallel": 3,
    "startup": False,
    "clipboard": True,
}

lock = threading.RLock()
downloads = {}          # id -> Download
settings = dict(DEFAULT_SETTINGS)
quit_event = threading.Event()


# ---------------------------------------------------------------- עזר
def safe_name(name):
    name = urllib.parse.unquote(name or "").strip().replace("\x00", "")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:200] or "download"


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    p, i = os.path.join(folder, name), 1
    while os.path.exists(p) or os.path.exists(p + PART_EXT) or any(
            d.path() == p for d in downloads.values() if d.status not in ("done", "canceled")):
        p = os.path.join(folder, f"{base} ({i}){ext}")
        i += 1
    return p


def name_from_headers(headers, url):
    cd = headers.get("Content-Disposition") or ""
    if cd:
        m = Message()
        m["content-disposition"] = cd
        fn = m.get_param("filename*", header="content-disposition")
        if fn:
            if isinstance(fn, tuple):
                fn = fn[2]
            fn = re.sub(r"^[\w-]+''", "", str(fn))
            return safe_name(fn)
        fn = m.get_filename()
        if fn:
            try:
                fn = fn.encode("latin-1").decode("utf-8")
            except Exception:
                pass
            return safe_name(fn)
    path = urllib.parse.urlparse(url).path
    return safe_name(os.path.basename(path.rstrip("/")) or urllib.parse.urlparse(url).netloc)


def preallocate(path, size):
    """קובע את גודל הקובץ בלי לכתוב אפסים.
    ב-Windows ‏f.truncate() ממלא את כל הקובץ באפסים (40GB = כמה דקות המתנה). במקום זה מסמנים
    את הקובץ כ"דליל" (sparse) וקובעים את סופו ישירות, כך שזה לוקח שבריר שנייה."""
    mode = "r+b" if os.path.exists(path) else "w+b"
    if os.name != "nt":
        with open(path, mode) as f:
            f.truncate(size)
        return
    import ctypes, msvcrt
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k32.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.POINTER(ctypes.c_longlong), wintypes.DWORD]
    k32.SetEndOfFile.argtypes = [wintypes.HANDLE]
    with open(path, mode) as f:
        h = wintypes.HANDLE(msvcrt.get_osfhandle(f.fileno()))
        ret = wintypes.DWORD()
        k32.DeviceIoControl(h, 0x900C4, None, 0, None, 0, ctypes.byref(ret), None)  # FSCTL_SET_SPARSE; אם לא נתמך (NAS) ממשיכים
        if not k32.SetFilePointerEx(h, size, None, 0) or not k32.SetEndOfFile(h):
            raise ctypes.WinError(ctypes.get_last_error())


def human(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u in ("B", "KB") else f"{n:.1f} {u}"
        n /= 1024


# ---------------------------------------------------------------- MEGA
# קישורי MEGA מוצפנים: מקבלים מה-API כתובת הורדה זמנית, ומפענחים AES-CTR תוך כדי הורדה.
MEGA_RE = re.compile(r"https?://(?:www\.)?mega(?:\.co)?\.nz/(?:file/([\w-]{8,})#([\w-]{40,})|#!([\w-]{8,})!([\w-]{40,}))")
MEGA_API = os.environ.get("KDL_MEGA_API", "https://g.api.mega.co.nz/cs")


class MegaError(Exception):
    pass


def _aes_backend():
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        return "cryptography"
    except ImportError:
        pass
    try:
        from Crypto.Cipher import AES  # noqa
        return "pycryptodome"
    except ImportError:
        return None


def aes_ctr(key, iv8, offset):
    """מפענח AES-CTR שמתחיל מכל מיקום בקובץ (גם באמצע בלוק)."""
    block, skip = divmod(offset, 16)
    if _aes_backend() == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        d = Cipher(algorithms.AES(key), modes.CTR(iv8 + struct.pack(">Q", block))).decryptor()
        fn = d.update
    else:
        from Crypto.Cipher import AES
        c = AES.new(key, AES.MODE_CTR, nonce=iv8, initial_value=block)
        fn = c.decrypt
    if skip:
        fn(b"\0" * skip)
    return fn


def aes_cbc_decrypt(key, data):
    if _aes_backend() == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        d = Cipher(algorithms.AES(key), modes.CBC(b"\0" * 16)).decryptor()
        return d.update(data) + d.finalize()
    from Crypto.Cipher import AES
    return AES.new(key, AES.MODE_CBC, iv=b"\0" * 16).decrypt(data)


def b64url(s):
    s = s.replace("-", "+").replace("_", "/").replace(",", "")
    return base64.b64decode(s + "=" * (-len(s) % 4))


def mega_parse(url):
    m = MEGA_RE.match(url.strip())
    if not m:
        if re.match(r"https?://(?:www\.)?mega(?:\.co)?\.nz/(folder|#F!)", url):
            raise MegaError("קישורי תיקייה של MEGA עוד לא נתמכים. פתחו את התיקייה והעתיקו קישור לכל קובץ.")
        return None
    handle = m.group(1) or m.group(3)
    raw = b64url(m.group(2) or m.group(4))
    if len(raw) != 32:
        raise MegaError("המפתח בקישור MEGA לא שלם. העתיקו את הקישור המלא, כולל מה שאחרי #.")
    a = struct.unpack(">8I", raw)
    key = struct.pack(">4I", a[0] ^ a[4], a[1] ^ a[5], a[2] ^ a[6], a[3] ^ a[7])
    iv8 = struct.pack(">2I", a[4], a[5])
    return handle, key, iv8


MEGA_ERRORS = {-2: "בקשה לא תקינה ל-MEGA.", -9: "הקובץ לא נמצא ב-MEGA (נמחק או שהקישור שגוי).",
               -11: "אין גישה לקובץ ב-MEGA.", -16: "הקובץ נחסם ב-MEGA.",
               -17: "MEGA הגבילו את כמות ההורדה. נסו שוב מאוחר יותר.",
               -18: "MEGA לא זמינים כרגע. נסו שוב עוד כמה דקות."}


_mega_seq = [int(time.time())]


def mega_call(cmd, errors=None, use_session=True):
    """פקודה אחת ל-API של MEGA. כשמחוברים לחשבון, הבקשה נשלחת עם הסשן (מכסת הורדה של החשבון)."""
    _mega_seq[0] += 1
    url = f"{MEGA_API}?id={_mega_seq[0]}"
    sid = mega_session.get("sid") if use_session else None
    if sid:
        url += "&sid=" + urllib.parse.quote(sid)
    req = urllib.request.Request(url, data=json.dumps([cmd]).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA_DEFAULT})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.loads(r.read())
    if isinstance(res, int):            # שגיאה על כל הבקשה (למשל סשן שפג)
        if res == -15 and sid:
            mega_session.clear()
            save_state()
            raise MegaError("החיבור לחשבון MEGA פג. התחברו שוב בהגדרות.")
        raise MegaError((errors or MEGA_ERRORS).get(res, f"שגיאה מ-MEGA ({res})."))
    res = res[0] if isinstance(res, list) else res
    if isinstance(res, int) and res < 0:
        raise MegaError((errors or MEGA_ERRORS).get(res, MEGA_ERRORS.get(res, f"שגיאה מ-MEGA ({res}).")))
    if isinstance(res, dict) and isinstance(res.get("e"), int) and res["e"] < 0:
        raise MegaError((errors or MEGA_ERRORS).get(res["e"], f"שגיאה מ-MEGA ({res['e']})."))
    return res


def mega_api(handle):
    return mega_call({"a": "g", "g": 1, "ssl": 0, "p": handle})


# ---- התחברות לחשבון MEGA
# הסיסמה לא נשמרת בשום מקום: משתמשים בה פעם אחת כדי לקבל סשן, ושומרים רק את הסשן (מוצפן ב-Windows).
mega_session = {}          # {"sid", "email"} בזמן ריצה


def _b64url_enc(b):
    return base64.b64encode(b).decode().replace("+", "-").replace("/", "_").rstrip("=")


def _aes_ecb(key, data, decrypt=False):
    if _aes_backend() == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        c = Cipher(algorithms.AES(key), modes.ECB())
        o = c.decryptor() if decrypt else c.encryptor()
        return o.update(data) + o.finalize()
    from Crypto.Cipher import AES
    a = AES.new(key, AES.MODE_ECB)
    return a.decrypt(data) if decrypt else a.encrypt(data)


def _a32(b):
    b += b"\0" * (-len(b) % 4)
    return list(struct.unpack(f">{len(b) // 4}I", b))


def _legacy_password_key(password):
    """חשבונות MEGA ישנים (גרסה 1): 65536 סבבי AES על הסיסמה."""
    arr = _a32(password.encode("utf-8"))
    keys = []
    for j in range(0, len(arr), 4):
        k = arr[j:j + 4] + [0] * (4 - len(arr[j:j + 4]))
        keys.append(struct.pack(">4I", *k))
    if _aes_backend() == "cryptography":
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        encs = [Cipher(algorithms.AES(k), modes.ECB()).encryptor() for k in keys]
        fns = [e.update for e in encs]
    else:
        from Crypto.Cipher import AES
        fns = [AES.new(k, AES.MODE_ECB).encrypt for k in keys]
    pkey = struct.pack(">4I", 0x93C467E3, 0x7DB0C7A4, 0xD1BE3F81, 0x0152CB56)
    for _ in range(0x10000):
        for fn in fns:
            pkey = fn(pkey)
    return pkey


def _legacy_user_hash(email, pkey):
    s32 = _a32(email.encode("utf-8"))
    h = [0, 0, 0, 0]
    for i, v in enumerate(s32):
        h[i % 4] ^= v
    hb = struct.pack(">4I", *h)
    for _ in range(0x4000):
        hb = _aes_ecb(pkey, hb)
    h = struct.unpack(">4I", hb)
    return _b64url_enc(struct.pack(">2I", h[0], h[2]))


def _mpis(b):
    out, i = [], 0
    while i + 2 <= len(b) and len(out) < 4:
        bits = (b[i] << 8) | b[i + 1]
        n = (bits + 7) // 8
        out.append(int.from_bytes(b[i + 2:i + 2 + n], "big"))
        i += 2 + n
    return out


LOGIN_ERRORS = {-9: "אימייל או סיסמה שגויים.", -16: "החשבון חסום.",
                -26: "בחשבון מופעל אימות דו-שלבי: הקלידו גם את הקוד מאפליקציית האימות.",
                -3: "MEGA עמוסים כרגע. נסו שוב עוד דקה.", -6: "יותר מדי ניסיונות. חכו כמה דקות ונסו שוב."}


def mega_login(email, password, code=""):
    if not _aes_backend():
        raise MegaError("חסר רכיב הצפנה: הריצו פעם אחת את 'התקנה ראשונה.bat'.")
    email = email.strip().lower()
    pre = mega_call({"a": "us0", "user": email}, LOGIN_ERRORS, use_session=False)
    if pre.get("v") == 2:
        import hashlib
        dk = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), b64url(pre["s"]), 100000, 32)
        pkey, uh = dk[:16], _b64url_enc(dk[16:32])
    else:
        pkey = _legacy_password_key(password)
        uh = _legacy_user_hash(email, pkey)
    cmd = {"a": "us", "user": email, "uh": uh}
    if code.strip():
        cmd["mfa"] = code.strip()
    res = mega_call(cmd, LOGIN_ERRORS, use_session=False)
    master = _aes_ecb(pkey, b64url(res["k"]), decrypt=True)
    if res.get("csid"):
        priv = _aes_ecb(master, b64url(res["privk"]), decrypt=True)
        p, q, d, _u = _mpis(priv)
        c = _mpis(b64url(res["csid"]))[0]
        m = pow(c, d, p * q)
        hx = "%x" % m
        sid = _b64url_enc(bytes.fromhex(("0" if len(hx) % 2 else "") + hx)[:43])
    elif res.get("tsid"):
        t = b64url(res["tsid"])
        if _aes_ecb(master, t[:16]) != t[-16:]:
            raise MegaError("ההתחברות ל-MEGA נכשלה (אימות הסשן).")
        sid = res["tsid"]
    else:
        raise MegaError("ההתחברות ל-MEGA נכשלה.")
    mega_session.clear()
    mega_session.update({"sid": sid, "email": email})
    save_state()
    return mega_account_info()


def mega_account_info():
    if not mega_session.get("sid"):
        return None
    info = {"email": mega_session.get("email")}
    try:
        q = mega_call({"a": "uq", "xfer": 1, "pro": 1})
        lvl = int(q.get("utype") or 0)
        info["plan"] = {0: "חינמי", 1: "Pro I", 2: "Pro II", 3: "Pro III", 4: "Pro Lite"}.get(lvl, f"Pro ({lvl})")
        if q.get("mxfer"):
            info["quota_left"] = max(0, int(q["mxfer"]) - int(q.get("caxfer") or 0))
            info["quota_total"] = int(q["mxfer"])
    except Exception as e:
        info["warn"] = friendly_error(e)
    return info


def protect(text):
    """הצפנה עם DPAPI של Windows: רק המשתמש הזה במחשב הזה יכול לפענח."""
    if os.name != "nt" or not text:
        return text
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    data = text.encode()
    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = BLOB(len(data), buf), BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        return None
    enc = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return "dpapi:" + base64.b64encode(enc).decode()


def unprotect(text):
    if not text or not text.startswith("dpapi:"):
        return text
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    data = base64.b64decode(text[6:])
    buf = ctypes.create_string_buffer(data, len(data))
    inp, out = BLOB(len(data), buf), BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
        return None
    dec = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return dec.decode()


def mega_name(key, at):
    try:
        plain = aes_cbc_decrypt(key, b64url(at)).rstrip(b"\0")
        if plain.startswith(b"MEGA"):
            return json.loads(plain[4:].decode("utf-8", "replace")).get("n")
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- הורדה
class Download:
    def __init__(self, url, folder, filename=None, headers=None):
        self.id = uuid.uuid4().hex[:10]
        self.url = url
        self.folder = folder
        self.filename = filename or ""
        self.headers = headers or {}
        self.size = None
        self.resumable = False
        self.status = "queued"        # queued / probing / downloading / paused / done / error / canceled
        self.error = ""
        self.segments = []            # [{"s":start, "e":end, "p":next byte}]
        self.done_single = 0          # להורדה בלי חלוקה
        self.mega = False             # קישור MEGA (מוצפן)
        self._gurl = None             # כתובת הורדה זמנית של MEGA
        self.added = time.time()
        self.finished = None
        # בזמן ריצה בלבד
        self._stop = threading.Event()
        self._threads = []
        self._speed_hist = []
        self.speed = 0.0
        self.active_conns = 0

    # --- שמירה
    def to_json(self):
        return {k: getattr(self, k) for k in ("id", "url", "folder", "filename", "headers", "size", "resumable",
                                              "status", "error", "segments", "done_single", "added", "finished", "mega")}

    @classmethod
    def from_json(cls, j):
        d = cls(j["url"], j["folder"], j.get("filename"), j.get("headers"))
        for k, v in j.items():
            setattr(d, k, v)
        if d.status in ("downloading", "probing", "queued"):
            d.status = "paused"        # אחרי הפעלה מחדש - לא מתחילים לבד בלי שביקשו
        return d

    def path(self):
        return os.path.join(self.folder, self.filename) if self.filename else ""

    def downloaded(self):
        if self.segments:
            return sum(max(0, min(s["p"], s["e"] + 1) - s["s"]) for s in self.segments)
        return self.done_single

    def view(self):
        got = self.downloaded()
        eta = None
        if self.size and self.speed > 1:
            eta = (self.size - got) / self.speed
        segs = []
        if self.size and self.segments:
            segs = [[s["s"] / self.size, min(s["p"], s["e"] + 1) / self.size, (s["e"] + 1) / self.size]
                    for s in self.segments]
        return {"id": self.id, "url": self.url, "name": self.filename, "folder": self.folder,
                "size": self.size, "got": got, "status": self.status, "error": self.error,
                "speed": self.speed, "eta": eta, "resumable": self.resumable, "segs": segs,
                "conns": self.active_conns, "added": self.added, "finished": self.finished}

    # --- רשת
    def _mega_url(self):
        if not self._gurl:
            info = mega_api(mega_parse(self.url)[0])
            self._gurl = info.get("g")
            if not self._gurl:
                raise MegaError("MEGA לא החזירו כתובת הורדה.")
        return self._gurl

    def _open(self, rng=None, timeout=30):
        if self.mega:
            m = re.match(r"bytes=(\d+)-(\d*)", rng or "bytes=0-")
            url = self._mega_url() + f"/{m.group(1)}-{m.group(2) or (self.size - 1)}"
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA_DEFAULT}), timeout=timeout)
        h = {"User-Agent": self.headers.get("User-Agent") or UA_DEFAULT, "Accept": "*/*",
             "Accept-Encoding": "identity"}
        for k in ("Referer", "Cookie"):
            if self.headers.get(k):
                h[k] = self.headers[k]
        if rng:
            h["Range"] = rng
        req = urllib.request.Request(self.url, headers=h)
        return urllib.request.urlopen(req, timeout=timeout)

    def probe_mega(self, parsed):
        handle, key, iv8 = parsed
        if not _aes_backend():
            raise MegaError("כדי להוריד מ-MEGA צריך רכיב הצפנה: הריצו פעם אחת את 'התקנה ראשונה.bat'.")
        info = mega_api(handle)
        self.mega = True
        self.resumable = True
        self.size = int(info["s"])
        self._gurl = info.get("g")
        if not self.filename:
            name = safe_name(mega_name(key, info.get("at", "")) or handle)
            with lock:
                os.makedirs(self.folder, exist_ok=True)
                self.filename = os.path.basename(unique_path(self.folder, name))

    def probe(self):
        parsed = mega_parse(self.url)
        if parsed:
            return self.probe_mega(parsed)
        r = self._open("bytes=0-")
        try:
            ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            path = urllib.parse.urlparse(r.geturl()).path.lower()
            if ct in ("text/html", "application/xhtml+xml") and not path.endswith((".htm", ".html")):
                raise ValueError("זה קישור לדף אינטרנט ולא לקובץ. פתחו אותו בדפדפן ולחצו שם על כפתור ההורדה, "
                                 "או השתמשו בתוסף ל-Edge.")
            cr = r.headers.get("Content-Range") or ""
            m = re.search(r"/(\d+)", cr)
            if r.status == 206 and m:
                self.size = int(m.group(1))
                self.resumable = True
            else:
                cl = r.headers.get("Content-Length")
                self.size = int(cl) if cl and cl.isdigit() else None
                self.resumable = False
            if not self.filename:
                name = name_from_headers(r.headers, r.geturl())
                if "." not in name:
                    ct = (r.headers.get("Content-Type") or "").split(";")[0].strip()
                    ext = {"application/zip": ".zip", "application/pdf": ".pdf", "video/mp4": ".mp4",
                           "application/x-rar-compressed": ".rar", "application/vnd.rar": ".rar",
                           "audio/mpeg": ".mp3", "application/x-msdownload": ".exe",
                           "application/x-7z-compressed": ".7z", "video/x-matroska": ".mkv"}.get(ct, "")
                    name += ext
                with lock:
                    os.makedirs(self.folder, exist_ok=True)
                    self.filename = os.path.basename(unique_path(self.folder, name))
        finally:
            r.close()

    def plan_segments(self, n):
        size = self.size
        n = max(1, min(n, size // MIN_SPLIT or 1))
        step = size // n
        self.segments = []
        for i in range(n):
            s = i * step
            e = size - 1 if i == n - 1 else (i + 1) * step - 1
            self.segments.append({"s": s, "e": e, "p": s})

    # --- ריצה
    def start(self):
        self._stop.clear()
        self.error = ""
        self.status = "probing"
        t = threading.Thread(target=self._run, daemon=True)
        t.start()

    def stop(self, new_status="paused"):
        self._stop.set()
        for t in list(self._threads):
            t.join(timeout=5)
        self.active_conns = 0
        self.speed = 0
        if self.status not in ("done", "error") or new_status in ("canceled",):
            self.status = new_status

    def _run(self):
        try:
            first_time = not self.filename or (not self.segments and not self.done_single)
            if first_time or self.size is None:
                self.probe()
            part = self.path() + PART_EXT
            os.makedirs(self.folder, exist_ok=True)
            if self.resumable and self.size:
                if not self.segments or not os.path.exists(part):
                    self.plan_segments(int(settings["connections"]))
                    if os.path.exists(part):
                        os.remove(part)
                    preallocate(part, self.size)
                elif os.path.getsize(part) != self.size:
                    preallocate(part, self.size)
                self.status = "downloading"
                self._run_segmented(part)
            else:
                self.segments = []
                self.status = "downloading"
                self._run_single(part)
            if self._stop.is_set():
                return
            # סיום
            if self.size and self.downloaded() < self.size:
                raise IOError("ההורדה לא הושלמה")
            final = self.path()
            if os.path.exists(final):
                final = unique_path(self.folder, self.filename)
                self.filename = os.path.basename(final)
            os.replace(part, final)
            self.status = "done"
            self.finished = time.time()
            self.speed = 0
            self.active_conns = 0
            save_state()
        except Exception as e:
            if not self._stop.is_set():
                self.status = "error"
                self.error = friendly_error(e)
                self.speed = 0
                self.active_conns = 0
                save_state()

    def _run_single(self, part):
        self.done_single = 0
        r = self._open()
        try:
            with open(part, "wb") as f:
                self.active_conns = 1
                while not self._stop.is_set():
                    b = r.read(CHUNK)
                    if not b:
                        break
                    f.write(b)
                    with lock:
                        self.done_single += len(b)
                    self._tick(len(b))
        finally:
            r.close()
            self.active_conns = 0
        if self.size is None and not self._stop.is_set():
            self.size = self.done_single

    def _run_segmented(self, part):
        self._threads = []
        want = int(settings["connections"])
        errors = []

        def worker(seg):
            tries = 0
            while not self._stop.is_set():
                if seg["p"] > seg["e"]:
                    seg = self._steal()
                    if seg is None:
                        return
                    tries = 0
                    continue
                try:
                    r = self._open(f"bytes={seg['p']}-{seg['e']}")
                    dec = None
                    if self.mega:
                        _, key, iv8 = mega_parse(self.url)
                        dec = aes_ctr(key, iv8, seg["p"])
                    if r.status != 206 and not (self.mega and r.status == 200):
                        r.close()
                        raise IOError("השרת הפסיק לתמוך בהמשך הורדה")
                    with lock:
                        self.active_conns += 1
                    try:
                        # בלי באפר: ההתקדמות שנשמרת אף פעם לא מקדימה את מה שבאמת נכתב לדיסק
                        with open(part, "r+b", buffering=0) as f:
                            f.seek(seg["p"])
                            while not self._stop.is_set():
                                b = r.read(CHUNK)
                                if not b:
                                    break
                                # רק בדיקת הגבול ועדכון ההתקדמות תחת נעילה. הפענוח והכתיבה מחוץ לה,
                                # כדי שכל החיבורים יעבדו במקביל. (חלק שמתפצל תמיד נחתך לפחות 2MB
                                # אחרי המיקום הנוכחי, יותר מגוש אחד, ולכן אין חפיפה.)
                                with lock:
                                    room = seg["e"] + 1 - seg["p"]
                                if room <= 0:
                                    break
                                b = b[:room]
                                if dec:
                                    b = dec(b)
                                f.write(b)
                                with lock:
                                    seg["p"] += len(b)
                                self._tick(len(b))
                                tries = 0
                    finally:
                        with lock:
                            self.active_conns -= 1
                        r.close()
                except Exception as e:
                    if self.mega:
                        self._gurl = None      # כתובת ההורדה של MEGA אולי פגה - מבקשים חדשה
                        if isinstance(e, MegaError) or (isinstance(e, urllib.error.HTTPError) and e.code == 509):
                            errors.append(e)
                            return
                    tries += 1
                    if tries > 8:
                        errors.append(e)
                        return
                    self._stop.wait(min(30, 2 ** tries))

        pending = [s for s in self.segments if s["p"] <= s["e"]]
        for s in pending[:want]:
            t = threading.Thread(target=worker, args=(s,), daemon=True)
            self._threads.append(t)
            t.start()
        # חלקים שנשארו בלי חיבור (אם הורידו את מספר החיבורים) - יחולקו דרך _steal
        for s in pending[want:]:
            s["orphan"] = True
        extra = want - len(pending)
        for _ in range(max(0, extra)):
            seg = self._steal()
            if seg is None:
                break
            t = threading.Thread(target=worker, args=(seg,), daemon=True)
            self._threads.append(t)
            t.start()
        for t in self._threads:
            t.join()
        if errors and not self._stop.is_set() and self.downloaded() < self.size:
            raise errors[-1]

    def _steal(self):
        """חלק שסיים לוקח חצי מהחלק שנשאר בו הכי הרבה (כמו IDM)."""
        with lock:
            for s in self.segments:
                if s.pop("orphan", False) and s["p"] <= s["e"]:
                    return s
            live = [s for s in self.segments if s["e"] - s["p"] + 1 >= MIN_SPLIT * 2]
            if not live:
                return None
            big = max(live, key=lambda s: s["e"] - s["p"])
            mid = big["p"] + (big["e"] - big["p"] + 1) // 2
            new = {"s": mid, "e": big["e"], "p": mid}
            big["e"] = mid - 1
            self.segments.append(new)
            self.segments.sort(key=lambda s: s["s"])
            return new

    def _tick(self, n):
        now = time.time()
        with lock:
            self._speed_hist.append((now, n))
            while self._speed_hist and now - self._speed_hist[0][0] > 3:
                self._speed_hist.pop(0)
            span = max(0.5, now - self._speed_hist[0][0]) if self._speed_hist else 1
            self.speed = sum(x[1] for x in self._speed_hist) / span


def friendly_error(e):
    if isinstance(e, (MegaError, ValueError)):
        return str(e)
    if isinstance(e, urllib.error.HTTPError) and e.code == 509:
        return "MEGA הגבילו את כמות ההורדה למשתמש בלי חשבון (509). נסו שוב בעוד כמה שעות."
    if isinstance(e, urllib.error.HTTPError):
        return {403: "אין הרשאה (403). ייתכן שהקישור פג תוקף - נסו שוב מהאתר.",
                404: "הקובץ לא נמצא (404).", 410: "הקישור כבר לא קיים (410).",
                429: "השרת מגביל הורדות (429). נסו פחות חיבורים."}.get(e.code, f"שגיאת שרת {e.code}")
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, http.client.HTTPException)):
        return "בעיית חיבור לשרת. ההורדה תמשיך כשתלחצו 'המשך'."
    if isinstance(e, PermissionError):
        return "אין הרשאת כתיבה לתיקייה."
    if isinstance(e, OSError) and getattr(e, "winerror", None) in (53, 67, 3):
        return "התיקייה לא זמינה (ה-NAS כבוי או הכונן לא מחובר)."
    return str(e) or e.__class__.__name__


# ---------------------------------------------------------------- שמירה וטעינה
def save_state():
    with lock:
        data = {"settings": settings, "downloads": [d.to_json() for d in downloads.values()]}
        if mega_session.get("sid"):
            data["mega"] = {"email": mega_session.get("email"), "sid": protect(mega_session["sid"])}
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return
    settings.update(data.get("settings") or {})
    m = data.get("mega") or {}
    sid = unprotect(m.get("sid"))
    if sid:
        mega_session.update({"sid": sid, "email": m.get("email")})
    for j in data.get("downloads") or []:
        try:
            d = Download.from_json(j)
            downloads[d.id] = d
        except Exception:
            pass


def saver_loop():
    while not quit_event.wait(2):
        try:
            if any(d.status in ("downloading", "probing") for d in downloads.values()):
                save_state()
        except Exception:
            pass


# ---------------------------------------------------------------- לוח ההעתקה
# מעתיקים קישור MEGA בכל מקום (כפתור "העתק קישור" באתר, הודעה, פורום) וההורדה מתחילה לבד.
MEGA_FIND = re.compile(r"https?://(?:www\.)?mega(?:\.co)?\.nz/(?:file/[\w-]{8,}#[\w-]{40,}|#![\w-]{8,}![\w-]{40,})")
clip_events = []          # [{"t", "name"}] להודעה בחלון


def handle_clipboard_text(text, seen):
    """מוסיף הורדה לכל קישור MEGA חדש בטקסט. קישור שכבר ברשימה (גם אם הושלם) לא יורד שוב."""
    added = []
    if not text or len(text) > 50000:
        return added
    for url in dict.fromkeys(MEGA_FIND.findall(text)):
        if url in seen:
            continue
        seen.add(url)
        with lock:
            exists = any(d.url == url and d.status != "canceled" for d in downloads.values())
        if exists:
            continue
        try:
            d = add_download({"url": url})
            added.append(d)
            clip_events.append({"t": time.time(), "id": d.id})
            del clip_events[:-20]
        except Exception:
            pass
    return added


def clipboard_loop():
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.GetClipboardData.argtypes = [wintypes.UINT]
    u32.GetClipboardData.restype = wintypes.HANDLE
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    last = u32.GetClipboardSequenceNumber()      # מה שכבר היה בלוח לפני שהתוכנה עלתה - לא נוגעים
    seen = set()
    while not quit_event.wait(0.7):
        if not settings.get("clipboard", True):
            continue
        seq = u32.GetClipboardSequenceNumber()
        if seq == last:
            continue
        last = seq
        text = None
        for _ in range(5):
            if u32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            continue
        try:
            h = u32.GetClipboardData(13)                 # CF_UNICODETEXT
            if h:
                ptr = k32.GlobalLock(h)
                if ptr:
                    try:
                        text = ctypes.wstring_at(ptr)
                    finally:
                        k32.GlobalUnlock(h)
        except Exception:
            text = None
        finally:
            u32.CloseClipboard()
        try:
            handle_clipboard_text(text, seen)
        except Exception:
            pass


def queue_loop():
    while not quit_event.wait(0.5):
        with lock:
            running = sum(1 for d in downloads.values() if d.status in ("downloading", "probing"))
            waiting = sorted((d for d in downloads.values() if d.status == "queued"), key=lambda d: d.added)
            for d in waiting[:max(0, int(settings["parallel"]) - running)]:
                d.start()


# ---------------------------------------------------------------- פעולות
def add_download(j):
    url = (j.get("url") or "").strip()
    if not re.match(r"^(https?|ftp)://", url, re.I):
        raise ValueError("קישור לא תקין")
    headers = {}
    if j.get("referer"):
        headers["Referer"] = j["referer"]
    if j.get("cookies"):
        headers["Cookie"] = j["cookies"]
    if j.get("ua"):
        headers["User-Agent"] = j["ua"]
    folder = j.get("folder") or settings["folder"]
    name = safe_name(j["filename"]) if j.get("filename") else None
    d = Download(url, folder, None, headers)
    if name:
        with lock:
            os.makedirs(folder, exist_ok=True)
            d.filename = os.path.basename(unique_path(folder, name))
    d.status = "queued" if j.get("start", True) else "paused"
    with lock:
        downloads[d.id] = d
    save_state()
    return d


def do_action(did, action):
    d = downloads.get(did)
    if not d:
        raise ValueError("ההורדה לא נמצאה")
    if action == "pause":
        if d.status in ("downloading", "probing"):
            d.stop("paused")
        elif d.status == "queued":
            d.status = "paused"
    elif action in ("resume", "retry"):
        if d.status in ("paused", "error"):
            d.status = "queued"
    elif action == "restart":
        d.stop("paused")
        part = d.path() + PART_EXT if d.filename else ""
        if part and os.path.exists(part):
            os.remove(part)
        d.segments, d.done_single, d.size = [], 0, None
        d.status = "queued"
    elif action in ("cancel", "remove", "delete"):
        if d.status in ("downloading", "probing"):
            d.stop("canceled")
        part = d.path() + PART_EXT if d.filename else ""
        if part and os.path.exists(part):
            try:
                os.remove(part)
            except OSError:
                pass
        if action == "delete" and d.status == "done" and os.path.exists(d.path()):
            os.remove(d.path())
        with lock:
            downloads.pop(did, None)
    elif action == "open":
        os.startfile(d.path())
    elif action == "folder":
        p = d.path()
        if d.status == "done" and os.path.exists(p):
            subprocess.Popen(["explorer", "/select,", p])
        else:
            os.startfile(d.folder)
    save_state()


def pick_folder(initial):
    result = {}

    def run():
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        result["p"] = filedialog.askdirectory(initialdir=initial, title="לאן לשמור את ההורדות?")
        root.destroy()
    t = threading.Thread(target=run)
    t.start()
    t.join()
    p = result.get("p")
    return os.path.normpath(p) if p else ""


def set_startup(on):
    sd = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
    vbs = os.path.join(sd, "King Downloader.vbs")
    if on:
        pyw = sys.executable.replace("python.exe", "pythonw.exe")
        me = os.path.abspath(__file__)
        with open(vbs, "w", encoding="utf-16") as f:
            f.write(f'CreateObject("WScript.Shell").Run """{pyw}"" ""{me}"" --background", 0\r\n')
    elif os.path.exists(vbs):
        os.remove(vbs)


# ---------------------------------------------------------------- שרת
def ui_html():
    with open(os.path.join(HERE, "ui.html"), encoding="utf-8") as f:
        return f.read()


class Handler(BaseHTTPRequestHandler):
    server_version = "KingDownloader"

    def log_message(self, *a):
        pass

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _origin_ok(self):
        o = self.headers.get("Origin")
        if not o:
            return True                                  # לא מדפדפן (או בקשה מאותו דף)
        o = o.lower()
        return o in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}") or \
            o.startswith(("chrome-extension://", "extension://", "moz-extension://"))

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, ui_html(), "text/html; charset=utf-8")
        if path == "/api/ping":
            return self._send(200, {"ok": True, "app": APP, "v": VERSION})
        if path == "/api/state":
            with lock:
                items = sorted((d.view() for d in downloads.values()), key=lambda x: -x["added"])
            return self._send(200, {"settings": settings, "downloads": items,
                                    "mega": mega_session.get("email"), "clip": clip_events[-5:]})
        if path == "/api/mega":
            return self._send(200, {"account": mega_account_info()})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok() or not self._origin_ok():
            return self._send(403, {"error": "forbidden"})
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self._send(415, {"error": "json only"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            j = json.loads(self.rfile.read(min(n, 1_000_000)) or b"{}")
            path = self.path.split("?")[0]
            if path == "/api/add":
                urls = j.get("urls") or [j.get("url")]
                ids = []
                for u in urls:
                    if u and u.strip():
                        ids.append(add_download({**j, "url": u}).id)
                return self._send(200, {"ok": True, "ids": ids})
            if path == "/api/action":
                do_action(j.get("id"), j.get("action"))
                return self._send(200, {"ok": True})
            if path == "/api/settings":
                for k in ("folder", "connections", "parallel", "startup", "clipboard"):
                    if k in j:
                        v = j[k]
                        if k == "connections":
                            v = max(1, min(32, int(v)))
                        if k == "parallel":
                            v = max(1, min(10, int(v)))
                        if k == "clipboard":
                            v = bool(v)
                        if k == "startup":
                            v = bool(v)
                            set_startup(v)
                        settings[k] = v
                save_state()
                return self._send(200, {"ok": True, "settings": settings})
            if path == "/api/mega_login":
                info = mega_login(j.get("email") or "", j.get("password") or "", j.get("code") or "")
                j["password"] = None
                return self._send(200, {"ok": True, "account": info})
            if path == "/api/mega_logout":
                mega_session.clear()
                save_state()
                return self._send(200, {"ok": True})
            if path == "/api/pickfolder":
                return self._send(200, {"ok": True, "folder": pick_folder(j.get("folder") or settings["folder"])})
            if path == "/api/quit":
                self._send(200, {"ok": True})
                threading.Thread(target=shutdown, daemon=True).start()
                return
            self._send(404, {"error": "not found"})
        except Exception as e:
            self._send(400, {"error": friendly_error(e)})


server = None


def shutdown():
    time.sleep(0.3)
    for d in list(downloads.values()):
        if d.status in ("downloading", "probing"):
            d.stop("paused")
            d.status = "queued"            # ימשיך לבד בפעם הבאה שהתוכנה תיפתח
    save_state()
    quit_event.set()
    if server:
        server.shutdown()


def open_ui():
    url = f"http://127.0.0.1:{PORT}/"
    if os.name == "nt":
        cands = [os.path.join(os.environ.get(v, ""), r"Microsoft\Edge\Application\msedge.exe")
                 for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for c in cands:
            if os.path.exists(c):
                subprocess.Popen([c, f"--app={url}", "--window-size=1000,700"])
                return
    webbrowser.open(url)


def running_version():
    """הגרסה של מנהל ההורדות שכבר רץ, או None אם אף אחד לא רץ."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/ping", timeout=1.5) as r:
            j = json.loads(r.read())
            return j.get("v") or "0" if j.get("app") == APP else None
    except Exception:
        return None


def replace_old_instance():
    """גרסה ישנה רצה ברקע: מבקשים ממנה להיסגר ומחכים שהפורט יתפנה."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/quit", data=b"{}",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass
    for _ in range(40):
        time.sleep(0.25)
        if running_version() is None:
            time.sleep(0.5)
            return True
    return False


def main():
    global server
    background = "--background" in sys.argv
    v = running_version()
    if v == VERSION:
        if not background:
            open_ui()
        return
    if v is not None and not replace_old_instance():
        return
    load_state()
    # הורדות שהיו באמצע כשהתוכנה נסגרה ממשיכות לבד
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            prev = {j["id"]: j.get("status") for j in json.load(f).get("downloads", [])}
        for d in downloads.values():
            if prev.get(d.id) in ("queued", "downloading", "probing"):
                d.status = "queued"
    except Exception:
        pass
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    threading.Thread(target=saver_loop, daemon=True).start()
    threading.Thread(target=queue_loop, daemon=True).start()
    threading.Thread(target=clipboard_loop, daemon=True).start()
    if not background:
        threading.Timer(0.3, open_ui).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
