"""Fast local skills: common commands done directly through UI Automation,
without asking Claude (1-3 s instead of 10-16 s). Each returns a short report,
or None when the command is not theirs or something went wrong (then Claude
takes over)."""
import ctypes
from builtins import open as builtins_open
import re
import time

import uiautomation as auto

import hands

WA_URL = "https://web.whatsapp.com"


def _stem(name: str) -> str:
    """«любимой» -> «любим»: Russian case endings must not break the search."""
    name = name.strip(" .,!?«»\"'")
    words = name.split()
    out = []
    for w in words:
        out.append(w[:max(3, len(w) - 2)] if len(w) > 4 and re.search(r"[а-яё]", w, re.I) else w)
    return " ".join(out)


def _titles():
    """All top-level window titles via plain Win32 (instant, unlike UIA)."""
    import ctypes
    u = ctypes.windll.user32
    out = []
    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(h, _):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                b = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, b, n + 1)
                out.append((h, b.value))
        return True
    u.EnumWindows(cb, 0)
    return out


def _wa_window():
    for h, title in _titles():
        if title.endswith("- Google Chrome") and "WhatsApp" in title:
            return auto.ControlFromHandle(h)
    # WhatsApp is open in a background tab: switch to it (cached tab strips, prefers «(32) WhatsApp»)
    import catalog
    w = catalog._chrome_tab(["WhatsApp"])
    if w is not None:
        time.sleep(0.3)
        return w
    return None


def _wa_front():
    """WhatsApp Web in Chrome, in front, page loaded. Returns its document."""
    w = _wa_window()
    if w is None:
        hands._chrome_open(WA_URL)
        end = time.time() + 12
        while time.time() < end and _wa_window() is None:
            time.sleep(0.3)
        w = _wa_window()
        if w is None:
            return None
    try:
        w.SetActive(waitTime=0.05); w.SetFocus()
    except Exception:
        pass
    end = time.time() + 15                         # wait until the chat list is there
    while time.time() < end:
        box = _search_box(w)
        if box is not None:
            return w, box
        time.sleep(0.3)
    return None


def find_all(w, *types):
    """Native UIA FindAll by control type: ~0.05 s instead of a 0.65 s Python tree walk."""
    from uiautomation.uiautomation import _AutomationClient
    ia = _AutomationClient.instance().IUIAutomation
    conds = [ia.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, getattr(auto.ControlType, t)) for t in types]
    cond = conds[0]
    for c in conds[1:]:
        cond = ia.CreateOrCondition(cond, c)
    try:
        arr = w.Element.FindAll(4, cond)                  # TreeScope_Descendants
    except Exception:
        return []
    return [auto.Control.CreateControlFromElement(arr.GetElement(i)) for i in range(arr.Length)]


def wait_until(pred, timeout: float = 2.0, interval: float = 0.05):
    """Poll pred() until it returns something truthy; None on timeout (never act blindly)."""
    import abort
    t0 = time.time()
    end = t0 + timeout
    while True:
        if abort.since(t0):
            return None
        try:
            r = pred()
        except Exception:
            r = None
        if r:
            return r
        if time.time() > end:
            return None
        time.sleep(interval)


def _search_box(w):
    """Chat search field: named by its placeholder while empty, nameless once typed in."""
    for c in find_all(w, "EditControl"):
        n = c.Name or ""
        if n in ("Поиск или новый чат", "Search or start a new chat") or "html-input" in (c.ClassName or ""):
            return c
    return None


def _message_box(w):
    for c in find_all(w, "EditControl"):
        n = (c.Name or "").lower()
        if n.startswith("введите сообщение") or n.startswith("type a message"):
            return c
    return None


def _chat_name(w) -> str:
    mb = _message_box(w)
    return re.sub(r'^.*?"(.*)"\s*$', r"\1", mb.Name or "") if mb else ""


_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщыэюя",
               ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s",
                "t", "u", "f", "x", "ts", "ch", "sh", "sh", "i", "e", "yu", "ya"]))


def _latin(name: str) -> str:
    """«Тураль» -> «tural» (Azerbaijani-style contacts are often saved in Latin)."""
    out = "".join(_TR.get(ch, "" if ch in "ьъ" else ch) for ch in name.lower())
    return out


def _search_chat(w, box, query: str) -> str | None:
    """Type the name, wait for a matching result (not a fixed pause), open it, wait until
    the chat header really is that chat. Returns the opened chat name or None."""
    q = query.lower()[:4]
    hands._point(box, "поиск")
    box.Click(simulateMove=False, waitTime=0.02)
    auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.01)
    auto.SetClipboardText(query)
    auto.SendKeys("{Ctrl}v", waitTime=0.01)
    hit = wait_until(lambda: any(q in (c.Name or "").lower() for c in find_all(w, "ListItemControl", "DataItemControl")), 1.5)
    if not hit:
        return None                                   # no such contact: don't open a random chat
    import abort
    if abort.since(time.time() - 3):            # «стоп» while searching: don't open anything
        return None
    auto.SendKeys("{Enter}", waitTime=0.01)
    return wait_until(lambda: (lambda n: n if q in n.lower() else None)(_chat_name(w)), 2.0)


