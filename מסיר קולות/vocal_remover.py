# -*- coding: utf-8 -*-
"""
מסיר קולות - King400
הפרדת שירה ומנגינה, פיצול לכלים, שינוי סולם וקצב, זיהוי BPM וסולם, חיתוך וחיבור.
הכול רץ אצלך במחשב (עם GPU אם יש כרטיס NVIDIA).
"""
import os, sys, json, threading, uuid, subprocess, shutil, time, re, logging
import webbrowser, urllib.parse, mimetypes, socket, ipaddress
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
APPDIR = Path(os.environ.get('APPDATA', str(Path.home() / '.config'))) / 'king400' / 'vocal-remover'
WORK = APPDIR / 'work'
MODELS = APPDIR / 'models'
OUT = Path.home() / 'Music' / 'מסיר קולות'
for d in (WORK, MODELS, OUT):
    d.mkdir(parents=True, exist_ok=True)

PORT = 8765


def add_ffmpeg_to_path():
    # אחרי התקנה עם winget, ffmpeg עוד לא ב-PATH של החלון הנוכחי - מוצאים אותו לבד
    if shutil.which('ffmpeg'):
        return
    la = os.environ.get('LOCALAPPDATA', '')
    cands = [os.path.join(la, 'Microsoft', 'WinGet', 'Links')]
    pk = os.path.join(la, 'Microsoft', 'WinGet', 'Packages')
    try:
        for d in os.listdir(pk):
            if d.lower().startswith('gyan.ffmpeg'):
                for root, dirs, files in os.walk(os.path.join(pk, d)):
                    if 'ffmpeg.exe' in files:
                        cands.append(root)
    except Exception:
        pass
    for c in cands:
        if os.path.isfile(os.path.join(c, 'ffmpeg.exe')):
            os.environ['PATH'] = c + os.pathsep + os.environ.get('PATH', '')
            return


add_ffmpeg_to_path()

if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w', encoding='utf-8')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w', encoding='utf-8')
VERSION = '1.7'
NOWIN = 0x08000000 if os.name == 'nt' else 0
AUDIO_EXT = {'.mp3', '.wav', '.flac', '.m4a', '.ogg', '.aac', '.wma', '.opus', '.mp4', '.mkv', '.webm', '.aiff', '.aif'}

STEM_HE = {
    'vocals': 'שירה', 'instrumental': 'מנגינה', 'no vocals': 'מנגינה', 'drums': 'תופים',
    'bass': 'בס', 'other': 'כלים אחרים', 'guitar': 'גיטרה', 'piano': 'פסנתר',
}
STEM_ORDER = ['vocals', 'instrumental', 'drums', 'bass', 'guitar', 'piano', 'other']
MODEL_MAP = {
    ('2', 'best'): 'model_bs_roformer_ep_317_sdr_12.9755.ckpt',
    ('2', 'fast'): 'UVR-MDX-NET-Inst_HQ_3.onnx',
    ('4', 'best'): 'htdemucs_ft.yaml',
    ('4', 'fast'): 'htdemucs.yaml',
    ('6', 'best'): 'htdemucs_6s.yaml',
    ('6', 'fast'): 'htdemucs_6s.yaml',
}
CODEC = {
    'mp3': ['-c:a', 'libmp3lame', '-b:a', '320k'],
    'wav': ['-c:a', 'pcm_s16le'],
    'flac': ['-c:a', 'flac'],
}

ALLOWED = set()          # קבצים שהמשתמש בחר בעצמו ומותר להגיש לדפדפן
JOBS = {}
SEP_LOCK = threading.Lock()
_SEP_CACHE = {}
LAST_PING = [0.0]


# ---------------------------------------------------------------- עזרים
def safe_name(s):
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', s).strip().strip('.')
    return s[:80] or 'שיר'


def unique_path(p: Path):
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f'{p.stem} ({i}){p.suffix}') if p.suffix else p.with_name(f'{p.name} ({i})')
        if not q.exists():
            return q
        i += 1


def run(cmd, j=None):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', creationflags=NOWIN)
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or '').strip().splitlines()[-3:]
        raise RuntimeError('\n'.join(tail) or f'הפקודה נכשלה ({r.returncode})')
    return r.stdout


def ffmpeg_ok():
    return shutil.which('ffmpeg') is not None


def duration(path):
    try:
        out = run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)])
        return float(out.strip())
    except Exception:
        return 0.0


def allow(p):
    p = str(Path(p).resolve())
    ALLOWED.add(p)
    return p


