"""Local skills without Claude: windows & system, reminders & timers, files & folders.

parse(low_text) -> router.Action | None   (kind starts with "x_")
run(action)     -> str                      (what to say)
start(notify)   -> starts the reminder clock; notify(text) speaks + shows it
"""
import ctypes
import datetime as dt
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

HOME = Path.home()
DIR = Path(__file__).parent
REM_FILE = DIR / "reminders.json"
FAIL = "✗ "

NUM = {"одну": 1, "одна": 1, "один": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
       "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "пятнадцать": 15, "двадцать": 20,
       "тридцать": 30, "сорок": 40, "пятьдесят": 50, "полчаса": 30, "полтора": 90, "пару": 2}

FOLDERS = {
    r"загрузк\w*|скачанн\w*|downloads?": HOME / "Downloads",
    r"документ\w*|documents?": HOME / "Documents",
    r"рабоч\w+\s+стол\w*|desktop": HOME / "Desktop",
    r"картинк\w*|изображени\w*|фото(?:графии)?|фотки|pictures?": HOME / "Pictures",
    r"видео|videos?": HOME / "Videos",
    r"музык\w*|music": HOME / "Music",
    r"скриншот\w*|снимк\w+\s+экрана": HOME / "Pictures" / "Screenshots",
    r"мои\s+reels|мои\s+рилс\w*": HOME / "Desktop" / "Мои Reels",
}


_Q = [""]


def _fm(pat):
    return re.fullmatch(pat, _Q[0], re.I)


def _A(kind, **kw):
    from router import Action
    return Action(kind, **kw)


def _num(w: str) -> int | None:
    w = w.strip()
    if w.isdigit():
        return int(w)
    return NUM.get(w)


