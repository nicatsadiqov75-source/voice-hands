"""Android phone over Wi-Fi ADB: «позвони Алиу с телефона», «открой на телефоне инстаграм», «заряд телефона».

personal.json: "adb": path to adb.exe, "phone_ip": "192.168.0.10" (or a file with the last IP: "phone_ip_file").
A call only opens the dialer with the number filled in: the owner presses the green button himself.
"""
import os
import re
import subprocess

import personal

ADB = personal.get("adb") or os.path.join(os.path.expanduser("~"), "Android", "sdk", "platform-tools", "adb.exe")
APPS = {"инстаграм": "com.instagram.android", "instagram": "com.instagram.android",
        "ватсап": "com.whatsapp", "whatsapp": "com.whatsapp", "ватсап бизнес": "com.whatsapp.w4b",
        "ютуб": "com.google.android.youtube", "youtube": "com.google.android.youtube",
        "тикток": "com.zhiliaoapp.musically", "камера": "camera", "телеграм": "org.telegram.messenger",
        "карты": "com.google.android.apps.maps", "хром": "com.android.chrome", "chrome": "com.android.chrome"}


def _ip() -> str:
    ip = personal.get("phone_ip", "")
    f = personal.get("phone_ip_file") or os.path.join(os.path.expanduser("~"), "tools", "phone-ip.txt")
    if not ip and os.path.exists(f):
        ip = open(f, encoding="utf-8").read().strip()
    return ip


def _adb(*args, timeout=8) -> str:
    r = subprocess.run([ADB, "-s", f"{_ip()}:5555", *args], capture_output=True, timeout=timeout,
                       creationflags=0x08000000)
    return (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")


def connected() -> bool:
    if not os.path.exists(ADB) or not _ip():
        return False
    try:
        out = subprocess.run([ADB, "connect", f"{_ip()}:5555"], capture_output=True, timeout=6,
                             creationflags=0x08000000).stdout.decode("utf-8", "replace")
        return "connected" in out and "cannot" not in out
    except Exception:
        return False


OFF = "✗ Телефон не на связи: включи на нём отладку по Wi-Fi (adb tcpip 5555) или подключи кабелем."


def number_for(name: str) -> str | None:
    """Phone number from WhatsApp contacts («Али» → 99450…)."""
    if re.fullmatch(r"[+\d\s()-]{6,}", name):
        return re.sub(r"[^\d+]", "", name)
    try:
        import sqlite3
        import wa
        c = wa.find_chat(name)
        if not c:
            return None
        jid = c[0]
        if jid.endswith("@lid"):
            with sqlite3.connect(f"file:{os.path.join(wa.STORE, 'whatsapp.db')}?mode=ro", uri=True) as db:
                r = db.execute("select pn from whatsmeow_lid_map where lid=?", (jid.split("@")[0],)).fetchone()
            return "+" + r[0] if r else None
        return "+" + jid.split("@")[0]
    except Exception:
        return None


def call(name: str) -> str:
    import contacts
    import waskills
    if not re.fullmatch(r"[+\d\s()-]{6,}", name):
        dial = lambda c: call("+" + next((p["phone"] for p in contacts.people() if p["jid"] == c[0]), ""))
        try:
            c = waskills.pick(name)
            return dial(c) if c else f"✗ Не знаю номер «{name}»."
        except waskills.Ambiguous as e:
            return waskills._ask(e, dial)
    num = number_for(name)
    if not num:
        return f"✗ Не знаю номер «{name}»."
    if not connected():
        return OFF
    _adb("shell", "am", "start", "-a", "android.intent.action.DIAL", "-d", f"tel:{num}")
    return f"Набрал {name} на телефоне — нажми зелёную кнопку."


def open_app(app: str) -> str:
    pkg = APPS.get(app.lower().strip())
    if not pkg:
        return f"✗ Не знаю приложение «{app}» на телефоне."
    if not connected():
        return OFF
    if pkg == "camera":
        _adb("shell", "am", "start", "-a", "android.media.action.STILL_IMAGE_CAMERA")
    else:
        _adb("shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
    return f"Открыл на телефоне: {app}."


def battery() -> str:
    if not connected():
        return OFF
    out = _adb("shell", "dumpsys", "battery")
    lvl = re.search(r"level:\s*(\d+)", out)
    ac = re.search(r"(?:AC|USB) powered:\s*true", out)
    return f"Телефон заряжен на {lvl.group(1)}%{', заряжается' if ac else ''}." if lvl else "✗ Не смог узнать заряд."

