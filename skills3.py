"""More instant skills (no Claude):

- files:    «найди файл договор», «открой последнюю загрузку», «покажи последние загрузки», «что я недавно открывал»
- modes:    «рабочий режим», «режим отдыха», «режим записи видео» — a set of sites/apps from personal.json "modes"
- stopwatch:«засеки время» / «сколько прошло» / «стоп секундомер»
- units:    «сколько в 5 милях километров», «30 фаренгейт в цельсии», «2 фунта в килограммах»
- system:   «что тормозит компьютер», «сколько свободной памяти», «сколько работает компьютер»
- clipboard:«что я копировал» (history of the last 10 copies, kept while the app runs)
- repeat:   «повтори» — say the last answer again
- dice:     handled in skills2
"""
import datetime as dt
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import personal

HOME = Path.home()
DL = HOME / "Downloads"
SEARCH_DIRS = [HOME / "Desktop", HOME / "Documents", DL, HOME / "Pictures", HOME / "Videos", HOME / "OneDrive"]
KINDS = {"x_lastdl", "x_listdl", "x_recent", "x_mode", "x_sw_start", "x_sw_read", "x_sw_stop",
         "x_unit", "x_top", "x_mem", "x_uptime", "x_cliphist", "x_repeat", "x_hello", "x_hear", "x_wa"}
LAST_ANSWER = [""]
PRIVATE = re.compile(r"secret|token|key|password|passwd|credential|\.env|парол|ключ|секрет|токен", re.I)
SHORT = {"километр": "км", "км": "км", "метр": "м", "сантиметр": "см", "см": "см", "миллиметр": "мм", "мил": "миль",
         "фут": "футов", "дюйм": "дюймов", "ярд": "ярдов", "килограмм": "кг", "кг": "кг", "грамм": "г", "фунт": "фунтов",
         "унци": "унций", "тонн": "т", "литр": "л", "миллилитр": "мл", "галлон": "галлонов", "цельси": "°C",
         "фаренгейт": "°F", "кельвин": "K", "гигабайт": "ГБ", "мегабайт": "МБ", "терабайт": "ТБ", "час": "ч",
         "минут": "мин", "секунд": "с", "сут": "сут", "дн": "дн", "недел": "нед"}
CLIP: list = []
_sw = {"t": 0.0}


def _A(kind, **kw):
    from router import Action
    return Action(kind, **kw)


def _n(s: str) -> float | None:
    s = s.replace(",", ".").strip()
    try:
        return float(s)
    except ValueError:
        try:
            from extras import _num
            v = _num(s)
            return float(v) if v is not None else None
        except Exception:
            return None


# ---------------- units ----------------
UNITS = {  # stem → (dimension, factor to base)
    "километр": ("len", 1000), "км": ("len", 1000), "метр": ("len", 1), "сантиметр": ("len", 0.01), "см": ("len", 0.01),
    "миллиметр": ("len", 0.001), "мил": ("len", 1609.344), "фут": ("len", 0.3048), "дюйм": ("len", 0.0254),
    "ярд": ("len", 0.9144),
    "килограмм": ("mass", 1), "кг": ("mass", 1), "грамм": ("mass", 0.001), "фунт": ("mass", 0.45359237),
    "унци": ("mass", 0.0283495), "тонн": ("mass", 1000),
    "литр": ("vol", 1), "миллилитр": ("vol", 0.001), "галлон": ("vol", 3.78541),
    "цельси": ("temp", "c"), "фаренгейт": ("temp", "f"), "кельвин": ("temp", "k"),
    "гигабайт": ("data", 1024), "мегабайт": ("data", 1), "терабайт": ("data", 1024 * 1024),
    "час": ("time", 3600), "минут": ("time", 60), "секунд": ("time", 1), "сут": ("time", 86400), "дн": ("time", 86400),
    "недел": ("time", 604800),
}


def _unit(w: str):
    w = w.lower()
    for stem in sorted(UNITS, key=len, reverse=True):
        if w.startswith(stem):
            return stem, UNITS[stem]
    return None


