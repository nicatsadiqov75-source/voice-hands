"""The assistant's own Russian phrases said in English when the owner speaks English.

ui() calls to_en() for answers and statuses while azlang.LAST == "en". Names and message texts
inside the phrases pass through untouched. Unknown phrases stay as they are.
"""
import re

_T = r"(.+?)"
RULES = [
    # drafts and sending
    (r"^\u2063?Черновик для (.+?): (.*)\. Отправить\?$", r"Draft for \1: \2. Send it?"),
    (r"^Новый черновик: «(.*)»\. Отправить\?$", r"New draft: “\1”. Send it?"),
    (r"^Черновик: «(.*)»$", r"Draft: “\1”"),
    (r"^Черновик готов\. Отправить\?$", "Draft ready. Send it?"),
    (r"^Черновик готов · «отправь» или «отмена»$", "Draft ready · say “send” or “cancel”"),
    (r"^Черновик готов · «отправь» или «редактируй»$", "Draft ready · say “send” or “edit”"),
    (r"^Черновик готов · «отправь» · «редактируй» · «отмена»$", "“send” · “edit” · “cancel”"),
    (r"^Черновик готов(?: · «отправь»)?$", "Draft ready"),
    (r"^Черновик · «отправь» или «отмена»$", "Draft · say “send” or “cancel”"),
    (r"^Черновик удалён(?:, ничего не отправлено)?\.?$", "Draft deleted, nothing was sent."),
    (r"^Черновика нет\. Кому и что написать\?$", "There is no draft. Who should I write to, and what?"),
    (r"^(?:Отправлять нечего: черновика нет|Неотправленного черновика нет)\. Кому и что написать\?$",
     "Nothing to send: there is no draft. Who should I write to, and what?"),
    (r"^Сначала выбери, кому: (.+)\?$", r"First choose who: \1?"),
    (r"^Это черновик для: (.+?)\. Ещё не отправлен\. Отправить или отмена\?$", r"This draft is for \1. Not sent yet. Send or cancel?"),
    (r"^Сейчас (\d\d:\d\d)\. Черновик для (.+?) ждёт\. Отправить\?$", r"It's \1. The draft for \2 is waiting. Send it?"),
    (r"^Отправляю (.+?)… «стоп», чтобы отменить$", r"Sending to \1… say “stop” to cancel"),
    (r"^Отправил(?: для (.+?))?: «(.*)»$", lambda m: f"Sent{' to ' + m.group(1) if m.group(1) else ''}: “{m.group(2)}”"),
    (r"^Отправлено$", "Sent"),
    (r"^Не отправлено$", "Not sent"),
    (r"^Хорошо, не отправляю\. Черновик ждёт\.$", "OK, not sending. The draft is waiting."),
    (r"^Остановил, не отправлено\. Черновик ждёт\.$", "Stopped, not sent. The draft is waiting."),
    (r"^Остановил и удалил, ничего не отправлено\.$", "Stopped and deleted, nothing was sent."),
    (r"^Не успел: сообщение уже ушло\.$", "Too late: the message has already gone."),
    (r"^Не отправил: (.+?)\. Повтори «Клод, отправь»$", r"Not sent: \1. Say “Claude, send” again"),
    (r"^Не отправилось: (.+)$", r"Sending failed: \1"),
    (r"^Не отправил\. Черновик для (.+?), а ты сказал «(.+?)»\. Кому писать\?$", r"Not sent. The draft is for \1, but you said “\2”. Who should get it?"),
    (r"^Черновик остался в поле — проверь сам\.$", "The draft is still in the field — please check it."),
    (r"^\u2063?Таких несколько: (.+?)\. Какой из них\?$", r"There are several: \1. Which one?"),
    (r"^\u2063?Таких несколько: (.+)$", r"There are several: \1"),
    (r"^Не нашёл контакт «(.+?)»\. Назови имя ещё раз или последние 4 цифры номера\.$",
     r"I couldn't find “\1”. Say the name again or the last 4 digits of the number."),
    (r"^Не понял\. Повтори, пожалуйста: кому и что написать\?$", "Sorry, I didn't get it. Who should I write to, and what?"),
    (r"^Текст: (.+?)\. Кому: ?(.*)$", r"Text: \1. To: \2"),
    # general
    (r"^Остановлено\.$", "Stopped."),
    (r"^Отменено$", "Cancelled"),
    (r"^Готово$", "Done"),
    (r"^Понимаю…$", "Thinking…"),
    (r"^Думаю…?$", "Thinking…"),
    (r"^Слушаю(?: · «Клод» или «Брат»)?$", "Listening · say “Claude”"),
    (r"^Да\? Говорите…$", "Yes? Go on…"),
    (r"^Не разобрал$", "Didn't catch that"),
    (r"^Не получилось\.$", "That didn't work."),
    (r"^Остановился — ты взял управление\. Скажи «продолжай», и я доделаю\.$", "Paused — you took over. Say “continue” and I'll finish."),
    (r"^Пауза$", "Paused"),
    (r"^Молчу\. Скажи «говори», чтобы вернуть голос$", "Muted. Say “speak” to turn my voice back on"),
    (r"^Хорошо, снова говорю$", "OK, speaking again"),
    (r"^Открыл (.+)$", r"Opened \1"),
    (r"^Закрыл (.+)$", r"Closed \1"),
    (r"^Открыл окно подключений\.$", "Opened the connections window."),
    (r"^Открыл окно настроек\.$", "Opened the settings window."),
    (r"^Проверка при запуске: (.+)$", r"Start-up check: \1"),
    (r"^Обновил до версии (.+)\. Перезапускаюсь\.$", r"Updated to version \1. Restarting."),
    (r"^У тебя последняя версия \((.+)\)\.$", r"You have the latest version (\1)."),
    (r"^Это рабочая копия без файла VERSION — обновлять нечего\.$", "This is a developer copy without a VERSION file — nothing to update."),
]
_C = [(re.compile(a), b) for a, b in RULES]


def to_en(text: str) -> str:
    tail = ""
    m = re.search(r"\s*·\s*[\d.,]+\s*с$", text)
    if m:                                               # «… · 0.4 с» timing suffix
        tail, text = " · " + re.sub(r"[^\d.,]", "", m.group(0)) + " s", text[:m.start()]
    for rx, rep in _C:
        if rx.search(text):
            return rx.sub(rep, text, count=1) + tail
    return text + tail


def localize(text: str) -> str:
    """Translate only when the current phrase is English and the text has Russian letters."""
    try:
        import azlang
        if getattr(azlang, "LAST", "ru") == "en" and re.search(r"[А-Яа-яЁё]", text):
            return to_en(text)
    except Exception:
        pass
    return text
