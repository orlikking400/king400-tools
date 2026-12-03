# -*- coding: utf-8 -*-
"""
כיבוי ה-NAS מהמחשב
-------------------
לחיצה כפולה -> מנתק את כונן Z: ושולח ל-NAS פקודת כיבוי (דרך SSH).
בפעם הראשונה מבקש פעם אחת: כתובת ה-NAS, שם משתמש וסיסמה (נשמרים במחשב).
כדי שזה יעבוד צריך שב-NAS יהיה מופעל SSH (בהגדרות -> שירותים / Terminal -> SSH).
"""
import os, re, sys, json, time, socket, subprocess, getpass

def ensure(mod, pkg):
    try: __import__(mod)
    except ImportError: subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])
ensure("paramiko", "paramiko")
import paramiko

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
CONFIG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "shutdown_nas.json")
WAKE_CFG = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "wake_nas.json")

def load():
    try: return json.load(open(CONFIG, encoding="utf-8"))
    except Exception: return {}

def save(c):
    json.dump(c, open(CONFIG, "w", encoding="utf-8"))

def resolve(name):
    try: return socket.gethostbyname(name)
    except Exception: return None

def alive(ip):
    r = subprocess.run(["ping", "-n", "1", "-w", "1000", ip], capture_output=True)
    return r.returncode == 0

def disconnect_z():
    for d in ("Z:",):
        subprocess.call(["net", "use", d, "/delete", "/y"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

SHUTDOWN_CMDS = [
    "poweroff",
    "shutdown -h now",
    "sudo -n poweroff",
    "sudo -n shutdown -h now",
    "/usr/sbin/poweroff",
]

if __name__ == "__main__":
    print("=========== כיבוי ה-NAS ===========\n")
    c = load()
    wake = {}
    try: wake = json.load(open(WAKE_CFG, encoding="utf-8"))
    except Exception: pass
    ip = c.get("ip") or wake.get("ip") or resolve(NAS_NAME)

    if not ip or not c.get("user"):
        print("בפעם הראשונה אני צריך את פרטי ה-NAS (נשמרים רק במחשב שלך).")
        print("צריך שב-NAS יהיה מופעל SSH: הגדרות -> שירותים / Terminal -> לסמן SSH.\n")
        ip = (ip and input(f"כתובת ה-NAS [{ip}]: ").strip()) or ip or input("כתובת ה-NAS (IP): ").strip()
        user = input("שם משתמש (אדמין) ב-NAS: ").strip()
        print("הסיסמה (לא תוצג על המסך):")
        pw = getpass.getpass("  > ") if sys.stdin.isatty() else input("  > ")
        c.update(ip=ip, user=user, pw=pw); save(c)
    user, pw = c["user"], c.get("pw", "")

    if not alive(ip):
        print(f"ה-NAS ({ip}) כבר כבוי או לא זמין."); input("\nלחץ Enter לסגירה"); sys.exit()

    print(f"מתחבר ל-NAS ({ip})...")
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        cli.connect(ip, username=user, password=pw, timeout=15, allow_agent=False, look_for_keys=False)
    except paramiko.AuthenticationException:
        print("✗ שם משתמש או סיסמה שגויים. מוחק את הפרטים - הרץ שוב והזן מחדש.")
        try: os.remove(CONFIG)
        except Exception: pass
        input("\nלחץ Enter לסגירה"); sys.exit()
    except Exception as e:
        print(f"✗ לא מצליח להתחבר ב-SSH: {e}")
        print("  ודא שב-NAS מופעל SSH (הגדרות -> שירותים -> SSH).")
        input("\nלחץ Enter לסגירה"); sys.exit()

    print("✓ מחובר. מנתק את כונן Z: ושולח פקודת כיבוי...")
    disconnect_z()
    done = False
    for cmd in SHUTDOWN_CMDS:
        try:
            stdin, stdout, stderr = cli.exec_command(cmd, timeout=10)
            err = stderr.read().decode("utf-8", "replace").lower()
            if "permission" in err or "not permitted" in err or "a password is required" in err:
                continue
            done = True
            break
        except Exception:
            continue
    cli.close()

    if not done:
        print("✗ לא הצלחתי לכבות - כנראה שהמשתמש לא מנהל, או שצריך סיסמת sudo.")
        print("  נסה עם חשבון admin ראשי של ה-NAS.")
        input("\nלחץ Enter לסגירה"); sys.exit()

    print("פקודת הכיבוי נשלחה. מחכה שה-NAS ייכבה:")
    for i in range(60):
        if not alive(ip):
            print("\n✓ ה-NAS כבוי."); break
        sys.stdout.write("\r   " + "." * (i % 6 + 1) + "   "); sys.stdout.flush()
        time.sleep(3)
    else:
        print("\n⚠ ה-NAS עדיין עונה. ייתכן שהוא בתהליך כיבוי, המתן עוד דקה.")
    input("\nלחץ Enter לסגירה")