def is_allowed(p):
    try:
        rp = Path(p).resolve()
    except Exception:
        return False
    if str(rp) in ALLOWED:
        return True
    for root in (OUT, WORK):
        try:
            rp.relative_to(root.resolve())
            return True
        except ValueError:
            pass
    return False


def file_info(p):
    p = Path(allow(p))
    return {'path': str(p), 'name': p.name, 'title': p.stem, 'dur': duration(p), 'size': p.stat().st_size}


_DEV = [None]
def device_name():
    if _DEV[0]:
        return _DEV[0]
    name = 'CPU'
    try:
        import torch
        if torch.cuda.is_available():
            name = 'GPU · ' + torch.cuda.get_device_name(0)
    except Exception:
        pass
    _DEV[0] = name
    return name


# ---------------------------------------------------------------- חלונות עיון ושמירה (של Windows)
DLG = r'''
import sys, json, tkinter as tk
from tkinter import filedialog as fd
r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); r.update()
k = sys.argv[1]; a = json.loads(sys.argv[2])
AUD = [('קבצי שמע ווידאו', '*.mp3 *.wav *.flac *.m4a *.ogg *.aac *.wma *.opus *.mp4 *.mkv *.webm *.aiff *.aif'), ('כל הקבצים', '*.*')]
if k == 'open':
    res = fd.askopenfilenames(parent=r, title=a.get('title', 'בחר שיר'), filetypes=AUD) if a.get('multi') else fd.askopenfilename(parent=r, title=a.get('title', 'בחר שיר'), filetypes=AUD)
    res = list(res) if isinstance(res, (tuple, list)) else ([res] if res else [])
elif k == 'save':
    ext = a.get('ext', '.mp3')
    res = fd.asksaveasfilename(parent=r, title='שמירה', initialdir=a.get('dir'), initialfile=a.get('name'), defaultextension=ext, filetypes=[(ext[1:].upper(), '*' + ext), ('כל הקבצים', '*.*')])
else:
    res = fd.askdirectory(parent=r, title=a.get('title', 'בחר תיקייה לשמירה'), initialdir=a.get('dir'))
sys.stdout.write(json.dumps(res, ensure_ascii=True))
'''


def dialog(kind, **a):
    exe = sys.executable
    if exe.lower().endswith('pythonw.exe'):
        alt = exe[:-11] + 'python.exe'
        if os.path.exists(alt):
            exe = alt
    r = subprocess.run([exe, '-c', DLG, kind, json.dumps(a)], capture_output=True, text=True, creationflags=NOWIN)
    try:
        return json.loads(r.stdout.strip() or 'null')
    except Exception:
        return None


# ---------------------------------------------------------------- משימות ברקע
def log(j, msg):
    j['log'].append(msg)
    j['log'] = j['log'][-40:]
    filelog(f"[{j['id']}] {msg}")


