# -*- coding: utf-8 -*-
"""
root לפיקסל - King400
אשף בעברית שעושה root לטלפון פיקסל (7 ומעלה, כולל Pixel 11 Pro XL) עם Magisk.

מה הוא עושה לבד:
  1. מוריד את Platform Tools (adb / fastboot) של גוגל
  2. מזהה את הטלפון, הדגם וגרסת המערכת
  3. משחרר את ה-bootloader (רק אחרי אישור כפול - זה מוחק את הטלפון!)
  4. מוריד את ה-Factory Image המדויק לגרסה שלך ומחלץ ממנו init_boot.img
  5. מתקין את Magisk (הגרסה הרשמית מ-GitHub)
  6. שולח את init_boot.img לטלפון ומחכה שתתקן אותו ב-Magisk (לחיצה אחת)
  7. צורב את הקובץ המתוקן ומפעיל מחדש

וגם: הסרת root (החזרת המקור), ו-root מחדש אחרי עדכון מערכת.
"""
import os, sys, re, io, json, time, shutil, zipfile, threading, queue, subprocess, urllib.request
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path

APP = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'king400' / 'pixel-root'
TOOLS = APP / 'platform-tools'
WORK = APP / 'images'
for d in (APP, WORK):
    d.mkdir(parents=True, exist_ok=True)
LOGF = Path(__file__).resolve().parent / 'root-log.txt'

PT_URL = 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip'
FACTORY_PAGE = 'https://developers.google.com/android/images'
MAGISK_API = 'https://api.github.com/repos/topjohnwu/Magisk/releases/latest'
NOWIN = 0x08000000 if os.name == 'nt' else 0
UA = {'User-Agent': 'Mozilla/5.0 king400-pixel-root'}


# ------------------------------------------------------------------ כלים
def flog(msg):
    try:
        with open(LOGF, 'a', encoding='utf-8') as f:
            f.write(time.strftime('%d/%m %H:%M:%S ') + msg + '\n')
    except Exception:
        pass


def exe(name):
    p = TOOLS / (name + ('.exe' if os.name == 'nt' else ''))
    return str(p) if p.exists() else name


def run(tool, *args, timeout=60):
    cmd = [exe(tool), *args]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=timeout, creationflags=NOWIN)
        out = (r.stdout or '') + (r.stderr or '')
        flog(f'$ {tool} {" ".join(args)} -> {r.returncode}\n{out.strip()[:800]}')
        return r.returncode, out
    except subprocess.TimeoutExpired:
        flog(f'$ {tool} {" ".join(args)} -> timeout')
        return -1, 'timeout'
    except FileNotFoundError:
        return -2, f'{tool} not found'


