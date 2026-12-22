"""Runs router Actions with the existing fast functions; every step reports a checked
result or a clear failure. None = not handled here, let Claude try."""
import time
import urllib.parse

from router import Action

FAIL = "✗ "          # prefix of an honest failure (shown/spoken, Claude not called)


def _keys(combo: str) -> None:
    import keyboard
    for step in combo.split(","):
        keyboard.send(step.strip())
        time.sleep(0.04)


def _close_app(app: str) -> str:
    """Politely close every window of an app (WM_CLOSE, like the X button). Chrome restores with Ctrl+Shift+T."""
    import ctypes, psutil
    from ctypes import wintypes
    u = ctypes.windll.user32
    exe = {"chrome": "chrome.exe", "telegram": "telegram.exe", "spotify": "spotify.exe"}[app]
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == exe}
    if not pids:
        return {"chrome": "Chrome", "telegram": "Telegram", "spotify": "Spotify"}[app] + " и так закрыт"
    wins = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        pid = wintypes.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0 and not u.GetWindow(h, 4):
            wins.append(h)
        return True
    u.EnumWindows(proc(cb), 0)
    for h in wins:
        u.PostMessageW(h, 0x0010, 0, 0)                    # WM_CLOSE
    name = {"chrome": "Chrome", "telegram": "Telegram", "spotify": "Spotify"}[app]
    end = time.time() + 3
    while time.time() < end:
        time.sleep(0.2)
        if not any(u.IsWindow(h) and u.IsWindowVisible(h) for h in wins):
            return f"Закрыл {name}"
    return f"{FAIL}{name} не закрылся — возможно, он спрашивает подтверждение"


def _close_window(app: str) -> str | None:
    """Close the one window whose title names this app; None = not sure which, let Claude look."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    names = {app.lower(), {"калькулятор": "calculator", "блокнот": "notepad", "ватсап": "whatsapp", "вотсап": "whatsapp",
                           "проводник": "file explorer", "настройки": "settings"}.get(app.lower(), app.lower())}
    wins = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        if u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(200)
            u.GetWindowTextW(h, b, 200)
            if b.value.strip().lower() in names or any(b.value.lower().endswith(" - " + n) for n in names):
                wins.append(h)
        return True
    u.EnumWindows(proc(cb), 0)
    if len(wins) != 1:
        return None
    u.PostMessageW(wins[0], 0x0010, 0, 0)
    end = time.time() + 3
    while time.time() < end:
        time.sleep(0.2)
        if not (u.IsWindow(wins[0]) and u.IsWindowVisible(wins[0])):
            return f"Закрыл {app}"
    return f"{FAIL}{app} не закрылся, возможно, спрашивает подтверждение"


def _url(url: str) -> None:
    import hands
    hands._chrome_open(url)


def run(a: Action) -> str | None:
    import catalog
    import skills
    if a.kind.startswith("x_"):
        import extras
        return extras.run(a)
    if a.kind == "play":
        import hands
        return hands.play(a.text)
    if a.kind == "say":
        return a.text
    if a.kind == "volume":
        from pycaw.pycaw import AudioUtilities
        v = AudioUtilities.GetSpeakers().EndpointVolume
        if a.text in ("mute", "unmute"):
            v.SetMute(a.text == "mute", None)
            return "Звук выключен" if a.text == "mute" else "Звук включён"
        now = round(v.GetMasterVolumeLevelScalar() * 100)
        new = now + int(a.text) if a.text[0] in "+-" else int(a.text)
        new = max(0, min(100, new))
        v.SetMute(False, None)
        v.SetMasterVolumeLevelScalar(new / 100, None)
        return f"Громкость {new}"
    if a.kind == "close_app":
        return _close_app(a.app) if a.app in ("chrome", "telegram", "spotify") else _close_window(a.app)
    if a.kind == "click":
        return None                                        # needs eyes: Claude with hands does it
    if a.kind == "keys":
        steps = [k.strip() for k in a.combo.split(",")]
        if all(k in ("l", "j", "k") for k in steps):           # YouTube player keys: only into YouTube
            import ctypes
            u = ctypes.windll.user32
            buf = ctypes.create_unicode_buffer(300)
            u.GetWindowTextW(u.GetForegroundWindow(), buf, 300)
            if "youtube" not in buf.value.lower():
                got = catalog.goto("ютуб")
                time.sleep(0.3)
                u.GetWindowTextW(u.GetForegroundWindow(), buf, 300)
                if not got or "youtube" not in buf.value.lower():
                    return f"{FAIL}YouTube не открыт — ничего не нажимал"
        _keys(a.combo)
        return a.text
    if a.kind == "goto":
        got = catalog.goto(a.target)
        return got[0] if got else None
    if a.kind == "search":
        q = urllib.parse.quote(a.text)
        if a.app == "youtube":
            _url("https://www.youtube.com/results?search_query=" + q)
            return f"Ищу на YouTube: {a.text}"
        _url("https://www.google.com/search?q=" + q)
        return f"Ищу в Google: {a.text}"
    if a.kind == "open_item":
        if a.app == "whatsapp":
            r = skills.wa_open_chat(a.target)
            return r or f"{FAIL}Не нашёл чат «{a.target}» в WhatsApp"
        r = catalog.open_item(a.app, a.target)
        return r or f"{FAIL}Не нашёл «{a.target}» в {a.app}"
    if a.kind == "compose":
        import wa, waskills
        if a.app == "here":
            t_go, title = catalog.LAST_GOTO
            went_elsewhere = time.time() - t_go < 300 and "whatsapp" not in title.lower()
            if skills._wa_chat_in_front() and not went_elsewhere:  # a popup closing can hand focus to WhatsApp
                return skills.wa_send(a.text)                     # whole phrase into the open chat
            if a.target and a.combo and wa.available():
                r = waskills.draft(a.target, a.combo)
                if r:
                    return r
            if a.target and a.combo:                              # «напиши Тураль, привет» from elsewhere
                return skills.wa_send(a.combo, a.target) or f"{FAIL}Не нашёл чат «{a.target}»"
            return None                                           # unclear where: Claude decides
        if a.app == "whatsapp":
            if a.target and wa.available():                       # the bridge is on: no screen, no clicks
                r = waskills.draft(a.target, a.text)
                if r:
                    return r
            if a.target:
                return skills.wa_send(a.text, a.target) or f"{FAIL}Не нашёл чат «{a.target}»"
            return skills.wa_send(a.text)
        return catalog.write_in(a.app, a.text)
    if a.kind == "chain":
        out = []
        import abort
        t0 = time.time()
        for s in a.steps:
            if abort.since(t0):
                out.append(f"{FAIL}остановлено"); break
            r = run(s)
            if not r:
                return None if not out else " · ".join(out) + f" · {FAIL}дальше не получилось"
            out.append(r)
            if r.startswith(FAIL):
                break
            time.sleep(0.3)
        return " · ".join(out)
    return None