def filelog(msg):
    try:
        with open(HERE / 'log.txt', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%d/%m %H:%M:%S ') + msg + '\n')
    except Exception:
        pass


def new_job(fn, *args):
    j = {'id': uuid.uuid4().hex[:10], 'state': 'running', 'log': [], 'out': [], 'error': None,
         'start': time.time(), 'end': None, 'result': None, 'progress': None}
    JOBS[j['id']] = j
    filelog(f"[{j['id']}] התחלה: {fn.__name__} {args}")

    def go():
        try:
            fn(j, *args)
            j['state'] = 'done'
        except Exception as e:
            import traceback
            j['state'] = 'error'
            j['error'] = str(e)
            log(j, 'שגיאה: ' + str(e))
            filelog(traceback.format_exc())
        j['end'] = time.time()
    threading.Thread(target=go, daemon=True).start()
    return j['id']


class JobLog(logging.Handler):
    def __init__(self, j):
        super().__init__(logging.INFO)
        self.j = j

    def emit(self, rec):
        try:
            m = rec.getMessage()
            if len(m) < 200:
                log(self.j, m)
            mm = re.search(r'(\d+)/(\d+)', m)
            if mm and 'chunk' in m.lower():
                self.j['progress'] = int(mm.group(1)) / max(1, int(mm.group(2)))
        except Exception:
            pass


class TqdmCatcher:
    """תופס את פס ההתקדמות של המנוע (tqdm שכותב ל-stderr) כדי להציג אחוזים."""
    def __init__(self, j, real):
        self.j, self.real = j, real

    def write(self, s):
        m = re.findall(r'(\d{1,3})%\|', s)
        if m:
            self.j['progress'] = int(m[-1]) / 100
        try:
            if self.real:
                self.real.write(s)
        except Exception:
            pass

    def flush(self):
        try:
            if self.real:
                self.real.flush()
        except Exception:
            pass


# ---------------------------------------------------------------- הפרדה
def get_separator(model, outdir, fmt):
    from audio_separator.separator import Separator
    key = (model, fmt)
    sep = _SEP_CACHE.get(key)
    if sep is None:
        kw = dict(log_level=logging.INFO, model_file_dir=str(MODELS), output_dir=str(outdir), output_format=fmt.upper())
        try:
            sep = Separator(output_bitrate='320k', **kw) if fmt == 'mp3' else Separator(**kw)
        except TypeError:
            sep = Separator(**kw)
        sep.load_model(model_filename=model)
        _SEP_CACHE.clear()
        _SEP_CACHE[key] = sep
    sep.output_dir = str(outdir)
    try:
        sep.model_instance.output_dir = str(outdir)
    except Exception:
        pass
    return sep


def stem_key(fname):
    tags = re.findall(r'\(([^)]+)\)', fname)
    for t in reversed(tags):
        k = t.strip().lower().replace('_', ' ')
        if k in STEM_HE:
            return 'instrumental' if k == 'no vocals' else k
    low = fname.lower()
    for k in STEM_HE:
        if k in low:
            return 'instrumental' if k == 'no vocals' else k
    return 'other'


def run_engine(j, src, model, fmt, tmp):
    """מריץ את מנוע ההפרדה ומחזיר {ערוץ: קובץ} בתיקייה הזמנית."""
    tmp.mkdir(parents=True, exist_ok=True)
    src = Path(src)
    if src.suffix.lower() not in ('.wav', '.flac', '.mp3', '.ogg'):
        # וידאו / M4A וכו' - מחלצים קודם את הקול
        j['phase'] = 'מחלץ את הקול מהקובץ'
        wav = tmp / 'input' / (safe_name(src.stem) + '.wav')
        wav.parent.mkdir(parents=True, exist_ok=True)
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vn', '-map', '0:a:0', '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', str(wav)])
        src = wav
    log(j, 'מעבד על ' + device_name())
    handler = JobLog(j)
    lg = logging.getLogger('audio_separator')
    lg.addHandler(handler)
    real_err = sys.stderr
    try:
        with SEP_LOCK:
            j['phase'] = 'טוען מודל (בפעם הראשונה הוא יורד, זה לוקח כמה דקות)'
            watching = [True]

            def watch():
                # מציג כמה MB של המודל כבר ירדו
                start = sum(f.stat().st_size for f in MODELS.rglob('*') if f.is_file())
                while watching[0]:
                    time.sleep(1.5)
                    try:
                        now = sum(f.stat().st_size for f in MODELS.rglob('*') if f.is_file())
                    except Exception:
                        continue
                    if now > start and watching[0]:
                        j['phase'] = f'מוריד את המודל · {(now - start) / 1048576:.0f} MB (רק בפעם הראשונה)'
                        filelog(f"[{j['id']}] הורדה: {(now - start) / 1048576:.0f} MB")
            threading.Thread(target=watch, daemon=True).start()
            sys.stderr = TqdmCatcher(j, real_err)
            try:
                sep = get_separator(model, tmp, fmt)
            finally:
                watching[0] = False
                sys.stderr = real_err
                j['progress'] = None
            log(j, 'המודל נטען')
            j['phase'] = 'מפריד'
            j['progress'] = 0
            sys.stderr = TqdmCatcher(j, real_err)
            try:
                files = sep.separate(str(src))
            finally:
                sys.stderr = real_err
    finally:
        lg.removeHandler(handler)
    got = {}
    for f in files:
        fp = Path(f)
        if not fp.is_absolute():
            fp = tmp / fp
        if fp.exists():
            got.setdefault(stem_key(fp.name), fp)
    if not got:
        raise RuntimeError('המנוע לא החזיר קבצים')
    return got


def do_separate(j, path, stems, quality, fmt):
    src = Path(path)
    model = MODEL_MAP[(stems, quality)]
    tmp = WORK / ('sep_' + j['id'])
    dest = unique_path(OUT / safe_name(src.stem))
    raw = run_engine(j, src, model, fmt, tmp)
    j['phase'] = 'מסדר קבצים'
    dest.mkdir(parents=True, exist_ok=True)
    got = {}
    for k, fp in raw.items():
        target = dest / f'{STEM_HE[k]}{fp.suffix.lower()}'
        shutil.move(str(fp), str(target))
        got[k] = target
    # במצב 4/6 ערוצים: נבנה גם "מנגינה" (הכול חוץ משירה) לקריוקי
    if 'vocals' in got and 'instrumental' not in got and len(got) > 2:
        others = [p for k, p in got.items() if k != 'vocals']
        target = dest / f'{STEM_HE["instrumental"]}.{fmt}'
        cmd = ['ffmpeg', '-y', '-v', 'error']
        for p in others:
            cmd += ['-i', str(p)]
        cmd += ['-filter_complex', f'amix=inputs={len(others)}:normalize=0', *CODEC[fmt], str(target)]
        try:
            run(cmd)
            got['instrumental'] = target
        except Exception as e:
            log(j, 'לא הצלחתי לבנות מנגינה משולבת: ' + str(e))
    shutil.rmtree(tmp, ignore_errors=True)
    j['out'] = [{'stem': k, 'label': STEM_HE[k], 'path': str(got[k])}
                for k in STEM_ORDER if k in got]
    j['result'] = {'folder': str(dest), 'title': src.stem}
    log(j, 'נשמר ב: ' + str(dest))


VIDEO_EXT = {'.mp4', '.mkv', '.webm', '.mov', '.avi', '.m4v', '.wmv', '.ts'}


def has_video(path):
    try:
        out = run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=codec_type,disposition=attached_pic',
                   '-of', 'json', str(path)])
        for st in json.loads(out).get('streams', []):
            if not st.get('disposition', {}).get('attached_pic'):
                return True
    except Exception:
        pass
    return False


