"""English: simple English commands mapped to the Russian phrases the fast path knows,
local answers said back in English, and the note that makes Claude reply in English.

Speech is told apart and transcribed by azlang.decide (the same Whisper model), so English
needs the language pack that install.bat offers (faster-whisper).
"""
import re

WAKE_EN = re.compile(r"^\W*(?:(?:hey|hi|okay|ok|yo)\W+)?(?:claude|cloud|clod|claud|klod|clawed|brother|bro)\b[\s,.!:—-]*", re.I)
HINT_EN = "Claude, open YouTube. What time is it? Turn the volume down. Set a timer for five minutes. Close Chrome."
HALLUCINATION = re.compile(r"thank(?:s| you) for watching|subscribe to|like and subscribe|^\W*you\W*$|subtitles by", re.I)
EN_WORDS = re.compile(r"\b(?:the|a|an|to|is|it|what|how|open|close|play|stop|turn|set|search|show|send|write|read|my|me|please|"
                      r"volume|timer|time|weather|music|up|down|for|on|off|and|of|in|this|that|you|i|at|look|draw|where|click|picture|photo)\b", re.I)
CMD_START = re.compile(r"^\W*(?:open|close|play|stop|pause|turn|set|search|google|find|show|send|write|text|message|read|"
                       r"take|lock|mute|unmute|remind|start|launch|go|scroll|minimize|switch|call|check|look|draw|circle|describe|clear)\b", re.I)
CONTROL = re.compile(r"^\W*(?:stop|cancel|send(?: it)?|yes|no|don't send|continue|go on|speak|be quiet|edit|skip the tour|start the tour)\W*$", re.I)
QUESTION = re.compile(r"\?|^\W*(?:what|how|when|where|who|why|which|is|are|do|does|can|will)\b", re.I)

_N = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
      "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "a": 1, "an": 1}
_CUR = {"dollar": "доллара", "usd": "доллара", "euro": "евро", "eur": "евро", "ruble": "рубля", "rouble": "рубля", "lira": "лиры"}


def looks_english(text: str) -> bool:
    words = re.findall(r"[a-z']+", text.lower())
    return len(words) >= 1 and not re.search(r"[а-яёА-ЯЁəğıöüşçƏĞÖÜŞÇİ]", text) and (
        len(EN_WORDS.findall(text)) >= 1 or len(words) <= 3)


def _num(w: str) -> str:
    w = w.strip().lower()
    return w if w.isdigit() else str(_N.get(w, "") or "")


def to_russian(t: str) -> str | None:
    """A simple English command as the Russian phrase the fast path knows, or None."""
    q = WAKE_EN.sub("", t.strip()).strip(" .!?,").lower()
    q = re.sub(r"[,.!?]", "", q)
    q = re.sub(r"^(?:please|can you|could you|would you)\s+", "", q)
    q = re.sub(r"\s+please$", "", q)
    q = re.sub(r"\s+", " ", q).strip()
    if not q:
        return None
    if re.fullmatch(r"(?:good morning|morning brief(?:ing)?|daily brief(?:ing)?|what(?:'s| is) my day(?: like)?|"
                    r"what do i have (?:today|on today)|what's on (?:my schedule )?today|my day)", q):
        return "сводка"
    if re.fullmatch(r"(?:stop|cancel|enough|never mind|shut up|be quiet)", q):
        return "стоп"
    if re.fullmatch(r"(?:what time is it|what's the time|what is the time|time|current time)", q):
        return "который час"
    if re.fullmatch(r"(?:what(?:'s| is) (?:the )?date(?: today)?|what day is (?:it )?today|today's date)", q):
        return "какое сегодня число"
    if re.search(r"\bweather\b", q):
        if "tomorrow" in q:
            return "погода завтра"
        if "week" in q:
            return "погода на неделю"
        return "какая погода"
    m = re.search(r"\b(dollar|usd|euro|eur|ruble|rouble|lira)s?\b.*\b(?:rate|price|exchange)|\b(?:rate|price) (?:of )?(?:the )?(dollar|usd|euro|eur|ruble|rouble|lira)", q)
    if m:
        return "курс " + _CUR[m.group(1) or m.group(2)]
    if re.fullmatch(r"(?:turn (?:it |the volume |the sound )?down|volume down|lower (?:the )?volume|quieter|softer)", q):
        return "тише"
    if re.fullmatch(r"(?:turn (?:it |the volume |the sound )?up|volume up|raise (?:the )?volume|louder)", q):
        return "громче"
    m = re.fullmatch(r"(?:set )?(?:the )?volume (?:to )?(\d{1,3})(?: percent)?", q)
    if m:
        return f"громкость {m.group(1)}"
    if re.fullmatch(r"(?:mute|mute (?:the )?sound|unmute)", q):
        return "выключи звук"
    if re.fullmatch(r"(?:pause|pause (?:the )?(?:music|video|song)|stop (?:the )?(?:music|video|song)|resume|play)", q):
        return "пауза"
    if re.fullmatch(r"(?:next|next (?:song|track|video)|skip(?: (?:it|this|song|track))?)", q):
        return "следующий трек"
    if re.fullmatch(r"(?:scroll )?down|scroll down", q):
        return "прокрути вниз"
    if re.fullmatch(r"(?:scroll )?up|scroll up", q):
        return "прокрути вверх"
    if re.fullmatch(r"(?:go )?back", q):
        return "назад"
    if re.fullmatch(r"(?:take a |make a )?screenshot|take a picture of the screen", q):
        return "сделай скриншот"
    if re.fullmatch(r"(?:minimi[sz]e (?:all|all windows|everything)|show (?:the )?desktop)", q):
        return "сверни все окна"
    if re.fullmatch(r"lock (?:the )?(?:computer|pc|screen)", q):
        return "заблокируй компьютер"
    m = re.fullmatch(r"(?:brightness|set (?:the )?brightness)(?: to)? (\d{1,3})(?: percent)?", q)
    if m:
        return f"яркость {m.group(1)}"
    if re.fullmatch(r"(?:what(?:'s| is) (?:the |my )?battery(?: level)?|battery|how much battery(?: is left)?)", q):
        return "какой заряд"
    m = re.fullmatch(r"(?:set (?:a |the )?)?timer (?:for )?(\S+(?: five)?) minutes?|(\S+(?: five)?) minute timer", q)
    if m:
        n = _num(m.group(1) or m.group(2))
        if n:
            return f"таймер на {n} минут"
    m = re.fullmatch(r"remind me in (\S+(?: five)?) minutes? to (.+)|remind me to (.+?) in (\S+(?: five)?) minutes?", q)
    if m:
        n = _num(m.group(1) or m.group(4))
        what = m.group(2) or m.group(3)
        if n:
            return f"напомни через {n} минут {what}"
    m = re.fullmatch(r"(?:google|search(?: google)?(?: for)?|look up) (.+)", q)
    if m and len(m.group(1).split()) <= 8:
        return f"загугли {m.group(1)}"
    m = re.fullmatch(r"(?:play|find|search)(?: on youtube)? (.+?) on youtube|youtube (.+)", q)
    if m:
        return f"найди на ютубе {m.group(1) or m.group(2)}"
    m = re.fullmatch(r"close (?:the )?(.+)", q)
    if m and len(m.group(1).split()) <= 2:
        return f"закрой {m.group(1)}"
    m = re.fullmatch(r"(?:open|launch|start|go to) (?:the )?(.+)", q)
    if m and len(m.group(1).split()) <= 3:
        return f"открой {m.group(1)}"
    return None


