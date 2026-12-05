# -*- coding: utf-8 -*-
"""
משלב תמונות - King400
גוררים תמונות של אנשים -> הרקע מוסר לבד -> כולם עומדים ביחד בתמונה אחת.
אחר כך מוסיפים רקע, טקסט בעברית וסמיילים, ושומרים.
"""
import os, sys, io, json, time, hashlib, threading, subprocess, webbrowser, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
APPDIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'king400' / 'photo-combiner'
CACHE = APPDIR / 'cache'
CACHE.mkdir(parents=True, exist_ok=True)
OUT = Path.home() / 'Pictures' / 'תמונות משולבות'
PORT = 8766
NOWIN = 0x08000000 if os.name == 'nt' else 0
MODEL = 'isnet-general-use'

if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w')
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w')

STATE = {'model': 'loading', 'error': None}
_SESSION = [None]
_LOCK = threading.Lock()


def log(msg):
    try:
        with open(HERE / 'log.txt', 'a', encoding='utf-8') as f:
            f.write(time.strftime('%d/%m %H:%M:%S ') + msg + '\n')
    except Exception:
        pass


def load_model():
    try:
        from rembg import new_session
        _SESSION[0] = new_session(MODEL)
        STATE['model'] = 'ready'
        log('model ready')
    except Exception as e:
        STATE['model'] = 'error'
        STATE['error'] = str(e)
        log('model error: ' + repr(e))


def cutout(data: bytes) -> bytes:
    key = hashlib.sha1(data).hexdigest()
    cached = CACHE / (key + '.png')
    if cached.exists():
        return cached.read_bytes()
    from PIL import Image, ImageOps
    from rembg import remove
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB')
    # תמונות ענקיות מאטות בלי סיבה
    im.thumbnail((2200, 2200))
    with _LOCK:
        if _SESSION[0] is None:
            load_model()
        out = remove(im, session=_SESSION[0], post_process_mask=True)
    bbox = out.getchannel('A').point(lambda a: 255 if a > 20 else 0).getbbox()
    if bbox:
        out = out.crop(bbox)
    buf = io.BytesIO()
    out.save(buf, 'PNG', optimize=False)
    b = buf.getvalue()
    cached.write_bytes(b)
    return b


def safe_name(s):
    import re
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', s).strip()
    return s[:80] or 'תמונה'


LAST_PING = [time.time()]


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        import socket
        if os.name == 'nt' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def watchdog():
    # נסגר לבד 2 דקות אחרי שסוגרים את החלון
    while True:
        time.sleep(15)
        if time.time() - LAST_PING[0] > 120:
            os._exit(0)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def local(self):
        return self.client_address[0] in ('127.0.0.1', '::1')

    def send(self, code, body, ctype='application/json; charset=utf-8'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        buf = bytearray()
        while len(buf) < n:
            c = self.rfile.read(min(1 << 20, n - len(buf)))
            if not c:
                break
            buf += c
        return bytes(buf)

    def do_GET(self):
        if not self.local():
            return self.send(403, {'error': 'local only'})
        u = urllib.parse.urlparse(self.path)
        if u.path in ('/', '/index.html'):
            return self.send(200, (HERE / 'ui.html').read_bytes(), 'text/html; charset=utf-8')
        if u.path == '/fabric.js':
            return self.send(200, (HERE / 'fabric.min.js').read_bytes(), 'application/javascript')
        if u.path == '/api/ping':
            LAST_PING[0] = time.time()
            return self.send(200, {'ok': True})
        if u.path == '/api/info':
            return self.send(200, {**STATE, 'out': str(OUT)})
        self.send(404, {'error': 'not found'})

    def do_POST(self):
        if not self.local():
            return self.send(403, {'error': 'local only'})
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path == '/api/cutout':
                data = self.body()
                t = time.time()
                png = cutout(data)
                log(f'cutout {len(data)//1024}KB in {time.time()-t:.1f}s')
                return self.send(200, png, 'image/png')
            if u.path == '/api/save':
                data = self.body()
                OUT.mkdir(parents=True, exist_ok=True)
                name = safe_name(q.get('name', ['תמונה משולבת.png'])[0])
                p = OUT / name
                i = 2
                while p.exists():
                    p = OUT / f'{Path(name).stem} ({i}){Path(name).suffix}'
                    i += 1
                p.write_bytes(data)
                if os.name == 'nt' and q.get('open', ['1'])[0] == '1':
                    subprocess.Popen(['explorer', '/select,', str(p)])
                return self.send(200, {'saved': str(p)})
            if u.path == '/api/quit':
                self.send(200, {'ok': True})
                threading.Timer(0.3, lambda: os._exit(0)).start()
                return
            self.send(404, {'error': 'not found'})
        except Exception as e:
            log('ERROR ' + repr(e))
            self.send(500, {'error': str(e)})


def open_window(url):
    if os.name == 'nt':
        subprocess.Popen(f'start "" msedge --app={url} --window-size=1400,900', shell=True, creationflags=NOWIN)
    else:
        webbrowser.open(url)


def main():
    url = f'http://127.0.0.1:{PORT}/'
    try:
        srv = Server(('127.0.0.1', PORT), H)
    except OSError:
        open_window(url)  # כבר פתוח
        return
    threading.Thread(target=load_model, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    if '--no-window' not in sys.argv:
        threading.Timer(0.5, lambda: open_window(url)).start()
    srv.serve_forever()


if __name__ == '__main__':
    main()