def do_bgremove(j, path, quality, fmt, keep):
    """מסיר מוזיקת רקע: משאיר דיבור / שירה. בסרטון - מחזיר סרטון עם הקול הנקי."""
    src = Path(path)
    model = MODEL_MAP[('2', quality)]
    tmp = WORK / ('bg_' + j['id'])
    folder = unique_path(OUT / 'בלי מוזיקת רקע' / safe_name(src.stem))
    raw = run_engine(j, src, model, 'wav', tmp)
    voice = raw.get('vocals')
    music = raw.get('instrumental')
    if not voice:
        raise RuntimeError('לא נמצא דיבור / שירה בקובץ')
    j['phase'] = 'בונה את הקובץ הנקי'
    j['progress'] = None
    folder.mkdir(parents=True, exist_ok=True)
    clean = folder / f'בלי מוזיקה.{fmt}'
    k = max(0.0, min(1.0, keep / 100.0))
    if k > 0 and music:
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(voice), '-i', str(music), '-filter_complex',
             f'[1:a]volume={k:.3f}[m];[0:a][m]amix=inputs=2:normalize=0', *CODEC[fmt], str(clean)])
    else:
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(voice), *CODEC[fmt], str(clean)])
    out = [{'stem': 'vocals', 'label': 'בלי מוזיקה', 'path': str(clean)}]
    if music:
        mus = folder / f'רק המוזיקה.{fmt}'
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(music), *CODEC[fmt], str(mus)])
        out.append({'stem': 'instrumental', 'label': 'רק המוזיקה (מה שהוסר)', 'path': str(mus)})
    video = None
    if src.suffix.lower() in VIDEO_EXT and has_video(src):
        j['phase'] = 'מכניס את הקול הנקי לסרטון'
        ext = src.suffix.lower() if src.suffix.lower() in ('.mp4', '.mkv', '.mov', '.m4v') else '.mkv'
        video = folder / f'{safe_name(src.stem)} - בלי מוזיקה{ext}'
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-i', str(clean),
             '-map', '0:v:0', '-map', '1:a:0', '-map', '0:s?', '-c:v', 'copy', '-c:s', 'copy',
             '-c:a', 'aac', '-b:a', '256k', '-shortest', str(video)])
        log(j, 'הסרטון נשמר: ' + str(video))
    shutil.rmtree(tmp, ignore_errors=True)
    j['out'] = out
    j['result'] = {'folder': str(folder), 'title': src.stem, 'video': str(video) if video else None}


# ---------------------------------------------------------------- כלי ffmpeg
def atempo_chain(x):
    parts = []
    while x > 2.0:
        parts.append('atempo=2.0'); x /= 2.0
    while x < 0.5:
        parts.append('atempo=0.5'); x /= 0.5
    parts.append(f'atempo={x:.6f}')
    return ','.join(parts)


