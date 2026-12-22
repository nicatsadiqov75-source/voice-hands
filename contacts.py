"""All WhatsApp contacts, read as soon as the bridge connects: names, numbers, who he writes with.

find("эльнаре") / find("4567") / find("номер 45 67") → people, best first. Kept in contacts.json (this PC only),
so names are known even while the bridge is off. Rebuilt on every connection and every 10 minutes.
"""
import json
import os
import re
import threading
import time

import azlang
import wa

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "contacts.json")
_c = {"t": 0.0, "people": []}                              # [{jid, names, phone, last, book}]
_lock = threading.Lock()


def sync() -> int:
    """Read every contact of the address book and everyone he has a personal chat with."""
    with wa._db("messages.db") as c:
        last = {j: str(t) for j, t in c.execute("select chat_jid, max(timestamp) from messages group by chat_jid")}
        chats = dict(c.execute("select jid, name from chats"))
    with wa._db("whatsapp.db") as c:
        lids = dict(c.execute("select pn, lid from whatsmeow_lid_map"))
        rows = c.execute("select their_jid, full_name, first_name, push_name, business_name from whatsmeow_contacts").fetchall()
    pns = {v: k for k, v in lids.items()}
    ppl: dict = {}
    for jid, full, first, push, biz in rows:
        user, _, host = jid.partition("@")
        if host not in ("s.whatsapp.net", "lid"):
            continue
        phone = user if host == "s.whatsapp.net" else pns.get(user, "")
        lid = (user if host == "lid" else lids.get(user, "")) + "@lid"
        pn = phone + "@s.whatsapp.net" if phone else ""
        chat = lid if lid in last or lid in chats else pn if pn in last or pn in chats else ""
        if not (full or chat):                             # a stranger from a group
            continue
        p = ppl.setdefault(phone or user, {"jid": "", "names": [], "phone": phone, "last": "", "book": False})
        p["jid"] = chat or p["jid"] or pn or jid
        p["last"] = max(p["last"], last.get(lid, ""), last.get(pn, ""))
        p["book"] = p["book"] or bool(full)
        for n in (full, first, biz, push, chats.get(chat)):
            if n and n not in p["names"]:
                p["names"].insert(0, n) if n == full else p["names"].append(n)
    people = sorted((p for p in ppl.values() if p["names"]), key=lambda p: p["last"], reverse=True)
    with _lock:
        _c.update(t=time.time(), people=people)
    with open(FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(people, f, ensure_ascii=False)
    __import__('safefile').swap(FILE + ".tmp", FILE)
    return len(people)


def people() -> list[dict]:
    if os.environ.get("VH_CONTACTS") and not _c["people"]:
        with open(os.environ["VH_CONTACTS"], encoding="utf-8") as f:
            _c["people"] = json.load(f)
    if not _c["people"]:
        try:
            with open(FILE, encoding="utf-8") as f:
                _c["people"] = json.load(f)
        except Exception:
            if os.path.exists(os.path.join(wa.STORE, "whatsapp.db")):
                sync()
    return _c["people"]


def start(log=print, on_ready=lambda n: None) -> None:
    if os.environ.get("VH_CONTACTS"):
        return
    def loop():
        was = False
        while True:
            try:
                on = wa.available()
                if on and (not was or time.time() - _c["t"] > 600):
                    n = sync()
                    if not was:
                        log(f"contacts: bridge connected, {n} people known")
                        on_ready(n)
                elif was and not on:
                    log("contacts: bridge went off")
                was = on
            except Exception as e:
                log(f"contacts failed: {e!r}")
            time.sleep(10)
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- numbers
_W = {"ноль": 0, "нуль": 0, "один": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
      "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
      "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20,
      "тридцать": 30, "сорок": 40, "пятьдесят": 50, "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90}
NUM = r"(?:\+?\d[\d\-]*|" + "|".join(_W) + r")"


def digits(text: str) -> str:
    """«45 67», «сорок пять шестьдесят семь», «четыре пять шесть семь» → 4567."""
    out, tens = "", None
    for w in re.findall(r"\d+|[а-яё]+", text.lower()):
        if w.isdigit():
            out, tens = out + (str(tens) if tens else "") + w, None
            continue
        n = _W.get(w)
        if n is None:
            continue
        if tens and 0 < n < 10:
            out, tens = out + str(tens + n), None
            continue
        if tens:
            out, tens = out + str(tens), None
        if n >= 20:
            tens = n
        else:
            out += str(n)
    return out + (str(tens) if tens else "")


def by_number(d: str) -> list[dict]:
    d = d[1:] if len(d) >= 9 and d[0] == "0" else d        # 050… = +99450…
    return [p for p in people() if p["phone"].endswith(d)] if len(d) >= 3 else []


# ---------------------------------------------------------------- names
def stem(q: str) -> str:
    return re.sub(r"(?:ой|ей|ом|ем|у|ю|е|и|ы|а|я)$", "", q) if len(q) > 4 else q


def _forms(q: str) -> list[str]:
    """«рашаду» → рашаду, rashadu, …, рашад, rashad (the case ending removed last)."""
    out = []
    for b in (q, stem(q)):
        l = wa._latin(b)
        for v in (b, l, l.replace("q", "g"), l.replace("x", "h")):
            if v and v not in out:
                out.append(v)
    return out


def by_name(query: str) -> tuple[list[tuple[dict, str]], bool]:
    """([(person, the name that matched)], sure). Not sure = only similar in sound: ask before using."""
    q = wa._norm(query)
    if not q:
        return [], True
    ppl = people()
    full = lambda v: (v, v + "a", v + "а")                  # «айсель» → aydin or aysel
    tests = (lambda w, v: w[0] in full(v), lambda w, v: any(x in w for x in full(v)),
             lambda w, v: w[0].startswith(v) and len(v) >= 4)
    if " " not in q:
        for test in tests:
            for v in _forms(q):
                hit = []
                for p in ppl:
                    n = next((n for n in p["names"] if wa._norm(n) and test(wa._norm(n).split(), v)), None)
                    if n:
                        hit.append((p, n))
                if hit:
                    return hit, True
    best = []
    for p in ppl:                                          # by sound: «Зум», «Озю» = Özüm; «Рашад Ворк»
        s, n = max(((max(_sound(q, n), _near(q, n), 0 if " " in q else max((max(_sound(q, w), _near(q, w)) for w in wa._norm(n).split()), default=0) - 0.03), n)
                    for n in p["names"]), default=(0, ""))
        if s >= 0.6:
            best.append((s + (0.12 if p["last"] else 0), p, n))   # he writes to people he already writes to
    best.sort(key=lambda x: (x[0], x[1]["last"]), reverse=True)
    if not best:
        return [], True
    top = best[0][0]
    near = [(p, n) for s, p, n in best if s >= top - 0.06][:4]
    if top >= 0.9 and len(near) == 1 and _sound(q, near[0][1]) >= 0.85:
        return near, True
    return [(p, n) for s, p, n in best if s >= top - 0.13][:4], False      # a guess: show a wider choice


_AZ = str.maketrans({"ə": "e", "ö": "o", "ü": "u", "ı": "i", "y": "i", "ş": "s", "ç": "c", "ğ": "g", "q": "g", "k": "g", "x": "h", "w": "v"})
_VOW = set("aeiou")
_PAIRS = [set(x) for x in ("zs", "dt", "bp", "vf", "gh", "cs")]


def _near(a: str, b: str) -> float:
    """Names the Russian recogniser bends: vowels cost little, so «Эзим», «ЭЗМ», «Эзюл» are all close to Özüm."""
    a, b = (wa._latin(wa._norm(x)).translate(_AZ).replace("iu", "u").replace(" ", "") for x in (a, b))
    if not 3 <= len(a) <= 14 or not b or abs(len(a) - len(b)) > 2:
        return 0.0

    def sub(x, y):
        if x == y:
            return 0.0
        if x in _VOW and y in _VOW:
            return 0.3
        if {x, y} <= set("mnl"):
            return 0.6
        return 0.3 if {x, y} in _PAIRS else 1.0
    gap = lambda x: 0.5 if x in _VOW else 1.0
    row = [0.0]
    for y in b:
        row.append(row[-1] + gap(y))
    for x in a:
        new = [row[0] + gap(x)]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + gap(x), new[-1] + gap(y), row[j - 1] + sub(x, y)))
        row = new
    return 1 - row[-1] / max(len(a), len(b))


