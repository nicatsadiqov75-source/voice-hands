"""Where everything is on the PC and how to get there fast (own places: personal.json).

goto(name)            -> already open window/tab is brought to front; else it is launched
open_item(app, item)  -> goto(app), then click the chat/project/item by its visible name
write_in(app, text)   -> goto(app), put text in its input field and press Enter
"""
import ctypes
import difflib
import json
import os
import re
import subprocess
import time

import uiautomation as auto

import hands

HERE = os.path.dirname(os.path.abspath(__file__))
DESKTOP = os.path.expanduser(r"~\Desktop")
DOCS = os.path.expanduser(r"~\Documents")

# spoken name -> site (url, words that appear in the tab title)
SITES = {
    "ватсап|вацап|whatsapp|вотсап|ватсапп|whatsup|whatsap|watsap|watsapp|вацапп|вотсапп": ("https://web.whatsapp.com", ["WhatsApp"]),
    "телеграм|телеграмм|telegram|телега|тг": ("https://web.telegram.org", ["Telegram"]),
    "ютуб|youtube|ютюб": ("https://www.youtube.com", ["YouTube"]),
    "инстаграм|instagram|инста|инсту": ("https://www.instagram.com", ["Instagram"]),
    "фейсбук|facebook": ("https://www.facebook.com", ["Facebook"]),
    "почта|почту|джимейл|gmail|гмейл": ("https://mail.google.com", ["Gmail", "Входящие", "Inbox"]),
    "реклама|рекламный кабинет|адс менеджер|ads manager|эдс менеджер|кабинет": ("https://adsmanager.facebook.com", ["Ads Manager"]),
    "бизнес сьют|meta business|бизнес менеджер|мета бизнес": ("https://business.facebook.com", ["Meta Business Suite", "Business"]),
    "гугл|google": ("https://www.google.com", ["Google"]),
    "супабейс|supabase|база": ("https://supabase.com/dashboard", ["Supabase"]),
    "версел|vercel|деплой": ("https://vercel.com", ["Vercel"]),
    "элевен лабс|eleven labs|elevenlabs|озвучка|озвучку": ("https://elevenlabs.io/app", ["ElevenLabs"]),
    "гитхаб|github": ("https://github.com", ["GitHub"]),
    "чатгпт сайт|чат гпт в браузере|gpt в хроме|чат в браузере|гпт в браузере|чатгпт в браузере|chatgpt в браузере|гпт в хроме": ("https://chatgpt.com", ["ChatGPT"]),
    "алибаба|alibaba": ("https://www.alibaba.com", ["Alibaba"]),
    "кагл|kaggle": ("https://www.kaggle.com", ["Kaggle"]),
    "фиверр|fiverr": ("https://www.fiverr.com", ["Fiverr"]),
}

import personal
SITES.update(personal.places())                       # the owner's own sites and places (personal.json)

# spoken name -> installed app (Start menu name)
APP_ALIASES = {
    "часть gpt|часть гпт|частью пяти|часть пяти|чат юпитей|чат юпити|гпт|gpt|чат gpt|chat gpt|джипити|чатгпт|чат гпт|chatgpt|кодекс|кодексе|кодексом|codex|кодэкс|жпт|гпт-шку|гптшке": "ChatGPT",
    "клод|claude|клауд|клоде|клод приложение": "Claude",
    "ворд|word": "Word",
    "эксель|excel|таблицы": "Excel",
    "пауэрпоинт|powerpoint|презентация": "PowerPoint",
    "блокнот|notepad|заметки": "Блокнот",
    "калькулятор": "Калькулятор",
    "настройки|параметры": "Настройки",
    "проводник|файлы|explorer": "File Explorer",
    "вс код|вскод|vs code|визуал студио|код редактор": "Visual Studio Code",
    "канва|canva": "Canva",
    "блендер|blender": "Blender 5.3",
    "стим|steam": "Steam",
    "опера|opera": "Браузер Opera GX",
    "кими|kimi": "Kimi",
    "игнис|ignis": "Ignis",
    "войс студио|voicestudio|голосовая студия": "VoiceStudio",
    "зум|zoom": "Zoom Workplace",
    "клайн|cline": "Cline",
    "оллама|ollama": "Ollama",
    "аутлук|outlook": "Outlook",
    "эверисинг|everything|поиск файлов": "Everything",
    "хром|chrome|браузер|гугл хром": "Google Chrome",
    "терминал|powershell|пауэршелл": "PowerShell",
    "ножницы|скриншот": "Ножницы",
    "диспетчер задач": "Диспетчер задач",
    "сити рт|cityrt": "CityRT.com",
}

