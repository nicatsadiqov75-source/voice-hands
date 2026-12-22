"""Drawing on top of the screen: circles, arrows, frames, lines, notes — «покажи, куда нажать».

A transparent, click-through, always-on-top window over all monitors. Shapes come from hands.py
(the `draw` tool) as JSON over UDP 47811: {"overlay": {"shapes": [...], "clear": bool, "ttl": s}}.
Coordinates are real screen pixels. Drawings stay until «убери пометки» / clear, or `ttl` seconds.
"""
import ctypes
import time

TRANSPARENT = "#010203"
COLORS = {"red": "#ff4d4f", "green": "#36d399", "blue": "#4da3ff", "yellow": "#ffd43b",
          "orange": "#d97757", "white": "#ffffff", "purple": "#b197fc", "black": "#111111"}


class Overlay:
    def __init__(self, root):
        import tkinter as tk
        u = ctypes.windll.user32
        self.x0, self.y0 = u.GetSystemMetrics(76), u.GetSystemMetrics(77)      # virtual screen origin
        w, h = u.GetSystemMetrics(78), u.GetSystemMetrics(79)
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.geometry(f"{w}x{h}+{self.x0}+{self.y0}")
        self.win.configure(bg=TRANSPARENT)
        self.win.attributes("-topmost", True)
        self.win.attributes("-transparentcolor", TRANSPARENT)
        self.cv = tk.Canvas(self.win, bg=TRANSPARENT, highlightthickness=0, width=w, height=h)
        self.cv.pack(fill="both", expand=True)
        self.win.update_idletasks()
        try:                                      # clicks go through to the windows below
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            ex = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80)   # LAYERED | TRANSPARENT | TOOLWINDOW
        except Exception:
            pass
        self.win.withdraw()
        self.until = 0.0

    def _c(self, s):
        return COLORS.get(str(s.get("color", "orange")).lower(), s.get("color") if str(s.get("color", "")).startswith("#") else COLORS["orange"])

    def clear(self) -> None:
        self.cv.delete("all")
        self.win.withdraw()
        self.until = 0.0

    def draw(self, msg: dict) -> None:
        if msg.get("clear"):
            self.cv.delete("all")
        shapes = msg.get("shapes") or []
        if not shapes:
            if msg.get("clear"):
                self.clear()
            return
        X, Y = lambda v: v - self.x0, lambda v: v - self.y0
        for s in shapes[:60]:
            t, col, wd = s.get("type", "circle"), self._c(s), int(s.get("width", 4))
            x, y = X(s.get("x", 0)), Y(s.get("y", 0))
            if t == "circle":
                r = int(s.get("r", 40))
                self.cv.create_oval(x - r, y - r, x + r, y + r, outline=col, width=wd)
            elif t in ("rect", "box", "frame"):
                self.cv.create_rectangle(x, y, x + int(s.get("w", 100)), y + int(s.get("h", 60)), outline=col, width=wd)
            elif t in ("arrow", "line"):
                x2, y2 = X(s.get("x2", s.get("x", 0) + 80)), Y(s.get("y2", s.get("y", 0)))
                self.cv.create_line(x, y, x2, y2, fill=col, width=wd, arrow="last" if t == "arrow" else "none",
                                    arrowshape=(18, 22, 8), capstyle="round")
            elif t in ("path", "pen"):
                pts = [v for p in s.get("points", []) for v in (X(p[0]), Y(p[1]))]
                if len(pts) >= 4:
                    self.cv.create_line(*pts, fill=col, width=wd, smooth=True, capstyle="round", joinstyle="round")
            elif t in ("text", "note"):
                txt = str(s.get("text", ""))[:300]
                size = int(s.get("size", 18))
                item = self.cv.create_text(x, y, text=txt, fill="white", anchor="nw", width=int(s.get("w", 420)),
                                           font=("Segoe UI Semibold", size))
                b = self.cv.bbox(item)
                if b:
                    bg = self.cv.create_rectangle(b[0] - 10, b[1] - 7, b[2] + 10, b[3] + 7, fill=s.get("bg", "#1f1f26"),
                                                  outline=col, width=2)
                    self.cv.tag_lower(bg, item)
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        ttl = float(msg.get("ttl", 0) or 0)
        self.until = time.time() + ttl if ttl > 0 else 0.0

    def tick(self) -> None:
        """Call ~every second from the UI loop: removes drawings whose time is up."""
        if self.until and time.time() > self.until:
            self.clear()
