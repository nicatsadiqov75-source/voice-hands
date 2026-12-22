"""Local command journal (SQLite, never leaves the PC). Message texts are NOT stored:
anything dictated after «напиши/ответь …» is replaced by its length. Room talk that was
ignored is counted, not written down."""
import json
import os
import re
import sqlite3
import threading
import time

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal.db")
_lock = threading.Lock()


def _db():
    c = sqlite3.connect(DB, timeout=5)
    c.execute("""CREATE TABLE IF NOT EXISTS cmd(
        id INTEGER PRIMARY KEY, ts REAL, asr TEXT, norm TEXT, path TEXT, route TEXT,
        tools TEXT, ms INTEGER, result TEXT, ok INTEGER, fix TEXT)""")
    return c


_VERB = re.compile(r"\b(напиши|набери|ответь|отправь|спроси|скажи|замени\s+на|вместо)\b", re.I)


def redact(text: str) -> str:
    """Keep the command, hide the message: «напиши Тураль: я опоздаю» -> «напиши Тураль: ‹текст 9›»."""
    if not text:
        return ""
    t = text.split("\n(перед этим")[0]
    m = _VERB.search(t)
    if m:
        rest = t[m.end():]
        cut = re.search(r":|\sчто\s|,", rest)
        if cut:
            head = t[:m.end()] + rest[:cut.end()]
        else:                                      # «напиши ей привет» -> keep verb + one word
            w = re.match(r"\s*(?:ей|ему|им|в\s+\S+|\S+)?", rest)
            head = t[:m.end()] + (w.group(0) if w else "")
        msg = t[len(head):]
        if msg.strip():
            return f"{head.rstrip()} ‹текст {len(msg.strip())}›"
    return t[:200]


def _redact_result(r: str) -> str:
    r = r or ""
    if re.search(r"написал|черновик|набрал|отправ|сообщени", r, re.I):
        r = re.sub(r"«[^»]*»", "«…»", r)                         # message texts never kept
        r = re.sub(r":\s*[^·]*$", ": …", r) if "«" not in r else r
    return re.sub(r"«[^»]{26,}»", "«…»", r)[:200]


def record(asr: str, path: str, norm: str = "", route: str = "", tools=None, ms: float = 0,
           result: str = "", ok: bool | None = None, fix: str = "") -> None:
    """path: local | claude | nlu | ignored | draft | wake"""
    if os.environ.get("VH_DRY") == "1":                   # tests are not his life
        return
    try:
        with _lock, _db() as c:
            c.execute("INSERT INTO cmd(ts,asr,norm,path,route,tools,ms,result,ok,fix) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (time.time(), "" if path == "ignored" else redact(asr), redact(norm), path,
                       route if not route.startswith("compose") else re.sub(r",[^,)]*\)$", ", ‹текст›)", route),
                       json.dumps(tools or [], ensure_ascii=False)[:300], int(ms), _redact_result(result),
                       None if ok is None else int(ok), fix))
    except Exception:
        pass