# ------------------------------------------------------------------ parse
def parse(q: str):
    q = q.strip().strip(" .!?")
    q = re.sub(r"^(?:пожалуйста|давай|ну|а)\s+", "", q, flags=re.I)
    low = q.lower()
    _Q[0] = q
    import skills2
    x = skills2.parse(q)
    if x:
        return x
    import skills3
    x = skills3.parse(q)
    if x:
        return x

    # ---- windows
    m = _fm(r"(?:окно|это\s+окно|поставь\s+окно|перенеси\s+окно|сдвинь\s+окно|прижми\s+окно)\s+(?:в\s+|на\s+)?(влево|вправо|налево|направо|лев\w+|прав\w+)(?:\s+половин\w+)?")
    if m:
        left = m.group(1).startswith(("лев", "нал", "вле"))
        return _A("x_keys", combo="win+left" if left else "win+right", text="Окно слева" if left else "Окно справа")
    if _fm(r"(?:раздели|подели)\s+экран(?:\s+на\s+(?:два|2|две\s+части))?|два\s+окна\s+рядом"):
        return _A("x_split")
    if _fm(r"(?:переключи|смени)\s+окно|следующее\s+окно|предыдущее\s+окно"):
        return _A("x_keys", combo="alt+tab", text="Переключил окно")

    # ---- system
    if _fm(r"(?:заблокируй|блокируй|закрой)\s+(?:компьютер|комп|ноутбук|экран)|блокировка"):
        return _A("x_lock")
    if _fm(r"(?:сделай|сними)\s+(?:скриншот|снимок\s+экрана|скрин)|скриншот|скрин(?:\s+экрана)?"):
        return _A("x_shot")
    if _fm(r"(?:выдели|вырежи)\s+(?:область|кусок|часть)(?:\s+экрана)?|скриншот\s+области|скрин\s+области"):
        return _A("x_keys", combo="win+shift+s", text="Выдели область мышкой")
    m = _fm(r"(?:поставь\s+|сделай\s+)?яркост\w*\s+(?:на\s+|в\s+)?(\d{1,3})\s*(?:%|процент\w*)?")
    if m:
        return _A("x_bright", text=m.group(1))
    if _fm(r"(?:сделай\s+)?(?:экран\s+)?(?:по)?ярче(?:\s+экран)?|прибавь\s+яркость|увеличь\s+яркость|яркость\s+(?:больше|выше)"):
        return _A("x_bright", text="+20")
    if _fm(r"(?:сделай\s+)?(?:экран\s+)?(?:по)?темнее(?:\s+экран)?|убавь\s+яркость|уменьши\s+яркость|яркость\s+(?:меньше|ниже)"):
        return _A("x_bright", text="-20")
    for pat, page, say in ((r"wi-?fi|вай\s?-?фай\w*|интернет\w*|сет\w*", "ms-settings:network-wifi", "Открыл настройки Wi‑Fi"),
                           (r"блютуз\w*|bluetooth|блютус\w*", "ms-settings:bluetooth", "Открыл настройки Bluetooth"),
                           (r"звука", "ms-settings:sound", "Открыл настройки звука"),
                           (r"экран\w*|дисплей\w*", "ms-settings:display", "Открыл настройки экрана")):
        if _fm(rf"(?:открой\s+)?(?:настройки|параметры)\s+{pat}|(?:включи|выключи|подключи|отключи)\s+{pat}"):
            return _A("x_open", target=page, text=say)
    if _fm(r"(?:какой|сколько)\s+заряд\w*(?:\s+батаре\w+)?|сколько\s+батаре\w+|заряд\s+батаре\w+|батарея"):
        return _A("x_battery")

    # ---- reminders & timers
    m = _fm(r"(?:поставь\s+|запусти\s+|включи\s+)?таймер\s+(?:на\s+)?(\S+)\s+(секунд\w*|минут\w*|час\w*)(?:\s+(.+))?")
    if m and _num(m.group(1)):
        return _A("x_remind", text=m.group(3) or "Таймер", target=str(_secs(_num(m.group(1)), m.group(2))))
    m = _fm(r"(?:напомни|поставь\s+напоминание)(?:\s+мне)?\s+через\s+(?:(\S+)\s+)?(секунд\w*|минут\w*|час\w*|полчаса)\s*(.*)")
    if m:
        n = _num(m.group(1) or ("30" if m.group(2).lower() == "полчаса" else "1")) or 1
        unit = "минут" if m.group(2).lower() == "полчаса" else m.group(2)
        return _A("x_remind", text=_what(m.group(3)), target=str(_secs(n, unit)))
    m = _fm(r"(?:напомни|поставь\s+напоминание|разбуди\s+меня)(?:\s+мне)?\s+(?:завтра\s+)?в\s+(\d{1,2})(?:[:.\s](\d{2}))?(?:\s+час\w*)?\s*(.*)")
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        when = dt.datetime.now().replace(hour=h % 24, minute=mi % 60, second=0, microsecond=0)
        if "завтра" in low or when <= dt.datetime.now():
            when += dt.timedelta(days=1)
        return _A("x_remind", text=_what(m.group(3)) if "разбуди" not in low else "Подъём!", target=f"@{when.timestamp():.0f}")
    if _fm(r"(?:какие|мои|покажи|прочитай)\s+(?:у\s+меня\s+)?(?:напоминани\w*|таймер\w*)(?:\s+есть)?|что\s+я\s+просил\s+напомнить"):
        return _A("x_list")
    if _fm(r"(?:отмени|удали|сбрось|убери|выключи)\s+(?:все\s+)?(?:напоминани\w*|таймер\w*|будильник\w*)"):
        return _A("x_clear")

    # ---- files & folders
    for pat, path in FOLDERS.items():
        if _fm(rf"(?:открой|покажи|зайди\s+в)\s+(?:папку\s+)?(?:{pat})(?:\s+папку)?"):
            return _A("x_folder", target=str(path))
    if _fm(r"(?:открой|покажи)\s+(?:последний|последнюю|последнее)\s+(?:скачанн\w+|загруженн\w+)(?:\s+файл)?|(?:открой|покажи)\s+(?:что|файл,?\s+который)\s+(?:я\s+)?(?:только\s+что\s+)?скачал"):
        return _A("x_last_download")
    m = _fm(r"(?:найди|поищи|где)\s+(?:мне\s+)?(?:файл|документ|папку|фото|видео|презентацию|таблицу|pdf|пдф)\s+(.+?)(?:\s+на\s+компьютере)?")
    if m:
        return _A("x_find", text=m.group(1).strip(" «»\""))
    return None


def _secs(n: int, unit: str) -> int:
    return n * (3600 if unit.startswith("час") else 1 if unit.startswith("сек") else 60)


def _what(s: str) -> str:
    s = re.sub(r"^(?:что\s+(?:надо|нужно)\s+|чтобы\s+|о\s+том,?\s+что\s+|про\s+|мне\s+)", "", (s or "").strip(" ,."))
    return s[:1].upper() + s[1:] if s else "Напоминание"


