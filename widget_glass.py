"""Glass pill widget: per-pixel alpha (Windows layered window), soft shadow,
glowing orb, live voice bars, smooth text. Same API as widget.Widget."""
import ctypes
import ctypes.wintypes as wt
import math
import time
import tkinter as tk

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Own DLL objects with full signatures: with the default 32-bit int return type the 64-bit GDI
# handles got cut, CreateDIBSection failed and every frame hit an access violation (crash.log flood).
user32, gdi32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
_H = ctypes.c_void_p
for _f, _res, _args in (
        (user32.GetDC, _H, [_H]), (user32.ReleaseDC, ctypes.c_int, [_H, _H]),
        (user32.GetAncestor, _H, [_H, ctypes.c_uint]),
        (user32.GetWindowLongW, ctypes.c_long, [_H, ctypes.c_int]),
        (user32.SetWindowLongW, ctypes.c_long, [_H, ctypes.c_int, ctypes.c_long]),
        (user32.UpdateLayeredWindow, wt.BOOL, [_H, _H, ctypes.c_void_p, ctypes.c_void_p, _H,
                                               ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, wt.DWORD]),
        (gdi32.CreateCompatibleDC, _H, [_H]), (gdi32.DeleteDC, wt.BOOL, [_H]),
        (gdi32.CreateDIBSection, _H, [_H, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, _H, wt.DWORD]),
        (gdi32.SelectObject, _H, [_H, _H]), (gdi32.DeleteObject, wt.BOOL, [_H])):
    _f.restype, _f.argtypes = _res, _args
