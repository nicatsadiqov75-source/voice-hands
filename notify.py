"""He speaks first: new WhatsApp messages from important people, and a morning brief.

personal.json:
  "notify_from": ["Leyla", "Aysel"]   — whose messages are announced aloud (others are only counted)
  "brief_time": "09:00"                    — the morning brief is said once a day at the first activity after it
«не беспокой» / «можно беспокоить» switch announcements off/on (dnd.flag).
"""
import ctypes
import datetime as dt
import os
import threading
import time

import personal

HERE = os.path.dirname(os.path.abspath(__file__))
DND = os.path.join(HERE, "dnd.flag")
STATE = os.path.join(HERE, "brief_day.txt")


def idle_seconds() -> float:
    class LII(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    li = LII(ctypes.sizeof(LII), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000


def dnd() -> bool:
    return os.path.exists(DND)


def set_dnd(on: bool) -> str:
    if on:
        open(DND, "w").close()
        return "Хорошо, не беспокою. Скажи «можно беспокоить», когда захочешь."
    try:
        os.remove(DND)
    except OSError:
        pass
    return "Хорошо, снова сообщаю о важном."


def brief() -> str:
    """Short morning summary: weather, dollar, WhatsApp, reminders, shopping list."""
    import skills2
    parts = []
    h = dt.datetime.now().hour
    parts.append("Доброе утро" if h < 12 else "Добрый день" if h < 18 else "Добрый вечер")
    for q in ("какая погода сегодня", "курс доллара"):
        try:
            act = skills2.parse(q)
            r = skills2.run(act) if act else ""
            if r and not r.startswith("✗"):
                parts.append(r.rstrip("."))
        except Exception:
            pass
    try:
        import wa
        if wa.available():
            msgs = wa.new_since(time.time() - 12 * 3600)
            if msgs:
                who = sorted({m["name"].split()[0] for m in msgs})
                parts.append(f"В WhatsApp {len(msgs)} новых сообщений: от {', '.join(who[:4])}")
    except Exception:
        pass
    try:
        import extras
        rem = [r for r in extras._load() if r.get("at", 0) - time.time() < 18 * 3600] if hasattr(extras, "_load") else []
        if rem:
            parts.append(f"Напоминаний на сегодня: {len(rem)}")
    except Exception:
        pass
    try:
        import json
        items = json.load(open(os.path.join(HERE, "shopping.json"), encoding="utf-8"))
        if items:
            parts.append(f"В списке покупок {len(items)}")
    except Exception:
        pass
    try:
        import selfcheck
        night = selfcheck.last_night()
        if night:
            parts.append(night)
    except Exception:
        pass
    return ". ".join(parts) + "."


def _brief_due() -> bool:
    t = personal.get("brief_time", "09:00")
    try:
        hh, mm = map(int, t.split(":"))
    except ValueError:
        return False
    now = dt.datetime.now()
    today = now.strftime("%Y-%m-%d")
    try:
        done = open(STATE, encoding="utf-8").read().strip()
    except OSError:
        done = ""
    return done != today and (now.hour, now.minute) >= (hh, mm) and now.hour < 14


def _mark_brief() -> None:
    with open(STATE, "w", encoding="utf-8") as f:
        f.write(dt.date.today().isoformat())


def start(say, busy, log=print) -> None:
    """say(text) speaks + shows; busy() → True while Claude works or the voice talks."""
    def loop():
        import wa
        last = time.time()
        important = [n.lower() for n in personal.get("notify_from", [])]
        while True:
            time.sleep(20)
            try:
                if busy() or dnd():
                    continue
                if _brief_due() and idle_seconds() < 60:          # the owner is at the PC
                    _mark_brief()
                    say(brief())
                    continue
                if not wa.available():
                    continue
                msgs = wa.new_since(last)
                if msgs:
                    last = time.time()
                    hits = [m for m in msgs if any(i in m["name"].lower() for i in important)]
                    if hits:
                        m = hits[-1]
                        more = f" И ещё {len(hits) - 1}." if len(hits) > 1 else ""
                        say(f"{m['name'].split()[0]} пишет: {m['text'][:140]}.{more}")
            except Exception as e:
                log(f"notify: {e!r}")
    threading.Thread(target=loop, daemon=True).start()
