"""WhatsApp by voice without the screen: who wrote, read a chat, who waits for an answer, prepare a message.

Never guesses between two people with the same name: it asks once and remembers the choice (wa_alias.json).
A message is only a draft here; main.py sends it after the owner's «отправь».
"""
import itertools
import json
import os
import re
import socket
import time

import azlang
import contacts
import personal
import wa

HERE = os.path.dirname(os.path.abspath(__file__))
ALIAS = os.path.join(HERE, "wa_alias.json") if not os.environ.get("VH_CONTACTS") else os.environ["VH_CONTACTS"] + ".alias"                # {"рашад": ["jid", "Rashad Work"]}
FULL = "\u2063"                                            # invisible mark: say the whole answer, not its first sentence
PENDING = {"t": 0.0, "key": "", "cands": [], "then": None, "sure": True, "keys": []}
EXPECT = {"t": 0.0, "c": None}
LASTTO = {"t": 0.0, "c": None}                             # the person of the last draft: «отправь сообщение Салам»
BARE = re.compile(r"^\W*(?:[а-яё]{1,3}\W+)?(?:(?:а|не|клод|кот|сообщение|ему|ей)\W+)*(?:напиши|отправь|скажи|сообщение|текст|клод)\W*$", re.I)
OFF = "Мост WhatsApp выключен."


class Ambiguous(Exception):
    def __init__(self, key: str, cands: list, sure: bool = True):
        super().__init__(", ".join(f"{n} (…{p[-4:]})" for _, n, p in cands[:5]))
        self.key, self.cands, self.sure = key, cands, sure