FONTS = "C:/Windows/Fonts/"
COLORS = {
    "idle": (148, 163, 184), "hear": (52, 211, 153), "think": (232, 190, 80),
    "act": (96, 165, 250), "done": (134, 239, 172), "error": (248, 113, 113),
    "off": (82, 82, 91),
}


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Widget:
    def __init__(self, root: tk.Tk, on_text, on_mic, on_stop):
        self.root, self.on_text, self.on_mic, self.on_stop = root, on_text, on_mic, on_stop
        self.state, self.level, self.open = "idle", 0.0, False
        self.title_txt, self.sub_txt = "Загружаю…", ""
        self.levels = [0.0] * 24
        self.hover = None
        self.t0 = time.time()
        self.s = max(1.0, user32.GetDpiForSystem() / 96)          # DPI scale
        s = self.s
        self.M = int(14 * s)                                       # margin for shadow
        self.PW, self.PH = int(440 * s), int(60 * s)               # pill size
        self.W, self.H = self.PW + 2 * self.M, self.PH + 2 * self.M
        self.SS = 2                                                # supersampling
        sw = user32.GetSystemMetrics(0)
        self.x, self.y = (sw - self.W) // 2, int(4 * s)

        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry(f"{self.W}x{self.H}+{self.x}+{self.y}")
        root.update_idletasks()
        self.hwnd = user32.GetAncestor(root.winfo_id(), 2)
        ex = user32.GetWindowLongW(self.hwnd, -20)
        user32.SetWindowLongW(self.hwnd, -20, ex | 0x80000 | 0x80 | 0x8)  # LAYERED|TOOLWINDOW|TOPMOST

        S = self.SS * s
        self.f_title = ImageFont.truetype(FONTS + "seguisb.ttf", int(14.5 * S))
        self.f_sub = ImageFont.truetype(FONTS + "segoeui.ttf", int(11.5 * S))
        self.f_icon = ImageFont.truetype(FONTS + "seguisb.ttf", int(13 * S))
        self.base = self._make_base()
        # buttons (in 1x window coords): stop, mic, more
        cy = self.M + self.PH // 2
        r = int(15 * s)
        right = self.M + self.PW - int(24 * s)
        self.buttons = {"more": (right, cy, r), "mic": (right - int(36 * s), cy, r),
                        "stop": (right - int(72 * s), cy, r)}
        root.bind("<Motion>", self._motion)
        root.bind("<Leave>", lambda e: setattr(self, "hover", None))
        root.bind("<ButtonPress-1>", self._press)
        root.bind("<B1-Motion>", self._drag)
        root.bind("<ButtonRelease-1>", self._release)
        self._build_panel()
        self._tick()

    # ---------- public API ----------
    def set(self, state=None, title=None, sub=None):
        if state:
            self.state = state
        if title is not None:
            self.title_txt = title
        if sub is not None:
            self.sub_txt = sub

    def add(self, kind, text):
        prefix = {"heard": "Вы  ", "act": "→  ", "answer": "Claude  ", "ignored": "·  "}[kind]
        self.box.insert("end", prefix, kind + "_p")
        self.box.insert("end", text + "\n", kind)
        self.box.see("end")

    def mic(self, on: bool):
        self.set("idle" if on else "off", "Слушаю «Клод, …»" if on else "Микрофон выключен", "")

    def toggle(self):
        self.open = not self.open
        if self.open:
            self.panel.geometry(f"+{self.x + self.M}+{self.y + self.H - self.M + int(6 * self.s)}")
            self.panel.deiconify()
            self.panel.lift()
            self.entry.focus_force()
        else:
            self.panel.withdraw()

    # ---------- drawing ----------
    def _make_base(self) -> Image.Image:
        S, s = self.SS, self.s
        W, H, M, PW, PH = self.W * S, self.H * S, self.M * S, self.PW * S, self.PH * S
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        # soft shadow
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((M, M + int(3 * s * S), M + PW, M + PH + int(3 * s * S)),
                                             radius=PH // 2, fill=(0, 0, 0, 150))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(int(7 * s * S))))
        # glass body with vertical gradient
        grad = Image.new("RGBA", (PW, PH))
        gd = ImageDraw.Draw(grad)
        for yy in range(PH):
            c = _lerp((34, 34, 42), (13, 13, 17), yy / PH)
            gd.line([(0, yy), (PW, yy)], fill=c + (238,))
        mask = Image.new("L", (PW, PH), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, PW - 1, PH - 1), radius=PH // 2, fill=255)
        body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        body.paste(grad, (M, M), mask)
        img = Image.alpha_composite(img, body)
        d = ImageDraw.Draw(img)
        # hairline border + top highlight
        d.rounded_rectangle((M, M, M + PW - 1, M + PH - 1), radius=PH // 2,
                            outline=(255, 255, 255, 34), width=max(2, S))
        # divider before buttons
        dx = M + PW - int(108 * s * S)
        d.line((dx, M + PH * 0.3, dx, M + PH * 0.7), fill=(255, 255, 255, 14), width=S)
        return img

    def _frame(self) -> Image.Image:
        S, s = self.SS, self.s
        t = time.time() - self.t0
        img = self.base.copy()
        d = ImageDraw.Draw(img)
        col = COLORS.get(self.state, COLORS["idle"])
        cx, cy = (self.M + int(34 * s)) * S, (self.M + self.PH // 2) * S
        R = int(15 * s * S)
        cy += int(math.sin(t * (6 if self.state == "act" else 2)) * (1.5 if self.state in ("act", "done") else 0.8) * s * S)
        # glow
        pulse = 0.5 + 0.5 * math.sin(t * 2.2)
        gr = R + int((7 + (self.level * 900 if self.state == "hear" else 4 * pulse)) * s * S)
        gr = min(gr, int(28 * s * S))
        glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((cx - gr, cy - gr, cx + gr, cy + gr),
                                     fill=col + (90 if self.state != "off" else 0,))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(int(6 * s * S))))
        d = ImageDraw.Draw(img)
        self._character(d, cx, cy, R, col, t, S, s)
        tx = (self.M + int(64 * s)) * S
        maxw = (self.PW - int(64 * s) - int(118 * s)) * S
        # live voice bars while hearing, else title + subtitle
        if self.state == "hear":
            n, bw = len(self.levels), int(3 * s * S)
            for i, lv in enumerate(self.levels):
                h = max(int(3 * s * S), int(min(1.0, lv * 40) * 30 * s * S))
                x = tx + i * (bw + int(3 * s * S))
                d.rounded_rectangle((x, cy - h // 2, x + bw, cy + h // 2), radius=bw // 2,
                                    fill=col + (200,))
            d.text((tx + n * (bw + int(3 * s * S)) + int(10 * s * S), cy), "Слышу…",
                   font=self.f_sub, fill=(200, 200, 210, 255), anchor="lm")
        else:
            title = self._fit(self.title_txt, self.f_title, maxw)
            sub = self._fit(self.sub_txt, self.f_sub, maxw)
            if sub:
                d.text((tx, cy - int(9 * s * S)), title, font=self.f_title, fill=(244, 244, 245, 255), anchor="lm")
                d.text((tx, cy + int(11 * s * S)), sub, font=self.f_sub, fill=(161, 161, 170, 255), anchor="lm")
            else:
                d.text((tx, cy), title, font=self.f_title, fill=(244, 244, 245, 255), anchor="lm")
        # buttons
        for name, (bx, by, br) in self.buttons.items():
            bx, by, br = bx * S, by * S, br * S
            if self.hover == name:
                d.ellipse((bx - br, by - br, bx + br, by + br), fill=(255, 255, 255, 26))
            ic = (228, 228, 231, 255) if self.hover == name else (161, 161, 170, 255)
            u = int(s * S)
            if name == "stop":
                d.rounded_rectangle((bx - 5 * u, by - 5 * u, bx + 5 * u, by + 5 * u), radius=2 * u,
                                    fill=(248, 113, 113, 255) if self.state in ("think", "act") else ic)
            elif name == "mic":
                mc = (82, 82, 91, 255) if self.state == "off" else ic
                d.rounded_rectangle((bx - 3 * u, by - 8 * u, bx + 3 * u, by + 2 * u), radius=3 * u, fill=mc)
                d.arc((bx - 6 * u, by - 5 * u, bx + 6 * u, by + 5 * u), 20, 160, fill=mc, width=max(2, int(1.6 * u)))
                d.line((bx, by + 5 * u, bx, by + 8 * u), fill=mc, width=max(2, int(1.6 * u)))
                if self.state == "off":
                    d.line((bx - 8 * u, by - 8 * u, bx + 8 * u, by + 8 * u), fill=(248, 113, 113, 255), width=max(2, int(1.8 * u)))
            else:
                k = -1 if self.open else 1
                d.line((bx - 5 * u, by - 2 * u * k, bx, by + 3 * u * k, bx + 5 * u, by - 2 * u * k),
                       fill=ic, width=max(2, int(1.8 * u)), joint="curve")
        return img.resize((self.W, self.H), Image.LANCZOS)

    def _character(self, d, cx, cy, R, col, t, S, s):
        """«Клод» — round glossy buddy. Eyes, mouth and mood follow the state."""
        st = self.state
        # body: soft radial gradient + rim light
        for i in range(R, 0, -1):
            k = i / R
            c = _lerp(tuple(min(255, v + 80) for v in col), col, k ** 0.55)
            off = int(R * 0.2 * (1 - k))
            d.ellipse((cx - i - off, cy - i - off, cx + i - off, cy + i - off), fill=c + (255,))
        d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=tuple(max(0, v - 60) for v in col) + (160,), width=max(1, S))
        # cheeks
        u = s * S
        ck = (255, 140, 150, 110)
        if st in ("done", "hear", "idle"):
            d.ellipse((cx - 11 * u, cy + 2 * u, cx - 6 * u, cy + 5 * u), fill=ck)
            d.ellipse((cx + 6 * u, cy + 2 * u, cx + 11 * u, cy + 5 * u), fill=ck)
        ink = (24, 24, 32, 255)
        ex, ey, er = 5.5 * u, -2.5 * u, 3.2 * u
        blink = (t % 4.2) < 0.12
        look = {"think": (1.6 * u, -1.8 * u), "act": (1.8 * u, 0), "hear": (0, 0.4 * u)}.get(st, (math.sin(t * 0.7) * 1.0 * u, 0))
        if st == "off":                                   # asleep
            for sx in (-1, 1):
                d.arc((cx + sx * ex - er, cy + ey - er, cx + sx * ex + er, cy + ey + er), 20, 160, fill=ink, width=max(2, int(1.4 * u)))
            zt = (t * 0.6) % 1
            d.text((cx + R * 0.7, cy - R * 0.9 - zt * 6 * u), "z", font=self.f_sub, fill=(200, 200, 210, int(255 * (1 - zt))), anchor="mm")
        elif st == "done":                                # happy ^ ^
            for sx in (-1, 1):
                d.arc((cx + sx * ex - er, cy + ey - er + u, cx + sx * ex + er, cy + ey + er + u), 200, 340, fill=ink, width=max(2, int(1.5 * u)))
        elif st == "error":                               # x x
            for sx in (-1, 1):
                x0, y0 = cx + sx * ex, cy + ey
                d.line((x0 - 2.2 * u, y0 - 2.2 * u, x0 + 2.2 * u, y0 + 2.2 * u), fill=ink, width=max(2, int(1.4 * u)))
                d.line((x0 - 2.2 * u, y0 + 2.2 * u, x0 + 2.2 * u, y0 - 2.2 * u), fill=ink, width=max(2, int(1.4 * u)))
        else:
            for sx in (-1, 1):
                x0, y0 = cx + sx * ex, cy + ey
                if blink:
                    d.line((x0 - er, y0, x0 + er, y0), fill=ink, width=max(2, int(1.4 * u)))
                    continue
                h = er * (0.6 if st == "act" else 1.0)
                d.ellipse((x0 - er, y0 - h, x0 + er, y0 + h), fill=(255, 255, 255, 255))
                pr = er * 0.62
                px, py = x0 + look[0] * 0.6, y0 + look[1] * 0.6
                d.ellipse((px - pr, py - pr * (h / er), px + pr, py + pr * (h / er)), fill=ink)
                d.ellipse((px - pr * 0.2 + 0.5 * u, py - pr * 0.75, px + pr * 0.35 + 0.5 * u, py - pr * 0.2), fill=(255, 255, 255, 230))
        # mouth
        my = cy + 6 * u
        if st == "hear":
            o = 1.2 * u + min(4.5 * u, self.level * 260 * u)
            d.ellipse((cx - 2.6 * u, my - o / 2, cx + 2.6 * u, my + o / 2), fill=(70, 20, 30, 255))
        elif st in ("done", "idle"):
            d.arc((cx - 4 * u, my - 4 * u, cx + 4 * u, my + 1.5 * u), 20, 160, fill=ink, width=max(2, int(1.4 * u)))
        elif st == "think":
            d.line((cx - 2.5 * u, my, cx + 2.5 * u, my - 0.6 * u), fill=ink, width=max(2, int(1.3 * u)))
            for i in range(3):                            # thinking dots
                a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 5 - i * 0.9))
                dx = cx + R + (3 + i * 4) * u
                d.ellipse((dx - 1.3 * u, cy - R - 1.3 * u - i * 2 * u, dx + 1.3 * u, cy - R + 1.3 * u - i * 2 * u), fill=col + (int(255 * a),))
        elif st == "act":
            d.line((cx - 3 * u, my, cx + 3 * u, my), fill=ink, width=max(2, int(1.4 * u)))
        elif st == "error":
            d.arc((cx - 4 * u, my, cx + 4 * u, my + 5 * u), 200, 340, fill=ink, width=max(2, int(1.4 * u)))

    @staticmethod
    def _fit(text, font, maxw):
        if not text or font.getlength(text) <= maxw:
            return text
        while text and font.getlength(text + "…") > maxw:
            text = text[:-1]
        return text + "…"

    def _blit(self, img: Image.Image):
        a = np.asarray(img, dtype=np.uint16)
        alpha = a[..., 3:4]
        rgb = (a[..., :3] * alpha // 255).astype(np.uint8)
        bgra = np.concatenate([rgb[..., ::-1], alpha.astype(np.uint8)], axis=2)
        w, h = img.size
        hdc_screen = user32.GetDC(0)
        hdc = gdi32.CreateCompatibleDC(hdc_screen)
        bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(hdc, hbmp)
        ctypes.memmove(bits, np.ascontiguousarray(bgra).ctypes.data, w * h * 4)
        blend = BLENDFUNCTION(0, 0, 255, 1)
        user32.UpdateLayeredWindow(self.hwnd, hdc_screen, ctypes.byref(wt.POINT(self.x, self.y)),
                                   ctypes.byref(wt.SIZE(w, h)), hdc, ctypes.byref(wt.POINT(0, 0)),
                                   0, ctypes.byref(blend), 2)
        gdi32.SelectObject(hdc, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc)
        user32.ReleaseDC(0, hdc_screen)

    def _tick(self):
        self.levels = self.levels[1:] + [self.level if self.state == "hear" else 0.0]
        try:
            self._blit(self._frame())
        except Exception:
            pass
        busy = self.state in ("think", "act", "hear")
        self.root.after(33 if busy else 60, self._tick)

    # ---------- mouse ----------
    def _hit(self, x, y):
        for name, (bx, by, br) in self.buttons.items():
            if (x - bx) ** 2 + (y - by) ** 2 <= br ** 2:
                return name
        return None

    def _motion(self, e):
        self.hover = self._hit(e.x, e.y)

    def _press(self, e):
        self._down = (e.x_root, e.y_root, self.x, self.y, self._hit(e.x, e.y))
        self._moved = False

    def _drag(self, e):
        x0, y0, wx, wy, _ = self._down
        if abs(e.x_root - x0) + abs(e.y_root - y0) > 3:
            self._moved = True
        self.x, self.y = wx + e.x_root - x0, wy + e.y_root - y0
        self.root.geometry(f"+{self.x}+{self.y}")
        if self.open:
            self.panel.geometry(f"+{self.x + self.M}+{self.y + self.H - self.M + int(6 * self.s)}")

    def _release(self, e):
        btn = self._down[4]
        if self._moved or not btn or btn != self._hit(e.x, e.y):
            return
        {"stop": self.on_stop, "mic": self.on_mic, "more": self.toggle}[btn]()

    # ---------- expandable panel ----------
    def _build_panel(self):
        s = self.s
        p = self.panel = tk.Toplevel(self.root)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.attributes("-alpha", 0.97)
        p.configure(bg="#16161b", highlightbackground="#2e2e36", highlightthickness=1)
        p.geometry(f"{self.PW}x{int(250 * s)}")
        f = ("Segoe UI", 10)
        self.box = tk.Text(p, bg="#16161b", fg="#d4d4d8", bd=0, wrap="word", font=f,
                           padx=int(14 * s), pady=int(10 * s), spacing1=3, highlightthickness=0)
        self.box.pack(fill="both", expand=True)
        for tag, col in (("heard", "#bfdbfe"), ("act", "#71717a"), ("answer", "#bbf7d0"), ("ignored", "#52525b")):
            self.box.tag_config(tag, foreground=col)
            self.box.tag_config(tag + "_p", foreground=col, font=("Segoe UI Semibold", 9))
        row = tk.Frame(p, bg="#16161b")
        row.pack(fill="x", padx=int(10 * s), pady=int(10 * s))
        self.entry = tk.Entry(row, bg="#202027", fg="#fafafa", insertbackground="#fafafa", bd=0,
                              font=("Segoe UI", 11), highlightthickness=1,
                              highlightbackground="#2e2e36", highlightcolor="#e8be50")
        self.entry.pack(side="left", fill="x", expand=True, ipady=int(6 * s))
        self.entry.bind("<Return>", self._submit)
        self.entry.bind("<Escape>", lambda e: self.toggle())
        tk.Button(row, text="Закрыть", command=self.root.destroy, bg="#202027", fg="#a1a1aa",
                  activebackground="#2a2a32", activeforeground="#fafafa", bd=0,
                  font=("Segoe UI", 9), padx=10).pack(side="right", padx=(8, 0), ipady=int(4 * s))
        p.withdraw()

    def _submit(self, _e=None):
        t = self.entry.get().strip()
        if t:
            self.entry.delete(0, "end")
            self.on_text(t)