def _sound(a: str, b: str) -> float:
    b = wa._norm(b)
    return max(azlang.agree(a, b), azlang.agree(stem(a), b)) if a and b and abs(len(a) - len(b)) <= 4 else 0.0


def _dist(a: str, b: str) -> float:
    """Like _near, for whole names of any length: 1 = the same sound."""
    def sub(x, y):
        if x == y:
            return 0.0
        if x in _VOW and y in _VOW:
            return 0.3
        return 0.3 if {x, y} in _PAIRS else 0.8 if {x, y} <= set("mnl") else 1.0
    gap = lambda x: 0.5 if x in _VOW or x == "h" else 1.0
    row = [0.0]
    for y in b:
        row.append(row[-1] + gap(y))
    for x in a:
        new = [row[0] + gap(x)]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + gap(x), new[-1] + gap(y), row[j - 1] + sub(x, y)))
        row = new
    return 1 - row[-1] / max(len(a), len(b), 1)


def spell(x):                                          # «Севиндж» = Sevinc, «эл эм» = LM
    x = re.sub(r"\bэл\b(?=\s+эм\b)", "l", re.sub(r"\bэм$", "m", wa._norm(x)))
    return re.sub(r"dzh|dj|дж", "c", wa._latin(x.replace("дж", "c")))