def wa_open_chat(name: str):
    with auto.UIAutomationInitializerInThread():
        got = _wa_front()
        if not got:
            return None
        w, box = got
        stem = _stem(name)
        import json, os
        cache_f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wa_names.json")
        try:
            cache = json.load(builtins_open(cache_f, encoding="utf-8"))
        except Exception:
            cache = {}
        tries = [cache[stem.lower()]] if stem.lower() in cache else []
        tries.append(stem)
        lat = _latin(stem)
        if lat != stem.lower() and re.search(r"[а-яё]", stem, re.I):
            tries.append(lat[:-1] if len(lat) > 4 and lat.endswith(("y", "i")) else lat)
        for q in tries:
            chat = _search_chat(w, box, q)
            if chat and q.lower()[:4] in chat.lower():
                if q != stem:                       # remember «тураль» -> «tura» for next time (one search)
                    cache[stem.lower()] = q
                    try:
                        json.dump(cache, builtins_open(cache_f, "w", encoding="utf-8"), ensure_ascii=False)
                    except Exception:
                        pass
                return f"Открыл чат «{chat}»"
            got = _wa_front()
            if not got:
                return None
            w, box = got
        try:                                        # leave no half-typed search behind
            b = _search_box(w)
            if b is not None:
                b.Click(simulateMove=False, waitTime=0.02)
                auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.05)   # no Esc: it would close the open chat
        except Exception:
            pass
        return None                                 # not found: caller says so honestly


def wa_send(text: str, name: str = "", send: bool = False):
    with auto.UIAutomationInitializerInThread():
        if name:
            if not wa_open_chat(name):
                return None
        got = _wa_front()
        if not got:
            return None
        w, _ = got
        mb = _message_box(w)
        if mb is None:
            return None
        hands._point(mb, "сообщение")
        mb.Click(simulateMove=False, waitTime=0.05)
        auto.SendKeys("{Ctrl}a", waitTime=0.05)       # replace any half-typed draft
        auto.SetClipboardText(text)
        auto.SendKeys("{Ctrl}v", waitTime=0.2)
        if send:
            auto.SendKeys("{Enter}", waitTime=0.3)
            return f"Отправил{(' ' + name) if name else ''}: «{text}»"
        hands.hold_draft(text)
        return f"Написал{(' ' + name) if name else ''}: «{text}» — отправить?"


# ---- phrase -> skill ----
_CHAT = r"(?:чат\w*|чек|чад|чатик|переписк\w*|диалог)"
_WA = r"(?:\s+(?:в|во)\s+(?:ватсап\w*|вацап\w*|whatsapp|ватсапп\w*))?"
_NAME = r"[«\"']?(?P<name>[^:«»\"']{2,40}?)[»\"']?"


_OPEN = r"(?:открой|открыть|зайди\s+в|перейди\s+в|перейди\s+на|запусти|покажи|включи)"
_ITEM = r"(?:чат|проект|диалог|переписк\w*|папк\w*|задач\w*)"


def _is_wa(app: str) -> bool:
    import catalog
    r = catalog.resolve(app)
    return bool(r and r[0] == "site" and "whatsapp" in r[1])


def _app_ok(app: str) -> bool:
    import catalog
    return catalog.resolve(app) is not None