def _convert(x: float, a: str, b: str) -> str | None:
    ua, ub = _unit(a), _unit(b)
    if not ua or not ub or ua[1][0] != ub[1][0]:
        return None
    if ua[1][0] == "temp":
        c = {"c": x, "f": (x - 32) * 5 / 9, "k": x - 273.15}[ua[1][1]]
        y = {"c": c, "f": c * 9 / 5 + 32, "k": c + 273.15}[ub[1][1]]
    else:
        y = x * ua[1][1] / ub[1][1]
    ys = (f"{y:.2f}".rstrip("0").rstrip(".") if abs(y) < 1000 else f"{y:,.0f}".replace(",", " ")).replace(".", ",")
    xs = f"{x:g}".replace(".", ",")
    return f"{xs} {SHORT[ua[0]]} = {ys} {SHORT[ub[0]]}."


# ---------------- parse ----------------
def parse(q: str):
    t = q.strip().strip(" .!?").lower()
    t = re.sub(r"^(?:скажи|подскажи|а|пожалуйста)\s+", "", t)
    import hearing
    h = hearing.parse(t)
    if h:
        return _A("x_hear", text=h)
    import waskills
    w = waskills.parse(t, q)
    if w:
        return _A("x_wa", text=w[0], target=w[1], combo=w[2] if len(w) > 2 else "")

    if re.fullmatch(r"открой\s+(?:последн\w+\s+(?:загрузк\w+|скачанн\w+(?:\s+файл)?|файл\s+из\s+загрузок)|что\s+я\s+скачал\w*)", t):
        return _A("x_lastdl")
    if re.fullmatch(r"(?:покажи|какие|что)\s+(?:последние\s+)?(?:загрузки|скачанные\s+файлы|я\s+скачивал\w*)", t):
        return _A("x_listdl")
    if re.fullmatch(r"(?:что|какие\s+файлы)\s+я\s+(?:недавно\s+)?(?:открывал\w*|смотрел\w*)(?:\s+недавно)?|последние\s+файлы|недавние\s+файлы", t):
        return _A("x_recent")

    if re.fullmatch(r"(?:\w+\s+)?(?:блин\W+)?(?:ты\s+)?(?:меня\s+)?(?:не\s+)?слышишь(?:\s+меня)?|(?:ты\s+)?(?:тут|здесь|работаешь|живой)|привет(?:\s+\w+)?|алло|меня\s+слышно",
                    re.sub(r"[,.!?]+", "", t)):
        return _A("x_hello", text="hi" if t.startswith("привет") else "")

    modes = personal.get("modes", {})
    m = re.fullmatch(r"(?:включи\s+|давай\s+)?(?:режим\s+(\w+(?:\s+\w+)?)|(\w+)\s+режим)", t)
    if m:
        name = (m.group(1) or m.group(2)).strip()
        for k in modes:
            if k.startswith(name[:5]) or name.startswith(k[:5]):
                return _A("x_mode", text=k)

    if re.fullmatch(r"(?:засеки|засекай)\s+время|(?:запусти|включи)\s+секундомер|секундомер", t):
        return _A("x_sw_start")
    if re.fullmatch(r"сколько\s+(?:прошло|времени\s+прошло)|(?:что|сколько)\s+на\s+секундомере", t):
        return _A("x_sw_read")
    if re.fullmatch(r"(?:стоп|останови|выключи)\s+секундомер", t):
        return _A("x_sw_stop")

    m = (re.fullmatch(r"сколько\s+(?:будет\s+)?(?:в\s+)?([\d.,]+|\w+)\s+(\w+)\s+(\w+)", t)
         or re.fullmatch(r"(?:переведи\s+)?([\d.,]+|\w+)\s+(\w+)\s+(?:в|во)\s+(\w+)", t))
    if m and _unit(m.group(2)) and _unit(m.group(3)) and _n(m.group(1)) is not None:
        return _A("x_unit", text=m.group(1), app=m.group(2), target=m.group(3))

    if re.fullmatch(r"(?:что|кто)\s+(?:тормозит|грузит|нагружает)\s+(?:компьютер|комп|систему|процессор)|почему\s+(?:компьютер|комп)\s+тормозит", t):
        return _A("x_top")
    if re.fullmatch(r"сколько\s+(?:свободной\s+)?(?:памяти|оперативки|оперативной\s+памяти)(?:\s+свободно)?|(?:свободная\s+)?оперативная\s+память", t):
        return _A("x_mem")
    if re.fullmatch(r"(?:сколько|как\s+долго)\s+(?:работает|включен)\s+(?:компьютер|комп)", t):
        return _A("x_uptime")
    if re.fullmatch(r"что\s+я\s+(?:копировал\w*|скопировал\w*)|история\s+буфера(?:\s+обмена)?", t):
        return _A("x_cliphist")
    if re.fullmatch(r"повтори(?:\s+(?:ещё\s+раз|еще\s+раз|что\s+ты\s+сказал|последнее))?|что\s+ты\s+сказал", t):
        return _A("x_repeat")
    return None