def do_pitch(j, path, semi, tempo, fmt):
    src = Path(path)
    folder = OUT / 'שינוי סולם וקצב'
    folder.mkdir(parents=True, exist_ok=True)
    tag = []
    if semi:
        tag.append(f'{semi:+g} טונים')
    if tempo != 100:
        tag.append(f'קצב {tempo:g}%')
    out = unique_path(folder / f'{safe_name(src.stem)} ({", ".join(tag) or "ללא שינוי"}).{fmt}')
    ratio = 2 ** (semi / 12.0)
    t = tempo / 100.0
    j['phase'] = 'משנה סולם וקצב'
    try:
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vn',
             '-af', f'aresample=44100,rubberband=pitch={ratio:.6f}:tempo={t:.6f}:formant=preserved',
             *CODEC[fmt], str(out)])
        log(j, 'עובד עם Rubber Band (איכות גבוהה)')
    except Exception:
        log(j, 'Rubber Band לא זמין, משתמש בשיטה חלופית')
        af = f'aresample=44100,asetrate={44100 * ratio:.3f},aresample=44100,{atempo_chain(t / ratio)}'
        run(['ffmpeg', '-y', '-v', 'error', '-i', str(src), '-vn', '-af', af, *CODEC[fmt], str(out)])
    j['out'] = [{'stem': 'result', 'label': 'תוצאה', 'path': str(out)}]
    j['result'] = {'folder': str(folder)}


def do_cut(j, path, start, end, fade_in, fade_out, fmt):
    src = Path(path)
    folder = OUT / 'חיתוכים'
    folder.mkdir(parents=True, exist_ok=True)
    length = max(0.05, end - start)
    out = unique_path(folder / f'{safe_name(src.stem)} ({fmt_t(start)} עד {fmt_t(end)}).{fmt}'.replace(':', '.'))
    af = []
    if fade_in > 0:
        af.append(f'afade=t=in:st=0:d={fade_in:.3f}')
    if fade_out > 0:
        af.append(f'afade=t=out:st={max(0, length - fade_out):.3f}:d={fade_out:.3f}')
    cmd = ['ffmpeg', '-y', '-v', 'error', '-ss', f'{start:.3f}', '-t', f'{length:.3f}', '-i', str(src), '-vn']
    if af:
        cmd += ['-af', ','.join(af)]
    j['phase'] = 'חותך'
    run(cmd + CODEC[fmt] + [str(out)])
    j['out'] = [{'stem': 'result', 'label': 'קטע חתוך', 'path': str(out)}]
    j['result'] = {'folder': str(folder)}


def do_join(j, paths, xfade, fmt):
    folder = OUT / 'חיבורים'
    folder.mkdir(parents=True, exist_ok=True)
    out = unique_path(folder / f'{safe_name(Path(paths[0]).stem)} + עוד {len(paths) - 1}.{fmt}')
    cmd = ['ffmpeg', '-y', '-v', 'error']
    for p in paths:
        cmd += ['-i', str(p)]
    fl = [f'[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]' for i in range(len(paths))]
    if xfade > 0 and len(paths) > 1:
        cur = 'a0'
        for i in range(1, len(paths)):
            nxt = f'x{i}'
            fl.append(f'[{cur}][a{i}]acrossfade=d={xfade:.2f}:c1=tri:c2=tri[{nxt}]')
            cur = nxt
        last = cur
    else:
        fl.append(''.join(f'[a{i}]' for i in range(len(paths))) + f'concat=n={len(paths)}:v=0:a=1[out]')
        last = 'out'
    cmd += ['-filter_complex', ';'.join(fl), '-map', f'[{last}]', *CODEC[fmt], str(out)]
    j['phase'] = 'מחבר'
    run(cmd)
    j['out'] = [{'stem': 'result', 'label': 'שיר מחובר', 'path': str(out)}]
    j['result'] = {'folder': str(folder)}


def fmt_t(s):
    s = max(0, s)
    return f'{int(s // 60)}:{int(s % 60):02d}'


# ---------------------------------------------------------------- BPM וסולם
NOTES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
NOTES_HE = ['דו', 'דו דיאז', 'רה', 'רה דיאז', 'מי', 'פה', 'פה דיאז', 'סול', 'סול דיאז', 'לה', 'לה דיאז', 'סי']
CAMELOT_MAJ = ['8B', '3B', '10B', '5B', '12B', '7B', '2B', '9B', '4B', '11B', '6B', '1B']
CAMELOT_MIN = ['5A', '12A', '7A', '2A', '9A', '4A', '11A', '6A', '1A', '8A', '3A', '10A']