# ------------------------------------------------------------------ run
def run(a) -> str:
    import skills2
    if a.kind in skills2.KINDS:
        return skills2.run(a)
    import skills3
    if a.kind in skills3.KINDS:
        return skills3.run(a)
    import keyboard
    k = a.kind
    if k == "x_keys":
        for step in a.combo.split(","):
            keyboard.send(step.strip()); time.sleep(0.15)
        return a.text
    if k == "x_split":
        keyboard.send("win+left"); time.sleep(0.6)
        return "Окно слева — выбери второе окно справа"
    if k == "x_lock":
        ctypes.windll.user32.LockWorkStation()
        return "Заблокировал компьютер"
    if k == "x_shot":
        from PIL import ImageGrab
        d = HOME / "Pictures" / "Screenshots"; d.mkdir(parents=True, exist_ok=True)
        f = d / f"Скрин {dt.datetime.now():%Y-%m-%d %H-%M-%S}.png"
        ImageGrab.grab(all_screens=True).save(f)
        return "Скриншот сохранён в Картинки, Скриншоты"
    if k == "x_bright":
        return _brightness(a.text)
    if k == "x_open":
        os.startfile(a.target)
        return a.text
    if k == "x_battery":
        import psutil
        b = psutil.sensors_battery()
        if not b:
            return FAIL + "Не вижу батарею"
        return f"Заряд {round(b.percent)}%, " + ("заряжается" if b.power_plugged else "от батареи")
    if k == "x_remind":
        return add_reminder(a.text, a.target)
    if k == "x_list":
        items = _load()
        if not items:
            return "Напоминаний нет"
        return "; ".join(f"{dt.datetime.fromtimestamp(r['at']):%H:%M} — {r['text']}" for r in items[:5])
    if k == "x_clear":
        n = len(_load()); _save([])
        return f"Удалил напоминаний: {n}" if n else "Напоминаний и так нет"
    if k == "x_folder":
        p = Path(a.target)
        if not p.exists():
            return FAIL + f"Папки «{p.name}» нет"
        os.startfile(p)
        return f"Открыл папку {p.name}"
    if k == "x_last_download":
        files = [f for f in (HOME / "Downloads").iterdir() if f.is_file() and not f.name.endswith((".crdownload", ".tmp", ".part"))]
        if not files:
            return FAIL + "В загрузках пусто"
        f = max(files, key=lambda f: f.stat().st_mtime)
        subprocess.Popen(["explorer", "/select,", str(f)])
        return f"Последний скачанный: {f.name}"
    if k == "x_find":
        return _find(a.text)
    return FAIL + "Не знаю такой команды"


def _brightness(v: str) -> str:
    def ps(cmd):
        return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True,
                              timeout=8, creationflags=0x08000000).stdout.strip()
    try:
        now = int(ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness") or "50")
    except Exception:
        return FAIL + "Яркость этого экрана не меняется"
    new = now + int(v) if v[0] in "+-" else int(v)
    new = max(5, min(100, new))
    ps(f"(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods) | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={new}}}")
    return f"Яркость {new}"


SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "AppData", "site-packages", ".next", "dist", "build"}


def _find(name: str) -> str:
    words = [w for w in re.findall(r"\w+", name.lower()) if len(w) > 1]
    if not words:
        return FAIL + "Что искать?"
    roots = [HOME / "Desktop", HOME / "Downloads", HOME / "Documents", HOME / "Pictures", HOME / "Videos"]
    hits, t0 = [], time.time()
    for root in roots:
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")]
            if dp.count(os.sep) - str(root).count(os.sep) > 4 or time.time() - t0 > 4:
                dns[:] = []
            for f in fns + dns:
                lf = f.lower()
                if all(w[:max(3, len(w) - 2)] in lf for w in words):
                    p = Path(dp) / f
                    try:
                        hits.append((p.stat().st_mtime, p))
                    except OSError:
                        pass
    if not hits:
        return FAIL + f"Не нашёл «{name}» на рабочем столе, в загрузках и документах"
    hits.sort(reverse=True)
    best = hits[0][1]
    subprocess.Popen(["explorer", "/select,", str(best)])
    more = f", и ещё {len(hits) - 1}" if len(hits) > 1 else ""
    return f"Нашёл {best.name} в папке {best.parent.name}{more}"


# ------------------------------------------------------------------ reminders
_lock = threading.Lock()


def _load() -> list:
    try:
        return sorted(json.loads(REM_FILE.read_text(encoding="utf-8")), key=lambda r: r["at"])
    except Exception:
        return []


def _save(items: list) -> None:
    REM_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def add_reminder(text: str, when: str) -> str:
    at = float(when[1:]) if when.startswith("@") else time.time() + int(when)
    with _lock:
        items = _load(); items.append({"at": at, "text": text}); _save(items)
    secs = at - time.time()
    if secs < 3600 and not when.startswith("@"):
        m, s = divmod(int(round(secs)), 60)
        span = (f"{m} мин" if m else "") + (f" {s} с" if s and m < 5 else "")
        return f"Напомню через {span.strip()}: {text}" if text not in ("Таймер", "Напоминание") else f"Таймер на {span.strip()}"
    return f"Напомню в {dt.datetime.fromtimestamp(at):%H:%M}: {text}"


def start(notify) -> None:
    def loop():
        while True:
            time.sleep(1)
            now = time.time()
            with _lock:
                items = _load()
                due = [r for r in items if r["at"] <= now]
                if due:
                    _save([r for r in items if r["at"] > now])
            for r in due:
                late = now - r["at"]
                txt = r["text"] if r["text"] != "Таймер" else "Время вышло"
                notify(("Напоминание: " if r["text"] != "Таймер" else "") + txt + (" (пропущено, пока программа была выключена)" if late > 120 else ""))
                try:
                    import winsound
                    winsound.MessageBeep(0x40)
                except Exception:
                    pass
    threading.Thread(target=loop, daemon=True).start()
