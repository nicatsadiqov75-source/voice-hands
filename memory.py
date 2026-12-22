"""Memory that survives restarts, and learning from use.

- dialog.jsonl : every exchange (owner's phrase → answer). The last ones go into Claude's
                 system prompt at start, so he remembers yesterday's talk.
- learned.md   : facts Claude saved with remember() (also put into the prompt).
- macros.json  : learned commands «phrase → one action». A phrase that Claude solved twice the
                 same simple way becomes local (instant, no Claude). The owner can also teach one
                 («когда я говорю X — делай Y»). A complaint right after a macro ran forgets it.
"""
import builtins
import json
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DIALOG = os.path.join(HERE, "dialog.jsonl")
MACROS = os.path.join(HERE, "macros.json")
CANDS = os.path.join(HERE, "macro_candidates.json")
LEARNED = os.path.join(HERE, "learned.md")
_lock = threading.Lock()
_turn = {"id": 0, "q": ""}
LAST_MACRO = {"phrase": "", "t": 0.0}

WAKE = re.compile(r"^\W*(?:клод\w*|брат\w*|claude|qardaş|klod)\W*", re.I)
COMPLAINT = re.compile(r"\b(?:не\s+то|не\s+так|не\s+туда|неправильно|не\s+сработал\w*|ошиб\w*|не\s+это)\b", re.I)


def norm(text: str) -> str:
    t = WAKE.sub("", text.strip().lower())
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _jload(path, default):
    try:
        with builtins.open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _jsave(path, data):
    tmp = path + ".tmp"
    with builtins.open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    __import__('safefile').swap(tmp, path)


# ------------------------------------------------------------------ dialog
def heard(text: str) -> None:
    _turn["id"] = int(time.time() * 1000)
    _turn["q"] = text


def answered(text: str) -> None:
    if os.environ.get("VH_DRY") == "1" or not _turn["q"] or not text or text.startswith(("Думаю", "Сбой")):
        return
    try:
        import telemetry
        q = telemetry.redact(_turn["q"])
    except Exception:
        q = _turn["q"]
    a = re.sub(r"\s*·\s*[\d.,]+\s*с$", "", text.strip())
    with _lock, builtins.open(DIALOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": _turn["id"], "t": time.strftime("%d.%m %H:%M"), "q": q, "a": a[:400]},
                           ensure_ascii=False) + "\n")


def recent(n: int = 25, chars: int = 3000) -> str:
    try:
        with builtins.open(DIALOG, encoding="utf-8") as f:
            lines = f.readlines()[-400:]
    except OSError:
        return ""
    turns = {}
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        turns[r["id"]] = r                                   # the last answer of each turn wins
    out = []
    for r in list(turns.values())[-n:]:
        out.append(f"[{r['t']}] Владелец: {r['q']} → Ты: {r['a'][:200]}")
    text = "\n".join(out)
    return text[-chars:]


def build_prompt() -> str:
    """prompt.md + what you know about the owner + the last talks → prompt_live.md (path)."""
    import personal
    base = builtins.open(os.path.join(HERE, "prompt.md"), encoding="utf-8").read()
    base = base.replace("{OWNER}", personal.get("owner", "владелец")).replace("{PROFILES_NOTE}", personal.get("profiles_note", ""))
    parts = [base]
    extra = "\n".join(x for x in (personal.get("owner_note", ""), personal.get("prompt", "")) if x)
    if extra:
        parts.append("\n\n# О владельце (personal.json)\n" + extra)
    if os.path.exists(LEARNED):
        facts = builtins.open(LEARNED, encoding="utf-8").read().strip()
        if facts:
            parts.append("\n\n# Что ты уже знаешь о владельце (сохранено раньше)\n" + facts[-4000:])
    macros = _jload(MACROS, {})
    if macros:
        parts.append("\n\n# Выученные команды (выполняются сами, без тебя)\n" +
                     "\n".join(f"- «{p}» → {m['call']}" for p, m in list(macros.items())[-40:]))
    r = recent()
    if r:
        parts.append("\n\n# Последние разговоры (из прошлых запусков — помни их, опирайся на них)\n" + r)
    path = os.path.join(HERE, "prompt_live.md")
    with builtins.open(path, "w", encoding="utf-8") as f:
        f.write("".join(parts))
    return path


# ------------------------------------------------------------------ macros
SAFE = {"go", "chrome", "play", "open", "focus", "do"}


def _simple(name: str, inp: dict) -> dict | None:
    """A call that will do the same thing next time (no screen numbers, no typed text)."""
    if name not in SAFE:
        return None
    if name == "do":
        steps = inp.get("steps") or []
        if not steps or len(steps) > 6 or any(re.match(r"(?:type|click:#|write)", str(s), re.I) for s in steps):
            return None
    return {"name": name, "input": inp}


def observe(phrase: str, calls: list, ok: bool) -> str | None:
    """After Claude finished: learn «phrase → call» when it was solved the same simple way twice."""
    p = norm(phrase)
    if not ok or not p or len(p.split()) > 8 or len(calls) != 1:
        return None
    c = _simple(*calls[0])
    if c is None:
        return None
    key = json.dumps(c, ensure_ascii=False, sort_keys=True)
    with _lock:
        cands = _jload(CANDS, {})
        e = cands.get(p)
        if e and e.get("key") == key:
            e["n"] += 1
        else:
            e = {"key": key, "n": 1}
        cands[p] = e
        if e["n"] >= 2:
            macros = _jload(MACROS, {})
            macros[p] = {"call": c, "t": time.strftime("%d.%m.%Y"), "how": "auto"}
            _jsave(MACROS, macros)
            cands.pop(p, None)
            _jsave(CANDS, cands)
            return p
        _jsave(CANDS, cands)
    return None


def teach(phrase: str, call: dict) -> None:
    with _lock:
        macros = _jload(MACROS, {})
        macros[norm(phrase)] = {"call": call, "t": time.strftime("%d.%m.%Y"), "how": "taught"}
        _jsave(MACROS, macros)


def forget(phrase: str) -> bool:
    p = norm(phrase)
    with _lock:
        macros = _jload(MACROS, {})
        hit = next((k for k in macros if k == p or p in k or k in p), None)
        if hit is None:
            return False
        macros.pop(hit)
        _jsave(MACROS, macros)
    return True


def match(text: str) -> dict | None:
    p = norm(text)
    if not p:
        return None
    m = _jload(MACROS, {}).get(p)
    return m["call"] if m else None


def run_macro(text: str) -> str | None:
    """Run a learned command. Returns the report, or None if there is none."""
    call = match(text)
    if call is None:
        return None
    import hands
    fn = getattr(hands, call["name"], None)
    if fn is None:
        return None
    LAST_MACRO.update(phrase=norm(text), t=time.time())
    r = fn(**call["input"])
    return str(r)[:200] if r else "Готово."


def complaint(text: str) -> str | None:
    """«Не то!» right after a learned command: forget it."""
    if LAST_MACRO["phrase"] and time.time() - LAST_MACRO["t"] < 40 and COMPLAINT.search(text):
        p = LAST_MACRO["phrase"]
        LAST_MACRO["phrase"] = ""
        forget(p)
        return f"Понял, забыл, что «{p}» значит это. В следующий раз спрошу Claude."
    return None
