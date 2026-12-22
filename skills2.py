"""More local skills: weather, currency (cbar.az), calculator, read selection / clipboard aloud,
dictation into the active field, coin / random number.

parse(q) -> router.Action | None ; run(a) -> str
"""
import datetime as dt
import json
import math
import random
import re
from pathlib import Path
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

KINDS = {"x_weather", "x_rate", "x_calc", "x_read_sel", "x_read_clip", "x_dictate", "x_coin", "x_rand",
         "x_note_add", "x_note_read", "x_shop_add", "x_shop_read", "x_shop_clear", "x_days", "x_tz",
         "x_shutdown", "x_shutdown_cancel", "x_playing", "x_disk", "x_net", "x_help", "x_lang", "x_skipad", "x_music", "x_brief", "x_dnd", "x_bg", "x_bg_status", "x_bg_stop", "x_ph_call", "x_ph_app", "x_ph_batt", "x_voice_forget", "x_voice_status"}
LANG_FILE = Path(__file__).parent / "reply_lang.txt"
LANGS = {"англ": "en", "english": "en", "русск": "ru", "азерб": "az", "azərbaycan": "az", "турец": "tr"}


def reply_lang() -> str:
    try:
        return LANG_FILE.read_text(encoding="utf-8").strip() or "ru"
    except OSError:
        return "ru"
import os
from pathlib import Path
NOTES = Path.home() / "Desktop" / "Заметки Клода.txt"
SHOP = Path(__file__).parent / "shopping.json"
MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6, "июл": 7, "август": 8,
          "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}
HOLIDAYS = {r"нового?\s+года|новый\s+год": (1, 1), r"новруз\w*": (3, 20), r"8\s+марта|восьмого\s+марта": (3, 8),
            r"дня\s+независимости": (10, 18)}
TZ = {r"москв\w*": ("Europe/Moscow", "Москве"), r"стамбул\w*|турци\w*": ("Europe/Istanbul", "Стамбуле"),
      r"дуба\w*|эмират\w*": ("Asia/Dubai", "Дубае"), r"лондон\w*|англи\w*": ("Europe/London", "Лондоне"),
      r"нью-?йорк\w*|америк\w*": ("America/New_York", "Нью-Йорке"), r"берлин\w*|германи\w*": ("Europe/Berlin", "Берлине"),
      r"париж\w*|франци\w*": ("Europe/Paris", "Париже"), r"токио|япони\w*": ("Asia/Tokyo", "Токио"),
      r"пекин\w*|кита\w*": ("Asia/Shanghai", "Пекине"), r"тбилиси|грузи\w*": ("Asia/Tbilisi", "Тбилиси"),
      r"киев\w*|украин\w*": ("Europe/Kyiv", "Киеве"), r"лос-?анджелес\w*": ("America/Los_Angeles", "Лос-Анджелесе")}

CUR = {  # spoken → code
    r"доллар\w*|бакс\w*|usd": "USD", r"евро|eur": "EUR", r"рубл\w*|rub": "RUB", r"лир\w*|try": "TRY",
    r"фунт\w*|gbp": "GBP", r"юан\w*|cny": "CNY", r"дирхам\w*|aed": "AED", r"лари|gel": "GEL",
    r"манат\w*|azn": "AZN",
}
CUR_RU = {"USD": "доллар", "EUR": "евро", "RUB": "рубль", "TRY": "лира", "GBP": "фунт", "CNY": "юань",
          "AED": "дирхам", "GEL": "лари", "AZN": "манат"}
CITY = {"баку": "Baku", "гянджа": "Ganja", "гяндже": "Ganja", "шеки": "Shaki", "габала": "Qabala",
        "габале": "Qabala", "сумгаит": "Sumqayit", "ленкорань": "Lankaran", "ленкорани": "Lankaran",
        "москва": "Moscow", "москве": "Moscow", "стамбул": "Istanbul", "стамбуле": "Istanbul",
        "дубай": "Dubai", "дубае": "Dubai", "тбилиси": "Tbilisi", "анкара": "Ankara", "анкаре": "Ankara"}
