"""WhatsApp without clicks, through the local whatsapp-bridge (lharries whatsapp-mcp, API on :8080).

Reading uses the bridge's SQLite files read-only; sending goes through POST /api/send and only after the
owner said «отправь» (main.py keeps the draft). When the bridge is not running everything returns None and
the caller falls back to the screen.
Paths come from personal.json "whatsapp_store" (default: ~/tools/whatsapp-mcp/whatsapp-bridge/store).
"""
import json
import os
import re
import sqlite3
import time
import urllib.request

import personal

API = personal.get("whatsapp_api", "http://127.0.0.1:8080")
STORE = personal.get("whatsapp_store") or os.path.join(os.path.expanduser("~"), "tools", "whatsapp-mcp",
                                                       "whatsapp-bridge", "store")
_up = {"t": 0.0, "ok": False}


def available() -> bool:
    """Bridge running? Cached for 20 s."""
    if os.environ.get("VH_CONTACTS"):                     # tests: invented people, no bridge
        return True
    if time.time() - _up["t"] < 20:
        return _up["ok"]
    ok = False
    try:
        urllib.request.urlopen(urllib.request.Request(API + "/api/send", method="GET"), timeout=0.4)
        ok = True
    except urllib.error.HTTPError:
        ok = True                                       # 405 = alive
    except Exception:
        ok = False
    _up.update(t=time.time(), ok=ok and os.path.exists(os.path.join(STORE, "messages.db")))
    return _up["ok"]


def _db(name: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{os.path.join(STORE, name)}?mode=ro", uri=True, timeout=2)


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", (s or "").lower().replace("ё", "е")).strip()


def names() -> dict:
    """jid → best display name (contacts first, then chat names)."""
    out = {}
    try:
        with _db("messages.db") as c:
            for jid, name in c.execute("select jid, name from chats"):
                if name:
                    out[jid] = name
        with _db("whatsapp.db") as c:
            lid = dict(c.execute("select pn, lid from whatsmeow_lid_map"))
            for jid, full, push, first in c.execute(
                    "select their_jid, full_name, push_name, first_name from whatsmeow_contacts"):
                n = full or first or push
                if n:
                    out[jid] = n
                    pn = jid.split("@")[0]
                    if pn in lid:
                        out.setdefault(lid[pn] + "@lid", n)
    except Exception:
        pass
    return out


_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
               ["a", "b", "v", "q", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                "u", "f", "x", "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya"]))


def _latin(s: str) -> str:
    return "".join(_TR.get(ch, ch) for ch in s.lower())


def _chat_jid(jid: str) -> str:
    """Contacts are stored by phone, chats often by @lid: use whichever has messages."""
    try:
        with _db("messages.db") as c:
            if c.execute("select 1 from messages where chat_jid=? limit 1", (jid,)).fetchone():
                return jid
        with _db("whatsapp.db") as c:
            r = c.execute("select lid from whatsmeow_lid_map where pn=?", (jid.split("@")[0],)).fetchone()
        if r:
            return r[0] + "@lid"
    except Exception:
        pass
    return jid


def find_chat(query: str) -> tuple[str, str] | None:
    """«Али», «любимая», «Лейла» → (jid, name). Aliases from personal.json "whatsapp_aliases"."""
    q = _norm(personal.get("whatsapp_aliases", {}).get(query.lower().strip(), query))
    if not q:
        return None
    nm = names()
    try:
        with _db("messages.db") as c:
            recent = {j: t for j, t in c.execute("select jid, last_message_time from chats")}
    except Exception:
        recent = {}
    best = None
    base = {q, re.sub(r"(?:ой|ей|у|ю|е|и)$", "", q)} if len(q) > 4 else {q}
    qs = {v for b in base for v in (b, _latin(b), _latin(b).replace("q", "g"), _latin(b).replace("x", "h"))}
    for jid, n in nm.items():
        x = _norm(n)
        score = max(3 if x == v else 2 if x.startswith(v) or v in x.split() else 1 if v in x else 0 for v in qs)
        if not score:
            continue
        key = (score, str(recent.get(jid) or ""))
        if best is None or key > best[0]:
            best = (key, jid, n)
    return (_chat_jid(best[1]), best[2]) if best else None


def last(jid: str, n: int = 5) -> list[dict]:
    with _db("messages.db") as c:
        rows = c.execute("select sender, content, timestamp, is_from_me from messages where chat_jid=? "
                         "and content<>'' order by timestamp desc limit ?", (jid, n)).fetchall()
    return [{"from_me": bool(m), "text": t, "time": str(ts)[11:16]} for s, t, ts, m in reversed(rows)]


def new_since(ts: float, limit: int = 30) -> list[dict]:
    """Incoming messages after a unix time, newest last, with chat names."""
    since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
    nm = names()
    try:
        with _db("messages.db") as c:
            rows = c.execute("select chat_jid, content, timestamp from messages where is_from_me=0 and content<>'' "
                             "and timestamp > ? order by timestamp limit ?", (since, limit)).fetchall()
    except Exception:
        return []
    return [{"jid": j, "name": nm.get(j, j.split("@")[0]), "text": t, "time": str(ts)[11:16]}
            for j, t, ts in rows if not j.endswith("@g.us") and "status@" not in j]


def send(jid: str, text: str) -> tuple[bool, str]:
    if os.environ.get("VH_TEST") == "1":
        return False, "тестовый режим, ничего не отправляю"
    data = json.dumps({"recipient": jid, "message": text}).encode("utf-8")
    req = urllib.request.Request(API + "/api/send", data=data, headers={"Content-Type": "application/json"})
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=10).read().decode("utf-8"))
        return bool(r.get("success")), r.get("message", "")
    except Exception as e:
        return False, repr(e)
