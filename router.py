"""Local command router: speech text -> Action, no LLM, no UI (~1 ms).
Claude is only the fallback for what this does not understand (GPT plan, 18.12).

Action kinds:
  say(text)                       answer from the PC itself (time, date)
  goto(name)                      site / app / folder; reuses an open tab or window
  open_item(app, item)            chat / project inside an app («в кодексе открой чат X»)
  compose(app, target, text)      message as a DRAFT; target "" = chat that is open now
  search(engine, query)           google / youtube
  keys(combo, label)              keyboard action (close tab, back, scroll, volume…)
  chain([actions])                «открой X, а потом Y»
"""
import re
from dataclasses import dataclass, field

import fix


@dataclass
class Action:
    kind: str
    app: str = ""
    target: str = ""
    text: str = ""
    combo: str = ""
    steps: list = field(default_factory=list)

    def __str__(self):
        if self.kind == "chain":
            return " → ".join(str(s) for s in self.steps)
        parts = [p for p in (self.app, self.target, self.text, self.combo) if p]
        return f"{self.kind}({', '.join(parts)})"


FILLER = re.compile(r"^(?:ну|так|вот|значит|давай|слушай|пожалуйста|а|и|теперь|ещё|еще)[\s,]+", re.I)
OPEN = r"(?:открой|открыть|запусти|зайди\s+(?:в|на)|перейди\s+(?:в|на|к)|покажи|включи|вернись\s+(?:в|на|к))"
ITEM = r"(?:чат\w*|чек|чад|проект\w*|переписк\w*|диалог\w*|разговор\w*|задач\w*)"
WA = r"(?:ватсап\w*|вацап\w*|whatsapp|ватсапп\w*|вотсап\w*)"
PRONOUN = r"(?:ей|ему|им|сюда|туда|тут|здесь|там)"
WRITE = r"(?:напиши|набери|ответь|отправь|спроси|скажи)"

KEYS = [   # (pattern, keyboard combo, what to say)
    (r"^(?:закрой|закрыть)\s+(?:эту\s+|текущую\s+)?вкладку$", "ctrl+w", "Закрыл вкладку"),
    (r"^(?:открой\s+)?нов(?:ую|ая)\s+вкладк\w*$", "ctrl+t", "Новая вкладка"),
    (r"^(?:верни|восстанови)\s+(?:закрытую\s+)?вкладку$", "ctrl+shift+t", "Вернул вкладку"),
    (r"^(?:следующ\w+)\s+вкладк\w*$", "ctrl+tab", "Следующая вкладка"),
    (r"^(?:предыдущ\w+)\s+вкладк\w*$", "ctrl+shift+tab", "Предыдущая вкладка"),
    (r"^(?:назад|вернись\s+назад|страница\s+назад)$", "alt+left", "Назад"),
    (r"^(?:вперёд|вперед)$", "alt+right", "Вперёд"),
    (r"^(?:обнови|перезагрузи)(?:\s+страницу)?$", "f5", "Обновил"),
    (r"^(?:прокрути|пролистай|листай|скролл\w*)(?:\s+(?:страницу|ниже|чуть))?(?:\s+вниз)?$", "page down", "Вниз"),
    (r"^(?:прокрути|пролистай|листай)(?:\s+страницу)?\s+(?:вверх|выше)$", "page up", "Вверх"),
    (r"^(?:в\s+начало|наверх|в\s+самый\s+верх)(?:\s+страницы)?$", "home", "В начало"),
    (r"^(?:в\s+конец|в\s+самый\s+низ)(?:\s+страницы)?$", "end", "В конец"),
    (r"^(?:сверни|скрой)\s+(?:все|всё)(?:\s+окна)?$|^(?:покажи\s+)?рабочий\s+стол$", "windows+d", "Свернул всё"),
    (r"^(?:сверни)(?:\s+(?:это\s+)?окно)?$", "windows+down", "Свернул окно"),
    (r"^(?:разверни)(?:\s+(?:это\s+)?окно)?(?:\s+на\s+весь\s+экран)?$", "windows+up", "Развернул окно"),
    (r"^(?:закрой|закрыть)\s+(?:это\s+)?окно$", "alt+f4", "Закрыл окно"),
    (r"^(?:выключи|отключи)\s+звук$|^(?:без\s+звука)$", "volume mute", "Звук выключен"),
    (r"^(?:включи)\s+звук$", "volume mute", "Звук включён"),
    (r"^(?:пауза|поставь\s+на\s+паузу|продолжи|воспроизведи|плей|останови(?:\s+(?:музыку|видео|песню|ютуб|ролик))?|выключи\s+(?:музыку|песню|видео)|включи\s+обратно)$", "play/pause media", "Пауза/плей"),
    (r"^(?:следующ\w+\s+(?:трек|песн\w+|видео))$", "next track", "Следующий"),
    (r"^(?:предыдущ\w+\s+(?:трек|песн\w+|видео))$", "previous track", "Предыдущий"),
    (r"^(?:сделай\s+)?(?:скриншот|снимок\s+экрана)$", "windows+shift+s", "Выдели область для скриншота"),
    (r"^(?:выдели\s+(?:все|всё))$", "ctrl+a", "Выделил всё"),
    (r"^(?:скопируй)(?:\s+(?:это|текст))?$", "ctrl+c", "Скопировал"),
    (r"^(?:вставь)(?:\s+(?:это|текст))?$", "ctrl+v", "Вставил"),
    (r"^(?:отмени\s+(?:действие|последнее))$", "ctrl+z", "Отменил"),
    (r"^(?:увеличь|приблизь)(?:\s+(?:масштаб|страницу))?$", "ctrl+=", "Крупнее"),
    (r"^(?:уменьши|отдали)(?:\s+(?:масштаб|страницу))?$", "ctrl+minus", "Мельче"),
    (r"^(?:переключи\s+окно|другое\s+окно|предыдущее\s+окно)$", "alt+tab", "Переключил окно"),
]

DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]


def _resolve(name):
    import catalog
    return catalog.resolve(name)


def _is_wa(app: str) -> bool:
    return bool(re.fullmatch(WA, app.strip(), re.I)) or "whatsapp" in str(_resolve(app) or "").lower()


def _app_known(app: str) -> bool:
    return bool(_resolve(app))


def _clean_msg(x: str) -> str:
    return re.sub(r"^[\s.,:;—-]+", "", x or "")


def _clean(t: str) -> str:
    t = re.sub(r"^[\s.,:;—-]+", "", t).strip().strip("«»\"")
    return t.rstrip(".!")


def parse(text: str) -> Action | None:
    t = text.strip()
    t = re.sub(r"\s+", " ", t)
    import music
    if music.wish(t):                                 # he named no song: chosen by his taste, not by Claude
        return Action("x_music", text=t)
    for _ in range(2):
        t = FILLER.sub("", t)
    t = fix.fix_verb(t)
    low = t.lower().rstrip(".!? ")
    low_q = t.lower().strip()

    import extras                                    # windows, system, reminders, files
    x = extras.parse(t)
    if x:
        return x

    # ---- the PC itself
    m = re.fullmatch(r"\W*(?:сколько\s+будет|посчитай|вычисли|подсчитай)\s+(-?\d+(?:[.,]\d+)?)\s*(плюс|\+|минус|-|умножить\s+на|умножь\s+на|помножить\s+на|на|x|х|×|\*|разделить\s+на|делить\s+на|поделить\s+на|/)\s*(-?\d+(?:[.,]\d+)?)\W*", low_q)
    if m:
        a, op, b = float(m.group(1).replace(",", ".")), m.group(2), float(m.group(3).replace(",", "."))
        if op in ("плюс", "+"): r, w = a + b, "плюс"
        elif op in ("минус", "-"): r, w = a - b, "минус"
        elif "дел" in op or op == "/": r, w = (a / b if b else None), "разделить на"
        else: r, w = a * b, "умножить на"
        if r is not None:
            f = lambda v: str(int(v)) if float(v).is_integer() else f"{v:.4g}".replace(".", ",")
            return Action("say", text=f"{f(a)} {w} {f(b)} = {f(r)}")
    if not re.search(r"\bдо\b|остал|\bна\b|нужно|займ|\bв\s+[а-яё]{4,}", low_q) and re.search(r"(который час|сколько времени|скажи время|какое время|время сейчас|сколько сейчас времени)", low_q):
        import time
        return Action("say", text="Сейчас " + time.strftime("%H:%M"))
    if re.search(r"(какое (сегодня )?число|какая (сегодня )?дата|какой (сегодня )?день)", low_q):
        import time
        lt = time.localtime()
        return Action("say", text=f"Сегодня {DAYS[lt.tm_wday]}, {lt.tm_mday} {MONTHS[lt.tm_mon - 1]}")

    # ---- keyboard actions
    for pat, combo, label in KEYS:
        if re.match(pat, low, re.I):
            return Action("keys", combo=combo, text=label)

    # ---- two steps: «открой мой сайт, а потом вернись в ватсап»
    parts = re.split(r"\s*(?:,\s*)?(?:а\s+)?(?:потом|затем|после\s+этого)\s+", t, flags=re.I)
    if 2 <= len(parts) <= 5 and all(parts):
        steps = []
        for i, p in enumerate(parts):                 # «потом ютуб» = «потом открой ютуб»
            a = parse(p) or (parse("открой " + p) if i and not re.match(r"(открой|запусти|включи|перейди|напиши)\b", p, re.I) else None)
            if not a or a.kind == "chain":
                steps = None; break
            steps.append(a)
        if steps:
            return Action("chain", steps=steps)

    # ---- web search
    m = re.match(r"^(?:найди|поищи|загугли|погугли|ищи)\s+(?:мне\s+)?(?:на|в)\s+(?:ютуб\w*|youtube\w*|ю\s?туб\w*)\s+(.+)$", t, re.I)
    if m:
        return Action("search", app="youtube", text=_clean(m.group(1)))
    m = re.match(r"^(?:включи|поставь|запусти)\s+(?:на\s+(?:ютуб\w*|youtube\w*)\s+)?(?:песню|музыку|видео|клип|трек)\s*(.*)$", t, re.I)
    if m:
        q = re.sub(r"(?:^|\s+)(?:на|в)\s+(?:ютуб\w*|youtube\w*)\s*", " ", _clean(m.group(1)), flags=re.I).strip(" .,!?")
        if not q or re.search(r"\b(?:какую-?нибудь|любую|на\s+свой\s+вкус|что-?нибудь|хорошую|спокойную|весёлую|веселую)\b", q, re.I):
            return None                                   # Claude picks a song and calls play()
        return Action("play", app="youtube", text=q)

    # ---- system volume: exact level or ±10 (pycaw, says the real level back)
    q = re.sub(r"^(?:ещё|еще|а|ну|сделай|сделать|поставь|сделай-ка)\s+", "", low_q.strip(" .!?"))
    q = re.sub(r"\s+(?:сделай|ещё|еще|пожалуйста)$", "", q)
    m = re.search(r"(\d{1,3})\s*(?:%|процент\w*)?$", q)
    if re.search(r"громкост|звук|тише|громче", q) and len(q.split()) <= 6:
        if m and re.search(r"громкост|звук|до\s+\d|на\s+\d", q):
            return Action("volume", text=str(min(100, int(m.group(1)))))
        if re.fullmatch(r"(?:по)?тише(?:\s+сделай)?|убав\w*\s+(?:громкость|звук)|уменьш\w*\s+(?:громкость|звук)|(?:громкость|звук)\s+(?:меньше|потише|ниже)", q):
            return Action("volume", text="-10")
        if re.fullmatch(r"(?:по)?громче|прибав\w*\s+(?:громкость|звук)|увелич\w*\s+(?:громкость|звук)|(?:громкость|звук)\s+(?:больше|погромче|выше)", q):
            return Action("volume", text="+10")
        if re.fullmatch(r"(?:выключи|отключи)\s+звук|без\s+звука", q):
            return Action("volume", text="mute")
        if re.fullmatch(r"(?:включи|верни)\s+звук", q):
            return Action("volume", text="unmute")

    # ---- close a whole app: «закрой хром», «полностью закрой хром»
    m = re.fullmatch(r"\W*(?:полностью\s+)?(?:закрой|закрыть|выключи)\s+(?:полностью\s+|весь\s+|совсем\s+)?(хром\w*|хран|храм|хрон|chrome|браузер|телеграм\w*|telegram|спотифай|spotify)(?:\s+(?:полностью|совсем|целиком))?\W*", low_q)
    if m:
        app = m.group(1)
        app = "chrome" if re.match(r"хр|chrome|браузер", app) else "telegram" if re.match(r"телеграм|telegram", app) else "spotify"
        return Action("close_app", app=app)

    # ---- seek in a video: «перемотай на 10 секунд вперёд» (YouTube: l/j = ±10 s, →/← = ±5 s)
    m = re.fullmatch(r"\W*(?:пере|про|от)?мота\w*\s+(?:видео\s+|музыку\s+)?(?:(?:вперёд|вперед|назад)\s+)?(?:на\s+)?(?:(\d+|десять|двадцать|тридцать|пять|минуту)\s*(?:секунд\w*|сек)?\s*)?(вперёд|вперед|назад)?\W*", low_q)
    if m and (m.group(1) or m.group(2) or re.search(r"вперё?е?д|назад", low_q)):
        words = {"пять": 5, "десять": 10, "двадцать": 20, "тридцать": 30, "минуту": 60}
        n = int(m.group(1)) if (m.group(1) or "").isdigit() else words.get(m.group(1) or "", 10)
        back = "назад" in low_q or low_q.lstrip().startswith("отмота")
        key = ("j" if back else "l") if n % 10 == 0 else ("left" if back else "right")
        steps = max(1, n // 10) if n % 10 == 0 else max(1, round(n / 5))
        return Action("keys", combo=", ".join([key] * min(steps, 12)), text=f"{'Назад' if back else 'Вперёд'} на {n} с")

    # ---- exact place name wins over item rules: «открой чат гпт в браузере»
    m = re.match(rf"^{OPEN}\s+(?P<what>.+?)\W*$", t, re.I)
    if m:
        import catalog
        if m.group("what").lower() in set(catalog.all_keys()):
            return Action("goto", target=m.group("what"))

    # ---- write into an app: «открой гпт и напиши ей: привет» / «в кодексе напиши …» / «напиши в гпт: …»
    m = (re.match(rf"^{OPEN}\s+(?P<app>.+?)\s+и\s+(?:напиши|спроси|отправь)\s*{PRONOUN}?\s*[:,]?\s*(?:что\s+)?(?P<msg>.+)$", t, re.I)
         or re.match(r"^(?:в|во)\s+(?P<app>.+?)\s+(?:напиши|спроси|отправь)\s*[:,]?\s*(?P<msg>.+)$", t, re.I)
         or re.match(r"^(?:напиши|спроси|отправь)\s+(?:в|во)\s+(?P<app>\S+(?:\s\S+)?)\s*[:,]\s*(?P<msg>.+)$", t, re.I))
    if m and _app_known(m.group("app")):
        app = "whatsapp" if _is_wa(m.group("app")) else m.group("app").strip()
        return Action("compose", app=app, text=_clean(m.group("msg")))

    # ---- item inside an app: «в кодексе открой чат X» / «открой чат X в кодексе» / «открой кодекс и найди чат X»
    m = (re.match(rf"^(?:в|во)\s+(?P<app>.+?)\s+(?:{OPEN}|найди)\s+(?:{ITEM}\s+)?(?P<item>.+)$", t, re.I)
         or re.match(rf"^(?:{OPEN}|найди)\s+{ITEM}\s+(?P<item>.+?)\s+(?:в|во)\s+(?P<app>[^\s]+(?:\s[^\s]+)?)$", t, re.I)
         or re.match(rf"^{OPEN}\s+(?P<app>.+?)\s+и\s+(?:{OPEN}|найди|выбери)\s+(?:{ITEM}\s+)?(?P<item>.+)$", t, re.I))
    if m and re.search(r"\bи\s+включи\b|музык|песн|видео", t, re.I):
        m = None                                          # «открой Хром и включи музыку» is not a chat called «музыка»
    if m and _app_known(m.group("app")):
        app = "whatsapp" if _is_wa(m.group("app")) else m.group("app").strip()
        item = re.sub(r"^(?:с|со)\s+(?:контактом\s+)?", "", _clean(m.group("item")), flags=re.I)
        return Action("open_item", app=app, target=item)

    # ---- WhatsApp chat: «открой чат с Тураль» / «открой чек Любимая»
    m = re.match(rf"^(?:открой|найди|зайди\s+в)\s+{ITEM}\s+(?:(?:с|со)\s+)?(?:контактом\s+)?(?P<name>[^:]{{2,40}}?)(?:\s+(?:в|во)\s+{WA})?$", t, re.I)
    if m and not re.search(r"(?:^|\s)(?:в|во|на)\s|браузер|гпт|gpt|клод|claude|кодекс", m.group("name"), re.I):
        return Action("open_item", app="whatsapp", target=_clean(m.group("name")))

    # ---- message to a contact: «напиши Тураль: привет» / «напиши Тураль что я опоздаю»
    m = re.match(rf"^(?:напиши|отправь|скажи)\s+(?:контакту\s+|сообщение\s+)?(?P<name>[^:,«»\"]{{2,30}}?)(?:\s+(?:в|во)\s+{WA})?(?:\s*:|\s*,?\s+что\s+|\s+текст\s+)\s*(?P<msg>.+)$", t, re.I)
    if m and not re.fullmatch(PRONOUN, m.group("name").strip(), re.I) and not re.match(r"^(?:в|во)\s", m.group("name"), re.I):
        return Action("compose", app="whatsapp", target=m.group("name").strip(), text=_clean(m.group("msg")))
    # «напиши ей: …» / «напиши <текст>» — the chat that is open now (decided by the executor)
    m = re.match(rf"^{WRITE}\s+(?:{PRONOUN}\s*[:,]?\s*)?(?:что\s+)?(?P<msg>.+)$", t, re.I)
    if m and not re.match(r"^(?:в|во)\s", m.group("msg"), re.I) and not re.match(r"^(?:письмо|почт|e-?mail|в\s)", m.group("msg"), re.I):
        # «напиши Тураль, привет» keeps the possible name for the executor
        nm = re.match(r"^(?P<name>[А-ЯЁA-Z][\w-]{1,20})\s*,\s*(?P<rest>.+)$", m.group("msg"))
        return Action("compose", app="here", target=nm.group("name") if nm else "", text=_clean(m.group("msg")),
                      combo=_clean(nm.group("rest")) if nm else "")

    # ---- google search
    m = re.match(r"^(?:найди|поищи|загугли|погугли|ищи)\s+(?:мне\s+)?(?:в\s+(?:гугле|google|интернете)\s+)?(.+)$", t, re.I)
    if m and not re.search(r"\b(файл|папк|сообщени|чат|письм|в ватсап|в whatsapp|в телеграм|в почте|у меня|проект)\w*", m.group(1), re.I):
        return Action("search", app="google", text=_clean(m.group(1)))

    # ---- go anywhere: «открой X» / «зайди в X» / «найди проект X»
    m = re.match(rf"^{OPEN}\s+(?:сайт\s+|страницу\s+|программу\s+|приложение\s+|папку\s+)?(?P<what>.+)$", t, re.I) \
        or re.match(r"^(?:найди|открой)\s+(?:проект|папку)\s+(?P<what>.+)$", t, re.I)
    if m and not re.search(r"\b(и|потом|затем|напиши|нажми)\b", m.group("what"), re.I):
        what = _clean(m.group("what"))
        better = fix.fix_target(what, _resolve)
        if _resolve(what) or better:
            return Action("goto", target=better or what)
    return None
