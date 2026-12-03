# -*- coding: utf-8 -*-
"""
רופא qBittorrent - מתקן "שגיאת ק/פ" (I/O error) אוטומטית
-----------------------------------------------------------
למה זה קורה כמעט תמיד:
  * כונן הרשת (Z:) לא היה זמין לרגע (ה-NAS נרדם / הרשת התנתקה)
  * qBittorrent רץ כמנהל - ואז הוא לא רואה כונני רשת ממופים
  * נתיב ארוך מ-260 תווים
  * הקבצים הוזזו או נמחקו מבחוץ
מה הכלי עושה:
  1. מוודא ש-Windows מרשה נתיבים ארוכים
  2. בודק שהכונן זמין
  3. מוצא טורנטים בשגיאה -> בודק אותם מחדש (Recheck) וממשיך אותם
  4. במצב "שמירה" - בודק כל 5 דקות, לבד, כל עוד החלון פתוח
צריך פעם אחת ב-qBittorrent:
  כלים -> אפשרויות -> ממשק רשת (Web UI) -> לסמן "ממשק משתמש רשת"
  ולסמן "עקוף אימות עבור לקוחות במארח המקומי" (localhost)
"""
import os, sys, json, time, ctypes, subprocess, urllib.request, urllib.parse, http.cookiejar

if os.name == "nt":
    os.system("chcp 65001 >nul")
try:
    from bidi.algorithm import get_display
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "python-bidi"])
        from bidi.algorithm import get_display
    except Exception:
        get_display = lambda s: s
_p, _i = print, input
def print(*a, **k): _p(*[get_display(str(x)) for x in a], **k)
def input(p=""): return _i(get_display(p))

PORT = 8080                  # הפורט של Web UI ב-qBittorrent (אפשר לשנות)
CHECK_EVERY = 5 * 60         # במצב שמירה: כל כמה שניות לבדוק
BASE = f"http://127.0.0.1:{PORT}/api/v2/"
jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