def _aliases() -> dict:
    try:
        with open(ALIAS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(d: dict) -> None:
    with open(ALIAS + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    __import__('safefile').swap(ALIAS + ".tmp", ALIAS)


def _key(q: str) -> str:
    return contacts.stem(q)


def pick(query: str) -> tuple[str, str] | None:
    """Spoken name or last digits → (jid, name). None = nobody; Ambiguous = ask which one."""
    q = wa._norm(query)
    q = wa._norm(personal.get("whatsapp_aliases", {}).get(q, q))
    if not q:
        return None
    a = _aliases().get(_key(q))
    if a:
        return a[0], a[1]
    d = contacts.digits(q)
    if len(d) >= 3 and re.fullmatch(rf"(?:(?:на|с|номер\w*|последн\w+|цифр\w*)\s+)*(?:{contacts.NUM}\s*)+", q):
        found, sure = [(p, p["names"][0]) for p in contacts.by_number(d)], True
    else:
        found, sure = contacts.by_name(q)
        a = _aliases().get("~" + _key(q))                   # misheard like this before, and he said who it was
        if a and not sure:
            return a[0], a[1]
    if not found:
        return None
    if sure:
        since = time.strftime("%Y-%m-%d", time.localtime(time.time() - 60 * 86400))
        live = [x for x in found if x[0]["last"] >= since]
        if len(live) == 1 or len(found) == 1:
            p, n = (live or found)[0]
            return p["jid"], n
        found = live + [x for x in found if x not in live]
    raise Ambiguous(_key(q), [(p["jid"], n, p["phone"]) for p, n in found], sure)


def _ask(e: Ambiguous, then) -> str:
    PENDING.update(t=time.time(), key=e.key, keys=getattr(e, "keys", [e.key]), cands=e.cands, then=then, sure=e.sure)
    if len(e.cands) == 1:
        return FULL + f"{e.cands[0][1]} — правильно?"
    top = e.cands[:4] if e.sure else e.cands[:2]           # a guess: two names, not a lecture
    PENDING["cands"] = e.cands if e.sure else top
    if not e.sure:
        return FULL + f"{top[0][1]} или {top[1][1]}?"
    twins = len({n for _, n, _ in top}) < len(top)
    lst = ", ".join(f"{i}) {n}" + (f" …{p[-4:]}" if twins and p else "") for i, (_, n, p) in enumerate(top, 1))
    more = f" Всего {len(e.cands)}, можно назвать последние 4 цифры." if len(e.cands) > 4 else ""
    return FULL + "Таких несколько: " + lst + "." + more + " Какой из них?"


ORD = {"перв": 0, "втор": 1, "трет": 2, "четв": 3, "один": 0, "два": 1, "три": 2, "1": 0, "2": 1, "3": 2, "4": 3}


def _choice(t: str) -> int | None:
    i = _choice0(t)                                        # «Elnur Kia?» … «Именно Эльвин Киа, не Эльнур»
    return None if i is not None and contacts.is_denied(t, PENDING["cands"][i][1]) else i


def _choice0(t: str) -> int | None:
    t = wa._norm(t)
    if not PENDING["then"] or time.time() - PENDING["t"] > 40 or not t or len(t.split()) > 5:
        return None
    c = PENDING["cands"]
    if re.match(r"(?:нет|не|yox)\b", t):
        return None                                        # «Sevinc — правильно?» … «Нет, Эльвин» is never a yes
    if len(c) == 1 and re.fullmatch(r"(?:да|ага|верно|правильно|точно|он|она|да\s+\w+)", t):
        return 0
    d = contacts.digits(t)
    if len(d) >= 3:
        hit = [i for i, x in enumerate(c) if x[2].endswith(d)]
        return hit[0] if len(hit) == 1 else None
    i = next((n for k, n in ORD.items() if re.search(rf"\b{k}", t)), None)
    if i is None:
        said = re.sub(r"^(?:да|ну|это)\s+|\s+(?:да|не\s.*)$", "", t)
        lk = sorted(((contacts.like(said, n), j) for j, (_, n, _) in enumerate(c)), reverse=True)
        if lk and lk[0][0] >= 0.87 and (len(lk) == 1 or lk[0][0] - lk[1][0] >= 0.08):
            return lk[0][1]
        words = [w for w in t.split() if _key(w) != PENDING["key"] and len(w) > 2]
        sc = [max((azlang.agree(w, x) for w in words for x in wa._norm(n).split()), default=0) for _, n, _ in c]
        if sc and max(sc) >= 0.7 and sc.count(max(sc)) == 1:
            i = sc.index(max(sc))
    return i if i is not None and i < min(len(c), 4) else None


def is_choice(t: str) -> bool:
    return _choice(t) is not None


def answer_choice(t: str) -> str | None:
    """«второй» / «гласстек» / «45 67» after «какой из них?» → do what was asked, and remember the person."""
    i = _choice(t)
    return None if i is None else choose(i)


def confirm(name: str, heard: str, text: str) -> str | None:
    """The name was heard badly: «Leyla — правильно?». His «да» also teaches this mishearing."""
    try:
        c = pick(name)
    except Ambiguous as e:
        return _ask(e, _make(text))
    if not c:
        return draft(heard, text, strict=True)
    ph = {p["jid"]: p["phone"] for p in contacts.people()}
    return _ask(Ambiguous(_key(wa._norm(heard)), [(c[0], c[1], ph.get(c[0], ""))], False), _make(text))


def offer(people: list, heard: str, text: str) -> str:
    """Several people sound like that (or one, not quite): ask, and keep the message."""
    return _ask(Ambiguous(_key(wa._norm(heard)), [(p["jid"], p["names"][0], p["phone"]) for p, _ in people],
                          len({wa._norm(p["names"][0]).split()[0] for p, _ in people}) == 1 < len(people)), _make(text))


def pending_text() -> str | None:
    """The message that waits while I am asking whose it is."""
    return getattr(PENDING["then"], "text", None) if choices() else None


def choices() -> list[str]:
    """Names I have just asked him to choose from."""
    return [c[1] for c in PENDING["cands"][:4]] if PENDING["then"] and time.time() - PENDING["t"] < 60 else []


def choose(i: int) -> str | None:
    if not 0 <= i < len(choices()):
        return None
    c, then = PENDING["cands"][i][:2], PENDING["then"]
    if not PENDING["key"].isdigit():
        d = _aliases()
        for k in PENDING["keys"]:                          # "~": how this name gets misheard; a real name always wins over it
            d[k if PENDING["sure"] else "~" + k] = list(c)
        _save(d)
    PENDING["then"] = None
    text = getattr(then, "text", "")
    person = next((p for p in contacts.people() if p["jid"] == c[0]), None)
    if text and person:                                    # «Кам ран | иш договор готов» … «Камран Иш»: «иш» was his name
        cut = contacts.surname_end(text, person)
        if cut and len(re.findall(r"\w+", text[cut:])) >= 2:
            then = _make(text[cut:].strip(" ,"))
    return then(c)


def _when(ts: str) -> str:
    day, hm = ts[:10], ts[11:16]
    if day == time.strftime("%Y-%m-%d"):
        return f"в {hm}"
    if day == time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400)):
        return f"вчера в {hm}"
    return f"{day[8:10]}.{day[5:7]} в {hm}"