def do_analyze(j, path):
    import numpy as np
    import librosa
    j['phase'] = 'מנתח'
    y, sr = librosa.load(str(path), sr=22050, mono=True, duration=240)
    j['progress'] = 0.3
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.atleast_1d(tempo)[0])
    j['progress'] = 0.6
    y_h = librosa.effects.harmonic(y)
    chroma = librosa.feature.chroma_cqt(y=y_h, sr=sr).mean(axis=1)
    maj = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    mnr = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    scores = []
    for i in range(12):
        scores.append((float(np.nan_to_num(np.corrcoef(chroma, np.roll(maj, i))[0, 1])), i, 'major'))
        scores.append((float(np.nan_to_num(np.corrcoef(chroma, np.roll(mnr, i))[0, 1])), i, 'minor'))
    scores.sort(reverse=True)
    sc, i, mode = scores[0]
    alt = scores[1]
    j['result'] = {
        'bpm': round(bpm, 1),
        'bpm_half': round(bpm / 2, 1), 'bpm_double': round(bpm * 2, 1),
        'key': f'{NOTES[i]} {"Major" if mode == "major" else "Minor"}',
        'key_he': f'{NOTES_HE[i]} {"מז׳ור" if mode == "major" else "מינור"}',
        'camelot': (CAMELOT_MAJ if mode == 'major' else CAMELOT_MIN)[i],
        'alt': f'{NOTES[alt[1]]} {"Major" if alt[2] == "major" else "Minor"}',
        'confidence': round(float(sc) * 100),
    }
    j['progress'] = 1


# ---------------------------------------------------------------- יוטיוב
def do_youtube(j, url):
    d = WORK / 'youtube'
    d.mkdir(parents=True, exist_ok=True)
    j['phase'] = 'מוריד מיוטיוב'
    out = run([sys.executable.replace('pythonw.exe', 'python.exe'), '-m', 'yt_dlp', '--no-playlist', '-f', 'bestaudio/best',
               '-x', '--audio-format', 'wav', '-o', str(d / '%(title).80s.%(ext)s'),
               '--print', 'after_move:filepath', '--no-progress', url])
    lines = [l for l in out.strip().splitlines() if l.strip()]
    if not lines or not os.path.exists(lines[-1]):
        raise RuntimeError('ההורדה נכשלה')
    j['result'] = file_info(lines[-1])


# ---------------------------------------------------------------- שרת
def read_html():
    return (HERE / 'ui.html').read_bytes()


TS_NET = ipaddress.ip_network('100.64.0.0/10')   # Tailscale


def client_ok(ip):
    try:
        a = ipaddress.ip_address(ip)
        if getattr(a, 'ipv4_mapped', None):
            a = a.ipv4_mapped
        return a.is_loopback or a.is_private or a in TS_NET
    except ValueError:
        return False