def api(path, data=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(BASE + path, data=body, headers={"Referer": f"http://127.0.0.1:{PORT}"})
    with op.open(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")

def connect():
    try:
        v = api("app/version")
        return v
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("✗ qBittorrent ביקש סיסמה.")
            print("  כלים -> אפשרויות -> ממשק רשת -> לסמן 'עקוף אימות עבור לקוחות במארח המקומי'")
        return None
    except Exception:
        print(f"✗ לא מצליח להתחבר ל-qBittorrent בפורט {PORT}.")
        print("  1. ודא ש-qBittorrent פתוח")
        print("  2. כלים -> אפשרויות -> ממשק רשת (Web UI) -> לסמן 'ממשק משתמש רשת'")
        print(f"     (הפורט שם צריך להיות {PORT})")
        print("  3. לסמן 'עקוף אימות עבור לקוחות במארח המקומי' ולשמור")
        return None

# ---------- נתיבים ארוכים ----------
def long_paths_enabled():
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem")
        return winreg.QueryValueEx(k, "LongPathsEnabled")[0] == 1
    except Exception:
        return False

def enable_long_paths():
    cmd = 'reg add "HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f'
    ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f"/c {cmd}", None, 0)

# ---------- בדיקות ----------
def drive_ok(path):
    root = os.path.splitdrive(path)[0] + "\\" if os.path.splitdrive(path)[0] else path
    try:
        os.listdir(root); return True
    except Exception:
        return False

def fix_once():
    try:
        tors = json.loads(api("torrents/info"))
    except Exception as e:
        print(f"✗ שגיאה בקריאת הרשימה: {e}"); return 0
    bad = [t for t in tors if t.get("state") in ("error", "missingFiles") and t.get("amount_left", 1) > 0
           and t.get("completion_on", 0) in (0, -1, 4294967295)]          # רק הורדות שלא הושלמו
    if not bad:
        print(f"{time.strftime('%H:%M')}  ✓ אין הורדות לא-גמורות בשגיאה ({len(tors)} טורנטים)")
        return 0
    print(f"{time.strftime('%H:%M')}  נמצאו {len(bad)} טורנטים בשגיאה:")
    fixed = 0
    for t in bad:
        name = t.get("name", "?")
        path = t.get("content_path") or t.get("save_path") or ""
        save = t.get("save_path") or ""
        _p("  • " + name[:80])
        if save and not drive_ok(save):
            print(f"    ✗ הכונן {os.path.splitdrive(save)[0] or save} לא זמין - מחכה שיחזור (ה-NAS כבוי/נרדם?)")
            continue
        if path and not os.path.exists(path) and t.get("progress", 0) > 0:
            print("    ⚠ הקבצים לא נמצאים במקום - אולי הוזזו או נמחקו. בודק מחדש בכל זאת.")
        if len(path) > 255:
            print(f"    ⚠ הנתיב ארוך ({len(path)} תווים)")
        h = t["hash"]
        try:
            api("torrents/recheck", {"hashes": h})
            time.sleep(1)
            for ep in ("torrents/start", "torrents/resume"):      # qBittorrent 5 / 4
                try:
                    api(ep, {"hashes": h}); break
                except urllib.error.HTTPError:
                    continue
            print("    ✓ נבדק מחדש והומשך")
            fixed += 1
        except Exception as e:
            print(f"    ✗ לא הצלחתי: {e}")
    return fixed

def stop_errored():
    """עוצר טורנטים שבשגיאה - כך qBittorrent מפסיק להקפיץ עליהם הודעות"""
    tors = json.loads(api("torrents/info"))
    bad = [t for t in tors if t.get("state") in ("error", "missingFiles")
           and t.get("completion_on", 0) in (0, -1, 4294967295)]          # רק הורדות שלא הושלמו
    if not bad:
        print("✓ אין הורדות לא-גמורות בשגיאה."); return
    for t in bad:
        for ep in ("torrents/stop", "torrents/pause"):        # qBittorrent 5 / 4
            try:
                api(ep, {"hashes": t["hash"]}); break
            except urllib.error.HTTPError:
                continue
        _p("  ⏸ " + t.get("name", "?")[:80])
    print(f"\n✓ {len(bad)} טורנטים נעצרו - לא יהיו עליהם יותר הודעות שגיאה.")
    print("  (כדי להמשיך אחד מהם: קליק ימני עליו ב-qBittorrent -> התחל)")

if __name__ == "__main__":
    print("=========== רופא qBittorrent ===========\n")
    if os.name == "nt" and not long_paths_enabled():
        print("Windows לא מרשה נתיבים ארוכים (מעל 260 תווים) - זו סיבה נפוצה לשגיאה.")
        if input("לתקן? (כ = כן / Enter = לא): ").strip() in ("כ", "כן"):
            enable_long_paths()
            print("✓ תוקן (צריך לאשר בחלון של Windows, ואז להפעיל מחדש את qBittorrent)\n")
    v = connect()
    if not v:
        input("\nלחץ Enter לסגירה"); sys.exit()
    print(f"✓ מחובר ל-qBittorrent {v}")
    try:
        prefs = json.loads(api("app/preferences"))
        # הסיבה הכי נפוצה ל"שגיאת ק/פ" בכונן רשת: qBittorrent 5 ניגש לקבצים ב"זיכרון ממופה",
        # וזה לא עובד טוב עם NAS. מצב POSIX פותר את זה.
        dio = prefs.get("disk_io_type")
        if dio is not None and dio != 2:
            print("⚠ qBittorrent מוגדר לגשת לקבצים בשיטה שלא עובדת טוב עם כונן רשת (Z:).")
            print("  זו כנראה הסיבה שההודעות חוזרות.")
            if input("לתקן? (כ = כן, מומלץ / Enter = לא): ").strip() in ("כ", "כן"):
                api("app/setPreferences", {"json": json.dumps({"disk_io_type": 2})})
                print("✓ תוקן. עכשיו צריך לסגור את qBittorrent לגמרי ולפתוח מחדש.")
                print("  (סגירה מלאה: קליק ימני על הסמל ליד השעון -> יציאה)\n")
        sp = prefs.get("save_path", "")
        if len(sp) >= 2 and sp[1] == ":" and not drive_ok(sp):
            print(f"⚠ תיקיית ההורדות {sp} לא זמינה עכשיו.")
    except Exception:
        pass
    print()
    print("  1 - לתקן עכשיו פעם אחת (רק הורדות שלא הושלמו - טורנטים גמורים לא נוגעים)")
    print("  2 - מצב שמירה: לבדוק ולתקן כל 5 דקות (להשאיר את החלון פתוח)")
    print("  3 - לעצור הורדות לא-גמורות שבשגיאה (שלא יקפצו יותר הודעות)")
    print("  4 - שומר שקט: עוצר אוטומטית כל טורנט שנכנס לשגיאה (בודק כל 30 שניות, להשאיר פתוח)")
    print("  5 - להחזיר את 'סוג גישה לדיסק' להגדרה הרגילה של qBittorrent")
    mode = input("בחר ולחץ Enter (ברירת מחדל 1): ").strip()
    if mode == "5":
        api("app/setPreferences", {"json": json.dumps({"disk_io_type": 0})})
        print("\n✓ הוחזר להגדרה הרגילה. צריך לסגור את qBittorrent לגמרי ולפתוח מחדש.")
        input("\nלחץ Enter לסגירה"); sys.exit()
    if mode == "4":
        print("\nשומר שקט פעיל. לסגירה - לסגור את החלון.\n")
        while True:
            try:
                tors = json.loads(api("torrents/info"))
                bad = [t for t in tors if t.get("state") in ("error", "missingFiles")
                       and t.get("completion_on", 0) in (0, -1, 4294967295)]
                if bad:
                    print(time.strftime("%H:%M:%S"))
                    stop_errored()
            except Exception as e:
                print(f"{time.strftime('%H:%M:%S')} שגיאת חיבור: {e}")
            time.sleep(30)
    if mode == "3":
        print(); stop_errored(); input("\nלחץ Enter לסגירה"); sys.exit()
    if mode == "2":
        print("\nמצב שמירה פעיל. לסגירה - לסגור את החלון.\n")
        while True:
            fix_once()
            time.sleep(CHECK_EVERY)
    else:
        print()
        n = fix_once()
        if n:
            print(f"\n✓ {n} הורדות נבדקו מחדש. אם השגיאה חוזרת על אותו טורנט - ראה את ההערות (⚠) למעלה.")
        input("\nלחץ Enter לסגירה")