# ---------------- run ----------------
def _ago(ts: float) -> str:
    d = time.time() - ts
    return "только что" if d < 90 else f"{int(d // 60)} мин назад" if d < 3600 else \
        f"{int(d // 3600)} ч назад" if d < 86400 else dt.datetime.fromtimestamp(ts).strftime("%d.%m")


def _files(folder: Path, n: int):
    try:
        items = [p for p in folder.iterdir() if p.is_file() and not p.name.startswith(("~$", "desktop.ini"))
                 and not p.suffix.lower() in (".tmp", ".crdownload", ".part")]
    except OSError:
        return []
    return sorted(items, key=lambda p: p.stat().st_mtime, reverse=True)[:n]


def find_file(q: str) -> str:
    words = [w for w in re.findall(r"\w+", q.lower()) if len(w) > 1]
    if not words:
        return "✗ Что искать?"
    hits, t0 = [], time.time()
    for root in SEARCH_DIRS:
        if not root.exists():
            continue
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith((".", "node_modules", "__pycache__", "venv", ".venv"))
                       and d not in ("AppData", "releases")]
            for f in files + dirs:
                low = f.lower()
                if all(w[:max(3, len(w) - 2)] in low for w in words):
                    p = Path(dirpath) / f
                    try:
                        hits.append((p.stat().st_mtime, p))
                    except OSError:
                        pass
            if time.time() - t0 > 4:
                break
    if not hits:
        return f"Не нашёл файлов с «{q}» на рабочем столе, в документах и загрузках."
    hits.sort(reverse=True)
    best = hits[0][1]
    subprocess.Popen(["explorer", "/select,", str(best)])
    more = f" Ещё нашёл {len(hits) - 1}." if len(hits) > 1 else ""
    return f"Нашёл «{best.name}» ({_ago(hits[0][0])}), показал в папке.{more}"


