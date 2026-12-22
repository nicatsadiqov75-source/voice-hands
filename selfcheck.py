"""Start-up self-check: ~45 s after start, say plainly what does not work instead of staying silent.

Checks the microphone (present and delivering sound), Claude Code (installed), the internet,
and the parts that report «ready» in the log (speech-to-text, understanding, voice, voiceprint,
the Whisper language pack). Nothing is said when all is well.
"""
import os
import shutil
import socket
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# log marker -> what to say when it never appeared
READY = [
    ("stt ", None),                                   # only seen after speech: not required
    ("nlu ready", "понимание команд (Claude Code) не запустилось"),
    ("voice ready", "голос не загрузился — отвечаю только текстом"),
    ("voiceprint ready", "отпечаток голоса не загрузился — слушаю любой голос"),
]


def _log_since_start(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            data = f.read()[-400_000:]
    except OSError:
        return ""
    i = data.rfind("=== start")
    return data[i:] if i >= 0 else data


def _internet() -> bool:
    for host in (("1.1.1.1", 443), ("8.8.8.8", 53)):
        try:
            socket.create_connection(host, timeout=3).close()
            return True
        except OSError:
            pass
    return False


def check(log_path: str, ears=None) -> list[str]:
    problems = []
    try:
        import sounddevice as sd
        sd.query_devices(kind="input")
    except Exception:
        problems.append("не вижу микрофон — проверь, что он подключён и выбран в Windows по умолчанию")
    else:
        if ears is not None and time.time() - getattr(ears, "beat", 0) > 10:
            problems.append("микрофон не передаёт звук — возможно, он занят другой программой или выключен в настройках конфиденциальности")
    if not (shutil.which("claude") or shutil.which("claude.cmd")):
        problems.append("не найден Claude Code — сложные команды работать не будут (npm install -g @anthropic-ai/claude-code и войти)")
    if not _internet():
        problems.append("нет интернета — работают только простые команды без Claude")
    text = _log_since_start(log_path)
    for marker, say in READY:
        if say and marker not in text:
            problems.append(say)
    if "az off" in text:
        problems.append("языковой пакет Whisper не установлен — азербайджанский и английский выключены (запусти install.bat и ответь Y)")
    return problems


def start(log_path: str, ears_ref, log, tell, delay: float = 45) -> None:
    """In the background: wait `delay` s, check, log the result, `tell(text)` only when something is wrong."""
    def run():
        time.sleep(delay)
        try:
            probs = check(log_path, ears_ref() if callable(ears_ref) else ears_ref)
        except Exception as e:
            log(f"selfcheck failed: {e!r}")
            return
        if not probs:
            log("selfcheck ok")
            return
        log("selfcheck: " + " | ".join(probs))
        tell("Проверка при запуске: " + "; ".join(probs) + ".")
    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":                            # manual run: python selfcheck.py
    ps = check(os.path.join(HERE, "voice-hands.log"))
    print("OK: всё работает" if not ps else "\n".join("- " + p for p in ps))