def flat(x):
    return re.sub(r"(.)\1", r"\1", spell(x).translate(_AZ).replace("iu", "u").replace("ia", "a").replace(" ", ""))


def like(heard: str, name: str) -> float:
    """0…1: how much the heard words sound like this contact, however the recogniser split them
    («Кам ран иш» = Kamran İş). The whole name counts most; a first name alone is allowed."""
    hs = {flat(heard), flat(" ".join(stem(w) for w in wa._norm(heard).split())), flat(stem(wa._norm(heard)))} - {""}
    ws = wa._norm(name).split()
    if not hs or not ws:
        return 0.0
    full = flat(name)
    best = max(_dist(h, full) for h in hs)
    if len(ws) > 1:
        # the name itself decides; «santexnik», «həkim», «servis» must not make a stranger look familiar
        raw = wa._norm(heard).split()
        first = max(_dist(flat(stem("".join(raw[:k])) if k == len(raw) else "".join(raw[:k])), flat(ws[0])) for k in range(1, len(raw) + 1))
        first = max([first] + [_dist(flat(stem(raw[0])), flat(ws[0]))])
        best = max(min(best, first + 0.02), max(_dist(h, flat(ws[0])) for h in hs) - 0.02)
    return best


def rank(heard: str) -> list[tuple[float, dict, str]]:
    """Everybody by sound, best first: (likeness, person, name)."""
    out = [(max((like(heard, n), n) for n in p["names"]), p) for p in people()]
    return sorted(((s, p, n) for (s, n), p in out), key=lambda x: (x[0], x[1]["last"]), reverse=True)


def who(heard: str) -> tuple[str, list[tuple[dict, str]]]:
    """("sure", [one]) | ("ask", [1…4 people]) | ("none", []): whom he means by these words, judged by sound alone."""
    q = wa._norm(heard)
    if not q:
        return "none", []
    r = rank(q)
    if not r:
        return "none", []
    (top, p, n), rest = r[0], r[1:]
    for x in dict.fromkeys((q, q.replace(" ", ""))):
        hits, sure = by_name(x)
        if sure and len(hits) == 1 and like(q, hits[0][1]) >= 0.8:
            return "sure", hits
    near = [(p, n)] + [(b, m) for s, b, m in rest if s >= top - 0.06][:3]
    if top >= 0.87 and len(near) == 1:
        return "sure", near
    if top >= 0.66:
        return "ask", near if top >= 0.87 else [(p, n)] + [(b, m) for s, b, m in rest if s >= max(0.6, top - 0.1)][:1]
    return "none", []


def maybe_surname(name: str, text: str, person: dict) -> bool:
    """«Камиль | зал сегодня приду»: the word after the name may belong to the name (Kamran Zal): then it is not certain."""
    w = re.findall(r"[^\W\d_]+", text)
    if not w or len(w[0]) < 2:
        return False
    for p in people():
        if p["jid"] == person["jid"]:
            continue
        for n in p["names"]:
            ws = wa._norm(n).split()
            if len(ws) > 1 and any(like(w[0], x) >= 0.85 for x in ws[1:]) and like(name, ws[0]) >= 0.5:
                return True
    return False


