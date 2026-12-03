# -*- coding: utf-8 -*-
"""
מגדיר את Edge בהגדרות הכי טובות
---------------------------------
לחיצה כפולה -> בוחרים 1 (להגדיר) או 2 (להחזיר הכול לרגיל).
מה זה עושה (הכול דרך "מדיניות" של Edge, מה שאפשר להחזיר בכל רגע):
  * חוסם פרסומות-התראות מאתרים (כמו y2mate)
  * מכבה את הפרסומות והחדשות בעמוד "כרטיסייה חדשה"
  * מכבה את הקופונים/קניות, הסרגל הצדי, Copilot שקופץ, ו-Rewards
  * מפעיל חוסם פרסומות מובנה והגנת מעקב מחמירה
  * מכבה "Startup boost" שמשאיר את Edge רץ ברקע תמיד
  * מכבה הצעות וחיפושים שנשלחים כל הקשה למיקרוסופט
לא נוגע בהיסטוריה, בסימניות או בסיסמאות שלך.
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

EDGE = r"SOFTWARE\Policies\Microsoft\Edge"

# שם הגדרה -> ערך (כולן DWORD). הערך נבחר כך שייתן את החוויה הכי נקייה.
POLICIES = {
    # התראות ופרסומות
    "DefaultNotificationsSetting": 2,          # 2 = לחסום הודעות מכל האתרים
    "EdgeShoppingAssistantEnabled": 0,         # בלי קופונים/השוואת מחירים
    "ShowMicrosoftRewards": 0,
    "HubsSidebarEnabled": 0,                   # בלי הסרגל הצדי
    "StandaloneHubsSidebarEnabled": 0,
    # עמוד כרטיסייה חדשה - בלי חדשות ופרסומות
    "NewTabPageContentEnabled": 0,
    "NewTabPageHideDefaultTopSites": 1,
    "NewTabPageAllowedBackgroundTypes": 3,     # רקע פשוט, בלי ספונסרים
    # Copilot / AI שקופץ
    "HubsSidebarEnabled": 0,
    "ShowRecommendationsEnabled": 0,           # בלי "מומלץ עבורך" בתפריטים
    "EdgeFollowEnabled": 0,
    # פרטיות ומעקב
    "TrackingPrevention": 3,                   # מחמיר
    "PersonalizationReportingEnabled": 0,
    "DiagnosticData": 0,
    "SearchSuggestEnabled": 0,                 # בלי לשלוח כל הקשה
    "UserFeedbackAllowed": 0,
    "EdgeCollectionsEnabled": 1,               # משאירים (שימושי)
    # רקע וביצועים
    "StartupBoostEnabled": 0,                  # שלא יישאר רץ ברקע
    "BackgroundModeEnabled": 0,
    "SleepingTabsEnabled": 1,                  # טאבים לא פעילים "נרדמים" - חוסך זיכרון
    "EfficiencyMode": 1,
    # חוסם פרסומות מובנה של Edge
    "AdBlockEnabled": 1,
}
# רשימת אתרי פרסומות לחסימת הודעות
SPAM = ["[*.]y2mate.gs", "[*.]y2mate.com", "[*.]y2mate.is", "[*.]savefrom.net", "[*.]y2meta.app"]

def root():
    return winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY

def enable():
    k = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, EDGE, 0, root())
    for name, val in POLICIES.items():
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)
    kb = winreg.CreateKeyEx(k, "NotificationsBlockedForUrls", 0, root())
    for i, u in enumerate(SPAM, 1):
        winreg.SetValueEx(kb, str(i), 0, winreg.REG_SZ, u)
    winreg.CloseKey(kb); winreg.CloseKey(k)
    print("✓ ההגדרות הוחלו.")

def disable():
    try:
        k = winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, EDGE, 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
    except OSError:
        print("אין מה להחזיר - לא היו הגדרות."); return
    for name in POLICIES:
        try: winreg.DeleteValue(k, name)
        except OSError: pass
    try:
        kb = winreg.OpenKeyEx(k, "NotificationsBlockedForUrls", 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
        while True:
            try: winreg.DeleteValue(kb, winreg.EnumValue(kb, 0)[0])
            except OSError: break
        winreg.CloseKey(kb); winreg.DeleteKey(k, "NotificationsBlockedForUrls")
    except OSError: pass
    winreg.CloseKey(k)
    print("✓ הכול הוחזר להגדרות הרגילות של Edge.")

def restart_edge():
    subprocess.call(["taskkill", "/IM", "msedge.exe", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == "__main__":
    print("=========== הגדרות הכי טובות ל-Edge ===========\n")
    print(" 1 - להגדיר (מומלץ)")
    print(" 2 - להחזיר הכול לרגיל")
    c = input("בחר ולחץ Enter: ").strip()
    print()
    if c == "2":
        disable()
    else:
        enable()
        print("\nמה הוגדר:")
        print("  • פרסומות-התראות מאתרים - חסומות")
        print("  • עמוד כרטיסייה חדשה - בלי חדשות ופרסומות")
        print("  • קופונים, סרגל צדי, Rewards - כבויים")
        print("  • הגנת מעקב - מחמירה")
        print("  • Edge לא יישאר רץ ברקע, וטאבים לא פעילים יחסכו זיכרון")
    print("\nצריך לסגור את Edge לגמרי ולפתוח מחדש.")
    if input("לסגור את Edge עכשיו? (כ = כן / Enter = לא): ").strip() in ("כ", "כן"):
        restart_edge()
        print("✓ נסגר. פתח אותו מחדש.")
    input("\nלחץ Enter לסגירה")