def lan_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(i for i in ips if not i.startswith('127.'))


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def local(self):
        return self.client_address[0] in ('127.0.0.1', '::1', '::ffff:127.0.0.1')

    def handle_one_request(self):
        if not client_ok(self.client_address[0]):
            self.close_connection = True
            return
        return super().handle_one_request()

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(b)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    # ---- GET
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path in ('/', '/index.html'):
            b = read_html()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b)
        elif u.path == '/file':
            p = q.get('p', [''])[0]
            if not p or not is_allowed(p) or not os.path.isfile(p):
                return self.send_json({'error': 'אין גישה לקובץ'}, 403)
            self.serve_file(p, q.get('dl', [''])[0] == '1')
        elif u.path == '/api/job':
            j = JOBS.get(q.get('id', [''])[0])
            if not j:
                return self.send_json({'error': 'משימה לא נמצאה'}, 404)
            el = (j['end'] or time.time()) - j['start']
            self.send_json({k: j.get(k) for k in ('id', 'state', 'log', 'out', 'error', 'result', 'progress', 'phase')} | {'elapsed': el})
        elif u.path == '/api/info':
            self.send_json({'device': device_name(), 'ffmpeg': ffmpeg_ok(), 'out': str(OUT), 'engine': engine_ok(),
                            'remote': not self.local(), 'version': VERSION, 'lan': [f'{i}:{PORT}' for i in lan_ips()], 'app': 'king400-vocal-remover'})
        else:
            self.send_json({'error': 'לא נמצא'}, 404)

    def serve_file(self, p, download=False):
        size = os.path.getsize(p)
        ctype = mimetypes.guess_type(p)[0] or 'application/octet-stream'
        rng = self.headers.get('Range')
        start, end = 0, size - 1
        if rng and rng.startswith('bytes='):
            a, _, b = rng[6:].partition('-')
            start = int(a) if a else 0
            end = int(b) if b else size - 1
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        if download:
            fn = os.path.basename(p)
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + urllib.parse.quote(fn))
        self.send_header('Content-Length', str(end - start + 1))
        self.end_headers()
        with open(p, 'rb') as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    # ---- POST
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        route = u.path[len('/api/'):] if u.path.startswith('/api/') else ''
        try:
            if route == 'upload':
                name = safe_name(q.get('name', ['song.mp3'])[0])
                d = WORK / 'uploads'
                d.mkdir(parents=True, exist_ok=True)
                p = unique_path(d / name)
                n = int(self.headers.get('Content-Length') or 0)
                with open(p, 'wb') as f:
                    while n > 0:
                        c = self.rfile.read(min(1 << 20, n))
                        if not c:
                            break
                        f.write(c)
                        n -= len(c)
                return self.send_json(file_info(p))
            if route == 'savebytes' and not self.local():
                d = OUT / 'מיקסים'
                d.mkdir(parents=True, exist_ok=True)
                p = unique_path(d / safe_name(q.get('name', ['mix.wav'])[0]))
                p.write_bytes(self.body())
                return self.send_json({'path': str(p)})
            if route == 'savebytes':
                name = safe_name(q.get('name', ['mix.wav'])[0])
                data = self.body()
                dest = dialog('save', name=name, ext=Path(name).suffix or '.wav', dir=str(OUT))
                if not dest:
                    return self.send_json({'cancel': True})
                Path(dest).write_bytes(data)
                return self.send_json({'saved': dest})

            a = json.loads(self.body() or b'{}')
            if route in ('pick', 'save', 'open', 'quit') and not self.local():
                return self.send_json({'error': 'הפעולה הזו זמינה רק במחשב עצמו'}, 403)
            if route == 'ping':
                LAST_PING[0] = time.time()
                return self.send_json({'ok': True})
            if route == 'pick':
                files = dialog('open', multi=bool(a.get('multi')), title=a.get('title', 'בחר שיר'))
                return self.send_json({'files': [file_info(f) for f in (files or []) if os.path.isfile(f)]})
            if route == 'fileinfo':
                return self.send_json(file_info(check(a['path'])))
            if route == 'youtube':
                return self.send_json({'job': new_job(do_youtube, a['url'])})
            if route == 'separate':
                if not engine_ok():
                    return self.send_json({'error': 'מנוע ההפרדה לא מותקן. הפעל את "התקנה ראשונה.bat"'})
                return self.send_json({'job': new_job(do_separate, check(a['path']), str(a.get('stems', '2')),
                                                      a.get('quality', 'best'), fmt_of(a))})
            if route == 'bgremove':
                if not engine_ok():
                    return self.send_json({'error': 'מנוע ההפרדה לא מותקן. הפעל את "התקנה ראשונה.bat"'})
                return self.send_json({'job': new_job(do_bgremove, check(a['path']), a.get('quality', 'best'),
                                                      fmt_of(a), float(a.get('keep', 0)))})
            if route == 'pitch':
                return self.send_json({'job': new_job(do_pitch, check(a['path']), float(a.get('semi', 0)),
                                                      float(a.get('tempo', 100)), fmt_of(a))})
            if route == 'cut':
                return self.send_json({'job': new_job(do_cut, check(a['path']), float(a['start']), float(a['end']),
                                                      float(a.get('fadeIn', 0)), float(a.get('fadeOut', 0)), fmt_of(a))})
            if route == 'join':
                ps = [check(p) for p in a['paths']]
                if len(ps) < 2:
                    return self.send_json({'error': 'צריך לפחות 2 שירים'})
                return self.send_json({'job': new_job(do_join, ps, float(a.get('xfade', 0)), fmt_of(a))})
            if route == 'analyze':
                return self.send_json({'job': new_job(do_analyze, check(a['path']))})
            if route == 'save':
                ps = [check(p) for p in a['paths']]
                if len(ps) == 1:
                    src = Path(ps[0])
                    name = a.get('name') or src.name
                    dest = dialog('save', name=name, ext=src.suffix, dir=str(src.parent))
                    if not dest:
                        return self.send_json({'cancel': True})
                    shutil.copy2(src, dest)
                    return self.send_json({'saved': dest})
                folder = dialog('dir', title='בחר איפה לשמור את כל הקבצים', dir=str(OUT))
                if not folder:
                    return self.send_json({'cancel': True})
                target = unique_path(Path(folder) / safe_name(a.get('title') or 'הפרדה'))
                target.mkdir(parents=True, exist_ok=True)
                for p in ps:
                    shutil.copy2(p, target / Path(p).name)
                return self.send_json({'saved': str(target)})
            if route == 'open':
                p = a.get('path') or str(OUT)
                if os.name == 'nt':
                    if os.path.isfile(p):
                        subprocess.Popen(['explorer', '/select,', p])
                    else:
                        os.startfile(p)
                return self.send_json({'ok': True})
            if route == 'quit':
                self.send_json({'ok': True})
                threading.Timer(0.3, lambda: os._exit(0)).start()
                return
            self.send_json({'error': 'לא נמצא'}, 404)
        except Exception as e:
            self.send_json({'error': str(e)})