def _rows(jid: str, n: int) -> list:
    with wa._db("messages.db") as c:
        return c.execute("select content, timestamp, is_from_me, media_type from messages where chat_jid=? "
                         "order by timestamp desc limit ?", (jid, n)).fetchall()


MEDIA = {"image": "фото", "video": "видео", "audio": "голосовое", "document": "документ", "sticker": "стикер"}


def _read(c) -> str:
    rows = _rows(c[0], 12)
    if not rows:
        return f"С {c[1]} переписки нет."
    inc = []
    for t, ts, mine, media in rows:                        # everything he wrote after my last message
        if mine:
            if inc:
                break
            continue
        inc.append((t or MEDIA.get(media, "вложение"), str(ts)))
        if len(inc) == 3:
            break
    if not inc:
        return f"{c[1]} давно не писал."
    answered = " Ты уже ответил." if rows[0][2] else ""
    return FULL + f"{c[1]}, {_when(inc[0][1])}: " + ". ".join(t.strip(" .")[:160] for t, _ in reversed(inc)) + "." + answered


def _waiting(days: float) -> list[tuple[str, str, float]]:
    """[(name, last text, hours)] of personal chats where the last word is not mine."""
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - days * 86400))
    nm = wa.names()
    with wa._db("messages.db") as c:
        rows = c.execute("select chat_jid, content, timestamp, is_from_me, media_type, max(timestamp) from messages "
                         "where timestamp > ? group by chat_jid order by timestamp desc", (since,)).fetchall()
    out = []
    for j, t, ts, mine, media, _ in rows:
        if mine or "@g.us" in j or "status@" in j or "@newsletter" in j or "@broadcast" in j:
            continue
        h = (time.time() - time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S"))) / 3600
        out.append((nm.get(j, "номер без имени"), t or MEDIA.get(media, "вложение"), h))
    return out


def _ago(h: float) -> str:
    return f"{max(1, round(h * 60))} мин" if h < 1 else f"{round(h)} ч" if h < 24 else f"{round(h / 24)} дн"


def _make(text: str):
    def make(c) -> str:
        if not text.strip():
            EXPECT.update(t=time.time(), c=c)
            return f"Что написать {c[1]}?"
        LASTTO.update(t=time.time(), c=c)
        msg = {"draft": text, "jid": c[0], "title": f"WhatsApp · {c[1]}", "hwnd": 0}
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(json.dumps(msg, ensure_ascii=False).encode("utf-8"),
                                                                ("127.0.0.1", 47811))
        return FULL + f"Черновик для {c[1]}: {text.rstrip('.')}. Отправить?"
    make.empty = not text.strip()
    make.text = text.strip()
    return make


def wants_text(t: str) -> bool:
    """«Напиши контакту Озюм» … «Салам» while I am still asking which contact: that is the message."""
    return (getattr(PENDING["then"], "empty", False) and time.time() - PENDING["t"] < 8
            and bool(re.search(r"\w{2,}", t)) and not BARE.match(t) and not is_choice(t))


def take_text(t: str) -> str:
    PENDING.update(t=time.time(), then=_make(t.strip()))
    if len(PENDING["cands"]) == 1:
        return FULL + f"Текст: {t.strip(' .')}. Для {PENDING['cands'][0][1]}, правильно?"
    return FULL + f"Текст: {t.strip(' .')}. Кому: " + ", ".join(f"{i}) {n}" for i, (_, n, _p) in enumerate(PENDING["cands"][:4], 1)) + "?"


def expecting() -> bool:
    """He was asked «Что написать …?»: the next phrase is the message."""
    return EXPECT["c"] is not None and time.time() - EXPECT["t"] < 35


def finish(text: str) -> str:
    if BARE.match(text):                                   # «…напиши» is not a message: never draft a command word
        EXPECT["t"] = time.time()
        return f"Не расслышал текст. Что написать {EXPECT['c'][1]}?"
    c, EXPECT["c"] = EXPECT["c"], None
    w = wa._norm(text).split()
    if len(w) == 1 and c[1].lower() != text.strip(" .!?").lower():   # «Что написать Ali Shop?» … «Özüm»: the person was wrong
        hits, sure = contacts.by_name(w[0])
        if sure and hits and not re.fullmatch(r"салам\w*|привет\w*|salam\w*|да|нет", w[0]):
            return draft(text, "", strict=True)
    return _make(re.sub(r"^\W*(?:напиши|что)\s+", "", text, flags=re.I).strip())(c)


def draft(name: str, text: str, strict: bool = False) -> str | None:
    """Prepare a message. None = no such contact (the caller may try the screen)."""
    then, asked, got, alls = _make(text), None, [], []
    for nm in [name] + _alt_names(name):                   # the other recogniser may have heard the name better
        try:
            c = pick(nm)
            if c and c[0] not in [g[0] for g in got]:
                got.append(c)
            bent = _aliases().get("~" + _key(wa._norm(nm)))
            if bent and bent[0] != (c or [""])[0]:
                alls.append(tuple(bent))
        except Ambiguous as e:
            alls.append(e)
            if asked is None or e.sure and not asked.sure:
                asked = e
    amb = [e for e in alls if isinstance(e, Ambiguous)]
    if not got and asked and not asked.sure and len(amb) > 1:    # both hearings are bent: offer the guesses of both
        mix = [c for pair in itertools.zip_longest(*(e.cands for e in amb)) for c in pair if c]
        both = [c for c in mix if all(c in e.cands for e in amb)]
        asked = Ambiguous(asked.key, list(dict.fromkeys(both + mix))[:4], False)
        asked.keys = list(dict.fromkeys(e.key for e in amb))
    if len(got) > 1:                                       # «Zoom» / «Озюм», and he already said Zoom means Özüm
        got = [g for g in got if any(isinstance(b, tuple) and b[0] == g[0] for b in alls)][:1] or got
    bent = next((b for b in alls if isinstance(b, tuple)), None)
    if len(got) == 1 and bent and bent[0] != got[0][0]:    # only «Zoom» was heard, but that once meant Özüm: ask
        got.append(bent)
    if len(got) == 1:
        return then(got[0])
    if got:                                                # «Zoom» or «Зум» (Özüm)? two people: never guess
        ph = {p["jid"]: p["phone"] for p in contacts.people()}
        asked = Ambiguous(_key(wa._norm(name)), [(j, n, ph.get(j, "")) for j, n in got], False)
    if asked:
        return _ask(asked, then)
    return f"Не нашёл контакт «{name}». Назови имя ещё раз или последние 4 цифры номера." if strict else None


def _alt_names(name: str) -> list[str]:
    import hearing
    if time.time() - hearing.RAW["t"] > 6:
        return []
    m = re.search(r"(?:напиши|отправь|скажи|ответь)\b.*", hearing.RAW["text"], re.I)
    w = split_write(m.group(0)) if m else None
    if w is None and m:
        x = re.match(r"\w+\s+([\w-]+)", m.group(0))
        w = (x.group(1), "") if x else None
    return [w[0]] if w and wa._norm(w[0]) != wa._norm(name) else []


KW = r"(?:(?:(?:в|во|на)\s+)?(?:whats?\s?app|ватсап\w*|вацап\w*|вотсап\w*)|контакт\w*|человеку|абоненту|(?:на\s+)?номер\w*|сообщение|на|по)"


def split_write(q: str) -> tuple[str, str] | None:
    """«напиши контакту Зум салам» → (Зум, салам); «напиши 45 67, что еду» → (4567, еду); «напиши Лейле» → (Лейле, '')."""
    m = re.match(rf"^\W*(?:напиши|отправь|скажи|ответь)\W+(?P<kw>(?:{KW}\W+)*)(?P<r>.+)$", q.strip(), re.I)
    if not m:
        return None
    r = re.sub(r"\s+(?:в|во)\s+(?:ватсап\w*|whatsapp|вацап\w*)\b", "", m.group("r"), flags=re.I).strip(" .!")
    kw = bool(re.search(r"контакт|человек|абонент|номер", m.group("kw"), re.I))
    tidy = lambda x: re.sub(r"^(?:[\s.,:;—-]+|(?:что|текст)\s+)+", "", x, flags=re.I).strip()
    n = re.match(rf"^(?:(?:(?:с\s+)?последн\w+|цифр\w*|четыре\s+цифр\w*)\s+)*(?P<d>(?:{contacts.NUM}(?![а-яё])[\s,-]*)+)", r, re.I)
    if n:
        d = contacts.digits(n.group("d"))
        if len(d) >= 4 and (kw or contacts.by_number(d)):
            return d, tidy(r[n.end():])
    words = r.split()
    if not words or not (kw or words[0][:1].isupper()):
        return None
    x = re.match(r"^(?P<n>[^,:]{2,40}?)\s*(?:[,:]|\s+что\s)\s*(?P<m>.+)$", r, re.I)
    if x and (kw or _known(x.group("n"))):
        return x.group("n"), tidy(x.group("m"))
    for k in (3, 2, 1):
        if len(words) >= k and _known(" ".join(words[:k]), words[k - 1] if k > 1 else ""):
            return " ".join(words[:k]), tidy(" ".join(words[k:]))
    return (words[0], tidy(" ".join(words[1:]))) if kw else None


def _known(name: str, tail: str = "") -> bool:
    q = wa._norm(name)
    if q in personal.get("whatsapp_aliases", {}) or _key(q) in _aliases():
        return True
    hit, sure = contacts.by_name(name)
    if tail and hit and not any(contacts._sound(wa._norm(tail), x) >= 0.7 for x in wa._norm(hit[0][1]).split()[1:]):
        return False                                       # «Лейле я …»: «я» is the message, not her surname
    return bool(hit) and sure


NAME = r"(?P<n>[\w-]{2,}(?:\s+[\w-]{2,})?)"
_IN = r"(?:\s+(?:в|на)\s+(?:ватсап\w*|whatsapp|вацап\w*))?"


def parse(t: str, q: str = ""):
    """lower-case phrase (and as it was heard) → (what, name[, message]) or None."""
    if is_choice(t):
        return "choice", t
    w = split_write(q or t) if wa.available() else None    # bridge off: the old way, through the screen
    if w:
        return "write", w[0], __import__("nlu").about_him(w[1])
    if LASTTO["c"] and time.time() - LASTTO["t"] < 180:
        m = re.match(r"^\W*(?:отправь|напиши)\W+(?:(?:ему|ей)\W+)?(?:сообщение|текст)\W+(?:что\s+)?(?P<m>.+)$", q or t, re.I)
        if m:
            return "again", "", m.group("m").strip(" .")
    m = re.match(r"^\W*контакту\W+(?P<n>[\w-]{2,}(?:\s+[\w-]+)?)\W*$", q or t, re.I)
    if m:
        return "write", m.group("n"), ""
    if re.fullmatch(r"(?:сколько\s+(?:у\s+меня\s+)?контактов(?:\s+ты\s+знаешь)?|обнови\s+контакты|прочитай\s+(?:все\s+)?контакты)", t):
        return "sync", ""
    m = re.fullmatch(rf"(?:чей\s+(?:это\s+)?номер|кто\s+(?:это\s+)?(?:с\s+номером|номер)|чьи\s+(?:это\s+)?цифры)\s+(?P<n>(?:{contacts.NUM}[\s-]*)+)", t)
    if m:
        return "who", contacts.digits(m.group("n"))
    m = re.fullmatch(r"(?:какой|скажи)\s+(?:номер|телефон)\s+(?:у\s+)?(?P<n>\D{3,40})", t)
    if m:
        return "number", m.group("n")
    t = re.sub(r"^(?:посмотри|проверь|глянь),?\s+(?=кто|что)", "", t)
    if re.fullmatch(rf"(?:кому\s+я\s+(?:ещё\s+|еще\s+)?не\s+ответил\w*|кто\s+(?:ждёт|ждет)\s+(?:моего\s+)?ответа|кто\s+без\s+ответа){_IN}", t):
        return "waiting", ""
    if re.fullmatch(rf"(?:кто\s+(?:мне\s+)?(?:на)?писал(?:\s+мне)?(?:{_IN}|\s+(?:whatsapp|ватсап))|(?:какие|есть|что\s+за|прочитай|покажи)?\s*(?:ли\s+)?новые\s+сообщения\s+(?:в|на)\s+(?:ватсап\w*|whatsapp|вацап\w*)|что\s+(?:нового\s+)?(?:в|на)\s+(?:ватсап\w*|whatsapp|вацап\w*))", t):
        return "new", ""
    m = (re.fullmatch(rf"что\s+(?:мне\s+)?(?:на)?писал[аи]?\s+(?:мне\s+)?{NAME}{_IN}", t)
         or re.fullmatch(rf"(?:прочитай|покажи|проверь)\s+(?:(?:последн\w+|нов\w+)\s+)?сообщени[ея]\s+от\s+{NAME}{_IN}", t)
         or re.fullmatch(rf"{NAME}\s+(?:мне\s+)?(?:что-?(?:то|нибудь)\s+)?(?:писал|написал)[аи]?{_IN}", t))
    if m and not re.fullmatch(r"(?:кто|что|я|он|она|ты|почте|гпт|клод)(?:\s.*)?", m.group("n")):
        return "read", m.group("n")
    m = re.fullmatch(rf"(?:это\s+)?(?:не\s+тот|другой|не\s+та|другая)\s+{NAME}", t)
    if m and _key(wa._norm(m.group("n"))) in _aliases():
        return "other", m.group("n")
    return None


def _number(c) -> str:
    p = next((p for p in contacts.people() if p["jid"] == c[0]), None)
    if not p or not p["phone"]:
        return f"У {c[1]} номер скрыт."
    d = p["phone"]
    if d.startswith("994") and len(d) == 12:
        d = f"0{d[3:5]} {d[5:8]} {d[8:10]} {d[10:]}"
    return f"{c[1]}: {d}"


def run(what: str, name: str, msg: str = "") -> str | None:
    if what == "sync":
        return f"Знаю {contacts.sync()} контактов."
    if what == "who":
        p = contacts.by_number(name)
        return ("Это " + ", ".join(x["names"][0] for x in p[:4]) + ".") if p else f"Контакта с номером на {name} нет."
    if what == "number":
        try:
            c = pick(name)
        except Ambiguous as e:
            return _ask(e, _number)
        return _number(c) if c else None
    if what == "choice":
        return answer_choice(name)
    if not wa.available():
        return None                                        # Claude reads it from the screen
    if what == "again":
        return _make(msg)(LASTTO["c"])
    if what == "write":
        return draft(name, msg, strict=True)
    if what == "read":
        try:
            c = pick(name)
        except Ambiguous as e:
            return _ask(e, _read)
        return _read(c) if c else None
    if what == "other":
        d = _aliases()
        d.pop(_key(wa._norm(name)), None)
        _save(d)
        try:
            c = pick(name)
            return f"Больше никого с таким именем не нашёл, только {c[1]}." if c else None
        except Ambiguous as e:
            return _ask(e, lambda c: f"Запомнил: {c[1]}. Повтори команду.")
    w = _waiting(1 if what == "new" else 3)
    if what == "new":
        if not w:
            return "Новых личных сообщений за сутки нет."
        return FULL + f"Написали {len(w)}: " + ". ".join(f"{n}, {_ago(h)} назад: {t.strip(' .')[:80]}" for n, t, h in w[:4]) + "."
    w = [x for x in w if x[2] > 0.5]
    if not w:
        return "Все получили ответ."
    more = f" и ещё {len(w) - 6}" if len(w) > 6 else ""
    return FULL + f"Без ответа {len(w)}: " + ", ".join(f"{n} ({_ago(h)})" for n, _, h in w[:6]) + more + "."