def run_apps(t: str):
    import catalog
    # «открой гпт и напиши ей: привет» / «в кодексе напиши: …» / «напиши в гпт: …»
    m = (re.match(rf"^{_OPEN}\s+(?P<app>.+?)\s+и\s+(?:напиши|спроси|отправь)\s*(?:ей|ему|им|там|туда)?\s*[:,]?\s*(?:что\s+)?(?P<msg>.+)$", t, re.I)
         or re.match(r"^(?:в|во)\s+(?P<app>.+?)\s+(?:напиши|спроси|отправь)\s*[:,]?\s*(?P<msg>.+)$", t, re.I)
         or re.match(r"^(?:напиши|спроси|отправь)\s+(?:в|во)\s+(?P<app>\S+(?:\s\S+)?)\s*[:,]\s*(?P<msg>.+)$", t, re.I))
    if m and _app_ok(m.group("app")):
        if _is_wa(m.group("app")):
            return wa_send(m.group("msg").strip())
        return catalog.write_in(m.group("app"), m.group("msg").strip().strip("«»\""))
    # «в кодексе открой чат 3D Баку» / «открой чат 3D Баку в кодексе» / «открой кодекс и найди чат X»
    m = (re.match(rf"^(?:в|во)\s+(?P<app>.+?)\s+(?:{_OPEN}|найди)\s+(?:{_ITEM}\s+)?(?P<item>.+)$", t, re.I)
         or re.match(rf"^(?:{_OPEN}|найди)\s+{_ITEM}\s+(?P<item>.+?)\s+(?:в|во)\s+(?P<app>[^\s]+(?:\s[^\s]+)?)$", t, re.I)
         or re.match(rf"^{_OPEN}\s+(?P<app>.+?)\s+и\s+(?:{_OPEN}|найди|выбери)\s+(?:{_ITEM}\s+)?(?P<item>.+)$", t, re.I))
    if m and _app_ok(m.group("app")):
        if _is_wa(m.group("app")):
            return wa_open_chat(re.sub(r"^(?:с|со)\s+", "", m.group("item")))
        return catalog.open_item(m.group("app"), m.group("item"))
    # «открой X» — anything known: already-open tab/window first
    m = re.match(rf"^{_OPEN}\s+(?P<what>.+)$", t, re.I)
    if m and not re.match(rf"^{_ITEM}\s+(?:с|со)\s", m.group("what"), re.I):
        got = catalog.goto(m.group("what"))
        if got:
            return got[0]
    return None


def _wa_chat_in_front() -> bool:
    """WhatsApp chat is in front AND the owner did not just go somewhere else
    (a closing popup can hand the focus back to WhatsApp by itself)."""
    import catalog
    t_go, title = getattr(catalog, "LAST_GOTO", (0.0, ""))
    if time.time() - t_go < 300 and title and "whatsapp" not in title.lower():
        return False
    h = ctypes.windll.user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(300)
    ctypes.windll.user32.GetWindowTextW(h, buf, 300)
    if "WhatsApp" not in buf.value:
        return False
    with auto.UIAutomationInitializerInThread():
        return _message_box(auto.ControlFromHandle(h)) is not None


def run(text: str):
    t = text.strip().rstrip(".!")
    t = re.sub(r"^(?:ну|так|вот|значит|давай|слушай|пожалуйста)[\s,]+", "", t, flags=re.I)
    if re.match(r"^(?:в|во)\s|^(?:напиши|спроси)\s+(?:в|во)\s|^\S+\s+\S+.*\s+и\s+(?:напиши|спроси|открой|найди)", t, re.I):
        r = run_apps(t)
        if r:
            return r
    # «напиши Любимой: я тебя люблю» / «напиши контакту Любимая что я тебя люблю»
    if _wa_chat_in_front():
        # a chat is open in front: «напиши Джанам, где ты?» is text for THIS chat;
        # another contact needs «напиши Тураль: …» or «напиши Тураль что …»
        c = re.match(r"^(?:напиши|набери|ответь)\s+(?![^:]{2,40}?\s*(?::|\s+что\s))(?!в\s|во\s)[«\"]?(?P<msg>.+?)[»\"]?$", t, re.I)
        if c:
            return wa_send(re.sub(r"^(?:тут|сюда|здесь)\b[\s:,.]*", "", c.group("msg").strip(), flags=re.I))
    m = re.match(rf"^(?:напиши|отправь|скажи)\s+(?:контакту\s+|сообщение\s+)?{_NAME}{_WA}\s*(?::|,|\s+что\s+|\s+текст\s+)\s*[«\"]?(?P<msg>.+?)[»\"]?$", t, re.I)
    if m and m.group("name").lower() not in ("ей", "ему", "им", "сюда", "туда", "тут", "здесь") and not re.match(r"^(?:в|во)\s", m.group("name"), re.I):
        return wa_send(m.group("msg").strip(), m.group("name").strip())
    # «напиши ей: …» — current chat
    m = re.match(r"^(?:напиши|отправь|ответь)\s+(?:ей|ему|им|сюда|тут|здесь)?\s*[:,]?\s*(?:что\s+)?[«\"]?(?P<msg>.+?)[»\"]?$", t, re.I)
    if m and _wa_chat_in_front() and re.match(r"^(?:напиши|отправь|ответь)\s+(?:ей|ему|им|сюда|тут|здесь)\b", t, re.I):
        return wa_send(m.group("msg").strip())
    # «открой чат/переписку с Любимой»
    m = re.match(rf"^(?:открой|найди|зайди\s+в)\s+{_CHAT}\s+(?:(?:с|со)\s+)?(?:контактом\s+)?{_NAME}{_WA}$", t, re.I)
    if m and not re.search(r"\s(?:в|во)\s", m.group("name")):
        return wa_open_chat(m.group("name").strip())
    return run_apps(t)