def check(p):
    if not p or not is_allowed(p) or not os.path.isfile(p):
        raise RuntimeError('הקובץ לא נמצא')
    return str(Path(p).resolve())


def fmt_of(a):
    f = str(a.get('fmt', 'mp3')).lower()
    return f if f in CODEC else 'mp3'


_ENGINE = [None]
def engine_ok():
    # לא שומרים "לא מותקן", כדי שאחרי ההתקנה זה יעבוד בלי לסגור את התוכנה
    if not _ENGINE[0]:
        try:
            import importlib, importlib.util
            importlib.invalidate_caches()
            _ENGINE[0] = all(importlib.util.find_spec(m) is not None for m in ('audio_separator', 'audioread', 'torch'))
        except Exception:
            _ENGINE[0] = False
    return _ENGINE[0]


def open_window(url):
    if os.name == 'nt':
        for exe in ('msedge', 'chrome'):
            try:
                subprocess.Popen(f'start "" {exe} --app={url} --window-size=1280,860', shell=True, creationflags=NOWIN)
                return
            except Exception:
                pass
    webbrowser.open(url)


def watchdog():
    # נסגר לבד כמה דקות אחרי שסוגרים את החלון (אם אין משימה שרצה)
    while True:
        time.sleep(15)
        busy = any(j['state'] == 'running' for j in JOBS.values())
        if LAST_PING[0] and not busy and time.time() - LAST_PING[0] > 120:
            os._exit(0)


class Server(ThreadingHTTPServer):
    # ב-Windows, reuse מאפשר לכמה עותקים לתפוס את אותו פורט - לא רוצים את זה
    allow_reuse_address = False

    def server_bind(self):
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def kill_old_copies():
    """סוגר עותקים ישנים של התוכנה שנשארו פתוחים ברקע (רק של vocal_remover.py)."""
    if os.name != 'nt':
        return
    ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%%'\" | "
          "Where-Object { $_.CommandLine -like '*vocal_remover.py*' -and $_.ProcessId -ne %d -and $_.ProcessId -ne %d } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" % (os.getpid(), os.getppid()))
    # (ב-venv של Windows, pythonw הוא משגר שמריץ אותנו כתהליך-בן - אסור לסגור אותו, אחרת נסגרים גם אנחנו)
    try:
        subprocess.run(['powershell', '-NoProfile', '-Command', ps], timeout=20, creationflags=NOWIN,
                       capture_output=True)
        time.sleep(0.8)
    except Exception:
        pass


def main():
    files = [a for a in sys.argv[1:] if os.path.isfile(a)]
    url = f'http://127.0.0.1:{PORT}/'
    if '--keep-old' not in sys.argv:
        kill_old_copies()
    try:
        srv = Server(('0.0.0.0', PORT), H)
    except OSError:
        # כבר פתוח. אם זו גרסה ישנה (או בלי המנוע) - סוגרים אותה ופותחים מחדש
        import urllib.request
        old = None
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/api/info', timeout=3) as r:
                old = json.loads(r.read().decode('utf-8'))
        except Exception:
            pass
        if old and old.get('version') == VERSION and old.get('engine'):
            open_window(url)
            return
        try:
            urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/api/quit', data=b'{}', method='POST'), timeout=3)
        except Exception:
            pass
        srv = None
        for _ in range(20):
            time.sleep(0.5)
            try:
                srv = Server(('0.0.0.0', PORT), H)
                break
            except OSError:
                pass
        if srv is None:
            startlog('port still busy after quitting old copy')
            open_window(url)
            return
    if files:
        url += '#open=' + urllib.parse.quote(allow(files[0]))
    if '--stay' not in sys.argv:
        threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=device_name, daemon=True).start()
    startlog('server listening on ' + url)
    if '--no-window' not in sys.argv:
        threading.Timer(0.4, lambda: open_window(url)).start()
    print('מסיר קולות פועל:', url)
    srv.serve_forever()


def startlog(msg):
    try:
        with open(HERE / 'start-log.txt', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%H:%M:%S ') + msg + '\n')
    except Exception:
        pass


if __name__ == '__main__':
    startlog(f'start pid={os.getpid()} ppid={os.getppid()} exe={sys.executable} args={sys.argv[1:]}')
    try:
        main()
    except BaseException as e:
        import traceback
        startlog('CRASH: ' + traceback.format_exc())
        raise