def download(url, dest, progress=None, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    tmp = Path(str(dest) + '.part')
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        got = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            got += len(b)
            if progress:
                progress(got, total)
    tmp.replace(dest)
    return dest


def fetch_text(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


# ------------------------------------------------------------------ טלפון
def adb_devices():
    code, out = run('adb', 'devices')
    devs = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devs.append((parts[0], parts[1]))
    return devs


def fastboot_devices():
    code, out = run('fastboot', 'devices', timeout=15)
    return [l.split()[0] for l in out.splitlines() if l.strip() and 'fastboot' in l]


def prop(name):
    code, out = run('adb', 'shell', 'getprop', name)
    return out.strip() if code == 0 else ''


def phone_info():
    return {
        'model': prop('ro.product.model'),
        'device': prop('ro.product.device'),
        'build': prop('ro.build.id'),
        'incremental': prop('ro.build.version.incremental'),
        'android': prop('ro.build.version.release'),
        'locked': prop('ro.boot.flash.locked'),
        'vbstate': prop('ro.boot.verifiedbootstate'),
        'oem_allowed': prop('sys.oem_unlock_allowed'),
        'slot': prop('ro.boot.slot_suffix'),
    }


def magisk_installed():
    code, out = run('adb', 'shell', 'pm', 'list', 'packages', 'com.topjohnwu.magisk')
    return 'com.topjohnwu.magisk' in out


def find_factory_url(device, build):
    """מוצא בעמוד של גוגל את הקישור ל-Factory Image של הגרסה המדויקת."""
    html = fetch_text(FACTORY_PAGE, headers={'Cookie': 'devsite_wall_acks=nexus-image-tos'})
    pat = re.compile(r'https://dl\.google\.com/dl/android/aosp/' + re.escape(device.lower()) + r'-'
                     + re.escape(build.lower()) + r'-factory-[0-9a-f]+\.zip')
    m = pat.findall(html)
    return m[-1] if m else None


def extract_init_boot(factory_zip, out_path, log):
    """factory.zip -> image-*.zip (בפנים) -> init_boot.img"""
    with zipfile.ZipFile(factory_zip) as outer:
        inner_name = next((n for n in outer.namelist() if re.search(r'/image-[^/]+\.zip$', n)), None)
        if not inner_name:
            # אולי המשתמש בחר ישר את image-*.zip
            if 'init_boot.img' in outer.namelist():
                with outer.open('init_boot.img') as src, open(out_path, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
                return out_path
            raise RuntimeError('לא מצאתי בקובץ את image-*.zip')
        log(f'מחלץ את {inner_name.split("/")[-1]}...')
        with outer.open(inner_name) as innerf:
            data = innerf.read()
    with zipfile.ZipFile(io.BytesIO(data)) as inner:
        if 'init_boot.img' not in inner.namelist():
            raise RuntimeError('בקובץ הזה אין init_boot.img (דגם ישן? בפיקסל 6 משתמשים ב-boot.img)')
        with inner.open('init_boot.img') as src, open(out_path, 'wb') as dst:
            shutil.copyfileobj(src, dst)
    return out_path


# ------------------------------------------------------------------ ממשק
STEPS = [
    ('tools', 'הורדת כלים של גוגל (adb / fastboot)'),
    ('phone', 'חיבור הטלפון וזיהוי'),
    ('unlock', 'שחרור bootloader'),
    ('image', 'הורדת הקובץ המקורי (init_boot)'),
    ('magisk', 'התקנת Magisk'),
    ('patch', 'תיקון הקובץ ב-Magisk'),
    ('flash', 'צריבה והפעלה מחדש'),
]


class App:
    def __init__(self, root):
        self.root = root
        root.title('root לפיקסל · King400')
        root.geometry('820x690')
        root.configure(bg='#121022')
        self.q = queue.Queue()
        self.answer = queue.Queue()
        self.busy = False
        st = ttk.Style()
        try:
            st.theme_use('clam')
        except Exception:
            pass
        st.configure('TProgressbar', troughcolor='#1e1a33', background='#8b5cf6', bordercolor='#1e1a33',
                     lightcolor='#8b5cf6', darkcolor='#8b5cf6')

        head = tk.Frame(root, bg='#121022')
        head.pack(fill='x', padx=22, pady=(18, 6))
        tk.Label(head, text='root לפיקסל', font=('Segoe UI', 24, 'bold'), fg='white', bg='#121022').pack(anchor='e')
        tk.Label(head, text='Magisk · פיקסל 7 עד 11 (כולל 11 Pro XL)', font=('Segoe UI', 11),
                 fg='#a59fc7', bg='#121022').pack(anchor='e')

        self.phone_lbl = tk.Label(root, text='📱 הטלפון עוד לא מחובר', font=('Segoe UI', 12, 'bold'),
                                  fg='#ffd38a', bg='#1e1a33', anchor='e', justify='right', padx=14, pady=10)
        self.phone_lbl.pack(fill='x', padx=22, pady=6)

        body = tk.Frame(root, bg='#121022')
        body.pack(fill='both', expand=True, padx=22)
        self.step_lbls = {}
        sf = tk.Frame(body, bg='#121022')
        sf.pack(side='right', fill='y', padx=(10, 0))
        for i, (k, t) in enumerate(STEPS, 1):
            l = tk.Label(sf, text=f'{t}  ⚪ {i}', font=('Segoe UI', 11), fg='#8a84b0', bg='#121022', anchor='e')
            l.pack(anchor='e', pady=3)
            self.step_lbls[k] = (l, i, t)

        lf = tk.Frame(body, bg='#121022')
        lf.pack(side='left', fill='both', expand=True)
        self.big = tk.Label(lf, text='לחץ "התחל root" כדי להתחיל', font=('Segoe UI', 14, 'bold'), fg='white',
                            bg='#121022', wraplength=430, justify='right', anchor='e')
        self.big.pack(fill='x', pady=(4, 8))
        self.prog = ttk.Progressbar(lf, mode='determinate', maximum=100)
        self.prog.pack(fill='x', pady=4)
        self.logbox = tk.Text(lf, height=14, bg='#0c0a18', fg='#c9c3ef', insertbackground='white', bd=0,
                              font=('Consolas', 10), wrap='word')
        self.logbox.pack(fill='both', expand=True, pady=6)
        self.logbox.tag_configure('r', justify='right')

        bf = tk.Frame(root, bg='#121022')
        bf.pack(fill='x', padx=22, pady=14)
        self.b_go = tk.Button(bf, text='🚀 התחל root', font=('Segoe UI', 13, 'bold'), bg='#8b5cf6', fg='white',
                              activebackground='#7c4dff', bd=0, padx=20, pady=8, command=lambda: self.start('root'))
        self.b_go.pack(side='right', padx=4)
        self.b_re = tk.Button(bf, text='🔄 root מחדש אחרי עדכון', font=('Segoe UI', 11), bg='#272143', fg='white',
                              bd=0, padx=14, pady=8, command=lambda: self.start('reroot'))
        self.b_re.pack(side='right', padx=4)
        self.b_un = tk.Button(bf, text='↩ הסרת root', font=('Segoe UI', 11), bg='#272143', fg='white',
                              bd=0, padx=14, pady=8, command=lambda: self.start('unroot'))
        self.b_un.pack(side='right', padx=4)
        self.b_ok = tk.Button(bf, text='✔ עשיתי, המשך', font=('Segoe UI', 12, 'bold'), bg='#16a34a', fg='white',
                              bd=0, padx=16, pady=8, command=lambda: self.answer.put(True))
        root.after(100, self.pump)

    # --- ממשק בטוח מתוך thread
    def pump(self):
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def ui(self, fn, *args):
        self.q.put((fn, args))

    def log(self, msg):
        flog(msg)
        self.ui(self._log, msg)

    def _log(self, msg):
        self.logbox.insert('end', msg + '\n', 'r')
        self.logbox.see('end')

    def say(self, msg):
        self.log('• ' + msg)
        self.ui(self.big.configure, {'text': msg})

    def step(self, key, state):
        icon = {'run': '🟣', 'ok': '✅', 'skip': '➖', 'err': '❌'}[state]
        color = {'run': '#ffffff', 'ok': '#7ee2a8', 'skip': '#6c668f', 'err': '#ff8aa8'}[state]
        l, i, t = self.step_lbls[key]
        self.ui(l.configure, {'text': f'{t}  {icon} {i}', 'fg': color})

    def setprog(self, frac):
        self.ui(self.prog.configure, {'value': max(0, min(100, frac * 100))})

    def ask(self, title, msg, warn=False):
        """שאלה כן/לא מתוך ה-thread."""
        res = queue.Queue()
        fn = messagebox.askyesno if not warn else (lambda t, m: messagebox.askyesno(t, m, icon='warning'))
        self.ui(lambda: res.put(fn(title, msg)))
        return res.get()

    def wait_button(self, msg):
        """מציג הוראה ומחכה ללחיצה על 'עשיתי, המשך'."""
        while not self.answer.empty():
            self.answer.get()
        self.say(msg)
        self.ui(self.b_ok.pack, {'side': 'left', 'padx': 4})
        self.answer.get()
        self.ui(self.b_ok.pack_forget)

    def start(self, mode):
        if self.busy:
            return
        self.busy = True
        for b in (self.b_go, self.b_re, self.b_un):
            b.configure(state='disabled')
        threading.Thread(target=self.flow, args=(mode,), daemon=True).start()

    def done(self):
        self.busy = False
        for b in (self.b_go, self.b_re, self.b_un):
            self.ui(b.configure, {'state': 'normal'})

    # ------------------------------------------------------------------ התהליך
    def flow(self, mode):
        try:
            self.do_tools()
            info = self.do_phone()
            if mode == 'unroot':
                self.do_unroot(info)
                return
            if mode == 'root':
                info = self.do_unlock(info)
            else:
                self.step('unlock', 'skip')
                if info['locked'] == '1':
                    raise RuntimeError('ה-bootloader נעול. ל-root ראשון לוחצים "התחל root".')
            img = self.do_image(info)
            self.do_magisk()
            patched = self.do_patch(img)
            self.do_flash(patched, 'patched')
            self.say('🎉 סיימנו! אחרי שהטלפון עולה, פתח את Magisk. אם כתוב שם "Installed" עם מספר גרסה, יש root.')
            self.setprog(1)
        except Exception as e:
            flog('ERROR ' + repr(e))
            self.say('❌ ' + str(e))
            self.ui(messagebox.showerror, 'משהו לא הצליח',
                    str(e) + '\n\nהפירוט נשמר בקובץ root-log.txt שבתיקייה של התוכנה.')
        finally:
            self.done()

    def do_tools(self):
        self.step('tools', 'run')
        if (TOOLS / ('adb.exe' if os.name == 'nt' else 'adb')).exists():
            self.log('הכלים של גוגל כבר מותקנים')
        else:
            self.say('מוריד את הכלים של גוגל (adb ו-fastboot)...')
            z = APP / 'platform-tools.zip'
            download(PT_URL, z, lambda g, t: self.setprog(g / t if t else 0))
            with zipfile.ZipFile(z) as zf:
                zf.extractall(APP)
            z.unlink(missing_ok=True)
        run('adb', 'start-server', timeout=30)
        self.step('tools', 'ok')

    def wait_adb(self, msg):
        self.say(msg)
        warned = False
        for i in range(600):
            devs = adb_devices()
            states = [s for _, s in devs]
            if 'device' in states:
                return
            if 'unauthorized' in states and not warned:
                self.say('בטלפון הופיעה שאלה "Allow USB debugging?" - סמן "Always allow" ולחץ Allow')
                warned = True
            time.sleep(1)
        raise RuntimeError('הטלפון לא התחבר. ודא שהכבל מחובר ושהפעלת USB debugging.')

    def wait_fastboot(self, msg):
        self.say(msg)
        for i in range(120):
            if fastboot_devices():
                return
            time.sleep(1)
        raise RuntimeError('המחשב לא רואה את הטלפון במצב Fastboot.\n'
                           'פתרון נפוץ: מנהל ההתקנים ← Android ← עדכון מנהל התקן ← Google USB Driver.')

    def do_phone(self):
        self.step('phone', 'run')
        if not any(s == 'device' for _, s in adb_devices()):
            self.wait_adb('חבר את הטלפון בכבל USB.\n'
                          'בטלפון: הגדרות ← מערכת ← אפשרויות למפתחים ← הפעל "USB debugging".\n'
                          '(אם אין "אפשרויות למפתחים": הגדרות ← מידע על הטלפון ← 7 לחיצות על "מספר Build")')
        info = phone_info()
        locked = 'נעול 🔒' if info['locked'] == '1' else 'משוחרר 🔓'
        txt = (f"📱 {info['model']}  ({info['device']})\n"
               f"אנדרואיד {info['android']} · גרסה {info['build']} · bootloader {locked}")
        self.ui(self.phone_lbl.configure, {'text': txt, 'fg': '#7ee2a8'})
        self.log(txt.replace('\n', ' | '))
        if 'pixel' not in info['model'].lower():
            if not self.ask('זה לא פיקסל?', f"זוהה: {info['model']}\nהתוכנה בנויה לפיקסל. להמשיך בכל זאת?", True):
                raise RuntimeError('בוטל')
        self.step('phone', 'ok')
        return info

    def do_unlock(self, info):
        self.step('unlock', 'run')
        if info['locked'] != '1':
            self.log('ה-bootloader כבר משוחרר')
            self.step('unlock', 'skip')
            return info
        if info['oem_allowed'] != '1':
            self.wait_button('צריך להפעיל "OEM unlocking":\n'
                             'בטלפון: הגדרות ← מערכת ← אפשרויות למפתחים ← "OEM unlocking" ← הפעל.\n'
                             '(אם האפשרות אפורה: הטלפון נעול על ידי ספק סלולר ואי אפשר לשחרר)\n'
                             'ואז לחץ "עשיתי, המשך".')
            if prop('sys.oem_unlock_allowed') != '1':
                raise RuntimeError('"OEM unlocking" עדיין כבוי.')
        if not self.ask('⚠️ אזהרה: הכול יימחק',
                        'שחרור ה-bootloader מוחק את כל מה שיש בטלפון:\nתמונות, וואטסאפ, אפליקציות, הכול.\n\n'
                        'גיבית הכול?\nלהמשיך ולמחוק את הטלפון?', True):
            raise RuntimeError('בוטל - שום דבר לא השתנה')
        if not self.ask('אישור אחרון', 'בטוח? אין דרך חזרה אחרי זה. הטלפון יימחק.', True):
            raise RuntimeError('בוטל - שום דבר לא השתנה')
        run('adb', 'reboot', 'bootloader')
        self.wait_fastboot('מעביר את הטלפון למצב Fastboot...')
        run('fastboot', 'flashing', 'unlock', timeout=120)
        self.say('בטלפון: לחץ על כפתורי הווליום עד שמופיע "Unlock the bootloader", ואז לחץ על כפתור ההדלקה.')
        for i in range(180):
            code, out = run('fastboot', 'getvar', 'unlocked', timeout=10)
            if 'unlocked: yes' in out:
                break
            time.sleep(2)
        run('fastboot', 'reboot', timeout=30)
        self.step('unlock', 'ok')
        self.wait_button('✅ ה-bootloader שוחרר והטלפון נמחק ועולה מחדש.\n'
                         'עכשיו: הגדר את הטלפון מחדש (אפשר לדלג על הכול), ושוב הפעל\n'
                         'אפשרויות למפתחים ← USB debugging. ואז לחץ "עשיתי, המשך".')
        self.wait_adb('מחכה לטלפון...')
        return phone_info()

    def do_image(self, info):
        self.step('image', 'run')
        dev, build = info['device'], info['build']
        out = WORK / f'init_boot-{dev}-{build}.img'
        if out.exists():
            self.log(f'הקובץ המקורי כבר קיים: {out.name}')
            self.step('image', 'ok')
            return out
        self.say(f'מחפש באתר של גוגל את הגרסה {build} של {dev}...')
        url = None
        try:
            url = find_factory_url(dev, build)
        except Exception as e:
            self.log(f'לא הצלחתי לקרוא את האתר של גוגל: {e}')
        if url:
            fz = WORK / url.rsplit('/', 1)[-1]
            if not fz.exists():
                self.say(f'מוריד את הגרסה המקורית ({build}). זה קובץ גדול (2–4GB), זה ייקח כמה דקות...')
                download(url, fz, lambda g, t: (self.setprog(g / t if t else 0),
                                                self.ui(self.big.configure,
                                                        {'text': f'מוריד את הגרסה המקורית · {g/1073741824:.2f} / {t/1073741824:.2f} GB'})))
            self.say('מחלץ את init_boot.img...')
            extract_init_boot(fz, out, self.log)
            try:
                fz.unlink()  # חוסך 3GB
            except Exception:
                pass
        else:
            # גרסת בטא / לא נמצא - המשתמש בוחר קובץ
            res = queue.Queue()
            self.ui(lambda: res.put(messagebox.showinfo(
                'צריך את הקובץ המקורי',
                f'לא מצאתי באתר של גוגל את הגרסה {build}.\n(זה קורה בגרסאות בטא)\n\n'
                'הורד את ה-Factory Image של הגרסה הזו בדיוק\n(לבטא: developer.android.com ← Android Beta ← Factory images)\n'
                'ואז בחר אותו בחלון הבא (קובץ ZIP, או init_boot.img).')))
            res.get()
            pick = queue.Queue()
            self.ui(lambda: pick.put(filedialog.askopenfilename(
                title='בחר Factory Image (zip) או init_boot.img',
                filetypes=[('Factory image / init_boot', '*.zip *.img'), ('הכול', '*.*')])))
            f = pick.get()
            if not f:
                raise RuntimeError('לא נבחר קובץ')
            if f.lower().endswith('.img'):
                shutil.copy2(f, out)
            else:
                self.say('מחלץ את init_boot.img...')
                extract_init_boot(f, out, self.log)
        self.log(f'✔ init_boot.img מקורי נשמר: {out}')
        self.step('image', 'ok')
        return out

    def do_magisk(self):
        self.step('magisk', 'run')
        if magisk_installed():
            self.log('Magisk כבר מותקן בטלפון')
        else:
            self.say('מוריד את Magisk מה-GitHub הרשמי...')
            rel = json.loads(fetch_text(MAGISK_API))
            asset = next((a for a in rel.get('assets', []) if a['name'].lower().endswith('.apk')), None)
            if not asset:
                raise RuntimeError('לא מצאתי את קובץ ההתקנה של Magisk')
            apk = APP / asset['name']
            download(asset['browser_download_url'], apk, lambda g, t: self.setprog(g / t if t else 0))
            self.say(f"מתקין את Magisk {rel.get('tag_name', '')} בטלפון...")
            code, out = run('adb', 'install', '-r', str(apk), timeout=180)
            if 'Success' not in out:
                raise RuntimeError('ההתקנה של Magisk נכשלה:\n' + out[-300:])
        self.step('magisk', 'ok')

    def do_patch(self, img):
        self.step('patch', 'run')
        run('adb', 'shell', 'rm', '-f', '/sdcard/Download/magisk_patched-*.img')
        code, out = run('adb', 'push', str(img), '/sdcard/Download/init_boot.img', timeout=120)
        if code != 0:
            raise RuntimeError('לא הצלחתי להעביר את הקובץ לטלפון:\n' + out[-300:])
        run('adb', 'shell', 'monkey', '-p', 'com.topjohnwu.magisk', '1')
        self.say('עכשיו בטלפון, ב-Magisk (נפתח לבד):\n'
                 '1. ליד "Magisk" לחץ Install\n'
                 '2. בחר "Select and Patch a File"\n'
                 '3. בחר את init_boot.img מתיקיית ההורדות\n'
                 '4. לחץ "LET\'S GO"\n'
                 'התוכנה תזהה לבד כשזה מוכן.')
        found = None
        for i in range(900):
            code, out = run('adb', 'shell', 'ls', '-t', '/sdcard/Download/', timeout=15)
            names = [n.strip() for n in out.splitlines() if n.strip().startswith('magisk_patched') and n.strip().endswith('.img')]
            if names:
                found = names[0]
                time.sleep(3)  # שהכתיבה תסתיים
                break
            time.sleep(2)
        if not found:
            raise RuntimeError('לא זיהיתי קובץ מתוקן מ-Magisk בתיקיית ההורדות.')
        dest = WORK / found
        code, out = run('adb', 'pull', f'/sdcard/Download/{found}', str(dest), timeout=120)
        if code != 0 or not dest.exists() or dest.stat().st_size < 1_000_000:
            raise RuntimeError('לא הצלחתי למשוך את הקובץ המתוקן מהטלפון.')
        self.log(f'✔ הקובץ המתוקן: {dest.name}')
        self.step('patch', 'ok')
        return dest

    def do_flash(self, image, kind):
        self.step('flash', 'run')
        txt = 'הקובץ המתוקן (root)' if kind == 'patched' else 'הקובץ המקורי (הסרת root)'
        if not self.ask('לצרוב?', f'לצרוב עכשיו את {txt} לטלפון?\n(הטלפון יופעל מחדש)'):
            raise RuntimeError('בוטל לפני הצריבה - שום דבר לא השתנה')
        run('adb', 'reboot', 'bootloader')
        self.wait_fastboot('מעביר את הטלפון למצב Fastboot...')
        self.say(f'צורב את {txt}...')
        code, out = run('fastboot', 'flash', 'init_boot', str(image), timeout=180)
        if code != 0 or 'FAILED' in out.upper():
            raise RuntimeError('הצריבה נכשלה:\n' + out[-400:] +
                               '\n\nהטלפון עדיין במצב Fastboot. אפשר לנסות שוב, או "הסרת root" כדי להחזיר את המקור.')
        run('fastboot', 'reboot', timeout=30)
        self.step('flash', 'ok')
        self.say('✔ נצרב. הטלפון עולה מחדש (עד דקה)...')
        try:
            self.wait_adb('מחכה שהטלפון יעלה...')
        except Exception:
            pass

    def do_unroot(self, info):
        for k in ('unlock', 'magisk', 'patch'):
            self.step(k, 'skip')
        img = self.do_image(info)
        self.do_flash(img, 'stock')
        self.say('✅ ה-root הוסר (הוחזר הקובץ המקורי). ה-bootloader נשאר משוחרר.')


def main():
    root = tk.Tk()
    try:
        root.iconbitmap(default='')
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