FOLDERS = {
    "рилсы|мои рилсы|папка рилсов|reels": os.path.join(DESKTOP, "Мои Reels"),
    "проекты|папка проектов": os.path.join(DESKTOP, "Проекты"),
    "рабочий стол|десктоп": DESKTOP,
    "документы": DOCS,
    "загрузки|downloads": os.path.expanduser(r"~\Downloads"),
}

# window titles to look for when an app is already running
APP_WINDOWS = {"ChatGPT": ["ChatGPT"], "Claude": ["Claude"], "Word": ["Word"], "Excel": ["Excel"],
               "Visual Studio Code": ["Visual Studio Code"], "Блокнот": ["Блокнот", "Notepad"],
               "Google Chrome": ["Google Chrome"], "Telegram": ["Telegram"]}

_apps_cache = None


def _apps() -> dict:
    global _apps_cache
    if _apps_cache is None:
        try:
            data = json.load(open(os.path.join(HERE, "apps.json"), encoding="utf-8-sig"))
            _apps_cache = {a["Name"]: a["AppID"] for a in data}
        except Exception:
            _apps_cache = {}
    return _apps_cache


def _norm(s: str) -> str:
    s = s.lower().replace("ё", "е")
    s = re.sub(r"[«»\"'.,!?]", " ", s)
    s = re.sub(r"\b(мой|мою|моё|мое|мои|программу|приложение|сайт|страницу|вкладку)\b", lambda m: m.group(0) if m.group(0) == "сайт" else "", s)
    return re.sub(r"\s+", " ", s).strip()


def resolve(name: str):
    """-> ('site', url, title_words) | ('app', start_name) | ('folder', path) | None"""
    n = _norm(name)
    if not n:
        return None
    if re.fullmatch(r"(https?://)?[\w.-]+\.(com|az|ru|net|org|io|me|ai|app|dev)(/\S*)?", n):
        return ("site", n if n.startswith("http") else "https://" + n, [n.split("/")[0].replace("www.", "").split(".")[0]])
    table = []
    for keys, val in SITES.items():
        table += [(k, ("site",) + val) for k in keys.split("|")]
    for keys, val in APP_ALIASES.items():
        table += [(k, ("app", val)) for k in keys.split("|")]
    for keys, val in FOLDERS.items():
        table += [(k, ("folder", val)) for k in keys.split("|")]
    for app in _apps():
        table.append((app.lower(), ("app", app)))
    for k, v in table:                               # exact
        if n == k:
            return v
    for k, v in sorted(table, key=lambda kv: -len(kv[0])):   # contained («мой сайт example»)
        if len(k) > 3 and re.search(rf"(?<!\w){re.escape(k)}(?!\w)", n):
            return v
    keys = [k for k, _ in table]
    close = difflib.get_close_matches(n, keys, n=1, cutoff=0.72)
    if close:
        return dict(table)[close[0]]
    # a folder in Documents / Desktop\Проекты by name
    for base in (DOCS, os.path.join(DESKTOP, "Проекты"), DESKTOP):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        c = difflib.get_close_matches(n, [x.lower() for x in names], n=1, cutoff=0.75)
        if c:
            real = next(x for x in names if x.lower() == c[0])
            return ("folder", os.path.join(base, real))
    return None


# ---------- going to things ----------
def _titles():
    u = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(h, _):
        if u.IsWindowVisible(h):
            k = u.GetWindowTextLengthW(h)
            if k:
                b = ctypes.create_unicode_buffer(k + 1)
                u.GetWindowTextW(h, b, k + 1)
                out.append((h, b.value))
        return True
    u.EnumWindows(cb, 0)
    return out


def _front(hwnd) -> auto.Control:
    c = auto.ControlFromHandle(hwnd)
    try:
        if ctypes.windll.user32.IsIconic(hwnd):
            ctypes.windll.user32.ShowWindow(hwnd, 9)          # restore minimised
        c.SetActive(waitTime=0.05)
        c.SetFocus()
    except Exception:
        pass
    return c