def run(a) -> str:
    k = a.kind
    if k == "x_lastdl":
        f = _files(DL, 1)
        if not f:
            return "В загрузках пусто."
        os.startfile(str(f[0]))
        return f"Открыл «{f[0].name}», скачан {_ago(f[0].stat().st_mtime)}."
    if k == "x_listdl":
        f = _files(DL, 5)
        return "Последние загрузки: " + "; ".join(f"{p.name} ({_ago(p.stat().st_mtime)})" for p in f) if f else "В загрузках пусто."
    if k == "x_recent":
        rec = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Recent"
        f = [p for p in _files(rec, 20) if p.suffix.lower() == ".lnk" and not PRIVATE.search(p.stem)
             and not p.stem.startswith(("ms-", "http"))][:6]
        return "Недавно открывал: " + "; ".join(p.stem for p in f) if f else "Не вижу недавних файлов."
    if k == "x_mode":
        items = personal.get("modes", {}).get(a.text, [])
        import executor, router
        done = []
        for it in items:
            act = router.parse(it) or router.parse(f"открой {it}")   # a command («не беспокой», «включи спокойную музыку») or a place
            if act:
                executor.run(act)
                done.append(it)
                time.sleep(0.4)
        return f"Режим «{a.text}»: открыл {', '.join(done)}." if done else f"✗ В режиме «{a.text}» нечего открыть."
    if k == "x_sw_start":
        _sw["t"] = time.time()
        return "Засёк. Скажи «сколько прошло»."
    if k in ("x_sw_read", "x_sw_stop"):
        if not _sw["t"]:
            return "Секундомер не запущен."
        d = int(time.time() - _sw["t"])
        if k == "x_sw_stop":
            _sw["t"] = 0.0
        h, r = divmod(d, 3600)
        m, s = divmod(r, 60)
        span = (f"{h} ч " if h else "") + (f"{m} мин " if m else "") + f"{s} с"
        return ("Остановил: " if k == "x_sw_stop" else "Прошло ") + span + "."
    if k == "x_unit":
        r = _convert(_n(a.text), a.app, a.target)
        return r or "✗ Не умею переводить эти единицы."
    if k == "x_top":
        import psutil
        psutil.cpu_percent(None)
        procs = list(psutil.process_iter(["name", "memory_info"]))
        for p in procs:
            try:
                p.cpu_percent(None)
            except Exception:
                pass
        time.sleep(0.8)
        cpu, mem = {}, {}
        for p in procs:
            try:
                n = (p.info["name"] or "").replace(".exe", "")
                if n in ("System Idle Process", "Idle", "Memory Compression", "MemCompression", "System", "Registry"):
                    continue
                cpu[n] = cpu.get(n, 0) + p.cpu_percent(None) / psutil.cpu_count()
                mem[n] = mem.get(n, 0) + (p.info["memory_info"].rss if p.info["memory_info"] else 0)
            except Exception:
                pass
        total = psutil.cpu_percent(None)
        vm = psutil.virtual_memory()
        tc = [f"{n} {v:.0f}%" for n, v in sorted(cpu.items(), key=lambda x: -x[1])[:3] if v >= 1]
        tm = [f"{n} {v / 2**30:.1f} ГБ" for n, v in sorted(mem.items(), key=lambda x: -x[1])[:3]]
        msg = f"Процессор {total:.0f}%, память {vm.percent:.0f}%."
        if vm.percent >= 85:
            msg += " Память почти кончилась — больше всего берут: " + ", ".join(tm) + "."
        if tc:
            msg += " Процессор грузят: " + ", ".join(tc) + "."
        return msg
    if k == "x_mem":
        import psutil
        v = psutil.virtual_memory()
        return f"Свободно {v.available / 2**30:.1f} из {v.total / 2**30:.0f} гигабайт оперативной памяти."
    if k == "x_uptime":
        import psutil
        d = int(time.time() - psutil.boot_time())
        return f"Компьютер работает {d // 86400} дн {d % 86400 // 3600} ч." if d >= 86400 else \
            f"Компьютер работает {d // 3600} ч {d % 3600 // 60} мин."
    if k == "x_cliphist":
        if not CLIP:
            return "Пока ничего не копировал — запоминаю с момента запуска."
        return "Последнее скопированное: " + " | ".join(f"«{c[:60]}»" for c in CLIP[-5:][::-1])
    if k == "x_wa":
        import waskills
        return waskills.run(a.text, a.target, a.combo)
    if k == "x_hear":
        import hearing
        if a.text == "train":
            return hearing.train_start()
        if a.text == "forget":
            return f"Забыл выученные слова: {hearing.forget_all()}."
        w = hearing.words()
        return ("Выучил: " + ", ".join(dict.fromkeys(list(w.values())[-10:])) + ".") if w else "Пока ничего не выучил. Скажи «давай потренируемся»."
    if k == "x_hello":
        return "Привет! Что сделать?" if a.text else "Да, слышу тебя. Что сделать?"
    if k == "x_repeat":
        return LAST_ANSWER[0] or "Я ещё ничего не говорил."
    return "✗ Не умею."


def watch_clipboard() -> None:
    """Remembers the last 10 copied texts (only in memory, never on disk)."""
    def loop():
        import win32clipboard
        last = ""
        while True:
            time.sleep(1.5)
            try:
                win32clipboard.OpenClipboard()
                try:
                    txt = win32clipboard.GetClipboardData(13) if win32clipboard.IsClipboardFormatAvailable(13) else ""
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                continue
            if txt and txt != last and len(txt) < 5000:
                last = txt
                CLIP.append(txt.strip())
                del CLIP[:-10]
    threading.Thread(target=loop, daemon=True).start()
