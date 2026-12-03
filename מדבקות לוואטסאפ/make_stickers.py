# -*- coding: utf-8 -*-
"""ממיר תמונות למדבקות וואטסאפ: 512x512 WebP, מתחת ל-100KB.
אפשרות --removebg להסרת רקע (רקע שקוף)."""
import os, sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

if os.name == "nt":
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.SetConsoleMode(k.GetStdHandle(-11), 7)
    except Exception:
        pass

def ensure(mod, pip_name=None):
    try:
        __import__(mod)
        return True
    except ImportError:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet",
                        pip_name or mod], check=False)
        try:
            __import__(mod)
            return True
        except ImportError:
            return False

ensure("PIL", "Pillow")
ensure("bidi", "python-bidi")

try:
    from bidi.algorithm import get_display
    def H(s): return get_display(str(s))
except Exception:
    def H(s): return str(s)

from PIL import Image

GREEN = "\033[92m"; YELLOW = "\033[93m"; RED = "\033[91m"
CYAN = "\033[96m"; GRAY = "\033[90m"; BOLD = "\033[1m"; RESET = "\033[0m"

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".jfif"}
SIZE = 512
MAX_BYTES = 100 * 1024


def collect(args):
    files, base = [], None
    for a in args:
        if os.path.isfile(a) and os.path.splitext(a)[1].lower() in IMG_EXT:
            files.append(a)
            if base is None:
                base = os.path.dirname(a)
        elif os.path.isdir(a):
            if base is None:
                base = a
            for root, _, names in os.walk(a):
                for n in names:
                    if os.path.splitext(n)[1].lower() in IMG_EXT:
                        files.append(os.path.join(root, n))
    return sorted(set(files)), base


def to_sticker(img, remover=None, fill=False):
    img = img.convert("RGBA")
    if remover is not None:
        try:
            img = remover(img).convert("RGBA")
        except Exception as e:
            print(YELLOW + H(f"   (הסרת רקע נכשלה, ממשיך עם רקע מקורי: {e})") + RESET)
    if fill:
        # מילוי ריבוע 1:1 - מגדיל שיכסה את כל הריבוע ואז חותך מהמרכז
        w, h = img.size
        scale = SIZE / min(w, h)
        nw, nh = max(SIZE, int(round(w * scale))), max(SIZE, int(round(h * scale)))
        img = img.resize((nw, nh), Image.LANCZOS)
        left = (nw - SIZE) // 2
        top = (nh - SIZE) // 2
        return img.crop((left, top, left + SIZE, top + SIZE)).convert("RGBA")
    # התאמה לתוך 512x512 תוך שמירת יחס (שוליים שקופים)
    img.thumbnail((SIZE, SIZE), Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    x = (SIZE - img.width) // 2
    y = (SIZE - img.height) // 2
    canvas.paste(img, (x, y), img)
    return canvas


def save_webp(canvas, out_path):
    for q in (90, 80, 70, 60, 50, 42, 35, 28, 20):
        canvas.save(out_path, "WEBP", quality=q, method=6)
        if os.path.getsize(out_path) <= MAX_BYTES:
            return os.path.getsize(out_path)
    return os.path.getsize(out_path)


def run(args):
    remove_bg = "--removebg" in args
    fill = "--fill" in args
    args = [a for a in args if a not in ("--removebg", "--fill")]
    files, base = collect(args)

    if not files:
        print(H("לא נמצאו תמונות. גרור תיקייה או קבצי תמונה על הקובץ."))
        return

    remover = None
    if remove_bg:
        print(BOLD + H("מצב הסרת רקע מופעל.") + RESET)
        print(H("בפעם הראשונה זה מוריד מודל (~170MB) - צריך אינטרנט, קח כמה דקות..."))
        if ensure("rembg", "rembg[cpu]") and ensure("onnxruntime"):
            try:
                from rembg import remove, new_session
                sess = new_session("u2net")
                remover = lambda im: remove(im, session=sess)
            except Exception as e:
                print(RED + H(f"לא הצלחתי להפעיל הסרת רקע: {e}") + RESET)
                print(YELLOW + H("ממשיך עם רקע מקורי.") + RESET)
        else:
            print(RED + H("לא הצלחתי להתקין את מנוע הסרת הרקע. ממשיך עם רקע מקורי.") + RESET)

    out_dir = os.path.join(base or os.path.dirname(files[0]), "מדבקות וואטסאפ")
    os.makedirs(out_dir, exist_ok=True)

    print()
    print(BOLD + H(f"ממיר {len(files)} תמונות למדבקות...") + RESET)
    print("=" * 60)
    ok = 0
    for i, p in enumerate(files, 1):
        name = os.path.splitext(os.path.basename(p))[0]
        out = os.path.join(out_dir, f"{i:02d}_{name}.webp")
        try:
            with Image.open(p) as im:
                canvas = to_sticker(im, remover, fill)
            size = save_webp(canvas, out)
            kb = size / 1024
            col = GREEN if size <= MAX_BYTES else YELLOW
            print(col + H(f"  נוצר: {os.path.basename(out)}  ({kb:.0f}KB)") + RESET)
            ok += 1
        except Exception as e:
            print(RED + H(f"  נכשל: {os.path.basename(p)}  ({e})") + RESET)

    print("=" * 60)
    print(BOLD + GREEN + H(f"הוכנו {ok} מדבקות!") + RESET)
    print(BOLD + H("המדבקות נשמרו בתיקייה:") + RESET)
    print("   " + out_dir)


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as e:
        print(H(f"שגיאה: {e}"))
        import traceback; traceback.print_exc()
