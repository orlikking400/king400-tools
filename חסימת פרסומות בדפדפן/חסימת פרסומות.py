# -*- coding: utf-8 -*-
"""
חוסם פרסומות-התראות מאתרים (כמו y2mate) ב-Edge וב-Chrome
---------------------------------------------------------
אתרים מסוימים מבקשים "לאפשר הודעות" ואז שולחים פרסומות לפינת המסך.
הכלי מגדיר בדפדפנים: אף אתר לא יכול לשלוח הודעות / לבקש רשות לשלוח.
1 = לחסום   2 = לבטל את החסימה (להחזיר כמו שהיה)
"""
import ctypes, os, sys, subprocess, winreg

def is_admin():
    try: return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception: return False

if not is_admin():
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1)
    sys.exit()

os.system("chcp 65001 >nul")
try:
    from bidi.algorithm import get_display
except ImportError:
    get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

BROWSERS = {"Edge": r"SOFTWARE\Policies\Microsoft\Edge", "Chrome": r"SOFTWARE\Policies\Google\Chrome"}
# 2 = לחסום הודעות מכל האתרים
SETTINGS = {"DefaultNotificationsSetting": 2}
SPAM = ["[*.]y2mate.gs", "[*.]y2mate.com", "[*.]y2mate.is", "[*.]y2meta.app", "[*.]savefrom.net"]

def block():
    for name, path in BROWSERS.items():
        k = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY)
        for v, d in SETTINGS.items():
            winreg.SetValueEx(k, v, 0, winreg.REG_DWORD, d)
        kb = winreg.CreateKeyEx(k, "NotificationsBlockedForUrls", 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY)
        for i, u in enumerate(SPAM, 1):
            winreg.SetValueEx(kb, str(i), 0, winreg.REG_SZ, u)
        winreg.CloseKey(kb); winreg.CloseKey(k)
        print(f"✓ {name}: הודעות מאתרים נחסמו")

def unblock():
    for name, path in BROWSERS.items():
        try:
            k = winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
        except OSError:
            continue
        for v in SETTINGS:
            try: winreg.DeleteValue(k, v)
            except OSError: pass
        try: winreg.DeleteKeyEx(k, "NotificationsBlockedForUrls", winreg.KEY_WOW64_64KEY, 0)
        except OSError:
            try:
                kb = winreg.OpenKeyEx(k, "NotificationsBlockedForUrls", 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
                while True:
                    try: winreg.DeleteValue(kb, winreg.EnumValue(kb, 0)[0])
                    except OSError: break
                winreg.CloseKey(kb); winreg.DeleteKey(k, "NotificationsBlockedForUrls")
            except OSError: pass
        winreg.CloseKey(k)
        print(f"✓ {name}: החסימה בוטלה")

print("=========== חסימת פרסומות-הודעות ===========")
print(" 1 - לחסום (מומלץ)")
print(" 2 - לבטל את החסימה")
c = input("בחר ולחץ Enter: ").strip()
if c == "2":
    unblock()
else:
    block()
print("\nצריך לסגור את Edge / Chrome לגמרי ולפתוח מחדש כדי שזה ייכנס לתוקף.")
if input("לסגור את הדפדפנים עכשיו? (כ = כן / Enter = לא): ").strip() in ("כ", "כן"):
    for exe in ("msedge.exe", "chrome.exe"):
        subprocess.call(["taskkill", "/IM", exe, "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("✓ נסגרו. פתח אותם מחדש.")
input("\nלחץ Enter לסגירה")