NUMW = {"ноль": 0, "один": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
        "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "сто": 100, "тысяча": 1000, "тысячу": 1000}


def _A(kind, **kw):
    from router import Action
    return Action(kind, **kw)


def _cur(w: str) -> str | None:
    for pat, code in CUR.items():
        if re.fullmatch(pat, w.strip(), re.I):
            return code
    return None


def _n(w: str) -> float | None:
    w = w.strip().replace(",", ".").replace(" ", "")
    try:
        return float(w)
    except ValueError:
        return NUMW.get(w)


def parse(q: str):
    t = q.strip().strip(" .!?").lower()
    t = re.sub(r"^(?:скажи|подскажи|а)\s+", "", t)

    # ---- weather
    m = re.fullmatch(r"(?:какая\s+)?погод\w*(?:\s+(сейчас|сегодня|завтра|на\s+завтра|на\s+неделю))?(?:\s+(?:в|во)\s+(\w+))?(?:\s+(сейчас|сегодня|завтра))?"
                     r"|(?:сколько\s+)?(?:градусов|температура)(?:\s+на\s+улице)?(?:\s+(сейчас|завтра))?(?:\s+в\s+(\w+))?(?:\s+(сейчас|завтра))?"
                     r"|(?:будет\s+ли|пойд[её]т\s+ли)\s+(?:дождь|снег)(?:\s+(сегодня|завтра))?(?:\s+в\s+(\w+))?(?:\s+(сегодня|завтра))?"
                     r"|(?:нужен\s+ли|брать\s+ли)\s+зонт\w*(?:\s+(сегодня|завтра))?", t)
    if m:
        g = [x for x in m.groups() if x]
        day = "завтра" if any("завтра" in x for x in g) else ("неделя" if any("недел" in x for x in g) else "сегодня")
        spoken = next((x for x in g if x not in ("сейчас", "сегодня", "завтра", "на завтра", "на неделю")), "баку")
        return _A("x_weather", target=CITY.get(spoken, spoken), app=spoken, text=day)

    # ---- currency
    m = re.fullmatch(r"(?:какой\s+|сколько\s+стоит\s+|почём\s+|почем\s+)?курс\s+(\w+)(?:\s+(?:к|в)\s+(\w+))?(?:\s+сегодня)?"
                     r"|сколько\s+(?:стоит\s+)?(?:один\s+)?(доллар\w*|евро|рубл\w*|лир\w*|фунт\w*)(?:\s+(?:в|к)\s+(\w+))?", t)
    if m:
        a = _cur(m.group(1) or m.group(3) or "")
        b = _cur(m.group(2) or m.group(4) or "манат") or "AZN"
        if a:
            return _A("x_rate", text="1", app=a, target=b)
    m = re.fullmatch(r"(?:сколько\s+будет\s+|переведи\s+|посчитай\s+)?([\d\s.,]+|\w+)\s+(\w+)\s+(?:в|на)\s+(\w+)", t)
    if m and _cur(m.group(2)) and _cur(m.group(3)) and _n(m.group(1)) is not None:
        return _A("x_rate", text=str(_n(m.group(1))), app=_cur(m.group(2)), target=_cur(m.group(3)))

    # ---- calculator
    if re.fullmatch(r"(?:квадратный\s+)?корень\s+(?:из\s+)?\d.*|\d+\s+в\s+(?:квадрате|степени\s+\d+)", t):
        e = _expr(t)
        if e:
            return _A("x_calc", text=e)
    m = re.fullmatch(r"(?:сколько\s+будет\s+|посчитай\s+|сколько\s+)?(\d[\d.,]*)\s*(?:процент\w*|%)\s+от\s+(\d[\d.,]*)", t)
    if m:
        return _A("x_calc", text=f"{m.group(1).replace(',', '.')}/100*{m.group(2).replace(',', '.')}")
    m = re.fullmatch(r"(?:сколько\s+будет|посчитай|вычисли|сколько)\s+(.+)", t)
    if m:
        e = _expr(m.group(1))
        if e:
            return _A("x_calc", text=e)
    m = re.fullmatch(r"(\d[\d.,]*)\s*(?:процент\w*|%)\s+от\s+(\d[\d.,]*)", t)
    if m:
        return _A("x_calc", text=f"{m.group(1).replace(',', '.')}/100*{m.group(2).replace(',', '.')}")

    # ---- read aloud
    if re.fullmatch(r"(?:прочитай|прочти|озвучь)\s+(?:мне\s+)?(?:это|выделенное|выделенный\s+текст|вслух|что\s+выделено)(?:\s+вслух)?", t):
        return _A("x_read_sel")
    if re.fullmatch(r"(?:прочитай|прочти|что)\s+(?:в\s+)?буфер\w*(?:\s+обмена)?|что\s+я\s+скопировал", t):
        return _A("x_read_clip")

    # ---- dictation into the active field (keeps the original case)
    m = re.fullmatch(r"(?:напечатай|введи|впиши|набери\s+текст)(?:\s+(?:здесь|тут|сюда|текст))*\s*[:,]?\s+(.+)", q.strip(), re.I | re.S)
    if m and not re.match(r"(?:то|это)\W+(?:что\b|$)", m.group(1), re.I):
        return _A("x_dictate", text=m.group(1).strip())

    # ---- notes & shopping list
    m = re.fullmatch(r"(?:запиши|добавь|сделай|создай)\s+(?:в\s+)?заметк\w*\s*[:,]?\s+(.+)|заметка\s*[:,]?\s+(.+)", q.strip(" .!"), re.I | re.S)
    if m:
        return _A("x_note_add", text=(m.group(1) or m.group(2)).strip())
    if re.fullmatch(r"(?:прочитай|покажи|открой|какие)\s+(?:мои\s+|у\s+меня\s+)?заметк\w*(?:\s+есть)?", t):
        return _A("x_note_read")
    m = re.fullmatch(r"(?:добавь|запиши|внеси)\s+(?:в\s+)?(?:список\s+покупок|покупк\w*)\s*[:,]?\s+(.+)|(?:нужно|надо)\s+купить\s+(.+)", t)
    if m:
        return _A("x_shop_add", text=(m.group(1) or m.group(2)).strip())
    if re.fullmatch(r"(?:что\s+(?:в\s+)?(?:списке\s+покупок|купить|надо\s+купить|нужно\s+купить)|(?:прочитай|покажи)\s+список\s+покупок|список\s+покупок)", t):
        return _A("x_shop_read")
    if re.fullmatch(r"(?:очисти|удали|сотри)\s+(?:весь\s+)?список\s+покупок|(?:я\s+)?вс[её]\s+купил", t):
        return _A("x_shop_clear")

    # ---- dates & time zones
    m = re.fullmatch(r"сколько\s+(?:дней|осталось(?:\s+дней)?)\s+до\s+(.+)", t)
    if m:
        return _A("x_days", text=m.group(1))
    m = re.fullmatch(r"(?:который|сколько)\s+(?:сейчас\s+)?(?:час|времени)\s+(?:сейчас\s+)?(?:в|во)\s+(.+)|время\s+(?:в|во)\s+(.+)", t)
    if m:
        w = (m.group(1) or m.group(2)).strip()
        for pat, (zone, name) in TZ.items():
            if re.fullmatch(pat, w):
                return _A("x_tz", target=zone, text=name)

    # ---- computer
    m = re.fullmatch(r"(?:выключи|выключить)\s+(?:компьютер|комп|ноутбук|пк)\s+через\s+(\S+)\s+(минут\w*|час\w*)|(?:выключи|выключить)\s+(?:компьютер|комп|ноутбук|пк)\s+через\s+(полчаса|час)", t)
    if m:
        if m.group(3):
            mins = 30 if m.group(3) == "полчаса" else 60
        else:
            n = _n(m.group(1)) or {"пять": 5, "десять": 10, "пятнадцать": 15, "двадцать": 20, "тридцать": 30, "сорок": 40, "два": 2}.get(m.group(1))
            if not n:
                return None
            mins = int(n * (60 if m.group(2).startswith("час") else 1))
        return _A("x_shutdown", text=str(mins))
    if re.fullmatch(r"(?:отмени|отменить|не\s+выключай)\s+(?:выключение|компьютер)(?:\s+компьютера)?", t):
        return _A("x_shutdown_cancel")
    if re.fullmatch(r"(?:что|какая\s+песня|какой\s+трек|какое\s+видео)\s+(?:сейчас\s+)?(?:играет|звучит|идёт|идет)(?:\s+сейчас)?|что\s+за\s+(?:песня|трек|музыка)", t):
        return _A("x_playing")
    if re.fullmatch(r"(?:сколько\s+)?(?:свободного\s+)?места\s+(?:на\s+)?(?:диске|компьютере)(?:\s+осталось)?|сколько\s+(?:свободного\s+)?места(?:\s+осталось)?", t):
        return _A("x_disk")
    if re.fullmatch(r"(?:есть\s+(?:ли\s+)?)?интернет\s*(?:есть|работает)?|(?:работает|есть)\s+(?:ли\s+)?интернет|проверь\s+интернет|какой\s+пинг", t):
        return _A("x_net")
    if re.fullmatch(r"что\s+ты\s+(?:умеешь|можешь)|(?:твои|какие)\s+(?:у\s+тебя\s+)?(?:умения|команды|возможности)|помощь", t):
        return _A("x_help")

    # ---- owner's voice
    if re.fullmatch(r"забудь\s+мой\s+голос|сбрось\s+(?:мой\s+)?голос", t):
        return _A("x_voice_forget")
    if re.fullmatch(r"(?:ты\s+)?(?:знаешь|выучил|запомнил)\s+мой\s+голос|узнаёшь\s+мой\s+голос|узнаешь\s+мой\s+голос", t):
        return _A("x_voice_status")
    # ---- phone (adb)
    m = re.fullmatch(r"(?:позвони|набери|звони)\s+(.+?)\s+(?:с|по)\s+телефон\w*|(?:с|на)\s+телефон\w*\s+(?:позвони|набери)\s+(.+)", t)
    if m:
        return _A("x_ph_call", text=(m.group(1) or m.group(2)).strip())
    m = re.fullmatch(r"(?:открой|запусти|включи)\s+на\s+телефоне\s+(.+)|(?:открой|запусти)\s+(.+?)\s+на\s+телефоне", t)
    if m:
        return _A("x_ph_app", text=(m.group(1) or m.group(2)).strip())
    if re.fullmatch(r"(?:какой\s+)?заряд\s+(?:на\s+)?телефон\w*|сколько\s+заряда\s+(?:на|у)\s+телефон\w*", t):
        return _A("x_ph_batt")
    # ---- background tasks
    m = re.fullmatch(r"(?:сделай\s+|займись\s+)?(?:в\s+фоне|фоном|на\s+фоне)[\s,:]+(.{8,})", t) \
        or re.fullmatch(r"(.{8,}?)[\s,]+(?:в\s+фоне|фоном)", t)
    if m:
        return _A("x_bg", text=m.group(1).strip(" ,.:"))
    if re.fullmatch(r"(?:что\s+с|как\s+там|статус)\s+фонов\w+(?:\s+задач\w*)?|что\s+в\s+фоне", t):
        return _A("x_bg_status")
    if re.fullmatch(r"(?:останови|отмени|стоп)\s+фонов\w+(?:\s+задач\w*)?", t):
        return _A("x_bg_stop")
    # ---- he speaks first
    if re.fullmatch(r"(?:доброе\s+утро|сводка|утренняя\s+сводка|сводка\s+на\s+(?:сегодня|день)|что\s+нового(?:\s+сегодня)?|какие\s+новости|брифинг|"
                    r"что\s+у\s+меня\s+(?:сегодня|на\s+сегодня|по\s+плану)|(?:какие\s+)?планы\s+на\s+сегодня|мой\s+день)", t):
        return _A("x_brief")
    if re.fullmatch(r"(?:не\s+беспокой(?:\s+меня)?|режим\s+тишины|не\s+мешай)", t):
        return _A("x_dnd", text="on")
    if re.fullmatch(r"(?:можно\s+беспокоить|можешь\s+беспокоить|выключи\s+режим\s+тишины)", t):
        return _A("x_dnd", text="off")
    # ---- reply language
    m = re.fullmatch(r"(?:перейди|переходи|переключись|давай)\s+на\s+(\w+)(?:\s+язык)?|(?:говори|отвечай|разговаривай)\s+(?:со\s+мной\s+)?(?:по-|по\s+)(\w+)|(?:speak|talk)\s+(english)", t)
    if m:
        w = (m.group(1) or m.group(2) or m.group(3) or "").lower()
        code = next((v for k, v in LANGS.items() if w.startswith(k)), None)
        if code:
            return _A("x_lang", text=code)
    if re.fullmatch(r"(?:пропусти|скипни|пропустить)\s+(?:рекламу|рекламку)|скип(?:ни)?\s+рекламу|skip\s+ad", t):
        return _A("x_skipad")
    if re.fullmatch(r"(?:включи|поставь)\s+(?:какую-?нибудь\s+|мою\s+|любимую\s+)?музыку|включи\s+что-?нибудь\s+послушать", t):
        return _A("x_music")

    # ---- fun
    if re.fullmatch(r"(?:подбрось|кинь|брось)\s+монет\w*|орёл\s+или\s+решка|орел\s+или\s+решка", t):
        return _A("x_coin")
    m = re.fullmatch(r"(?:назови\s+|дай\s+|выбери\s+)?случайное\s+число(?:\s+от\s+(\d+))?(?:\s+до\s+(\d+))?", t)
    if m:
        return _A("x_rand", text=f"{m.group(1) or 1},{m.group(2) or 100}")
    m = re.fullmatch(r"(?:кинь|брось)\s+(?:кубик|кости)", t)
    if m:
        return _A("x_rand", text="1,6")
    return None


OPS = [(r"\s*(?:плюс|\+)\s*", "+"), (r"\s*(?:минус|−|-)\s*", "-"),
       (r"\s*(?:умножить\s+на|умножь\s+на|помножить\s+на|на|x|х|×|\*)\s*", "*"),
       (r"\s*(?:разделить\s+на|делить\s+на|поделить\s+на|/|÷)\s*", "/")]


def _expr(s: str) -> str | None:
    """«15 умножить на 7», «корень из 144», «2 в степени 10», «300 минус 15 процентов»."""
    s = s.strip().replace(",", ".")
    s = re.sub(r"(\d)\s+(?=\d{3}\b)", r"\1", s)                     # «1 500» → 1500
    m = re.fullmatch(r"(?:квадратный\s+)?корень\s+(?:из\s+)?(\d+(?:\.\d+)?)", s)
    if m:
        return f"sqrt({m.group(1)})"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s+в\s+квадрате", s)
    if m:
        return f"{m.group(1)}**2"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s+в\s+степени\s+(\d+)", s)
    if m:
        return f"{m.group(1)}**{m.group(2)}"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s+(плюс|минус)\s+(\d+(?:\.\d+)?)\s*(?:процент\w*|%)", s)
    if m:
        return f"{m.group(1)}*(1{'+' if m.group(2) == 'плюс' else '-'}{m.group(3)}/100)"
    for w, v in NUMW.items():
        s = re.sub(rf"\b{w}\b", str(v), s)
    # «разделить на» before «на» (multiplication)
    s = re.sub(r"\s*(?:разделить|делить|поделить)\s+на\s*", "/", s)
    s = re.sub(r"\s*(?:умножить|умножь|помножить)\s+на\s*", "*", s)
    s = re.sub(r"\s*(?:плюс)\s*", "+", s)
    s = re.sub(r"\s*(?:минус)\s*", "-", s)
    s = re.sub(r"(\d)\s+на\s+(\d)", r"\1*\2", s)
    s = s.replace("×", "*").replace("÷", "/").replace("х", "*").replace("x", "*").replace(" ", "")
    if re.fullmatch(r"[\d.]+(?:[-+*/][\d.]+)+", s):
        return s
    return None


def run(a) -> str:
    k = a.kind
    if k == "x_weather":
        return _weather(a.target, a.text, a.app)
    if k == "x_rate":
        return _rate(float(a.text), a.app, a.target)
    if k == "x_calc":
        try:
            v = eval(a.text, {"__builtins__": {}}, {"sqrt": math.sqrt})
        except ZeroDivisionError:
            return "✗ На ноль делить нельзя."
        except Exception:
            return "✗ Не смог посчитать."
        v = round(v, 4)
        v = int(v) if float(v).is_integer() else v
        return f"Получается {str(v).replace('.', ',')}"
    if k in ("x_read_sel", "x_read_clip"):
        return _read(k == "x_read_sel")
    if k == "x_dictate":
        import keyboard
        time.sleep(0.2)
        keyboard.write(a.text, delay=0.005)
        return "Напечатал."
    if k == "x_coin":
        return random.choice(["Орёл.", "Решка."])
    if k == "x_rand":
        lo, hi = (int(x) for x in a.text.split(","))
        if lo > hi:
            lo, hi = hi, lo
        return str(random.randint(lo, hi))
    if k == "x_note_add":
        with open(NOTES, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%d.%m.%Y %H:%M')} — {a.text}\n")
        return "Записал в заметки."
    if k == "x_note_read":
        if not NOTES.exists():
            return "Заметок пока нет."
        lines = [l.split(" — ", 1)[-1].strip() for l in NOTES.read_text(encoding="utf-8").splitlines() if l.strip()][-5:]
        return "Последние заметки: " + "; ".join(lines) + "."
    if k.startswith("x_shop"):
        items = json.loads(SHOP.read_text(encoding="utf-8")) if SHOP.exists() else []
        if k == "x_shop_add":
            new = [x.strip() for x in re.split(r",|\s+и\s+", a.text) if x.strip()]
            items += [x for x in new if x not in items]
            SHOP.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            return "Добавил: " + ", ".join(new) + "."
        if k == "x_shop_clear":
            SHOP.write_text("[]", encoding="utf-8")
            return "Список покупок очищен."
        return ("Купить: " + ", ".join(items) + ".") if items else "Список покупок пуст."
    if k == "x_days":
        return _days(a.text)
    if k == "x_tz":
        from zoneinfo import ZoneInfo
        now = dt.datetime.now(ZoneInfo(a.target))
        return f"В {a.text} сейчас {now:%H:%M}."
    if k == "x_shutdown":
        import subprocess
        subprocess.run(["shutdown", "/s", "/t", str(max(20, int(a.text) * 60))], creationflags=0x08000000)
        if a.text == "0":
            return "Выключу компьютер через 20 секунд. Передумаешь — скажи «отмени выключение»."
        return f"Выключу компьютер через {a.text} минут. Передумаешь — скажи «отмени выключение»."
    if k == "x_shutdown_cancel":
        import subprocess
        r = subprocess.run(["shutdown", "/a"], creationflags=0x08000000, capture_output=True)
        return "Выключение отменено." if r.returncode == 0 else "Выключение и не было запланировано."
    if k == "x_playing":
        return _playing()
    if k == "x_disk":
        import shutil
        u = shutil.disk_usage("C:\\")
        return f"На диске C свободно {u.free / 2**30:.0f} гигабайт из {u.total / 2**30:.0f}."
    if k == "x_net":
        import socket
        t0 = time.time()
        try:
            socket.create_connection(("1.1.1.1", 443), timeout=3).close()
            return f"Интернет есть, отклик {int((time.time() - t0) * 1000)} миллисекунд."
        except OSError:
            return "✗ Интернета нет."
    if k == "x_help":
        return ("Умею: открыть сайт или программу, найти и включить музыку, громкость, яркость, окна, скриншот, "
                "таймеры и напоминания, погода, курс валют, калькулятор, заметки, список покупок, сколько дней до даты, "
                "время в других городах, прочитать выделенное, напечатать под диктовку, найти файл, открыть последнюю загрузку, "
                "режимы работы, секундомер, перевод единиц, что тормозит компьютер, фоновые задачи, телефон, почту и сообщения — "
                "а что сложнее, делает Claude. Говорю и по-азербайджански.")
    if k == "x_lang":
        LANG_FILE.write_text(a.text, encoding="utf-8")
        return {"en": "OK, I'll speak English now.", "ru": "Хорошо, говорю по-русски.",
                "az": "Yaxşı, azərbaycanca danışıram.", "tr": "Tamam, Türkçe konuşuyorum."}[a.text]
    if k == "x_voice_forget":
        import voiceprint
        return voiceprint.forget()
    if k == "x_voice_status":
        import voiceprint
        n = voiceprint.samples()
        return (f"Да, знаю: {n} образцов, чужие голоса не слушаю." if n >= voiceprint.NEED
                else f"Учусь: {n} из {voiceprint.NEED} образцов. Говори команды с «Клод» — запомню сам.")
    if k.startswith("x_ph_"):
        import phone
        return phone.call(a.text) if k == "x_ph_call" else phone.open_app(a.text) if k == "x_ph_app" else phone.battery()
    if k in ("x_bg", "x_bg_status", "x_bg_stop"):
        import bg
        return bg.run(a.text) if k == "x_bg" else bg.status() if k == "x_bg_status" else bg.stop_all()
    if k == "x_brief":
        import notify
        return notify.brief()
    if k == "x_dnd":
        import notify
        return notify.set_dnd(a.text == "on")
    if k == "x_skipad":
        return _skip_ad()
    if k == "x_music":
        return _music(a.text)
    return "✗ Не умею."


def _days(what: str) -> str:
    today = dt.date.today()
    w = what.strip()
    target, name = None, w
    for pat, (mo, d) in HOLIDAYS.items():
        if re.search(pat, w):
            target = dt.date(today.year, mo, d)
            break
    if target is None:
        m = re.search(r"(\d{1,2})\s+([а-я]+)", w)
        if m:
            mo = next((v for k, v in MONTHS.items() if m.group(2).startswith(k)), None)
            if mo:
                try:
                    target = dt.date(today.year, mo, int(m.group(1)))
                except ValueError:
                    return "✗ Такой даты нет."
    if target is None:
        return "✗ Не понял дату."
    if target < today:
        target = target.replace(year=today.year + 1)
    n = (target - today).days
    word = "день" if n % 10 == 1 and n % 100 != 11 else "дня" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "дней"
    return f"До {name} — {n} {word}." if n else f"{name.capitalize()} — сегодня!"


def _playing() -> str:
    import ctypes
    u = ctypes.windll.user32
    found = []

    def cb(h, _):
        if u.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(300)
            u.GetWindowTextW(h, b, 300)
            t = b.value
            if " - YouTube" in t or t.endswith("Spotify") or ("Spotify" in t and " - " in t):
                found.append(t)
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(cb), 0)
    if not found:
        return "Сейчас ничего не нашёл — ни YouTube, ни Spotify не открыты."
    t = re.sub(r"\s*-\s*YouTube.*$|^\(\d+\)\s*", "", found[0])
    return f"Играет: {t}."


def _get(url: str, timeout: float = 6) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 voice-hands"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


WWO = {149: "дымка", 150: "дымка", 151: "смог", 113: "ясно", 116: "переменная облачность", 119: "облачно", 122: "пасмурно", 143: "дымка", 248: "туман",
       260: "туман", 176: "местами дождь", 263: "морось", 266: "морось", 293: "небольшой дождь",
       296: "небольшой дождь", 299: "дождь", 302: "дождь", 305: "сильный дождь", 308: "сильный дождь",
       353: "ливень", 356: "ливень", 359: "сильный ливень", 179: "местами снег", 227: "метель", 230: "метель",
       323: "небольшой снег", 326: "небольшой снег", 329: "снег", 332: "снег", 335: "сильный снег",
       338: "сильный снег", 368: "снег", 371: "снегопад", 200: "гроза", 386: "гроза с дождём",
       389: "гроза с ливнем", 392: "гроза со снегом", 395: "гроза со снегом"}


def _weather(city: str, day: str, spoken: str = "") -> str:
    try:
        d = json.loads(_get(f"https://wttr.in/{urllib.parse.quote(city)}?format=j1&lang=ru"))
    except Exception:
        return "✗ Не смог узнать погоду — нет связи с сервисом."
    sp = (spoken or "баку").strip()
    name = "В " + (sp[:1].upper() + sp[1:] if not sp.endswith(("е", "и", "у")) or sp in ("баку", "шеки", "тбилиси") else sp[:1].upper() + sp[1:])

    def desc(x):
        code = int(x.get("weatherCode", 0) or 0)
        if code in WWO:
            return WWO[code]
        en = ((x.get("weatherDesc") or [{"value": ""}])[0]["value"]).lower()
        for k, v in (("thunder", "гроза"), ("snow", "снег"), ("sleet", "мокрый снег"), ("rain", "дождь"),
                     ("drizzle", "морось"), ("fog", "туман"), ("mist", "дымка"), ("haze", "дымка"),
                     ("smog", "смог"), ("smoke", "дымка"), ("overcast", "пасмурно"), ("cloud", "облачно"),
                     ("sun", "ясно"), ("clear", "ясно")):
            if k in en:
                return v
        return "без осадков"
    if day == "сегодня":
        c = d["current_condition"][0]
        w = d["weather"][0]
        rain = max(int(h.get("chanceofrain", 0)) for h in w["hourly"])
        out = (f"{name} сейчас {int(c['temp_C']):+d}°, {desc(c)}, ветер {round(int(c['windspeedKmph']) / 3.6)} м/с. "
               f"Днём до {int(w['maxtempC']):+d}°.")
        return out + (f" Дождь — вероятность {rain}%." if rain >= 30 else "")
    if day == "завтра":
        w = d["weather"][1]
        mid = w["hourly"][4]
        rain = max(int(h.get("chanceofrain", 0)) for h in w["hourly"])
        return (f"{name} завтра от {int(w['mintempC']):+d}° до {int(w['maxtempC']):+d}°, {desc(mid)}."
                + (f" Дождь — вероятность {rain}%." if rain >= 30 else ""))
    days = []
    for w in d["weather"][:3]:
        wd = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"][dt.date.fromisoformat(w["date"]).weekday()]
        days.append(f"{wd} {int(w['mintempC']):+d}…{int(w['maxtempC']):+d}°")
    return f"{name}: " + ", ".join(days) + "."


_RATES = {"t": 0.0, "r": {}}


def _rates() -> dict:
    if time.time() - _RATES["t"] < 3600 and _RATES["r"]:
        return _RATES["r"]
    r = {"AZN": 1.0}
    for back in range(0, 5):
        day = (dt.date.today() - dt.timedelta(days=back)).strftime("%d.%m.%Y")
        try:
            root = ET.fromstring(_get(f"https://www.cbar.az/currencies/{day}.xml"))
        except Exception:
            continue
        for v in root.iter("Valute"):
            code, nom, val = v.get("Code"), v.findtext("Nominal") or "1", v.findtext("Value")
            try:
                r[code] = float(val) / float(re.sub(r"[^\d.]", "", nom) or 1)
            except (TypeError, ValueError):
                pass
        if len(r) > 5:
            break
    _RATES.update(t=time.time(), r=r)
    return r


def _rate(amount: float, a: str, b: str) -> str:
    r = _rates()
    if a not in r or b not in r:
        return "✗ Не смог получить курс Центробанка."
    v = amount * r[a] / r[b]
    def num(x):
        if abs(x - round(x)) < 0.005 or x >= 1000:
            return f"{round(x):,}".replace(",", " ")
        return f"{x:.2f}".replace(".", ",")
    if amount == 1:
        return f"Один {CUR_RU[a]} — {num(v)} {GEN_SG.get(b, CUR_RU[b])}, курс Центробанка."
    return f"{num(amount)} {GEN_PL[a]} — это {num(v)} {GEN_PL[b]}."


GEN_SG = {"AZN": "маната", "USD": "доллара", "EUR": "евро", "RUB": "рубля", "TRY": "лиры"}
GEN_PL = {"USD": "долларов", "EUR": "евро", "RUB": "рублей", "TRY": "лир", "GBP": "фунтов", "CNY": "юаней",
          "AED": "дирхамов", "GEL": "лари", "AZN": "манатов"}


def _read(selection: bool) -> str:
    import keyboard
    import win32clipboard as wc

    def clip() -> str:
        for _ in range(5):
            try:
                wc.OpenClipboard()
                try:
                    return wc.GetClipboardData(wc.CF_UNICODETEXT) if wc.IsClipboardFormatAvailable(wc.CF_UNICODETEXT) else ""
                finally:
                    wc.CloseClipboard()
            except Exception:
                time.sleep(0.1)
        return ""
    if selection:
        old = clip()
        keyboard.send("ctrl+c")
        time.sleep(0.35)
        text = clip()
        if not text or text == old and not old:
            return "✗ Ничего не выделено."
    else:
        text = clip()
        if not text:
            return "✗ В буфере пусто."
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= 700 else text[:700].rsplit(" ", 1)[0] + "… дальше длинно, остановлюсь."


def _skip_ad() -> str:
    """YouTube: press «Пропустить / Skip» as soon as it appears (waits for the countdown, up to 8 s)."""
    import uiautomation as auto
    import skills
    end = time.time() + 8
    with auto.UIAutomationInitializerInThread():
        while time.time() < end:
            win = auto.GetForegroundControl()
            top = (win.GetTopLevelControl() or win) if win else None
            if top is None or "youtube" not in (top.Name or "").lower():
                return "✗ YouTube не на экране."
            for c in skills.find_all(top, "ButtonControl"):
                try:
                    n = (c.Name or "").strip()
                    if re.match(r"^(?:Пропустить|Skip|Пропустить рекламу|Skip Ad)s?\b", n, re.I) and not c.IsOffscreen:
                        c.GetInvokePattern().Invoke() if c.GetInvokePattern() else c.Click(simulateMove=False)
                        return "Пропустил рекламу."
                except Exception:
                    continue
            time.sleep(0.5)
    return "Кнопки «Пропустить» нет — эту рекламу пропустить нельзя или она уже кончилась."


def _music(words: str = "") -> str:
    """He named no song: a well-known one of his taste, and never the same again."""
    import music
    if words.startswith("{"):                              # Claude understood the mood he described
        import json
        d = json.loads(words)
        v = music.pick("", **d)
        return (f"Понял: {d['feel']}. " if d.get("feel") else "") + music.show(v) if v else "✗ YouTube не ответил, музыку не включил."
    v = music.pick(words)
    return music.show(v) if v else "✗ YouTube не ответил, музыку не включил."
