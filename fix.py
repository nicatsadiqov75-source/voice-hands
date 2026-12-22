"""Local router helpers: repair misheard command verbs and target names, no LLM (~1 ms).
Only the command part is corrected, never dictated message text."""
import difflib
import re

VERBS = ["открой", "закрой", "напиши", "отправь", "найди", "поищи", "загугли", "включи", "выключи",
         "запусти", "нажми", "перейди", "покажи", "зайди", "сделай", "прочитай", "ответь", "сверни",
         "разверни", "переключи", "создай", "удали", "скачай", "вставь", "скопируй", "пролистай",
         "вернись", "обнови", "скажи", "верни", "переведи", "переводи", "посчитай", "расскажи", "объясни", "напомни", "запомни", "запиши", "очисти", "забудь", "напечатай", "подбрось", "покажи", "проверь", "сделай", "создай", "удали", "скопируй", "вставь", "сохрани", "переименуй", "восстанови", "листай", "прокрути", "громче", "тише",
         "пауза", "назад", "вперёд", "вперед", "выдели", "отмени", "увеличь", "уменьши", "поставь", "найди"]

# what the recogniser typically hears instead of a name
CONFUSIONS = {
    "кран": "хром", "крон": "хром", "гром": "хром", "ром": "хром", "хрон": "хром", "хран": "хром", "храм": "хром", "хромо": "хром",
    "хрум": "хром", "грома": "хром", "крем": "хром",
    "вацап": "ватсап", "вотсап": "ватсап", "ватсаб": "ватсап", "вадсап": "ватсап", "вацапп": "ватсап",
    "уотсап": "ватсап", "ватсапп": "ватсап", "вотцап": "ватсап",
    "телега": "телеграм", "телегу": "телеграм", "телеге": "телеграм", "телеграмм": "телеграм", "тилеграм": "телеграм",
    "ютюб": "ютуб", "ютьюб": "ютуб", "ютубе": "ютуб",
    "кодэкс": "кодекс", "кодексе": "кодекс", "кадекс": "кодекс", "кондекс": "кодекс",
    "джипити": "гпт", "чат джипити": "гпт", "чатгпт": "гпт", "гэпэтэ": "гпт", "жпт": "гпт",
    "клоду": "клод", "клода": "клод",
    "инстаграмм": "инстаграм", "инста": "инстаграм",
    "почту": "почта", "джимейл": "почта", "гмейл": "почта",
}

_PHON = str.maketrans({"х": "к", "г": "к", "д": "т", "б": "п", "в": "ф", "з": "с", "ж": "ш",
                       "щ": "ш", "ц": "с", "ё": "е", "э": "е", "ы": "и", "й": "и", "ъ": "", "ь": "",
                       "о": "а"})


def phon(s: str) -> str:
    """Rough sound key: voiced=voiceless, о=а; enough to match «кран» with «хром»-like slips."""
    s = s.lower().translate(_PHON)
    return re.sub(r"(.)\1+", r"\1", s)


def fix_verb(text: str) -> str:
    """«Окрой хром» -> «открой хром». Only the first word, never past tense («открыл»)."""
    m = re.match(r"^(\W*)([а-яё]+)(.*)$", text, re.I | re.S)
    if not m:
        return text
    w = m.group(2).lower()
    if w in VERBS or len(w) < 4 or re.search(r"(л|ла|ли|ло)$", w):
        return text
    c = difflib.get_close_matches(w, VERBS, n=1, cutoff=0.8)
    if not c or _dist(w, c[0]) > 1:          # only a one-letter slip («закрои»); «останови» ≠ «восстанови»
        return text
    return m.group(1) + c[0] + m.group(3)


def _dist(a: str, b: str) -> int:
    """Levenshtein distance (short words only)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def fix_target(name: str, resolve) -> str | None:
    """A better target name when `resolve(name)` fails, else None."""
    n = name.lower().strip(" .,!?")
    if not n or resolve(n):
        return None
    words = n.split()
    for i, w in enumerate(words):                       # confusion table, word by word
        for k in (w, " ".join(words[i:i + 2])):
            if k in CONFUSIONS:
                cand = n.replace(k, CONFUSIONS[k], 1)
                if resolve(cand):
                    return cand
    import catalog
    keys = catalog.all_keys()
    pk = {}
    for k in keys:
        if len(k) >= 3:
            pk.setdefault(phon(k), k)
    c = difflib.get_close_matches(phon(n), list(pk), n=1, cutoff=0.84)
    if c and resolve(pk[c[0]]):
        return pk[c[0]]
    return None


OPEN = re.compile(r"^(\W*(?:открой|запусти|зайди\s+(?:в|на)|перейди\s+(?:в|на)|покажи|включи)\s+)(.+?)([.!?]*)$", re.I | re.S)


def normalize(text: str, resolve) -> tuple[str, str | None]:
    """-> (text, note). note says what was corrected, for the log."""
    t = fix_verb(text)
    note = None if t == text else f"{text.split()[0]}→{t.split()[0]}"
    m = OPEN.match(t)
    if m and not re.search(r"\b(и|потом|затем|напиши|найди|нажми)\b", m.group(2), re.I):
        better = fix_target(m.group(2), resolve)
        if better:
            note = (note + ", " if note else "") + f"{m.group(2)}→{better}"
            t = m.group(1) + better + m.group(3)
    return t, note