_TABSTRIPS: dict = {}          # hwnd -> cached Chrome tab strip (finding it costs 0.35-0.6 s, reusing 0.01-0.04 s)


def _tabstrip(h):
    tc = _TABSTRIPS.get(h)
    if tc is not None:
        try:
            tc.GetChildren()
            return tc
        except Exception:
            _TABSTRIPS.pop(h, None)
    tc = auto.ControlFromHandle(h).TabControl(searchDepth=10)
    if tc.Exists(0.05):
        _TABSTRIPS[h] = tc
        return tc
    return None


def prewarm(stop_after: float = 0) -> None:
    """Background: keep tab strips of all Chrome windows cached."""
    import threading

    def loop():
        with auto.UIAutomationInitializerInThread():
            while True:
                try:
                    live = {h for h, t in _titles() if t.endswith("- Google Chrome")}
                    for h in list(_TABSTRIPS):
                        if h not in live:
                            _TABSTRIPS.pop(h, None)
                    for h in live - set(_TABSTRIPS):
                        _tabstrip(h)
                except Exception:
                    pass
                time.sleep(3)
    threading.Thread(target=loop, daemon=True).start()


def _chrome_tab(words: list[str]):
    """Find an open Chrome tab whose title contains one of words; switch to it."""
    wl = [w.lower() for w in words]
    # 1) a Chrome window whose ACTIVE tab matches: just front it
    for h, t in _titles():
        if t.endswith("- Google Chrome") and any(w in t.lower() for w in wl):
            return _front(h)
    # 2) a background tab
    best = None
    for h, t in _titles():
        if not t.endswith("- Google Chrome"):
            continue
        tc = _tabstrip(h)
        if tc is None:
            continue
        for tab in tc.GetChildren():
            name = (tab.Name or "").lower()
            if tab.ControlTypeName == "TabItemControl" and any(x in name for x in wl):
                score = 2 if re.match(r"^\(\d+\)", name) else 1         # «(32) WhatsApp» = logged in
                if best is None or score > best[0]:
                    best = (score, h, tab)
        if best and best[0] == 2:
            break
    if best:
        _, h, tab = best
        w = _front(h)
        try:
            tab.GetSelectionItemPattern().Select(waitTime=0.02)     # no mouse, exact tab
        except Exception:
            try:
                tab.Click(simulateMove=False, waitTime=0.05)
            except Exception:
                pass
        return w
    return None


def _app_window(app: str):
    words = APP_WINDOWS.get(app, [app])
    for h, t in _titles():
        if any(t == w or t.startswith(w + " ") or t.endswith(" - " + w) or t.endswith("- " + w) for w in words):
            return h
    return None


def wake(win) -> None:
    """Electron/Chromium apps build their accessibility tree only when asked."""
    try:
        for c, _d in auto.WalkControl(win, maxDepth=12):
            if c.ControlTypeName == "DocumentControl":
                break
        ctypes.windll.user32.SendMessageW(win.NativeWindowHandle, 0x003D, 0, 1)
    except Exception:
        pass


def goto(name: str):
    """Returns (report, window) or None if the name is unknown."""
    r = resolve(name)
    if r is None:
        return None
    with auto.UIAutomationInitializerInThread():
        if r[0] == "site":
            _, url, words = r
            w = _chrome_tab(words)
            if w is not None:
                return f"Переключился на {words[0]}", w
            hands._chrome_open(url)
            return f"Открыл {url.split('//')[-1]}", auto.GetForegroundControl()
        if r[0] == "folder":
            os.startfile(r[1])
            time.sleep(0.8)
            return f"Открыл папку {os.path.basename(r[1])}", auto.GetForegroundControl()
        app = r[1]
        if app == "Google Chrome":
            h = next((h for h, t in _titles() if t.endswith("- Google Chrome")), None)
            if h:
                return "Chrome", _front(h)
            hands._chrome_open("")
            return "Открыл Chrome", auto.GetForegroundControl()
        h = _app_window(app)
        if h:
            return f"Переключился на {app}", _front(h)
        aid = _apps().get(app)
        if not aid:
            return None
        before = {h for h, _ in _titles()}
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{aid}"])
        end = time.time() + 10
        while time.time() < end:
            time.sleep(0.25)
            h = _app_window(app) or next((h for h, t in _titles() if h not in before), None)
            if h:
                time.sleep(0.6)
                return f"Открыл {app}", _front(h)
        return f"Запускаю {app}", auto.GetForegroundControl()