def local_ok(act) -> bool:
    """The same safe set as Azerbaijani: run locally only when the mapping is surely right."""
    import azlang
    return azlang.local_ok(act) or (act is not None and act.kind in ("x_media", "media"))


def answer_ru_to_en(text: str) -> str:
    """Short local results («Громкость 40») said in English."""
    t = re.sub(r"\s*·\s*[\d.,]+\s*с$", "", text.strip())
    rules = [
        (r"^Сейчас (\d\d:\d\d)$", r"It's \1"),
        (r"^Громкость (\d+)$", r"Volume \1"),
        (r"^Яркость (\d+)$", r"Brightness \1"),
        (r"^(?:Открыл|Переключился на) (.+)$", r"Opened \1"),
        (r"^Закрыл (.+)$", r"Closed \1"),
        (r"^Ищу в Google: (.+)$", r"Searching Google for \1"),
        (r"^Ищу на YouTube: (.+)$", r"Searching YouTube for \1"),
        (r"^Напомню через (.+?): (.+)$", r"I'll remind you in \1: \2"),
        (r"^Таймер на (.+)$", r"Timer set for \1"),
        (r"^Заряд (\d+)%.*$", r"Battery \1 percent"),
    ]
    w = re.match(r"^В (\S+) (сейчас|завтра) (?:от )?([+-]?\d+)°(?: до ([+-]?\d+)°)?, ([^,.]+)", t)
    if w:
        city = {"Баку": "Baku"}.get(w.group(1), w.group(1))
        when = "now" if w.group(2) == "сейчас" else "tomorrow"
        temp = f"{w.group(3)} degrees" if not w.group(4) else f"{w.group(3)} to {w.group(4)} degrees"
        sky = {"ясно": "clear", "облачно": "cloudy", "пасмурно": "overcast", "переменная облачность": "partly cloudy",
               "дымка": "hazy", "туман": "foggy", "дождь": "rain", "небольшой дождь": "light rain", "ливень": "heavy rain",
               "снег": "snow", "гроза": "thunderstorm"}.get(w.group(5).strip(), "")
        return f"In {city} {when}: {temp}" + (f", {sky}." if sky else ".")
    for a, b in rules:
        if re.match(a, t):
            return re.sub(a, b, t).replace(" мин", " min").replace(" с", " s")
    return "Done."


NOTE = ("\n\n(The owner speaks English. Do what he asks and answer ONLY in English, in one or two short sentences. "
        "Message drafts stay in the language he dictates them in.)")


def is_en_text(text: str) -> bool:
    body = WAKE_EN.sub("", text)
    return looks_english(text) and (len(EN_WORDS.findall(body)) >= 2 or bool(CMD_START.match(body)) or bool(CONTROL.match(body)))
