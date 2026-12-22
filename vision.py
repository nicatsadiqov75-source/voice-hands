"""Seeing the screen when UI Automation can't (games, canvas, pictures of text).
Windows' own OCR (ru + en), on demand only — nothing runs in the background.
find_text(query) -> matches with screen coordinates; click_text clicks only an
unambiguous match on a fresh frame."""
import asyncio
import ctypes
import difflib
import re
import time

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


def _fg_rect():
    u = ctypes.windll.user32
    h = u.GetForegroundWindow()
    r = ctypes.wintypes.RECT() if hasattr(ctypes, "wintypes") else None
    import ctypes.wintypes as wt
    r = wt.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    return h, (r.left, r.top, r.right, r.bottom)


async def _ocr(img, lang: str):
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, BitmapAlphaMode, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter
    img = img.convert("RGBA")
    w = DataWriter()
    r, g, b, a = img.split()
    from PIL import Image
    w.write_bytes(Image.merge("RGBA", (b, g, r, a)).tobytes())      # BGRA
    bmp = SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.BGRA8,
                                                 img.width, img.height, BitmapAlphaMode.PREMULTIPLIED)
    eng = OcrEngine.try_create_from_language(Language(lang))
    res = await eng.recognize_async(bmp)
    out = []
    for line in res.lines:
        words = list(line.words)
        if not words:
            continue
        x0 = min(wd.bounding_rect.x for wd in words); y0 = min(wd.bounding_rect.y for wd in words)
        x1 = max(wd.bounding_rect.x + wd.bounding_rect.width for wd in words)
        y1 = max(wd.bounding_rect.y + wd.bounding_rect.height for wd in words)
        out.append({"text": line.text, "box": (x0, y0, x1, y1),
                    "words": [(wd.text, (wd.bounding_rect.x, wd.bounding_rect.y,
                                         wd.bounding_rect.x + wd.bounding_rect.width,
                                         wd.bounding_rect.y + wd.bounding_rect.height)) for wd in words]})
    return out


def read_screen(lang: str = "ru", whole: bool = False):
    """OCR of the foreground window (or the whole screen). Boxes are in screen pixels."""
    from PIL import ImageGrab
    t0 = time.time()
    if whole:
        img, ox, oy = ImageGrab.grab(all_screens=True), 0, 0
    else:
        _, (l, t, r, b) = _fg_rect()
        img, ox, oy = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True), l, t
    if img.width > 2600:                       # Windows OCR limit is 10k px; big frames are just slower
        scale = 2600 / img.width
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    else:
        scale = 1.0
    lines = asyncio.run(_ocr(img, lang))
    for ln in lines:
        x0, y0, x1, y1 = ln["box"]
        ln["box"] = (int(ox + x0 / scale), int(oy + y0 / scale), int(ox + x1 / scale), int(oy + y1 / scale))
        ln["words"] = [(t, (int(ox + a / scale), int(oy + b / scale), int(ox + c / scale), int(oy + d / scale)))
                       for t, (a, b, c, d) in ln["words"]]
    return lines, time.time() - t0


def _norm(s: str) -> str:
    return re.sub(r"[^\w ]", "", s.lower()).strip()


def find_text(query: str, lines=None):
    """Matches for query: exact phrase inside a line (word-precise box) > fuzzy line match."""
    if lines is None:
        lines, _ = read_screen()
    q = _norm(query)
    qw = q.split()
    hits = []
    for ln in lines:
        words = [(_norm(t), box) for t, box in ln["words"]]
        names = [w for w, _ in words]
        for i in range(len(names) - len(qw) + 1):            # phrase inside the line
            if names[i:i + len(qw)] == qw:
                boxes = [b for _, b in words[i:i + len(qw)]]
                hits.append((1.0, ln["text"], (boxes[0][0], min(b[1] for b in boxes), boxes[-1][2], max(b[3] for b in boxes))))
        if not any(h[1] == ln["text"] for h in hits):
            sc = difflib.SequenceMatcher(None, q, _norm(ln["text"])).ratio()
            if sc >= 0.9:
                hits.append((sc, ln["text"], ln["box"]))
    hits.sort(key=lambda h: -h[0])
    return hits


def click_text(query: str, point=None) -> str:
    """Click a text only if it is unambiguous on a fresh frame."""
    hits = find_text(query)
    _, (_l, top, _r, _b) = _fg_rect()
    hits = [h for h in hits if (h[2][1] + h[2][3]) // 2 > top + 45]    # never the title bar / tab strip
    if not hits:
        return f"На экране не вижу «{query}»."
    best = [h for h in hits if h[0] >= hits[0][0] - 0.02]
    if len(best) > 1:
        where = "; ".join(f"«{h[1][:30]}» ({h[2][0]},{h[2][1]})" for h in best[:4])
        return f"«{query}» встречается {len(best)} раза: {where}. Уточни, какой."
    sc, text, (x0, y0, x1, y1) = hits[0]
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    if point:
        point(cx, cy, x1 - x0, y1 - y0, text)
    import uiautomation as auto
    auto.Click(cx, cy, waitTime=0.1)
    return f"Нажал на текст «{text[:40]}» ({cx},{cy})."