def denied(text: str) -> list[str]:
    """The names he rejects: «Именно Эльвин Киа, не Эльнур», «Nərgiz yox, Nərmin xanım», «Sevda xala da yox»."""
    up = r"[A-ZА-ЯЁƏĞİÖŞÜÇ]"
    text = re.split(r"(?<!\w)(?:текст|сообщение|mətn|mesaj)(?!\w)", text)[0]      # a «не …» inside the dictated text rejects nobody
    out = [m.group(1) for m in re.finditer(rf"(?<!\w)(?:[Нн]е|[Нн]и)\s+({up}[\w-]*(?:\s+{up}[\w-]*)?)", text)]
    out += [m.group(1) for m in re.finditer(rf"({up}[\w-]*(?:\s+{up}[\w-]*)?)\s+(?:не\s+(?:подход|нуж|тот|та\b)|исключ)", text)]
    return out + [m.group(1) for m in re.finditer(rf"({up}[\w-]*(?:\s+(?!yox|da\b|də\b)[\w-]+)?)\s+(?:da\s+|də\s+)?yox(?!\w)", text)]


def is_denied(text: str, name: str) -> bool:
    first, second = wa._norm(name).split()[:1], wa._norm(name).split()[1:]
    for w in re.findall(r"(?<!\w)не\s+([а-яё]{3,})", re.split(r"(?<!\w)(?:текст|сообщение)(?!\w)", text)[0]):
        if second and _dist(flat(w), flat(" ".join(second))) >= 0.85:      # «Ферид, но не сантехник»
            return True
    def near(d, f):
        return max(_dist(flat(d), flat(f)), _dist(flat(stem(d)), flat(f)), _dist(flat(stem(d)), flat(re.sub(r"[aeəiıuü]$", "", f) if len(f) > 4 else f)))
    for d in denied(text):
        if len(d.split()) > 1:
            if like(d, name) >= 0.87:
                return True
        elif first:                                        # «не Лейла» rejects Leyla, not Elnur who merely sounds like her
            q, s = wa._norm(d), near(wa._norm(d), first[0])
            if s >= 0.85 and s >= max((near(q, wa._norm(n).split()[0]) for p in people() for n in p["names"][:1] if wa._norm(n)), default=0) - 0.02:
                return True
    return False


def to_somebody(text: str) -> bool:
    """«Айгюн, напиши мне …», «Мурад, напиши Камрану …»: a person is asked to write to somebody else."""
    m = re.match(r"^\W*([A-ZА-ЯЁƏĞİÖŞÜÇ][\w-]+),\s*(?:напиши|скажи|передай|позвони|отправь)\s+(мне|нам|[A-ZА-ЯЁƏĞİÖŞÜÇ][\w-]+)", text)
    if not m or wa._norm(m.group(1)) != stem(wa._norm(m.group(1))) and not re.search(r"[ая]$", m.group(1)):
        return False                                       # «Айгюну, …» is the one to write to
    return who(m.group(1))[0] == "sure" and (m.group(2) in ("мне", "нам") or who(m.group(2))[0] != "none")


def second_name(name: str, text: str) -> bool:
    """«Камрану | Иш буду вечером»: the message starts with the second name of somebody called so."""
    q = wa._norm(name).split()
    if len(q) != 1 or not text.strip():
        return False
    return any(surname_end(text, p) for p in people() for n in p["names"]
               if len(wa._norm(n).split()) > 1 and like(q[0], wa._norm(n).split()[0]) >= 0.85)


def complete(name: str, person: dict) -> bool:
    """«Камрану Зал»: his second name was said already, the words after it are the message."""
    w = name.split()
    return any(surname_end(" ".join(w[i:]), person) >= len(" ".join(w[i:])) for i in range(1, len(w)))


def surname_end(rest: str, person: dict, least: float = 0.82) -> int:
    """How many letters of `rest` are still his second name, however it was split: «кия …», «эл эм …», «баг ча …»."""
    toks = list(re.finditer(r"[\w-]+", rest))[:3]
    best = (0.0, 0)
    for n in person["names"]:
        ws = wa._norm(n).split()
        if len(ws) < 2:
            continue
        tail = flat(" ".join(ws[1:]))
        for k in range(1, len(toks) + 1):
            if re.search(r"[,.:;]", rest[:toks[k - 1].start()]):
                break
            said = wa._norm(rest[toks[0].start():toks[k - 1].end()])
            s = max(_dist(flat(said), tail), _dist(flat(stem(said)), tail))
            if s >= least and s > best[0] + 0.03:
                best = (s, toks[k - 1].end())
    return best[1]
