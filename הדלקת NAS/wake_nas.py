# -*- coding: utf-8 -*-
"""
הדלקת ה-NAS מהמחשב (Wake-on-LAN)
----------------------------------
לחיצה כפולה -> שולח ל-NAS "התעורר" ברשת, ומחכה שיעלה (עם מד התקדמות).
בפעם הראשונה הכלי מנסה למצוא לבד את כתובת ה-MAC של ה-NAS (כשהוא דלוק),
ושומר אותה. אם לא מצא - מבקש אותה פעם אחת.
צריך שב-NAS תהיה מופעלת האפשרות Wake-on-LAN (WOL) בהגדרות החשמל/חומרה.
"""
import os, re, sys, json, time, socket, subprocess

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    from bidi.algorithm import get_display
except ImportError:
    get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

NAS_NAME = "Fs6712x-58b7"
CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "wake_nas.json")
WAIT_MAX = 240          # כמה שניות לחכות שה-NAS יעלה

def load():
    try: return json.load(open(CONFIG, encoding="utf-8"))
    except Exception: return {}

def save(c):
    json.dump(c, open(CONFIG, "w", encoding="utf-8"))

def resolve(name):
    try: return socket.gethostbyname(name)
    except Exception: return None

def mac_from_arp(ip):
    try:
        out = subprocess.run(["arp", "-a", ip], capture_output=True, text=True, errors="replace").stdout
        m = re.search(r"([0-9a-f]{2}[-:]){5}[0-9a-f]{2}", out, re.I)
        return m.group(0).replace("-", ":").lower() if m else None
    except Exception:
        return None

def alive(ip):
    r = subprocess.run(["ping", "-n" if os.name == "nt" else "-c", "1", "-w" if os.name == "nt" else "-W",
                        "1000" if os.name == "nt" else "1", ip], capture_output=True)
    return r.returncode == 0

def send_wol(mac, ip=None):
    b = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", mac))
    pkt = b"\xff" * 6 + b * 16
    targets = ["255.255.255.255"]
    if ip:
        targets.append(".".join(ip.split(".")[:3] + ["255"]))
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    for t in targets:
        for port in (9, 7):
            try: s.sendto(pkt, (t, port))
            except Exception: pass
    s.close()

def bar(sec, total):
    pct = min(100, sec / total * 100); full = int(pct / 4)
    sys.stdout.write(f"\r   [{'█' * full}{'░' * (25 - full)}] {int(sec)} שניות   "); sys.stdout.flush()

if __name__ == "__main__":
    print("=========== הדלקת ה-NAS ===========\n")
    c = load()
    ip = c.get("ip") or resolve(NAS_NAME)
    if ip and alive(ip):
        print(f"✓ ה-NAS כבר דלוק ({ip}).")
        if not c.get("mac"):
            mac = mac_from_arp(ip)
            if mac:
                c.update(ip=ip, mac=mac); save(c)
                print(f"  שמרתי את הכתובת שלו ({mac}) - בפעם הבאה שהוא כבוי אוכל להדליק אותו.")
        if os.name == "nt":
            os.startfile("Z:\\") if os.path.exists("Z:\\") else None
        input("\nלחץ Enter לסגירה"); sys.exit()

    mac = c.get("mac") or (mac_from_arp(ip) if ip else None)
    if not mac:
        print("אני צריך פעם אחת את כתובת ה-MAC של ה-NAS.")
        print("איפה מוצאים: בממשק של ה-NAS -> הגדרות -> רשת (MAC Address),")
        print("או על מדבקה בגב ה-NAS. נראית כך: 00:11:32:AB:CD:EF")
        mac = input("כתובת MAC: ").strip()
        if not re.fullmatch(r"([0-9a-fA-F]{2}[-: ]?){5}[0-9a-fA-F]{2}", mac):
            print("הכתובת לא נראית תקינה."); input(); sys.exit()
        if not ip:
            ip = input("כתובת IP של ה-NAS (אם יודע, אחרת Enter): ").strip() or None
    c.update(mac=mac, ip=ip); save(c)

    print(f"שולח 'התעורר' ל-NAS ({mac})...")
    send_wol(mac, ip)
    if not ip:
        print("✓ נשלח. תוך דקה-שתיים ה-NAS אמור לעלות."); input(); sys.exit()
    print("מחכה שה-NAS יעלה:")
    t0 = time.time()
    while time.time() - t0 < WAIT_MAX:
        bar(time.time() - t0, WAIT_MAX)
        if alive(ip):
            _p(); print("✓ ה-NAS דלוק!")
            time.sleep(5)
            if os.name == "nt" and os.path.exists("Z:\\"):
                os.startfile("Z:\\")
            break
        if int(time.time() - t0) % 30 == 0:
            send_wol(mac, ip)
        time.sleep(2)
    else:
        _p()
        print("✗ ה-NAS לא עלה. בדוק:")
        print("  1. שב-NAS מופעל Wake-on-LAN (הגדרות -> חומרה/חשמל)")
        print("  2. שה-NAS מחובר בכבל רשת (WOL לא עובד ב-WiFi)")
        print("  3. אחרת - להדליק בכפתור שעל ה-NAS")
    input("\nלחץ Enter לסגירה")
