"""Skydive-style overlay with a «Клод» character as the cursor.

- At rest: the character sits in the bottom-right corner with a speech bubble.
- While Claude works: the character flies to the element it is about to click,
  a glowing frame highlights that element, then it flies home.
- Click the character: log + text field. Drag it to move its home.
Same API as widget.Widget, plus fly(rect, label).
"""
import ctypes
import ctypes.wintypes as wt
import math
import random
import time
import tkinter as tk

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from widget_glass import BITMAPINFOHEADER, BLENDFUNCTION, FONTS, gdi32, user32   # typed DLLs
CLAY = (217, 119, 87)                 # terracotta
CLAY_L = (236, 158, 128)
INK = (45, 28, 24, 255)
TINT = {"hear": (52, 211, 153), "think": (232, 190, 80), "act": (96, 165, 250),
        "error": (248, 113, 113)}
EX_LAYERED, EX_TOOL, EX_TOP, EX_NOACT, EX_CLICKTHRU = 0x80000, 0x80, 0x8, 0x08000000, 0x20


def blit(hwnd, img: Image.Image, x: int, y: int) -> None:
    a = np.asarray(img, dtype=np.uint16)
    alpha = a[..., 3:4]
    rgb = (a[..., :3] * alpha // 255).astype(np.uint8)
    bgra = np.ascontiguousarray(np.concatenate([rgb[..., ::-1], alpha.astype(np.uint8)], axis=2))
    w, h = img.size
    sdc = user32.GetDC(0)
    dc = gdi32.CreateCompatibleDC(sdc)
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old = gdi32.SelectObject(dc, hbmp)
    ctypes.memmove(bits, bgra.ctypes.data, w * h * 4)
    user32.UpdateLayeredWindow(hwnd, sdc, ctypes.byref(wt.POINT(int(x), int(y))),
                               ctypes.byref(wt.SIZE(w, h)), dc, ctypes.byref(wt.POINT(0, 0)),
                               0, ctypes.byref(BLENDFUNCTION(0, 0, 255, 1)), 2)
    gdi32.SelectObject(dc, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(dc)
    user32.ReleaseDC(0, sdc)


def layered(win: tk.Misc, clickthrough: bool) -> int:
    win.update_idletasks()
    hwnd = user32.GetAncestor(win.winfo_id(), 2)
    ex = user32.GetWindowLongW(hwnd, -20) | EX_LAYERED | EX_TOOL | EX_TOP | EX_NOACT
    if clickthrough:
        ex |= EX_CLICKTHRU
    user32.SetWindowLongW(hwnd, -20, ex)
    return hwnd


def ease(t: float) -> float:
    return 1 - (1 - t) ** 3


class Widget:
    on_connect = None                    # opens the Connections window (set by main)
    on_settings = None                   # opens the Settings window (set by main)

    def __init__(self, root: tk.Tk, on_text, on_mic, on_stop):
        self.root, self.on_text, self.on_mic, self.on_stop = root, on_text, on_mic, on_stop
        self.state, self.level, self.open = "idle", 0.0, False
        self.title_txt, self.sub_txt = "Загружаю…", ""
        self.bubble_until = time.time() + 999
        self.levels = [0.0] * 18
        self.t0 = time.time()
        s = self.s = max(1.0, user32.GetDpiForSystem() / 96)
        self.SS = 2
        self.C = int(58 * s)                                  # character box
        self.BW, self.BH = int(290 * s), int(56 * s)          # bubble
        self.W, self.H = self.BW + self.C + int(16 * s), max(self.C, self.BH) + int(16 * s)
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        self.sw, self.sh = sw, sh
        # home = bottom-right, above the taskbar
        self.home = (sw - self.W - int(18 * s), sh - self.H - int(64 * s))
        self.x, self.y = self.home
        self.fly_from = self.fly_to = self.home
        self.fly_t0, self.fly_dur = 0.0, 0.0
        self.away = False                                      # character is out at a target
        self.last_target = 0.0
        # rays: Claude-like spark, fixed random lengths
        rnd = random.Random(7)
        self.rays = [(i * 360 / 12 + rnd.uniform(-7, 7), rnd.uniform(0.72, 1.0)) for i in range(12)]
        S = self.SS * s
        self.f_title = ImageFont.truetype(FONTS + "seguisb.ttf", int(13.5 * S))
        self.f_sub = ImageFont.truetype(FONTS + "segoeui.ttf", int(11 * S))

        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry(f"{self.W}x{self.H}+{self.x}+{self.y}")
        self.hwnd = layered(root, clickthrough=False)
        root.bind("<ButtonPress-1>", self._press)
        root.bind("<B1-Motion>", self._drag)
        root.bind("<ButtonRelease-1>", self._release)
        root.bind("<Button-3>", lambda e: self.on_mic())

        # highlight frame window (click-through)
        self.hl = tk.Toplevel(root)
        self.hl.overrideredirect(True)
        self.hl.geometry("10x10+0+0")
        self.hl_hwnd = layered(self.hl, clickthrough=True)
        self.hl_rect, self.hl_t0, self.hl_label = None, 0.0, ""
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
        keep = {"done": 6, "error": 8, "idle": 3, "off": 4}.get(self.state, 999)
        self.bubble_until = time.time() + keep

    def add(self, kind, text):
        prefix = {"heard": "Вы  ", "act": "→  ", "answer": "Клод  ", "ignored": "·  "}[kind]
        self.box.insert("end", prefix, kind + "_p")
        self.box.insert("end", text + "\n", kind)
        self.box.see("end")

    def mic(self, on: bool):
        self.set("idle" if on else "off", "Слушаю · «Клод» или «Брат»" if on else "Сплю. Правый клик — разбудить", "")

    def fly(self, rect, label=""):
        """rect = (left, top, width, height) in screen pixels."""
        l, t, w, h = rect
        tx = min(max(l - self.C * 0.55, 0), self.sw - self.C)
        ty = min(max(t + h / 2 - self.C * 0.15, 0), self.sh - self.C)
        # window origin so that the character sits at (tx, ty)
        cx_off, cy_off = self.W - self.C - int(8 * self.s), (self.H - self.C) // 2
        self._fly_to((tx - cx_off, ty - cy_off), 0.26)
        self.away, self.last_target = True, time.time()
        self.hl_rect, self.hl_t0, self.hl_label = (l, t, w, h), time.time(), label
        user32.SetWindowLongW(self.hwnd, -20, user32.GetWindowLongW(self.hwnd, -20) | EX_CLICKTHRU)

    def toggle(self):
        self.open = not self.open
        if self.open:
            pw, ph = int(360 * self.s), int(260 * self.s)
            self.panel.geometry(f"{pw}x{ph}+{self.home[0] + self.W - pw}+{self.home[1] - ph - int(8 * self.s)}")
            self.panel.deiconify()
            self.panel.lift()
            self.entry.focus_force()
        else:
            self.panel.withdraw()

    # ---------- motion ----------
    def _fly_to(self, pos, dur):
        self.fly_from, self.fly_to = (self.x, self.y), pos
        self.fly_t0, self.fly_dur = time.time(), dur

    def _step_flight(self):
        if self.fly_dur:
            k = min(1.0, (time.time() - self.fly_t0) / self.fly_dur)
            e = ease(k)
            self.x = self.fly_from[0] + (self.fly_to[0] - self.fly_from[0]) * e
            self.y = self.fly_from[1] + (self.fly_to[1] - self.fly_from[1]) * e
            if k >= 1:
                self.fly_dur = 0.0
        # come home when the work is over
        if self.away and self.state not in ("act", "think") and time.time() - self.last_target > 1.2:
            self.away = False
            self._fly_to(self.home, 0.45)
            user32.SetWindowLongW(self.hwnd, -20, user32.GetWindowLongW(self.hwnd, -20) & ~EX_CLICKTHRU)

    # ---------- drawing ----------
    # «Хэнди» — original pixel mascot of Voice Hands: round dome, antenna,
    # cream face visor, two mitten hands. 12 x 10, # = shell, F = face, H = hand
    SPRITE = ["....####....",
              "..########..",
              ".##FFFFFF##.",
              ".#FFFFFFFF#.",
              ".#FFFFFFFF#.",
              ".##FFFFFF##.",
              "..########..",
              "...######..."]

    def _character(self, d, cx, cy, R, t, S):
        st = self.state
        grey = st == "off"
        shell = (120, 124, 130) if grey else ((228, 108, 98) if st == "error" else (247, 168, 60))   # amber
        shade = tuple(max(0, v - 45) for v in shell)
        face = (60, 62, 70) if grey else (255, 243, 222)                                      # cream visor
        ink = (40, 34, 52, 255)
        px = (R * 2) / 12.0
        x0 = cx - 6 * px
        y0 = cy - 5.2 * px
        busy = st in ("act", "hear") or self.fly_dur
        bob = math.sin(t * (8 if busy else 2.2)) * px * (0.45 if busy else 0.2)
        y0 += bob

        def block(c, r, col, w=1, h=1):
            d.rectangle((x0 + c * px, y0 + r * px, x0 + (c + w) * px - 0.5, y0 + (r + h) * px - 0.5), fill=col)

        # antenna with a light that pulses in the state colour
        tint = TINT.get(st, (255, 214, 120))
        block(5.5, -1.6, shade + (255,), 1, 1.6)
        glow = 0.5 + 0.5 * math.sin(t * (6 if st in ("think", "act") else 2))
        d.ellipse((x0 + 5.2 * px, y0 - 2.6 * px, x0 + 6.8 * px, y0 - 1.0 * px),
                  fill=(tint if not grey else (90, 90, 96)) + (int(160 + 95 * glow),))
        for r, row in enumerate(self.SPRITE):
            for c, ch in enumerate(row):
                if ch == "#":
                    block(c, r, (shade if r >= len(self.SPRITE) - 1 else shell) + (255,))
                elif ch == "F":
                    block(c, r, face + (255,))
        # mitten hands: wave when acting, cup the «ear» when hearing
        wave = math.sin(t * 10) * 0.8 if st == "act" else 0
        lift_r = -1.5 if st in ("hear", "done") else 0
        block(-0.6, 3.6 + wave, shell + (255,), 1.2, 1.5)
        block(11.4, 3.6 - wave + lift_r, shell + (255,), 1.2, 1.5)
        # little feet
        step = int(t * 8) % 2 if busy else 0
        block(3.5, 8 - (0.4 if step else 0), shade + (255,), 1.6, 0.8)
        block(6.9, 8 - (0 if step else 0.4), shade + (255,), 1.6, 0.8)
        # eyes (round, on the visor)
        blink = (t % 3.8) < 0.13
        look = {"think": (0, -0.4), "act": (0.4, 0)}.get(st, (0, 0))
        eyes = (4.2, 7.8)
        ey = 3.4 + look[1]
        if grey:
            for c in eyes:
                block(c - 0.5, ey + 0.4, (150, 150, 160, 255), 1, 0.3)
            zt = (t * 0.5) % 1
            d.text((x0 + 12.5 * px, y0 - 1.5 * px - zt * 3 * px), "z", font=self.f_sub,
                   fill=(230, 230, 235, int(255 * (1 - zt))), anchor="mm")
        elif st == "done":
            for c in eyes:
                ex = x0 + (c + look[0]) * px
                d.arc((ex - 0.75 * px, y0 + (ey - 0.1) * px, ex + 0.75 * px, y0 + (ey + 1.3) * px), 200, 340,
                      fill=ink, width=max(2, int(px * 0.4)))
        elif st == "error":
            for c in eyes:
                ex, eyy = x0 + c * px, y0 + (ey + 0.5) * px
                w = max(2, int(px * 0.35))
                d.line((ex - px * 0.6, eyy - px * 0.6, ex + px * 0.6, eyy + px * 0.6), fill=ink, width=w)
                d.line((ex - px * 0.6, eyy + px * 0.6, ex + px * 0.6, eyy - px * 0.6), fill=ink, width=w)
        elif blink:
            for c in eyes:
                block(c - 0.6, ey + 0.4, ink, 1.2, 0.3)
        else:
            for c in eyes:
                ex, eyy = x0 + (c + look[0]) * px, y0 + (ey + 0.5) * px
                rr = px * (0.55 if st != "hear" else 0.65)
                d.ellipse((ex - rr, eyy - rr, ex + rr, eyy + rr), fill=ink)
                d.ellipse((ex - rr * 0.1, eyy - rr * 0.8, ex + rr * 0.5, eyy - rr * 0.2), fill=(255, 255, 255, 230))
        # mouth on the visor
        my = y0 + 5.0 * px
        if st == "hear":
            o = px * (0.25 + min(0.9, self.level * 40))
            d.ellipse((cx - 0.5 * px, my - o / 2, cx + 0.5 * px, my + o / 2), fill=(120, 50, 60, 255))
        elif st in ("idle", "done"):
            d.arc((cx - 0.9 * px, my - 0.9 * px, cx + 0.9 * px, my + 0.4 * px), 20, 160, fill=ink, width=max(2, int(px * 0.3)))
        elif st == "error":
            d.arc((cx - 0.8 * px, my, cx + 0.8 * px, my + 0.9 * px), 200, 340, fill=ink, width=max(2, int(px * 0.3)))
        elif not grey:
            d.line((cx - 0.6 * px, my, cx + 0.6 * px, my), fill=ink, width=max(2, int(px * 0.3)))
        # thinking dots
        if st == "think":
            for i in range(3):
                a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 5 - i * 0.9))
                dx = x0 + (9.5 + i * 1.3) * px
                dy = y0 - (1.2 + i * 0.9) * px
                d.ellipse((dx, dy, dx + px * 0.8, dy + px * 0.8), fill=(232, 190, 80, int(255 * a)))

    def _frame(self) -> Image.Image:
        S, s = self.SS, self.s
        t = time.time() - self.t0
        W, H = self.W * S, self.H * S
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        C = self.C * S
        cx = W - int(8 * s * S) - C // 2
        bob = math.sin(t * (7 if self.fly_dur else 2)) * (2.2 if self.fly_dur else 1.2) * s * S
        cy = H // 2 + bob
        R = C * 0.46
        # glow in state colour
        tint = TINT.get(self.state)
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gr = R * (1.05 + (min(0.35, self.level * 15) if self.state == "hear" else 0.06 * math.sin(t * 3)))
        gd.ellipse((cx - gr, cy - gr, cx + gr, cy + gr),
                   fill=(tint or CLAY) + ((110 if tint else 60) if self.state != "off" else 0,))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(int(7 * s * S))))
        d = ImageDraw.Draw(img)
        self._character(d, cx, cy, R, t, S)
        # bubble (only at home)
        show = (not self.away and not self.fly_dur and time.time() < self.bubble_until
                and (self.title_txt or self.state == "hear"))
        if show:
            bw, bh = self.BW * S, self.BH * S
            bx1, by1 = cx - C // 2 - int(10 * s * S), cy - bh // 2
            bx0 = bx1 - bw
            title = self._fit(self.title_txt, self.f_title, bw - int(28 * s * S))
            sub = self._fit(self.sub_txt, self.f_sub, bw - int(28 * s * S))
            # size bubble to content
            need = max(self.f_title.getlength(title), self.f_sub.getlength(sub) if sub else 0)
            if self.state == "hear":
                need = 18 * 6 * s * S + 50 * s * S
            bx0 = max(bx0, bx1 - need - int(30 * s * S))
            if not sub and self.state != "hear":
                by1 += int(8 * s * S); bh -= int(16 * s * S)
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((bx0, by1 + 3 * s * S, bx1, by1 + bh + 3 * s * S), radius=int(16 * s * S), fill=(0, 0, 0, 120))
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(int(6 * s * S))))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((bx0, by1, bx1, by1 + bh), radius=int(16 * s * S), fill=(22, 22, 27, 240),
                                outline=(255, 255, 255, 30), width=S)
            acc = tint or ((134, 239, 172) if self.title_txt.startswith("Готово") else CLAY)
            d.rounded_rectangle((bx0 + int(6 * s * S), by1 + int(12 * s * S), bx0 + int(9 * s * S), by1 + bh - int(12 * s * S)),
                                radius=int(2 * s * S), fill=acc + (230,))
            # little tail toward the character
            ty = by1 + bh / 2
            d.polygon([(bx1 - 1, ty - 6 * s * S), (bx1 + 7 * s * S, ty), (bx1 - 1, ty + 6 * s * S)], fill=(22, 22, 27, 240))
            tx = bx0 + int(18 * s * S)
            if self.state == "hear":
                bw_ = int(3 * s * S)
                for i, lv in enumerate(self.levels):
                    hh = max(int(3 * s * S), int(min(1.0, lv * 40) * 24 * s * S))
                    x = tx + i * int(6 * s * S)
                    d.rounded_rectangle((x, ty - hh / 2, x + bw_, ty + hh / 2), radius=bw_ // 2, fill=(52, 211, 153, 220))
            elif sub:
                d.text((tx, ty - 9 * s * S), title, font=self.f_title, fill=(244, 244, 245, 255), anchor="lm")
                d.text((tx, ty + 10 * s * S), sub, font=self.f_sub, fill=(161, 161, 170, 255), anchor="lm")
            else:
                d.text((tx, ty), title, font=self.f_title, fill=(244, 244, 245, 255), anchor="lm")
        return img.resize((self.W, self.H), Image.LANCZOS)

    def _highlight(self):
        if not self.hl_rect:
            return
        age = time.time() - self.hl_t0
        if age > 1.6:
            self.hl_rect = None
            blit(self.hl_hwnd, Image.new("RGBA", (2, 2), (0, 0, 0, 0)), -10, -10)
            return
        s, pad = self.s, int(10 * self.s)
        l, t, w, h = self.hl_rect
        W, H = int(w) + 2 * pad, int(h) + 2 * pad
        a = min(1.0, age / 0.15) * (1.0 if age < 1.0 else max(0.0, 1 - (age - 1.0) / 0.6))
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        r = int(8 * s)
        grow = int(3 * s * (1 - min(1.0, age / 0.25)))
        ImageDraw.Draw(g).rounded_rectangle((pad - 4 - grow, pad - 4 - grow, W - pad + 4 + grow, H - pad + 4 + grow),
                                            radius=r + 4, outline=CLAY + (int(200 * a),), width=int(6 * s))
        img = Image.alpha_composite(img, g.filter(ImageFilter.GaussianBlur(int(4 * s))))
        ImageDraw.Draw(img).rounded_rectangle((pad - 3 - grow, pad - 3 - grow, W - pad + 3 + grow, H - pad + 3 + grow),
                                              radius=r, outline=CLAY_L + (int(255 * a),), width=max(2, int(2 * s)))
        blit(self.hl_hwnd, img, l - pad, t - pad)

    @staticmethod
    def _fit(text, font, maxw):
        if not text or font.getlength(text) <= maxw:
            return text or ""
        while text and font.getlength(text + "…") > maxw:
            text = text[:-1]
        return text + "…"

    def _tick(self):
        self.levels = self.levels[1:] + [self.level if self.state == "hear" else 0.0]
        try:
            self._step_flight()
            blit(self.hwnd, self._frame(), self.x, self.y)
            self._highlight()
        except Exception:
            pass
        busy = self.fly_dur or self.hl_rect or self.state in ("think", "act", "hear")
        self.root.after(30 if busy else 60, self._tick)

    # ---------- mouse ----------
    def _press(self, e):
        self._down = (e.x_root, e.y_root, self.x, self.y)
        self._moved = False

    def _drag(self, e):
        x0, y0, wx, wy = self._down
        if abs(e.x_root - x0) + abs(e.y_root - y0) > 4:
            self._moved = True
            self.x, self.y = wx + e.x_root - x0, wy + e.y_root - y0
            self.home = (self.x, self.y)

    def _release(self, e):
        if not self._moved:
            self.toggle()

    # ---------- panel ----------
    def _build_panel(self):
        s = self.s
        p = self.panel = tk.Toplevel(self.root)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.attributes("-alpha", 0.97)
        p.configure(bg="#16161b", highlightbackground="#3a2a24", highlightthickness=1)
        top = tk.Frame(p, bg="#16161b")
        top.pack(fill="x", padx=int(10 * s), pady=(int(8 * s), 0))
        tk.Label(top, text="Хэнди", bg="#16161b", fg="#e8a080", font=("Segoe UI Semibold", 11)).pack(side="left")
        for txt, cmd in (("✕", self.root.destroy), ("Стоп", self.on_stop), ("Микрофон", self.on_mic),
                         ("Подключения", lambda: self.on_connect and self.on_connect()),
                         ("Настройки", lambda: self.on_settings and self.on_settings())):
            tk.Button(top, text=txt, command=cmd, bg="#202027", fg="#a1a1aa", activebackground="#2a2a32",
                      activeforeground="#fafafa", bd=0, font=("Segoe UI", 9), padx=8).pack(side="right", padx=(6, 0))
        self.box = tk.Text(p, bg="#16161b", fg="#d4d4d8", bd=0, wrap="word", font=("Segoe UI", 10),
                           padx=int(12 * s), pady=int(8 * s), spacing1=3, highlightthickness=0)
        self.box.pack(fill="both", expand=True)
        for tag, col in (("heard", "#bfdbfe"), ("act", "#71717a"), ("answer", "#f3c4b0"), ("ignored", "#52525b")):
            self.box.tag_config(tag, foreground=col)
            self.box.tag_config(tag + "_p", foreground=col, font=("Segoe UI Semibold", 9))
        self.entry = tk.Entry(p, bg="#202027", fg="#fafafa", insertbackground="#fafafa", bd=0,
                              font=("Segoe UI", 11), highlightthickness=1,
                              highlightbackground="#2e2e36", highlightcolor="#d97757")
        self.entry.pack(fill="x", padx=int(10 * s), pady=int(10 * s), ipady=int(6 * s))
        self.entry.bind("<Return>", self._submit)
        self.entry.bind("<Escape>", lambda e: self.toggle())
        p.withdraw()

    def _submit(self, _e=None):
        t = self.entry.get().strip()
        if t:
            self.entry.delete(0, "end")
            self.on_text(t)
