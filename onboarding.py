"""First run: a two-minute guided tour. It suggests three commands one by one, moves on when the
owner does each, and marks itself done (onboarded.flag). Meanwhile the voiceprint learns his voice.

«пропусти знакомство» / “skip the tour” ends it at once; «начни знакомство» / “start the tour” runs it again.
"""
import os
import re
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FLAG = os.path.join(HERE, "onboarded.flag")
STEPS = [  # (route kinds that count, Russian tip, English tip)
    (("say",), "Привет! Я Voice Hands. Давай познакомимся за минуту. Скажи: «Клод, который час?»",
     "Hi! I'm Voice Hands. Let's get to know each other in a minute. Say: “Claude, what time is it?”"),
    (("goto", "search"), "Отлично. Теперь: «Клод, открой ютуб».",
     "Great. Now say: “Claude, open YouTube”."),
    (("volume", "keys", "x_music", "play"), "Супер. И последнее: «Клод, сделай тише» или «Брат, включи что-нибудь под настроение».",
     "Nice. Last one: “Claude, turn the volume down” or “Claude, play something for my mood”."),
]
DONE_RU = ("Готово, ты всё умеешь. Я запомнил твой голос — чужие голоса меня не запустят. "
           "Кнопки «Настройки» и «Подключения» на панели, F9 — экстренная остановка.")
DONE_EN = ("All set. I've learned your voice, so other voices won't trigger me. "
           "“Settings” and “Connections” are on the panel; F9 is the emergency stop.")
STATE = {"step": -1, "en": False}
_tell = [None]


def needed() -> bool:
    return not os.path.exists(FLAG) and os.environ.get("VH_TEST") != "1"


def _finish(text: str | None) -> None:
    STATE["step"] = -1
    with open(FLAG, "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M"))
    if text and _tell[0]:
        _tell[0](text)


def _say_step() -> None:
    i = STATE["step"]
    if 0 <= i < len(STEPS) and _tell[0]:
        _tell[0](STEPS[i][2] if STATE["en"] else STEPS[i][1])


def start(tell, english: bool = False, delay: float = 50) -> None:
    """Begin the tour after the models are ready (`delay` s), only on the very first run."""
    _tell[0] = tell
    if not needed():
        return

    def run():
        time.sleep(delay)
        if not os.path.exists(FLAG) and STATE["step"] < 0:
            STATE.update(step=0, en=english)
            _say_step()
    threading.Thread(target=run, daemon=True).start()


def control(text: str, lang: str) -> str | None:
    """Voice control of the tour itself; returns the answer or None."""
    if re.search(r"пропусти\w*\s+знакомств|skip\s+(?:the\s+)?tour|tanışlığı\s+keç", text, re.I):
        _finish(None)
        return "Skipped the tour." if lang == "en" else "Хорошо, без знакомства."
    if re.search(r"(?:начни|покажи)\s+знакомств|(?:start|show)\s+(?:the\s+)?tour", text, re.I):
        STATE.update(step=0, en=(lang == "en"))
        threading.Timer(0.8, _say_step).start()
        return "Starting the tour." if lang == "en" else "Начинаем знакомство."
    return None


def progress(kind: str) -> None:
    """A command was done locally: if it is what the current step asked for, go on."""
    i = STATE["step"]
    if i < 0 or not kind:
        return
    if kind in STEPS[i][0]:
        STATE["step"] = i + 1
        if STATE["step"] >= len(STEPS):
            threading.Timer(1.5, lambda: _finish(DONE_EN if STATE["en"] else DONE_RU)).start()
        else:
            threading.Timer(1.5, _say_step).start()
