"""Floating pill widget, always on top: animated orb + status + last line.
Click ▾ to open the log and a text field. Drag it anywhere."""
import math
import tkinter as tk

KEY = "#010203"                      # transparent colour (rounded corners)
BG, EDGE = "#141418", "#2b2b33"
COLORS = {
    "idle": "#6b7280", "hear": "#34d399", "think": "#d4af37",
    "act": "#60a5fa", "done": "#9be29b", "error": "#f87171", "off": "#3f3f46",
}


def _round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


class Widget:
    W, H = 470, 62

    def __init__(self, root: tk.Tk, on_text, on_mic, on_stop):
        self.root, self.on_text, self.on_mic, self.on_stop = root, on_text, on_mic, on_stop
        self.state, self.level, self.t = "idle", 0.0, 0
        self.open = False
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.97)
        root.attributes("-transparentcolor", KEY)
        root.configure(bg=KEY)
        x = (root.winfo_screenwidth() - self.W) // 2
        root.geometry(f"{self.W}x{self.H}+{x}+12")

        c = self.c = tk.Canvas(root, width=self.W, height=self.H, bg=KEY, highlightthickness=0)
        c.pack(side="top")
        _round_rect(c, 1, 1, self.W - 1, self.H - 1, 30, fill=BG, outline=EDGE, width=1)
        self.glow = c.create_oval(0, 0, 0, 0, fill="", outline="", width=2)
        self.orb = c.create_oval(19, 19, 43, 43, fill=COLORS["idle"], outline="")
        self.arc = c.create_arc(13, 13, 49, 49, start=0, extent=0, style="arc",
                                outline=COLORS["think"], width=2)
        self.title = c.create_text(62, 22, anchor="w", text="Загружаю…", fill="#f4f4f5",
                                   font=("Segoe UI Semibold", 11))
        self.sub = c.create_text(62, 42, anchor="w", text="", fill="#9ca3af",
                                 font=("Segoe UI", 9), width=300)
        self.btn_stop = c.create_text(self.W - 86, 31, text="■", fill="#71717a",
                                      font=("Segoe UI", 12))
        self.btn_mic = c.create_text(self.W - 58, 31, text="🎙", fill="#d4d4d8",
                                     font=("Segoe UI Emoji", 12))
        self.btn_more = c.create_text(self.W - 28, 31, text="▾", fill="#a1a1aa",
                                      font=("Segoe UI", 13))
        c.tag_bind(self.btn_stop, "<Button-1>", lambda e: self.on_stop())
        c.tag_bind(self.btn_mic, "<Button-1>", lambda e: self.on_mic())
        c.tag_bind(self.btn_more, "<Button-1>", lambda e: self.toggle())
        c.bind("<ButtonPress-1>", self._drag_start)
        c.bind("<B1-Motion>", self._drag)

        # expandable panel
        self.panel = tk.Frame(root, bg=BG, highlightbackground=EDGE, highlightthickness=1)
        self.box = tk.Text(self.panel, height=10, bg=BG, fg="#d4d4d8", bd=0, wrap="word",
                           font=("Segoe UI", 9), padx=10, pady=6)
        self.box.pack(fill="both", expand=True)
        for tag, col in (("heard", "#93c5fd"), ("act", "#71717a"), ("answer", "#86efac"),
                         ("ignored", "#52525b")):
            self.box.tag_config(tag, foreground=col)
        self.entry = tk.Entry(self.panel, bg="#1f1f25", fg="#fff", insertbackground="#fff",
                              bd=0, font=("Segoe UI", 10))
        self.entry.pack(fill="x", padx=8, pady=8, ipady=5)
        self.entry.bind("<Return>", self._submit)
        tk.Button(self.panel, text="Закрыть Voice Hands", command=root.destroy, bg="#1f1f25",
                  fg="#a1a1aa", bd=0, font=("Segoe UI", 9)).pack(pady=(0, 8))
        self._tick()

    # --- public ---
    def set(self, state=None, title=None, sub=None):
        if state:
            self.state = state
        if title is not None:
            self.c.itemconfig(self.title, text=title)
        if sub is not None:
            self.c.itemconfig(self.sub, text=sub[:70])

    def add(self, kind, text):
        prefix = {"heard": "Вы: ", "act": "  → ", "answer": "Claude: ", "ignored": "  · "}[kind]
        self.box.insert("end", prefix + text + "\n", kind)
        self.box.see("end")

    def mic(self, on: bool):
        self.c.itemconfig(self.btn_mic, fill="#d4d4d8" if on else "#52525b")
        self.set("idle" if on else "off", "Слушаю «Клод, …»" if on else "Микрофон выключен")

    def toggle(self):
        self.open = not self.open
        g = self.root.geometry().split("+")
        h = self.H + 230 if self.open else self.H
        if self.open:
            self.panel.pack(side="top", fill="both", expand=True, padx=14)
        else:
            self.panel.pack_forget()
        self.root.geometry(f"{self.W}x{h}+{g[1]}+{g[2]}")
        self.c.itemconfig(self.btn_more, text="▴" if self.open else "▾")

    # --- internals ---
    def _submit(self, _e=None):
        t = self.entry.get().strip()
        if t:
            self.entry.delete(0, "end")
            self.on_text(t)

    def _drag_start(self, e):
        self._dx, self._dy = e.x, e.y

    def _drag(self, e):
        x = self.root.winfo_x() + e.x - self._dx
        y = self.root.winfo_y() + e.y - self._dy
        self.root.geometry(f"+{x}+{y}")

    def _tick(self):
        self.t += 1
        col = COLORS.get(self.state, COLORS["idle"])
        cx, cy = 31, 31
        if self.state == "hear":
            r = 12 + min(10, self.level * 400)
        elif self.state in ("idle", "done"):
            r = 12 + 1.5 * math.sin(self.t / 9)
        else:
            r = 12
        self.c.coords(self.orb, cx - 10, cy - 10, cx + 10, cy + 10)
        self.c.itemconfig(self.orb, fill=col)
        self.c.coords(self.glow, cx - r - 2, cy - r - 2, cx + r + 2, cy + r + 2)
        self.c.itemconfig(self.glow, outline=col if self.state != "off" else "")
        if self.state in ("think", "act"):
            self.c.itemconfig(self.arc, start=(self.t * 12) % 360, extent=100, outline=col)
        else:
            self.c.itemconfig(self.arc, extent=0)
        self.root.after(33, self._tick)