def _items(win, kinds=("ListItemControl", "ButtonControl", "HyperlinkControl", "TreeItemControl", "DataItemControl", "TabItemControl")):
    import skills
    out = []
    for c in skills.find_all(win, *kinds):           # native FindAll: ~10x faster than a walk
        try:
            if c.Name:
                out.append(c)
        except Exception:
            continue
    if out:
        return out
    for c, _d in auto.WalkControl(win, maxDepth=45):   # fallback
        try:
            if c.ControlTypeName in kinds and c.Name:
                out.append(c)
        except Exception:
            continue
    return out


def open_item(app: str, item: str):
    """Go to app, then click the chat / project / item whose visible name is closest to item."""
    with auto.UIAutomationInitializerInThread():
        got = goto(app)
        if not got:
            return None
        _, win = got
        wake(win)
        want = _norm(item)
        for attempt in range(2):
            best, score = None, 0.0
            for c in _items(win):
                nm = _norm(c.Name)[:120]
                if not nm or nm in ("закрепить чат", "архивировать чат"):
                    continue
                s = (1.0 if nm == want else 0.92 if nm.startswith(want) else 0.85 if want in nm
                     else difflib.SequenceMatcher(None, want, nm[:len(want) + 10]).ratio() * 0.8)
                if c.ControlTypeName == "ButtonControl":
                    s += 0.01                                  # buttons are the clickable part
                if s > score:
                    best, score = c, s
            if best is not None and score >= 0.55:
                hands._point(best, best.Name)
                best.Click(simulateMove=False, waitTime=0.3)
                return f"Открыл «{best.Name[:60]}» в {app}"
            time.sleep(0.6)                                   # tree may still be building
            wake(win)
        return None


def write_in(app: str, text: str, send: bool = False):
    """Go to app and type text into its main input (chat box), then Enter."""
    with auto.UIAutomationInitializerInThread():
        got = goto(app)
        if not got:
            return None
        _, win = got
        wake(win)
        box = None
        for attempt in range(3):
            edits = []
            for c, _d in auto.WalkControl(win, maxDepth=45):
                try:
                    if c.ControlTypeName == "EditControl" and not c.IsOffscreen:
                        c.BoundingRectangle
                        edits.append(c)
                except Exception:
                    continue                      # element vanished while the page changed
            # the chat input is usually the lowest edit on screen
            edits = [e for e in edits if "address" not in (e.Name or "").lower() and "адрес" not in (e.Name or "").lower()]
            if edits:
                box = max(edits, key=lambda e: e.BoundingRectangle.bottom)
                break
            time.sleep(0.5)
            wake(win)
        if box is None:
            return None
        hands._point(box, "ввод")
        box.Click(simulateMove=False, waitTime=0.1)
        auto.SendKeys("{Ctrl}a", waitTime=0.03)          # replace an old draft
        auto.SetClipboardText(text)
        auto.SendKeys("{Ctrl}v", waitTime=0.15)
        if send:
            auto.SendKeys("{Enter}", waitTime=0.2)
            return f"Отправил в {app}: «{text[:60]}»"
        hands.hold_draft(text)
        return f"Написал в {app}: «{text[:80]}» — отправить?"


def all_keys() -> list[str]:
    keys = []
    for d in (SITES, APP_ALIASES, FOLDERS):
        for k in d:
            keys += k.split("|")
    keys += [a.lower() for a in _apps()]
    return keys


# Where the owner last asked to go (for «напиши тут»): (time, window title).
LAST_GOTO = [0.0, ""]
_goto_impl = goto


def goto(name, *a, **k):
    r = _goto_impl(name, *a, **k)
    try:
        if r and len(r) > 1 and r[1] is not None:
            LAST_GOTO[:] = [time.time(), getattr(r[1], "Name", "") or str(r[0])]
    except Exception:
        pass
    return r
