"""Pictures for Claude: the screen as an image (what UI Automation can't read — pictures, games,
canvases) and the webcam. Windows the owner hid in Settings («скрытые приложения») are painted black.
Also the mouse helpers: a visible glide at the chosen speed and real mouse drawing (paint strokes)."""
import ctypes
import ctypes.wintypes as W
import io
import time

import personal

u = ctypes.windll.user32
VIEW = {"x0": 0, "y0": 0, "k": 1.0}          # image px → screen px of the last see()
SPEED = {"fast": 0.0, "balanced": 0.22, "deliberate": 0.55}


def hidden_rects() -> list[tuple[int, int, int, int]]:
    words = [w.lower() for w in personal.get("hidden_apps", []) if w.strip()]
    if not words:
        return []
    out = []
    buf = ctypes.create_unicode_buffer(512)

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h) and not u.IsIconic(h):
            u.GetWindowTextW(h, buf, 512)
            t = buf.value.lower()
            if t and any(w in t for w in words):
                r = W.RECT()
                u.GetWindowRect(h, ctypes.byref(r))
                out.append((r.left, r.top, r.right, r.bottom))
        return True
    u.EnumWindows(cb, 0)
    return out


def is_hidden(title: str) -> bool:
    t = (title or "").lower()
    return any(w.lower() in t for w in personal.get("hidden_apps", []) if w.strip())


def screen_jpeg(max_w: int = 1600) -> tuple[bytes, str]:
    from PIL import ImageGrab, ImageDraw
    x0, y0 = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
    img = ImageGrab.grab(all_screens=True)
    d = ImageDraw.Draw(img)
    for l, t, r, b in hidden_rects():
        d.rectangle([l - x0, t - y0, r - x0, b - y0], fill="black")
    k = max(1.0, img.width / max_w)
    if k > 1:
        img = img.resize((int(img.width / k), int(img.height / k)))
    VIEW.update(x0=x0, y0=y0, k=k)
    bio = io.BytesIO()
    img.convert("RGB").save(bio, "JPEG", quality=70)
    return bio.getvalue(), f"{img.width}x{img.height}"


def to_screen(x: float, y: float) -> tuple[int, int]:
    return int(VIEW["x0"] + x * VIEW["k"]), int(VIEW["y0"] + y * VIEW["k"])


def camera_jpeg(index: int = 0) -> bytes:
    import cv2
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
    try:
        for _ in range(6):                    # the first frames are dark while the sensor adjusts
            ok, frame = cap.read()
            time.sleep(0.05)
        if not ok:
            raise RuntimeError("камера не отдаёт кадр")
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes()
    finally:
        cap.release()


def glide(x: int, y: int) -> None:
    """Move the cursor to (x, y) visibly at the owner's chosen speed (Настройки → скорость мыши)."""
    secs = SPEED.get(personal.get("mouse_speed", "fast"), 0.0)
    if secs <= 0:
        return
    p = W.POINT()
    u.GetCursorPos(ctypes.byref(p))
    n = max(8, int(secs * 60))
    for i in range(1, n + 1):
        f = i / n
        f = f * f * (3 - 2 * f)                # ease in-out
        u.SetCursorPos(int(p.x + (x - p.x) * f), int(p.y + (y - p.y) * f))
        time.sleep(secs / n)


def strokes(box: tuple[int, int, int, int], paths: list, stop=lambda: False) -> int:
    """Draw with the real mouse inside box=(x, y, w, h) on screen; paths are lists of [x, y] in 0..1000."""
    bx, by, bw, bh = box
    done = 0
    for path in paths[:400]:
        pts = [(bx + bw * min(max(p[0], 0), 1000) / 1000, by + bh * min(max(p[1], 0), 1000) / 1000) for p in path if len(p) >= 2]
        if not pts:
            continue
        if stop():
            break
        u.SetCursorPos(int(pts[0][0]), int(pts[0][1]))
        time.sleep(0.02)
        u.mouse_event(0x0002, 0, 0, 0, 0)          # left down
        last = pts[0]
        for q in pts[1:]:
            steps = max(1, int(max(abs(q[0] - last[0]), abs(q[1] - last[1])) / 6))
            for s in range(1, steps + 1):
                u.SetCursorPos(int(last[0] + (q[0] - last[0]) * s / steps), int(last[1] + (q[1] - last[1]) * s / steps))
                time.sleep(0.003)
            last = q
        u.mouse_event(0x0004, 0, 0, 0, 0)          # left up
        done += 1
        time.sleep(0.02)
    return done
