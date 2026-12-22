"""Voice Hands: always listening. Say «Клод, открой Chrome» — no buttons.

- Microphone is on all the time; speech is cut into phrases by loudness.
- A phrase is a command only if it starts with the wake word (Клод / Claude),
  or comes within FOLLOW_UP seconds after the last answer.
- Simple «открой …» commands run at once, without Claude.
- Everything else goes to Claude (subscription, persistent Claude Code session)
  which clicks and types through hands.py.
- «стоп» / «хватит» / «отмена» stops Claude; F9 does too.
"""
import collections
import glob
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser

import numpy as np
import sounddevice as sd

HERE = os.path.dirname(os.path.abspath(__file__))
BARGE = os.environ.get("VH_BARGE", "1") != "0"       # owner may cut in while it talks
# CUDA libraries from the nvidia-* pip packages, so Whisper runs on the video card
for _d in glob.glob(os.path.join(HERE, ".venv", "Lib", "site-packages", "nvidia", "*", "bin")):
    os.add_dll_directory(_d)
    os.environ["PATH"] = _d + os.pathsep + os.environ["PATH"]

STT_MODEL = os.environ.get("VH_STT", "gigaam-v4-e2e-ctc")
DRY = os.environ.get("VH_DRY") == "1"                    # understand and answer, but touch nothing: for tests
MODEL = os.environ.get("VH_MODEL", "haiku")          # haiku = fast; sonnet = smarter
LANG = os.environ.get("VH_LANG", "ru")
STOP_KEY = os.environ.get("VH_STOP", "f9")
RATE = 16000
BLOCK = 480                     # 30 ms
# A phrase is a command even without «Клод» when an action verb is among its first words.
COMMAND = re.compile(r"^(?:\W*\w+\W+){0,4}?\W*(открой|откройте|закрой|напиши|напишите|отправь|найди|поищи|загугли|включи|выключи|запусти|нажми|перейди|покажи|зайди|сделай|прочитай|прочти|ответь|позвони|сверни|разверни|переключи|создай|удали|скачай|вставь|скопируй|набери|пролистай|листай|вернись|обнови|перемотай|промотай|отмотай|мотни|останови|остановить|пропусти|посмотри|проверь|поставь|продолжи|продолжай|доделай|прокрути|выключи|убери|добавь|переведи|отмени|закрой|сохрани|верни|увеличь|уменьши|сделай|дальше|следующ\w*|предыдущ\w*|пауз\w*|громче|тише|уменьши|убавь|прибавь|громкость|напомни|разбуди|таймер|заблокируй|скриншот|скрин|яркость|ярче|темнее|какой\s+заряд|есть\s+(?:ли\s+)?(?:нов|непрочитан)\w*|что\s+(?:нового|пришло))\b", re.I)
MINE = re.compile(r"^\W*(?:вот\W+)?(?:провер\w*|прочита\w*|прочти|покажи|открой)\s+(?:мне\s+|мои\s+|мою\s+|все\s+|последн\w+\s+|нов\w+\s+|непрочитанн\w+\s+)*"
                  r"(?:письм\w*|почт\w*|gmail|джимейл\w*|сообщени\w*\s+(?:в|на|от)\s)", re.I)     # only a computer can do it: «Клод» was swallowed by noise
# Over a loud song his own voice looks like a stranger's. Making it quiet harms nobody: no voice check for that.
QUIET = re.compile(r"^\W*(?:\w+\W+){0,2}?(?:(?:останови|выключи|выруби|заглуши|убери)(?:м|те)?\W+(?:эту\W+|это\W+|уже\W+)?(?:музык\w*|песн\w*|видео|ютуб\w*|youtube|звук)"
                   r"|(?:поставь\W+(?:\w+\W+)?на\W+)?пауз\w|(?:сделай\W+)?(?:музыку\W+)?(?:по)?тише(?:\W+(?:музыку|сделай))?)\W*(?:пожалуйста|уже|там)?\W*$", re.I)
SEND_WAIT = float(os.environ.get("VH_SEND_WAIT", "2.5"))   # «стоп» still catches the message during these seconds
FOLLOW_UP = 30.0                 # seconds after an answer when no wake word is needed
WAKE = re.compile(r"^\W*(ко(?=,)|брат|братан|братишка|брат,|брад|прат|клод|клот|клауд|claude|cloud|клоуд|глод|кот|код|клад|плод|крот|клуд|лод|хлод|клон|клоп|квот|[кk][оo][дdт]|клоть|клодь|qarda[şs]|gardash|qlod|klaud|[cсkк][lл][aаoо][uу]?[dдt]e?)(?![\wа-яё])[\s,.!:—-]*", re.I)
HEAR_ME = re.compile(r"\bслышишь\b|\bслышно\s+меня\b|\bты\s+(?:тут|здесь|работаешь|живой)\b|^\W*(?:вот\W+)?(?:привет|алло)\b", re.I)
STOP_WORDS = re.compile(r"\b(стоп|хватит|отмена|остановись|dayan|dur|bəsdir|sus|saxla)\b", re.I)
PHANTOM = re.compile(r"продолжение следует|субтитр|спасибо за просмотр|подписывайтесь|редактор субтитров|^\W*$", re.I)
def _his(audio) -> bool:
    """A short answer over my own voice: his, not my echo (my voice scores far below him)."""
    try:
        import voiceprint
        return voiceprint.check(audio, least=0.5)[1] >= 0.42
    except Exception:
        return False


HINT = ("Клод, открой Chrome. Клод, открой WhatsApp, Telegram, Instagram, YouTube, ChatGPT, "
        "Блокнот, проводник, Gmail. " + __import__("personal").get("stt_hint", "") + ". "
        "Клод, нажми, напиши, отправь, закрой вкладку.")

SITES = {
    "whatsapp": "https://web.whatsapp.com", "ватсап": "https://web.whatsapp.com",
    "вотсап": "https://web.whatsapp.com", "телеграм": "https://web.telegram.org",
    "telegram": "https://web.telegram.org", "инстаграм": "https://www.instagram.com",
    "instagram": "https://www.instagram.com", "инсту": "https://www.instagram.com",
    "ютуб": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "chatgpt": "https://chatgpt.com", "чат gpt": "https://chatgpt.com", "чатgpt": "https://chatgpt.com",
    "gmail": "https://mail.google.com", "почту": "https://mail.google.com", "почта": "https://mail.google.com",
    "фейсбук": "https://www.facebook.com", "facebook": "https://www.facebook.com",
}
APPS = {
    "chrome": "chrome", "хром": "chrome", "хрон": "chrome", "хран": "chrome", "кром": "chrome", "гугл хром": "chrome", "браузер": "chrome", "ром": "chrome",
    "блокнот": "notepad", "проводник": "explorer", "калькулятор": "calc",
    "excel": "excel", "эксель": "excel", "word": "winword", "ворд": "winword",
    "настройки": "ms-settings:", "paint": "mspaint",
}
DOMAIN = re.compile(r"([a-z0-9-]+(?:\s*(?:точка|\.)\s*[a-z0-9-]+)+)", re.I)

ui_q: "queue.Queue[tuple[str, str]]" = queue.Queue()
LOG = os.path.join(HERE, "voice-hands.log" if not DRY else "tests/test.log")
import single
if not single.claim("VoiceHandsMain" + ("Test" if DRY else "")):
    sys.exit(0)                                     # already running: a second copy would double memory and the microphone
import faulthandler
_crash = os.path.join(HERE, "crash.log")
try:                                        # keep it small: one previous copy, then start fresh
    if os.path.getsize(_crash) > 5_000_000:
        os.replace(_crash, _crash + ".old")
except OSError:
    pass
_fault = open(_crash, "a")
faulthandler.enable(_fault)
if sys.stdout is None:                      # pythonw: no console
    sys.stdout = sys.stderr = open(os.path.join(HERE, "stderr.log"), "a", encoding="utf-8")


def _thread_crash(args):
    import traceback
    log("THREAD CRASH: " + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
threading.excepthook = _thread_crash


def log(text: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


LANG = {"now": "ru"}           # language of the phrase the ears just passed on


def ui(kind: str, text: str) -> None:
    if kind in ("answer", "status", "remind"):
        try:
            import i18n
            text = i18n.localize(text)                  # English owner: the assistant's own phrases in English
        except Exception:
            pass
    log(f"[{kind}] {text}")
    ui_q.put((kind, text))
    try:
        import memory
        if kind == "heard":
            memory.heard(text)
        elif kind in ("answer", "remind"):
            memory.answered(text)
            import skills3
            if not text.startswith(("Я ещё ничего", "Ошибка")):
                skills3.LAST_ANSWER[0] = re.sub(r"\s*·\s*[\d.,]+\s*с$", "", text)
    except Exception:
        pass


def safe(fn):
    def run(*a):
        try:
            return fn(*a)
        except Exception:
            import traceback
            ui("answer", "Сбой: " + traceback.format_exc().strip().splitlines()[-1])
            log(traceback.format_exc())
    return run


# ---------------- fast path: «открой …» without Claude ----------------
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def open_url(url: str) -> None:
    """Sites always open in Chrome, the owner's main profile (personal.json)."""
    if os.path.exists(CHROME):
        subprocess.Popen([CHROME, "--profile-directory=Profile 1", url])
    else:
        webbrowser.open(url)
def spoken_domain(text: str) -> str:
    """«мойбренд точка ком» -> «мойбренд.com»"""
    tl = {"ком": "com", "com": "com", "аз": "az", "az": "az", "ру": "ru", "ru": "ru", "нет": "net", "орг": "org", "ио": "io", "ми": "me", "ай": "ai"}
    return re.sub(r"\s*\b(?:точка|dot)\s+(\w+)", lambda m: "." + tl.get(m.group(1).lower(), m.group(1).lower()), text, flags=re.I)


LAST = {"route": "", "fail": False}


REPEAT = re.compile(r"(?:ещё|еще|повтори|давай)?\s*(?:(чуть[\s-]*чуть|немного|чуть)\s*)?(?:ещё|еще|раз|разок|больше|сильнее|дальше|повтори)?(?:\s+(?:раз|разок|больше|сильнее|дальше))?")


def _repeatable(act) -> bool:
    """Steps that make sense to repeat with «ещё»: scroll, seek, volume, brightness, tab/page keys."""
    if act.kind in ("volume", "x_bright"):
        return act.text[:1] in "+-"
    if act.kind == "keys":
        return bool(re.search(r"\b(?:l|j|left|right|page down|page up|down|up|ctrl\+tab|ctrl\+shift\+tab|alt\+left|alt\+right)\b", act.combo))
    if act.kind == "x_keys":
        return act.combo in ("alt+tab",)
    return act.kind == "scroll"


def _is_ru_command(t: str) -> bool:
    """A clearly Russian phrase the fast path will handle: no need to check for Azerbaijani."""
    t2 = WAKE.sub("", t, count=1)
    try:
        import router
        return router.parse(t2) is not None or bool(COMMAND.match(t2))
    except Exception:
        return False


def _live_prompt() -> str:
    try:
        import memory
        return memory.build_prompt()
    except Exception as e:
        log(f"memory prompt failed: {e!r}")
        return os.path.join(HERE, "prompt.md")


EARLY_KINDS = {"goto", "search", "play", "x_folder", "volume", "x_weather", "x_rate"}


def early_step(text: str):
    """Do the first part of a multi-step request at once, while Claude reads the rest.
    Only steps that are safe and surely meant as the first move (open a place, search, play)."""
    m = re.match(r"^(.{3,60}?)(?:,\s*|\s+(?:и|а|потом|затем|и\s+потом|и\s+там)\s+)(.{3,})$", text.strip(), re.I)
    if not m:
        return None
    first = m.group(1).strip(" ,.")
    try:
        import router, executor
        act = router.parse(first)
        if DRY or not act or act.kind not in EARLY_KINDS:
            return None
        t0 = time.time()
        r = executor.run(act)
        if not r or r.startswith(executor.FAIL):
            return None
        LAST["early_t"] = time.time()                 # the screen changed: the prefetched snapshot is stale
        log(f"early step: {act} ({time.time() - t0:.2f}s) — rest to Claude")
        ui("act", f"сразу: {first}")
        time.sleep(0.6)                               # let the page start loading before the screen snapshot
        return first, r
    except Exception as e:
        log(f"early step failed: {e!r}")
        return None


VISUAL = re.compile(
    r"посмотри\s+на\s+меня|глянь\s+на\s+меня|как\s+я\s+выгляж|что\s+у\s+меня\s+в\s+рук|сфо(?:т|то)\w*\s+меня|сфотографир\w*|"
    r"(?:через|с|по)\s+(?:веб[\s-]?)?камер\w*|видишь\s+меня|"
    r"покажи\W+(?:где|куда|как|что)\b|где\s+(?:тут|здесь)\s+(?:кнопк|нажать)|куда\s+(?:мне\s+)?нажать|"
    r"объясни\W+(?:что|как)\s+(?:тут|здесь|на\s+экране)|нарисуй|обведи|подчеркни|отметь\s+на\s+экране|"
    r"что\s+на\s+(?:картинке|фото|снимке|изображении|видео)|"
    r"\blook\s+at\s+me|what\s+do\s+i\s+look\s+like|(?:take|snap)\s+a\s+(?:photo|picture|selfie)|webcam|"
    r"show\s+me\s+(?:where|how)|where\s+(?:do\s+i|should\s+i|to)\s+click|\bdraw\b|\bcircle\s+(?:the|it)", re.I)
OVERLAY: list = [None]       # drawings on top of the screen (overlay.Overlay), made on first use
BRIEF_HOOK: list = []          # set by main(): fn(local_brief) -> what to say now


def quick(text: str, act=None) -> str | None:
    """Return a short report if the command was done locally, else None."""
    import urllib.parse
    given = act is not None                                 # already understood: do exactly this, no older shortcuts
    text = spoken_domain(text)
    try:
        import router, executor
        act = act or router.parse(text)
        rep = REPEAT.fullmatch(text.strip(" .!?,").lower())
        prev = LAST.get("act")
        if not act and rep and text.strip(" .!?,") and prev and time.time() - LAST.get("act_t", 0) < 60:
            act = prev                                      # «ещё» / «ещё раз» repeats the last repeatable step
            if rep.group(1) and prev.kind == "volume" and prev.text[0] in "+-":
                act = type(prev)(**{**prev.__dict__, "text": prev.text[0] + "5"})   # «чуть-чуть» = half
        LAST["route"], LAST["fail"] = (str(act) if act else ""), False
        if act:
            log(f"route: {act}")
            if act.kind == "x_brief" and BRIEF_HOOK and not DRY:
                try:
                    import connectors
                    if connectors.has("calendar", "gmail", "mail", "outlook"):
                        r = executor.run(act)
                        return BRIEF_HOOK[0](r) or r      # Claude adds meetings and mail to the local brief
                except Exception as e:
                    log(f"brief+ failed: {e!r}")
            if DRY and not (act.kind == "x_wa" and act.text in ("choice", "write", "again", "other")):
                return f"[dry] {act}"
            r = executor.run(act)
            if r and not r.startswith(executor.FAIL):
                try:
                    import onboarding
                    onboarding.progress(act.kind)          # first-run tour: next tip
                except Exception:
                    pass
            if r:
                LAST["fail"] = r.startswith(executor.FAIL)
                if not LAST["fail"] and _repeatable(act):
                    LAST["act"], LAST["act_t"] = act, time.time()
                return r.replace(executor.FAIL, "")
    except Exception as e:
        log(f"router failed: {e!r}")
    if DRY or given:
        return None
    try:
        import memory
        r = memory.run_macro(text)
        if r:
            LAST["route"] = "macro"
            log(f"macro: {memory.norm(text)}")
            return r
    except Exception as e:
        log(f"macro failed: {e!r}")
    # Below: older shortcuts that match a PART of the phrase. A multi-part request
    # («открой сайт, найди раздел и прочитай») must go whole to Claude, never half-done.
    if not re.search(r"\b(напиши|ответь|спроси|отправь|набери)\b", text, re.I) and (
            len(re.findall(r"\w+", text)) > 6 or re.search(r",|\bи\b|\bпотом\b|\bзатем\b|\bпрочитай|\bрасскажи|\bнайди\s+там", text, re.I)):
        return None
    if re.search(r"(который час|сколько времени|скажи время|какое время|время сейчас|сколько сейчас времени)", text, re.I):
        return "Сейчас " + time.strftime("%H:%M")
    if re.search(r"(какое (сегодня )?число|какая (сегодня )?дата|какой (сегодня )?день)", text, re.I):
        days = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
        months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
        t = time.localtime()
        return f"Сегодня {days[t.tm_wday]}, {t.tm_mday} {months[t.tm_mon - 1]}"
    try:
        import skills
        done = skills.run(text)
        if done:
            return done
    except Exception as e:
        log(f"skill failed: {e!r}")
    q = re.match(r"^\W*(найди|поищи|загугли|погугли|ищи)\s+(на|в)\s+(ютуб\w*|youtube\w*)\s+(.+?)[.!?]?$", text.strip(), re.I)
    if q:
        open_url("https://www.youtube.com/results?search_query=" + urllib.parse.quote(q.group(4)))
        return f"Ищу на YouTube: {q.group(4)}"
    q = re.match(r"^\W*(найди|поищи|загугли|погугли|ищи)\s+(?:в\s+(?:гугле|google|интернете)\s+)?(.+?)[.!?]?$", text.strip(), re.I)
    if q and not re.search(r"\b(файл|папк|сообщени|чат|письм|в ватсап|в whatsapp|в телеграм|в почте|у меня)\w*", q.group(2), re.I):
        open_url("https://www.google.com/search?q=" + urllib.parse.quote(q.group(2)))
        return f"Ищу в Google: {q.group(2)}"
    m = re.match(r"^\W*(открой|запусти|зайди на|открыть|включи)\s+(.+?)[.!]?$", text.strip(), re.I)
    if not m or re.search(r"\b(и|потом|затем|напиши|найди|нажми)\b", m.group(2), re.I):
        return None
    what = m.group(2).lower().strip()
    what = re.sub(r"^(сайт|страницу|программу|приложение)\s+", "", what)
    import difflib
    close = difflib.get_close_matches(what, list(SITES) + list(APPS), n=1, cutoff=0.6)
    if close and what not in SITES and what not in APPS and not DOMAIN.fullmatch(what.replace(" ", "")):
        what = close[0]
    if what in SITES:
        open_url(SITES[what]); return f"Открыл {SITES[what]}"
    if what in APPS:
        if APPS[what] == "chrome":
            open_url("chrome://newtab"); return "Открыл Chrome"
        os.startfile(APPS[what]); return f"Открыл {what}"
    d = DOMAIN.fullmatch(what.replace(" ", "")) or DOMAIN.fullmatch(what)
    if d:
        url = re.sub(r"\s*(точка)\s*", ".", d.group(1)).replace(" ", "")
        open_url("https://" + url); return f"Открыл {url}"
    return None


# ---------------- ears: always listening ----------------
class Ears:
    def __init__(self, on_phrase) -> None:
        self.on_phrase = on_phrase
        self.barge_ids: set = set()
        self.on_barge = lambda: None
        self.model = None
        self.paused = os.environ.get("VH_DRY") == "1"        # tests at night: the room microphone stays closed
        self.media = False                 # a video or music was sounding during the last phrase
        self.mute = lambda: False          # True while Хэнди is talking
        self.dictating = lambda: False     # True while a draft is being edited: allow longer pauses
        self.level, self.hearing, self.ready = 0.0, False, False
        self.open = False                        # a phrase is being recorded right now
        self.begun = self.finished = 0           # phrases started / fully handled: a message on its way out waits for them
        self.quit = False                        # set at exit: the microphone stream must close before Python does
        self.on_start = None                     # called when a phrase begins (screen prefetch)
        self.phrases: "queue.Queue[np.ndarray]" = queue.Queue()
        threading.Thread(target=self._load, daemon=True).start()

    @safe
    def _load(self) -> None:
        # GigaAM (Sber): Russian speech-to-text, ~0.1-0.25 s per phrase on CPU
        import onnx_asr
        self.model = onnx_asr.load_model(STT_MODEL, quantization="int8").with_timestamps()
        self.model.recognize((np.random.randn(RATE) * 0.01).astype(np.float32), sample_rate=RATE)
        self.ready = True
        log(f"stt = {STT_MODEL} (CPU)")
        ui("status", "Слушаю · «Клод» или «Брат»")
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._transcribe_loop, daemon=True).start()

    def _listen(self) -> None:
        """The microphone can vanish (headset unplugged, driver reset): reopen it instead of going deaf."""
        while not self.quit:
            try:
                self._listen_once()
            except Exception as e:
                if self.open:                              # the phrase died with the microphone: nobody will finish it
                    self.open = False
                    self.finished += 1
                log(f"mic lost: {e!r} — reopening in 2 s")
                time.sleep(2)

    def _listen_once(self) -> None:
        barge = False
        pre = collections.deque(maxlen=17)          # 0.5 s before speech starts
        noise, speech, loud, quiet = 0.003, [], 0, 0
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK) as st:
            while not self.quit:
                block, _ = st.read(BLOCK)
                self.beat = time.time()
                block = block[:, 0].copy()
                talking = self.mute()
                if self.paused or (talking and not BARGE):
                    if speech:
                        self.open = False
                        self.finished += 1
                    speech, loud = [], 0
                    pre.clear()
                    continue
                rms = float(np.sqrt(np.mean(block ** 2)))
                self.level, self.hearing = rms, bool(speech)
                # while it talks, only a clearly louder voice counts: the owner cutting in, not its own echo
                thr = max(0.02, noise * 6) if (talking or barge) else max(0.005, noise * 2.5)
                if not speech:
                    pre.append(block)
                    loud = loud + 1 if rms > thr else 0
                    if loud >= (5 if talking else 3):    # 90 ms of voice -> phrase starts (150 ms over its voice)
                        speech, quiet = list(pre), 0
                        self.open = True
                        self.begun += 1
                        barge = talking
                        if self.on_start:
                            try:
                                self.on_start()
                            except Exception:
                                pass
                    elif not talking:
                        noise = 0.95 * noise + 0.05 * rms
                    continue
                speech.append(block)
                quiet = quiet + 1 if rms < thr else 0
                n = len(speech)
                # short command ends after 0.27 s of silence, normal phrase 0.48 s, long dictation 0.75 s
                need = 25 if (self.dictating() or n > 200) else 9 if n < 60 else 16
                if quiet >= need or n >= 400:
                    self.open = False
                    if len(speech) > 15:
                        arr = np.concatenate(speech)
                        if barge:
                            self.barge_ids.add(id(arr))
                        self.phrases.put(arr)
                    else:
                        self.finished += 1
                    speech, loud, barge = [], 0, False
                    pre.clear()

    def _transcribe_loop(self) -> None:
        audio = None
        while True:
            if audio is not None:
                self.finished += 1                         # whatever became of it, the last phrase is dealt with
            audio = self.phrases.get()
            cut_in = id(audio) in self.barge_ids
            self.barge_ids.discard(id(audio))
            t0 = time.time()
            ui("status", "Распознаю…")
            peak = float(np.max(np.abs(audio))) or 1.0
            audio = (audio * min(20.0, 0.9 / peak)).astype(np.float32)     # quiet laptop mic -> louder
            try:
                try:
                    import hearing
                    if not hearing.is_speech(audio):
                        log(f"noise, not speech ({len(audio)/RATE:.1f}s)")
                        ui("status", "Слушаю")
                        continue
                    self.media = hearing.media_playing()
                except Exception as e:
                    hearing = None
                    log(f"hearing failed: {e!r}")
                r = self.model.recognize(audio, sample_rate=RATE)
                text, lps = r.text.strip(), getattr(r, "logprobs", None)
                lp = float(np.mean(lps)) if lps is not None and len(lps) else -1.0
                log(f"stt {len(audio)/RATE:.1f}s audio -> {time.time()-t0:.2f}s: {text}" + (" (звучит видео)" if self.media else ""))
            except Exception as e:
                log(f"transcribe error: {e}")
                continue
            if text and text != HINT and not PHANTOM.search(text):
                lang = "ru"
                try:
                    import azlang
                    lang, text = azlang.decide(text, audio, _is_ru_command)
                except Exception as e:
                    log(f"az decide failed: {e!r}")
                raw = text
                if hearing:
                    hearing.RAW.update(text=raw, t=time.time())
                if lang == "ru" and hearing:
                    try:
                        text = hearing.refine(text, lp, audio, HINT, _is_ru_command, WAKE)
                        if not text:
                            ui("status", "Не разобрал")
                            continue
                    except Exception as e:
                        log(f"refine failed: {e!r}")
                if hearing and hearing.training():
                    ui("answer", hearing.train_step(text, raw, audio))
                    continue
                LANG["now"] = lang
                self.last_audio = audio
                if cut_in:                    # spoken over its voice: only «Клод…» or «стоп» may interrupt
                    import waskills
                    if not (WAKE.match(text) or STOP_WORDS.search(text) or waskills.is_choice(text) and _his(audio)):
                        log(f"barge ignored (own echo?): {text}")
                        continue
                    log(f"barge-in: {text}")
                    try:
                        self.on_barge()
                    except Exception:
                        pass
                self.on_phrase(text)


# ---------------- Claude (persistent session) ----------------
class Brain:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.busy = False
        self.last_answer = 0.0
        self.pre = None
        self.start()

    def start(self) -> None:
        exe = shutil.which("claude") or shutil.which("claude.cmd")
        if not exe:
            ui("status", "Claude Code не найден.")
            return
        try:
            import connectors
            ca = connectors.claude_args()
        except Exception as e:
            log(f"connectors off: {e!r}")
            ca = {"strict": True, "allowed": [], "tools": [], "sources": "local"}
        cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
               "--verbose", "--model", MODEL, "--effort", "low", "--tools", ",".join(ca["tools"]),
               *(["--strict-mcp-config"] if ca["strict"] else []),
               "--mcp-config", __import__("personal").write_mcp_config(),
               "--allowedTools", " ".join(["mcp__hands__*", *ca["allowed"], *ca["tools"]]),
               "--setting-sources", ca["sources"],
               *([] if ca["tools"] else ["--disable-slash-commands"]),
               "--system-prompt-file", _live_prompt()]
        if ca["allowed"] or ca["tools"]:
            log(f"connectors: {' '.join(ca['allowed'] + ca['tools'])}")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, cwd=HERE,
                                     creationflags=subprocess.CREATE_NO_WINDOW,
                                     encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        self.warming = True
        msg = {"type": "user", "message": {"role": "user", "content": "Прогрев. Ответь одним словом: готов"}}
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    draft = None          # {"draft", "hwnd", "title", "x", "y"} — typed, waiting for «отправь»
    edit_wait = False

    def prefetch(self) -> None:
        """Take the screen snapshot while the owner is still talking (≈0.5–0.9 s saved per Claude command)."""
        if self.busy or (self.pre and self.pre.get("th") and self.pre["th"].is_alive()):
            return
        import ctypes
        pre = {"t": time.time(), "hwnd": ctypes.windll.user32.GetForegroundWindow(), "box": []}
        def run():
            import hands
            try:
                pre["box"].append(hands.screen(60))
            except Exception:
                pass
        pre["th"] = threading.Thread(target=run, daemon=True)
        pre["th"].start()
        self.pre = pre

    def _take_snapshot(self) -> str | None:
        import ctypes
        pre, self.pre = getattr(self, "pre", None), None
        if pre and time.time() - pre["t"] < 15 and pre["t"] > LAST.get("early_t", 0) and pre["hwnd"] == ctypes.windll.user32.GetForegroundWindow():
            pre["th"].join(1.8)
            if pre["box"]:
                return pre["box"][0]
        import hands
        box: list = []
        th = threading.Thread(target=lambda: box.append(hands.screen(60)), daemon=True)
        th.start()
        th.join(1.8)                                  # a hung window must not stall the command
        return box[0] if box else None

    def say(self, text: str, snapshot: bool = True) -> None:
        if DRY:
            log(f"[dry] claude: {text}")
            self.last_answer = time.time()
            ui("answer", "[dry] claude")
            return
        if not self.proc or self.proc.poll() is not None:
            self.start()
        if not self.proc:
            return
        self.busy = True
        self.acting = False                          # becomes True at the first action: then the owner's hands stop it
        self.last_task = (time.time(), text)
        self.spoke_early = False
        ui("status", "Думаю…")
        try:
            if not snapshot:
                raise StopIteration
            t0 = time.time()
            snap = self._take_snapshot()
            if not snap:
                log(f"snapshot skipped: no answer in {time.time() - t0:.1f}s")
                raise StopIteration
            text = f"{text}\n\n[Сейчас на экране — уже свежий screen(), не вызывай его снова:]\n{snap}"
            log(f"snapshot {time.time() - t0:.2f}s")
        except StopIteration:
            pass
        except Exception as e:
            log(f"snapshot failed: {e!r}")
        msg = {"type": "user", "message": {"role": "user", "content": text}}
        self.proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def stop(self) -> None:
        """Emergency stop: flag for every process, kill our own Claude tree (with its
        hands.py), drop the draft and anything waiting. Late events of the old process
        are ignored by _read (proc is not self.proc)."""
        import abort
        self.draft = None                                  # first of all: killing Claude takes a second, «отправь» may come sooner
        abort.trip()
        old, self.proc = self.proc, None
        if old and old.poll() is None:
            subprocess.run(["taskkill", "/PID", str(old.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.busy = False
        self.draft = None
        self.edit_wait = False
        self.pending_verb = None
        self.rec = None
        self.last_text = ""
        ui("answer", "Остановлено.")
        ui("status", "Слушаю · «Клод» или «Брат»")
        self.start()

    def reload(self) -> None:
        """New connections chosen: restart our own Claude with them (only when it is idle)."""
        if self.busy:
            threading.Timer(5, self.reload).start()
            return
        old, self.proc = self.proc, None
        if old and old.poll() is None:
            subprocess.run(["taskkill", "/PID", str(old.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log("connections changed: Claude restarted")
        self.start()

    def _read(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            if proc is not self.proc:                   # stopped: its late answers never act
                return
            try:
                ev = json.loads(line)
            except ValueError:
                if line.strip():
                    log("claude: " + line.strip()[:300])
                continue
            t = ev.get("type")
            if getattr(self, "warming", False):
                if t == "result":
                    self.warming = False
                    log(f"claude warm ({ev.get('duration_ms')} ms)")
                continue
            if t == "assistant":
                for part in ev["message"].get("content", []):
                    if part.get("type") == "tool_use":
                        name = part["name"].split("__")[-1]
                        self.acting = name not in ("screen", "notes", "remember", "windows")
                        rec = getattr(self, "rec", None)
                        if rec is not None:
                            inp = part.get("input", {})
                            keep = {k: v for k, v in inp.items() if k in ("name", "app", "item", "target", "n", "steps") and k != "text"}
                            if "steps" in keep:
                                keep["steps"] = [x if not str(x).lower().startswith("type:") else "type:‹текст›" for x in keep["steps"]][:8]
                            rec["tools"].append({name: keep})
                            rec.setdefault("raw", []).append((name, inp))
                        args = ", ".join(f"{k}={v}" for k, v in part.get("input", {}).items())
                        ui("act", f"{name}({args})"[:160])
                    elif part.get("type") == "text" and part["text"].strip():
                        self.last_text = part["text"].strip()
                        ui("answer", self.last_text)
            elif t == "result":
                self.busy = False
                self.acting = False
                rec = getattr(self, "rec", None)
                if rec is not None:
                    import telemetry
                    telemetry.record(rec["asr"], "claude", norm=rec["norm"], tools=rec["tools"],
                                     ms=(time.time() - rec["t0"]) * 1000, result=getattr(self, "last_text", ""),
                                     ok=not ev.get("is_error"), fix=rec["fix"])
                    try:
                        import memory
                        learned = memory.observe(rec["norm"], rec.get("raw", []), not ev.get("is_error"))
                        if learned:
                            log(f"learned macro: {learned}")
                            ui("status", f"Выучил: «{learned}» — дальше сам, мгновенно")
                    except Exception as e:
                        log(f"learn failed: {e!r}")
                    self.rec = None
                self.last_answer = time.time()
                if ev.get("is_error"):
                    ui("answer", "Ошибка: " + str(ev.get("result"))[:200])
                ui("status", "Готово")


# ---------------- widget ----------------
def _heartbeat(ears) -> None:
    """watchdog.py restarts the app when this file stops updating (frozen mic loop, hang, crash)."""
    path = os.path.join(HERE, "heartbeat.json")
    while True:
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "t": time.time(), "mic": getattr(ears, "beat", 0)}, f)
        except OSError:
            pass
        time.sleep(5)


def main() -> None:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)     # sharp, not blurry
    except Exception:
        pass
    try:
        from widget_claude import Widget
    except Exception as e:
        log(f"glass widget off: {e}")
        from widget import Widget
    root = tk.Tk()
    root.title("Voice Hands")
    log("=== start, claude = " + str(shutil.which("claude") or shutil.which("claude.cmd")))
    brain = Brain()
    ears: Ears | None = None
    from mouth import Mouth
    mouth = Mouth(log=log)
    SILENT = re.compile(r"^\W*(?:(?:клод|брат|кот|вот)\W+)?(молчи|помолчи|замолчи|без голоса|тише)\b", re.I)
    SPEAK = re.compile(r"^\W*(?:(?:клод|брат|кот|вот)\W+)?(говори|голос включи|включи голос|разговаривай)\b", re.I)

    SEND = re.compile(r"^\W*(?:(?:клод|кот|вот|брат|братан)\W+)?(?:да\W+|ок\W+|хорошо\W+)?(отправь(?:те)?|отправляй(?:те)?|отправить|отправим|отсылай|шли|send|göndər|yolla)"
                      r"(?:\W+(?:это|его|е[её]|сообщение|черновик|да|давай|сейчас|уже|пожалуйста|(?:в\s+)?(?:ватсап\w*|whatsapp)))*\W*$", re.I)   # the whole phrase: «отправь сообщение Привет» is a NEW text
    HOLD = re.compile(r"^\W*(?:(?:клод|кот|брат|нет|стой|стоп|подожди|yox)\W+)*(?:не\s+(?:надо\s+)?отправля\w*|göndərmə|забудь|отмен\w*|ləğv\s+et)\b", re.I)
    YES = re.compile(r"^\W*(?:клод\W+)?(?:да|ага|давай|конечно|верно|hə|bəli|да\W+да)\W*$", re.I)
    CANCEL = re.compile(r"^\W*(?:(?:клод|кот|вот|брат|братан)\W+)?(отмен\w*|(?:удали|сотри)\w*(?!\W+(?:\w+\W+){0,2}(?:слов\w*|фраз\w*)|\W+(?:только|из)\b)|не\s+отправляй|не\s+надо\s+отправлять)\b", re.I)
    EDIT = re.compile(r"^\W*(?:(?:клод|кот|вот|брат|братан)\W+)?(редакт\w*|измени\w*|исправ\w*|поменяй|перепиши|замени|добавь|убери|допиши|сократи|сделай|напиши\s+вместо)\b[\s,:]*(.*)$", re.I)

    DELETE = re.compile(r"отмен|удал|сотри|забудь|ləğv|\bsil\b", re.I)
    KEEP = re.compile(r"(?<!\w)(?:не\s+(?:надо\s+|нужно\s+)?отправля\w*|göndərmə)(?!\w)|(?<!\w)(?:остав\w*|сохрани\w*)\W+(?:\w+\W+){0,3}?черновик\w*|черновик\w*\W+(?:\w+\W+)?(?:остав\w*|сохрани\w*)", re.I)
    READ = re.compile(r"^\W*(?:(?:клод|брат|кот|вот|ну|а|нет|сначала|пожалуйста|вернись\W+к\W+(?:моему\W+)?(?:сообщению|черновику)\W+и)\W+)*(?:прочита\w*|прочти|зачита\w*|озвучь|повтори|oxu)"
                      r"(?:\W+(?:мне|мой|моё|мое|его|это|весь|сам|ещё|еще|раз|вслух|целиком|полностью|черновик\w*|сообщение|текст|что\W+(?:там|получилось|я\W+написал)|qaralamanı|mətni)(?!\w)(?=(.*)))+", re.I)
    CLOCK = re.compile(r"который\s+час|сколько\s+(?:сейчас\s+)?времени|какое\s+(?:сейчас\s+)?время|saat\s+neçədir", re.I)

    def draft_aside(text: str) -> bool:
        """Said while a message waits, and it needs no understanding: read it, keep it, the time. The message stays as it is."""
        d = brain.draft
        import nlu
        own = re.match(r"^\W*(?:(?:клод|нет|yox|лучше)\W+)*(?:mətni\s+dəyiş|yeni\s+mətn|новый\s+текст|текст\s+(?:такой|другой)|(?:поменяй|измени)\s+текст)\s*[,:]\s*(\w.*)$", text, re.I)
        own = own or re.match(r"^\W*(?:(?:клод|нет|лучше)\W+)*(?:весь\s+)?текст\s+(?:полностью\s+|целиком\s+)?(?:замени|поменяй)\s+на\W+(\w.*)$", text, re.I)
        end = re.match(r"^\W*(?:(?:клод|да|и|ещё|еще)\W+)*(?:добавь|допиши)\s+в\s+кон(?:це|ец)\W+(?!знак|точк|вопрос|восклиц|смайл|запят|слов[оа]?\b|что-|чтоб|подпис|ссылк)(\w.*)$", text, re.I)
        if end and (d or {}).get("jid") and not nlu.FIX.search(end.group(1)):
            own = re.match(r"(.*)", d["draft"].rstrip(" .") + " " + end.group(1), re.S)
        if own and (d or {}).get("jid") and not nlu.FIX.search(own.group(1)):      # the new text word for word: nobody translates or tidies it
            ui("heard", text)
            d["draft"], d["t"] = own.group(1).strip(" .«»\""), time.time()
            brain.last_answer, brain.last_text = time.time(), f"Черновик для {d['title'].split('· ')[-1]}: {d['draft']}. Отправить?"
            ui("answer", "\u2063" + brain.last_text)
            return True
        if not (d or {}).get("jid") or len(text.split()) > 14 or re.search(r"(?<!\w)(?:замени|добавь|измени|исправь|поменяй|напиши|допиши|убери|yaz|dəyiş)(?!\w)", text, re.I) and not re.search(r"получател\w*.*текст\s+(?:тот\s+же|не\s+(?:трогай|меняй))", text, re.I):
            return False
        to = d["title"].split("· ")[-1]
        if re.search(r"(?<!\w)(?:тот\s+же\s+(?:самый\s+)?текст|текст\s+(?:тот\s+же|не\s+(?:трогай|меняй)))(?!\w)", text, re.I):      # «Тот же текст, но Камрану Зал»
            import contacts
            import waskills
            name = re.sub(r"(?<!\w)(?:клод|нет|но|а|и|это|только|тот|же|самый|текст|для|контакту|отправь|пусть|будет|получател\w*|поменяй|замени|смени|на|не|трогай|меняй|yox)(?!\w)|[^\w\s-]", " ", text, flags=re.I)
            name = " ".join(name.split())
            how, ppl = contacts.who(name) if name[:1].isupper() and len(name.split()) < 4 else ("", [])
            if how == "sure":
                ui("heard", text)
                body, brain.draft, brain.half = d["draft"], None, None
                brain.last_text = waskills._make(body)((ppl[0][0]["jid"], ppl[0][0]["names"][0]))
                brain.last_answer = time.time()
                ui("answer", brain.last_text)
                return True
        rd = READ.match(text)
        same = re.match(r"^\W*(?:(?:клод|да|нет)\W+)*(?:(?:весь|этот|сам)\W+)?текст\W.*(?:без\s+изменени\w*|как\s+есть|не\s+меняй|не\s+трогай)\W*$"
                        r"|^\W*(?:(?:клод|да|нет)\W+)*вс[её]\s+это\W+(?:\w+\W+)?текст(?!\w)", text, re.I)
        rd = rd or same                                      # «весь текст оставь без изменений»: an order about the text, never the text
        if rd and not re.search(r"(?<!\w)(?:от|из|в\s+чате|последн\w*|нов\w*|непрочитанн\w*|сообщения|письм\w*|почт\w*)(?!\w)", text, re.I):
            said = f"Черновик для {to}: {d['draft']}. Отправить?"
        elif CLOCK.search(text):
            said = f"Сейчас {time.strftime('%H:%M')}. Черновик для {to} ждёт. Отправить?"
        elif KEEP.search(text) and not DELETE.search(text):
            said = "Хорошо, не отправляю. Черновик ждёт."
        else:
            return False
        ui("heard", text)
        brain.edit_wait = False
        if said.startswith("Черновик"):
            d["t"] = time.time()                             # he has just heard all of it
        brain.last_answer, brain.last_text = time.time(), said
        ui("answer", ("\u2063" if rd else "") + said)
        return True

    def draft_do(action: str, new: str = "", held: dict | None = None) -> bool:
        d = held or brain.draft
        if DRY:
            log(f"[dry] draft {action}: {d.get('title')} | {d.get('draft')} | {new}")
            return True
        if d.get("jid"):                                     # WhatsApp draft held here, sent by the bridge
            if action == "send":
                import wa
                ok, err = wa.send(d["jid"], d.get("draft", ""))
                if not ok and re.search(r"timed? ?out|reset|aborted", err, re.I):
                    ui("answer", "Мост не ответил: не знаю, ушло ли сообщение. Проверь чат, прежде чем повторять.")
                elif not ok:
                    ui("answer", f"Не отправилось: {err[:80]}")
                return ok
            return True                                      # replace / cancel: nothing on screen
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            import hands
            if action == "replace":
                hands._put_into(d["hwnd"], 0, 0, new, old=d.get("draft", ""))
                return True
            box = hands.draft_box(d)
            if box is None:                                  # never act on a guessed field
                ui("answer", "Не нашёл поле с черновиком — ничего не нажимаю.")
                return False
            want = (d.get("draft") or "").strip()[:25]
            if action == "send":
                auto.SendKeys("{End}{Enter}", waitTime=0.3)
            elif action == "cancel":
                auto.SendKeys("{Ctrl}a{Delete}", waitTime=0.15)
            time.sleep(0.2)
            left = want and want in hands._value(box)
            if left:
                ui("answer", "Черновик остался в поле — проверь сам.")
            return not left

    def may_send(typed: bool) -> str:
        """'' = the owner really said «отправь» now; otherwise why the WhatsApp draft must stay."""
        if typed:
            return ""
        if getattr(ears, "fake", "") == "other":           # tests: somebody else is speaking
            return "чужой голос"
        if time.time() - brain.draft.get("t", 0) > 300:
            return "старый черновик"
        if ears is None or getattr(ears, "last_audio", None) is None:
            return ""
        if ears.media:
            import voiceprint
            if voiceprint.check(ears.last_audio, least=0.6)[0] != "owner":
                return "играет звук, не уверен, что это ты"
        else:
            import voiceprint
            if voiceprint.check(ears.last_audio, least=0.6)[0] == "other":
                return "чужой голос"
        return ""

    def other_person(text: str, d: dict) -> bool:
        """«Отправь только Фархаду», and the draft is for somebody else: nothing is sent. Every way to send passes here."""
        named = re.sub(r"\b(?:клод|да|ну|только|именно|отправ\w*|отошли|отсыл\w*|шли|сообщение|это|этот|текст|черновик|всё|равно|уже|давай|пожалуйста|"
                       r"ему|ей|контакту|новый|новое|исправленн\w*|теперь|тогда|вот|yeni|indi|mətni|hə|yalnız|göndər\w*|yolla\w*|mesaj\w*)\b", " ", text, flags=re.I)
        named = re.sub(r"[^\w\s]+", " ", named).strip()
        if not d.get("jid") or not named[:1].isupper() or len(named.split()) > 4:
            return False
        import contacts
        how, ppl = contacts.who(named)
        if how == "sure" and ppl[0][0]["jid"] == d["jid"]:
            return False
        ui("heard", text)
        d["t"] = brain.last_answer = time.time()
        brain.last_text = f"Не отправил. Черновик для {d['title'].split('· ')[-1]}, а ты сказал «{named}». Кому писать?"
        ui("answer", brain.last_text)
        return True

    def draft_handle(text: str, typed: bool = False) -> bool:
        """Owner's words while a draft waits. True = handled."""
        d = brain.draft
        text = re.sub(r"^(\W*(?:\w+\W+)?)замени\s*на\b", r"\1замени на", text, flags=re.I)   # STT: «Заменина …»
        sw = re.match(r"^\W*(?:клод\W+|нет\W+)*(?:слово\s+)?(?:замени|поменяй|исправь)\s+(?:слово\s+)?(.+?)\s+на\s+(.+?)\W*$", text, re.I)
        if d.get("jid") and sw and len(re.findall(rf"(?<!\w){re.escape(sw.group(1))}(?!\w)", d["draft"], re.I)) == 1:
            ui("heard", text)
            d["draft"] = re.sub(rf"(?<!\w){re.escape(sw.group(1))}(?!\w)", lambda _: sw.group(2), d["draft"], flags=re.I)
            d["t"] = brain.last_answer = time.time()
            brain.last_text = f"Черновик для {d['title'].split('· ')[-1]}: {d['draft']}. Отправить?"
            ui("answer", "\u2063" + brain.last_text)
            return True
        if d.get("jid") and not SEND.match(text) and not CANCEL.match(text) and not HOLD.match(text) and not YES.match(text):
            return False                                   # a change or something else: understand() decides
        if brain.edit_wait or EDIT.match(text):
            em = EDIT.match(text)
            verb, rest = (em.group(1).lower(), em.group(2).strip(" .!?,:;")) if em else ("", text.strip())
            brain.edit_wait = False
            if em and not rest:
                brain.edit_wait = True
                brain.last_answer = time.time()
                ui("status", "Что изменить?")
                return True
            direct = re.match(r"^(?:на|текст)\s*[:,]?\s*(.+)$", rest, re.I) if verb.startswith(("замени", "напиши")) else None
            if direct:
                new = re.sub(r"^[\s.,:;—-]+", "", direct.group(1)).strip(" «»\"")
                try:
                    draft_do("replace", new)
                except Exception as e:
                    ui("answer", f"Не смог заменить черновик: {e}"); return True
                brain.draft["draft"] = new
                ui("answer", f"Новый черновик: «{new}». Отправить?")
                ui("status", "Черновик готов · «отправь»")
                brain.last_answer = time.time()
                return True
            ui("heard", text)
            if d.get("jid"):
                brain.say(f"Есть неотправленный черновик «{d.get('title', '')}»: «{d['draft']}».\n"
                          f"Владелец просит изменить: «{text}». Сделай новый текст и вызови "
                          f"wa_draft(chat=«{d.get('title', '').split('· ')[-1]}», text=новый_текст). НЕ отправляй.", snapshot=False)
                return True
            brain.say(f"Есть неотправленный черновик в окне «{d.get('title', '')}»: «{d['draft']}».\n"
                      f"Владелец просит изменить: «{text}».\n"
                      f"Сделай новый текст и вызови replace_draft(hwnd={d['hwnd']}, x={d.get('x', 0)}, y={d.get('y', 0)}, text=новый_текст). "
                      f"НЕ отправляй. Ответь одной строкой: новый текст.", snapshot=False)
            return True
        if YES.match(text) and d.get("jid") and (getattr(brain, "last_text", "") or "").rstrip().endswith("тправить?") \
                and time.time() - brain.last_answer < 25:
            text = "отправь"                               # «Отправить?» … «Да»
        if SEND.match(text):
            if other_person(text, d):
                return True
            if d.get("jid") and (len(text.split()) > 4 or re.search(r"отправ(?:ил|лял|лен|ля)", text, re.I)):
                return False                               # talk about sending is not an order to send
            why = may_send(typed) if d.get("jid") else ""
            if why == "старый черновик":
                d["t"] = time.time()
                brain.last_answer = time.time()
                ui("answer", f"\u2063Черновик старый, проверь: для {d.get('title', '').split('· ')[-1]}, {d['draft'][:200]}. Отправить?")
                return True
            if why:
                log(f"send refused: {why}")
                ui("answer", f"Не отправил: {why}. Повтори «Клод, отправь»")
                return True
            ui("heard", text)
            if d.get("jid"):
                brain.draft = None                         # confirmed once: no second «отправь» can repeat it
                to = d["title"].split("· ")[-1]

                def go(d):
                    brain.sending = None
                    ok = draft_do("send", held=d)
                    brain.last_answer = time.time()
                    if ok:
                        ui("answer", f"Отправил для {to}: «{d['draft'][:80]}»")
                        ui("status", "Отправлено")
                    else:
                        brain.draft = {**d, "t": 0}        # kept, but it will be read back before another try
                        ui("status", "Не отправлено")

                def gave_up(d):
                    brain.sending = None
                    brain.draft = {**d, "t": 0}
                    ui("answer", f"Не отправил для {to}: слышу разговор. Скажи «отправь» ещё раз.")
                import outbox
                brain.sending = outbox.Outgoing(d, SEND_WAIT, go, gave_up, lambda: ears.begun if ears else 0,
                                                lambda: ears.finished if ears else 0).start()
                brain.last_text = ""
                ui("status", f"Отправляю {to}… «стоп», чтобы отменить")
            elif draft_do("send"):
                to = d.get("title", "").split("· ")[-1] if d.get("jid") else ""
                ui("answer", f"Отправил{' для ' + to if to else ''}: «{d['draft'][:80]}»")
                ui("status", "Отправлено")
                brain.draft = None
            else:
                ui("status", "Не отправлено")
            brain.last_answer = time.time()
            return True
        if CANCEL.match(text) or HOLD.match(text):
            ui("heard", text)
            if draft_do("cancel"):
                ui("answer", "Черновик удалён, ничего не отправлено")
            ui("status", "Отменено")
            brain.draft = None
            return True
        return False

    @safe
    def follow_ok(text: str) -> bool:
        import waskills
        if waskills.expecting() or waskills.wants_text(text) or re.match(r"\W*контакту\s+\w", text, re.I):
            return True                                    # «Что написать Özüm?» … «Salam»
        if (brain.draft or {}).get("jid") and time.time() - brain.last_answer < 25 or getattr(brain, "half", None) or waskills.choices():
            return True                                    # the answer to «Отправить?» / «Кому?»: understand() drops room talk
        if waskills.PENDING["then"] and time.time() - waskills.PENDING["t"] < 40 and waskills.is_choice(text):
            return True                                    # «какой из них?» … «второй»
        """Without a wake word, a phrase counts only as a reply to a question Хэнди asked,
        not as any talk in the room (that used to reach Claude and get answered)."""
        latin = len(re.findall(r"[a-z]", text, re.I)); cyr = len(re.findall(r"[а-яё]", text, re.I))
        if text.strip(" .!?,") and REPEAT.fullmatch(text.strip(" .!?,").lower()) and time.time() - LAST.get("act_t", 0) < 60:
            return True                                    # «ещё» right after a scroll/seek/volume step
        if getattr(brain, "pending_verb", None) and time.time() - brain.pending_verb[0] < 10:
            return True                                    # «открой» … «YouTube»: the object may be Latin
        if latin > cyr or len(re.findall(r"\w+", text)) == 0:
            return False                                   # garbage from noise / English mishearing
        if re.search(r"\bне\s+(?:за|от|с|вы|в|по|пере|про)?\w*(?:лся|лась|лось|л|ло|ла|ли|ет|ют|ается|ается)\b|\bне\s+(?:работает|получилось|сработало|то)\b|\bошиб", text, re.I) \
                and len(re.findall(r"\w+", text)) <= 8:
            return True                                    # «Он не закрылся» right after an action
        if text.rstrip().endswith("?") and len(re.findall(r"\w+", text)) <= 8:
            return True                                    # «Что в промоакциях?» right after an answer
        asked = (getattr(brain, "last_text", "") or "").rstrip().endswith("?")
        return asked or bool(getattr(brain, "pending_verb", None))

    def understand(text: str, orig: str, woke: bool) -> str:
        """Claude turns the phrase into one exact command; this code checks it and does it.
        "done" | "ignored" (not for me) | "agent" (look at the screen / talk) | "off" (no answer: old way)."""
        import hearing, nlu, waskills
        t0 = time.time()
        d = brain.draft if (brain.draft or {}).get("jid") else None
        half = getattr(brain, "half", None)
        if half and time.time() - half["t"] > 60:
            half = brain.half = None
        other = hearing.RAW["text"] if time.time() - hearing.RAW["t"] < 20 else ""
        q = {"heard": text, "wake": woke, "ago": round(min(999, time.time() - brain.last_answer)), "now": time.strftime("%Y-%m-%d %H:%M, %A")}
        if other and other.lower().strip(" .!?") != orig.lower().strip(" .!?"):
            q["heard2"] = other
        if time.time() - brain.last_answer < 90 and getattr(brain, "last_text", ""):
            q["said"] = brain.last_text[:200]
        import music
        asked = getattr(brain, "asked", None)
        if music.describes(text) or music.fresh() or asked and time.time() - asked[0] < 40 and music.describes(asked[1]):
            q.update(music.about())
        if asked and time.time() - asked[0] < 40:
            q["before"] = asked[1]
        who = d["title"].split("· ")[-1] if d else ""
        if d or half:
            q["draft"] = {"to": who, "text": (d["draft"] if d else half["text"])}
        names = nlu.names_for(text, other)
        if who and who not in names:
            names.append(who)
        if names:
            q["names"] = names
        kn = nlu.known(text, other)
        if kn:
            q["known"] = kn
        if os.environ.get("VH_HERE", nlu.here()):
            q["here"] = os.environ.get("VH_HERE", nlu.here())
        if waskills.choices():
            q["choices"] = waskills.choices()
            q["said"] = "Кому из них?"
        wait = waskills.pending_text()
        rt = nlu.retold(text) if d or wait is not None else None
        rn = rt[:2] if rt else nlu.renamed(text) if d or wait is not None else None
        if rn:                                             # the reply is only a name: the sound decides, no model needed
            import contacts
            no, name = rn
            body = rt[2] if rt else d["draft"] if d else wait
            how, ppl = contacts.who(name)
            left = [x for x in ppl if not contacts.is_denied(text, x[1])]
            if len(left) < len(ppl) or how == "sure" and contacts.denied(text) and contacts.like(name, ppl[0][1]) < 0.87:
                ppl, how, no = left, "ask" if left else "none", True      # «Именно Эльвин Киа, не Эльнур»: never Эльнур
            log(f"name «{name}»: {how} {[n for _, n in ppl]}")
            if how == "sure":
                brain.draft = brain.half = None
                waskills.PENDING["then"] = None
                say = waskills._make(body)((ppl[0][0]["jid"], ppl[0][0]["names"][0]))
            elif how == "ask":
                brain.draft = brain.half = None
                say = waskills.offer(ppl, name, body)
            elif no:
                brain.draft = waskills.PENDING["then"] = None
                if body:
                    brain.half = {"t": time.time(), "text": body}
                say = f"Не нашёл контакт «{name}». Назови имя ещё раз или последние 4 цифры номера."
            else:
                say = None
            if say:
                brain.last_answer = time.time()
                brain.last_text = say
                ui("answer", say)
                ui("status", "Готово")
                return "done"
        om = re.match(r"^\W*(?:(?:клод|нет|не\s+\w+)\W+)*друг(?:ому|ой|ого)\s+(\w+)\W*$", text, re.I) if d else None
        if om:                                             # «Нет, другому Камрану»: the same name, another person
            import contacts
            rest = [p for p, _ in contacts.by_name(om.group(1))[0] if p["jid"] != d["jid"]]
            rest = list({p["jid"]: p for p in rest}.values())[:4]
            if rest:
                body, brain.draft, brain.half = d["draft"], None, None
                say = waskills._make(body)((rest[0]["jid"], rest[0]["names"][0])) if len(rest) == 1 else waskills.offer([(p, 0) for p in rest], om.group(1), body)
                brain.last_answer = time.time()
                brain.last_text = say
                ui("answer", say)
                return "done"
        dk = nlu.dictated(text) if wait is None else None
        if dk and d:                                       # «…Вюгару Кафель другой текст приезжай»
            dk = dk[0], re.sub(r"^(?:другой|новый|yeni|başqa)\s+(?:текст|mətn|mesaj)\W+(?=\w)", "", dk[1], flags=re.I)
        if dk:                                             # the name is certain by sound, the rest is his text word for word
            who_p, body = dk
            log(f"dictated: {who_p['names'][0]} | {body}")
            brain.draft = brain.half = None
            waskills.PENDING["then"] = waskills.EXPECT["c"] = None
            say = waskills._make(body)((who_p["jid"], who_p["names"][0]))
            brain.last_answer = time.time()
            brain.last_text = say
            ui("answer", say)
            ui("status", "Черновик · «отправь» или «отмена»")
            return "done"
        ui("status", "Понимаю…")
        a = mind.ask(q)
        if a is None:
            return "off"
        log(f"nlu {time.time() - t0:.1f}s: {json.dumps(a, ensure_ascii=False)}")
        nlu.spoken(a, text, other)
        if a.get("do") == "message" and a.get("text"):
            a["text"] = nlu.verbatim(str(a["text"]), text, other)
            if len(re.findall(r"напиши", text, re.I)) == 1:
                a["text"] = re.sub(r"^напиши\s+(?=\w)", "", a["text"], flags=re.I)
            if d:
                a["text"] = re.sub(r"^(?:другой|новый|yeni|başqa)\s+(?:текст|mətn|mesaj)\W+(?=\w)", "", a["text"], flags=re.I)
            ws = a["text"].split()
            import contacts
            if len(ws) > 1 and a.get("by") and contacts.people():
                how1, p1 = contacts.who(str(a["by"]))
                if p1 and contacts.maybe_surname(str(a["by"]), a["text"], p1[0][0]):
                    a["by"], a["text"] = f"{a['by']} {ws[0]}", " ".join(ws[1:])
        r = nlu.resolve(a)

        if d and r[0] in ("edit", "draft") and re.search(r"(?:поисков|адресн)\w+\s+стро|\bв\s+поиск", text, re.I):
            d["t"] = 0                                     # «Напиши здесь в поисковой строке…» is about the screen, not the message
            return "agent"
        if d and r[0] in ("edit", "draft") and r[1]:
            import contacts
            if contacts.denied(text) and not a.get("cands") and contacts.is_denied(text, r[1]):
                brain.half, brain.draft = {"t": time.time(), "text": d["draft"]}, None
                brain.last_answer = time.time()
                brain.last_text = "Такого контакта не нашёл. Назови имя ещё раз или последние 4 цифры номера."
                ui("answer", brain.last_text)
                return "done"
        if d and r[0] not in ("edit", "draft", "none", "hold", "send", "cancel"):
            d["t"] = 0                                     # the talk went elsewhere: «отправь» reads the draft back first
        brain.asked = (time.time(), text) if r[0] == "ask" and len(r) > 1 else None

        def answer(t: str, status: str = "Готово") -> str:
            brain.last_answer = time.time()
            brain.last_text = t
            ui("answer", t)
            ui("status", status)
            return "done"

        def write(to: str, body: str) -> str:
            brain.draft = None                             # an old draft never survives a new message or a new person
            brain.half = None
            waskills.PENDING["then"] = None
            if not body:
                return answer(waskills.draft(to, "", strict=True) if to else "Что написать и кому?")
            if not to:
                brain.half = {"t": time.time(), "text": body}
                return answer(f"Кому написать «{body[:80]}»?", "Кому?")
            if not __import__("wa").available():
                return "agent"
            if nlu.FIX.search(text) and len(to.split()) > 1:        # «Камилу Бетон нужно пятнадцать, ой, двадцать»: «Бетон» is the name, not the text
                import contacts
                how_p, ppl_p = contacts.who(to)
                cut = contacts.surname_end(body, ppl_p[0][0]) if how_p == "sure" else 0
                if cut and len(re.findall(re.escape(body[:cut].strip()), text, re.I)) == 1 and re.search(r"\w", body[cut:]):
                    body = body[cut:].strip(" ,")
            return answer(waskills.draft(to, body, strict=True), "Черновик · «отправь» или «отмена»")
        if r[0] == "none":
            return "agent" if woke else "ignored"
        if r[0] == "send":
            if not d:
                return answer("Неотправленного черновика нет. Кому и что написать?" if not waskills.choices() else "Сначала выбери, кому: " + ", ".join(waskills.choices()) + "?")
            if not re.search(r"отправ|отсыл|отошл|шли|\bsend\b|göndər|yolla", text, re.I) or re.search(r"\bне\b|пока|göndərmə", text, re.I):
                return answer(f"\u2063Черновик для {who}: {d['draft'][:200]}. Отправить?")   # Claude alone never sends
            if other_person(text, d):
                return "done"
            draft_handle("отправь", False)
            return "done"
        if r[0] == "cancel":
            waskills.PENDING["then"] = waskills.EXPECT["c"] = brain.half = None
            if d:
                draft_handle("отмена", False)
                return "done"
            return answer("Хорошо, отменил.")
        if r[0] == "hold":
            if d and not re.search(r"\bне\b|\bнет\b|подожд|погод|пока|потом|стоп|остав|gözlə|hələ|saxla|yox", text, re.I):
                d["t"] = 0                                 # he did not say «wait»: read it back before sending
            return answer("Хорошо, не отправляю. Черновик ждёт." if d else "Хорошо, жду.")
        if r[0] == "pick":
            got = waskills.choose(r[1] - 1)
            return answer(got or "Кому из них: " + ", ".join(waskills.choices()) + "?")
        if r[0] == "edit" and d and r[1] and r[1] != who and r[2].strip(" .") == d["draft"].strip(" .") \
                and d["draft"].strip(" .").lower() not in text.lower() \
                and re.search(r"напиши|отправь|\byaz\b", text, re.I) and not re.search(r"тоже|то\s*же|лучше|вместо|\bнет\b|\bне\b|eyni|yox", text, re.I):
            return write(r[1], "")                         # «напиши Наргиз» starts a new message, the old text is not for her
        if r[0] in ("draft", "edit"):
            if d and r[1] and who and re.search(r"\bдруг(?:ой|ому|ого)\b|\bdigər|\bo biri", text, re.I):
                import contacts                            # «нет, другому Камрану» when there are only two of them
                rest = {p["jid"]: n for p, n in contacts.by_name(r[1].split()[0])[0] if p["jid"] != d["jid"]}
                if len(rest) == 1 and who.split()[0].lower() == r[1].split()[0].lower():
                    r = (r[0], next(iter(rest.values())), r[2], False, r[4])
            if r[1] and a.get("cands") and r[1] != who:
                body = r[2] or (d["draft"] if d and r[0] == "edit" else "")
                brain.draft = brain.half = None
                return answer(waskills.offer(a["cands"], r[4], body))
            if r[0] == "edit" and not r[1] and str(a.get("to") or "").strip() not in ("", who):
                return write("", r[2] or (d["draft"] if d else ""))      # another person was meant: never fall back to the old one
            return write(r[1] or (who if r[0] == "edit" else ""), r[2] or (d["draft"] if d and r[0] == "edit" else ""))
        if r[0] == "ask" and len(r) > 1:
            if d and re.search(r"отправ", r[1], re.I):     # my own question, so that «да» after it means what it says
                d["t"] = time.time()
                return answer(f"\u2063Черновик для {who}: {d['draft'][:200]}. Отправить?")
            return answer(r[1])
        if r[0] == "act" and r[1].kind == "x_dictate" and q.get("here"):
            r = ("act", type(r[1])("compose", app="here", text=r[1].text))   # typed into a chat: a draft that waits for «отправь»
        if r[0] == "act":
            if r[1].kind in ("x_ph_call", "x_shutdown"):   # a call or a shutdown on a guess: ask first
                brain.ask_act = (time.time(), r[1])
                log(f"route: {r[1]} (waits for his yes)")
                return answer(f"Позвонить {r[1].text}?" if r[1].kind == "x_ph_call" else "Выключить компьютер?")
            done = quick(text, r[1])
            if done:
                return answer(f"{done} · {time.time() - t0:.1f} с")
        return "agent"

    def handle_az(text: str, orig: str) -> None:
        """An Azerbaijani command: simple ones locally (answer in Azerbaijani), the rest to Claude."""
        import telemetry, azlang, router
        if brain.busy:
            ui("ignored", "(занят) " + text); return
        ui("heard", text)
        t0 = time.time()
        ru = azlang.to_russian(text)
        act = router.parse(ru) if ru else None
        if azlang.local_ok(act):
            done = quick(ru)
            if done:
                say = azlang.answer_ru_to_az(done)
                telemetry.record(orig, "local", norm=ru, route=LAST["route"], ms=(time.time() - t0) * 1000,
                                 result=done, ok=not LAST["fail"], fix="az")
                brain.last_answer = time.time()
                ui("answer", f"{say} · {time.time() - t0:.1f} с")
                ui("status", "Hazır")
                return
        u = understand(text, orig, brain.woke)
        if u in ("done", "ignored"):
            telemetry.record(orig if u == "done" else "", "nlu" if u == "done" else "ignored", norm=text, ms=(time.time() - t0) * 1000, fix="az")
            if u == "ignored":
                ui("ignored", text)
            return
        brain.rec = {"asr": orig, "norm": text, "t0": t0, "tools": [], "fix": "az"}
        brain.say(text + "\n\n(Владелец говорит по-азербайджански. Выполни просьбу и ответь ТОЛЬКО по-азербайджански, "
                         "латиницей, одной-двумя короткими фразами. Черновики сообщений — на том языке, на котором он диктует.)")

    def handle_en(text: str, orig: str) -> None:
        """An English command: simple ones locally (answer in English), the rest to Claude in English."""
        import telemetry, enlang, router
        if brain.busy:
            ui("ignored", "(busy) " + text); return
        ui("heard", text)
        t0 = time.time()
        if VISUAL.search(text):
            log("route: visual → Claude (en)")
            brain.say(text + enlang.NOTE + "\n(Это задача для глаз и рисования: используй see / camera / draw / paint, как в правилах.)")
            return
        ru = enlang.to_russian(text)
        act = router.parse(ru) if ru else None
        if enlang.local_ok(act):
            done = quick(ru)
            if done:
                say = enlang.answer_ru_to_en(done)
                telemetry.record(orig, "local", norm=ru, route=LAST["route"], ms=(time.time() - t0) * 1000,
                                 result=done, ok=not LAST["fail"], fix="en")
                brain.last_answer = time.time()
                ui("answer", f"{say} · {time.time() - t0:.1f} с")
                ui("status", "Ready")
                return
        u = understand(text, orig, brain.woke)
        if u in ("done", "ignored"):
            telemetry.record(orig if u == "done" else "", "nlu" if u == "done" else "ignored", norm=text, ms=(time.time() - t0) * 1000, fix="en")
            if u == "ignored":
                ui("ignored", text)
            return
        brain.rec = {"asr": orig, "norm": text, "t0": t0, "tools": [], "fix": "en"}
        brain.say(text + enlang.NOTE)

    def chirp() -> None:
        """A short soft tone: «I heard my name, go on» (no speech, so the microphone stays open)."""
        if mouth.enabled:
            import winsound
            threading.Thread(target=lambda: winsound.Beep(880, 90), daemon=True).start()

    def handle(text: str, typed: bool = False) -> None:
        import telemetry, azlang
        lang, LANG["now"] = LANG["now"], "ru"
        if typed:
            import enlang
            lang = "az" if azlang.is_az_text(text) else "en" if enlang.is_en_text(text) else "ru"
        azlang.LAST = lang
        orig = text
        if lang == "en":                                   # English: wake word as «Клод», control words as the Russian ones
            import enlang
            w = enlang.WAKE_EN.match(text)
            body = text[w.end():] if w else text
            ctl = {"stop": "стоп", "cancel": "отмена", "send": "отправь", "send it": "отправь", "yes": "да", "no": "нет",
                   "don't send": "не отправляй", "read the draft": "прочитай черновик", "be quiet": "молчи",
                   "speak": "говори", "continue": "продолжай", "go on": "продолжай"}.get(body.strip(" .!?,").lower())
            if ctl:
                text = ("Клод, " if w else "") + ctl
            elif w:
                text = "Клод, " + body
        if re.search(r"(?:открой|покажи|настрой)\w*\s+подключени|(?:open|show)\s+(?:the\s+)?connections|bağlantılar\w*\s+aç", text, re.I):
            ui("heard", text)
            ui("connect", "")
            ui("answer", "Открыл окно подключений." if lang != "en" else "Opened the connections window.")
            return
        try:
            import onboarding
            ob = onboarding.control(text, lang)
        except Exception:
            ob = None
        if ob:
            ui("heard", text)
            ui("answer", ob)
            return
        if re.search(r"^\W*(?:клод\W+|брат\W+)?(?:убери|сотри|очисти|удали)\s+(?:все\s+)?(?:пометки|рисунки|рисунок|стрелки|подсказки)\W*$|"
                     r"^\W*(?:hey\s+)?(?:claude\W+)?(?:clear|remove)\s+(?:the\s+)?(?:drawings|marks|annotations)\W*$", text, re.I):
            ui("heard", text)
            ui("clear_overlay", "")
            ui("answer", "Пометки убрал." if lang != "en" else "Cleared the drawings.")
            return
        if re.search(r"^\W*(?:клод\W+|брат\W+)?(?:обновись|обнови\s+себя|проверь\s+обновлени\w*|update\s+yourself|check\s+for\s+updates)\W*$", text, re.I):
            ui("heard", text)
            def upd():
                try:
                    import updater
                    r = updater.update(log)
                except Exception as e:
                    r = f"Обновление не удалось: {e.__class__.__name__}."
                ui("answer", r)
                if r.startswith("Обновил"):
                    time.sleep(4)
                    os._exit(3)                            # the watchdog starts the new version
            threading.Thread(target=upd, daemon=True).start()
            return
        if re.search(r"настройки\s+(?:помощника|клода|хэнди)|(?:открой|покажи)\s+(?:свои|твои|мои)\s+настройки|assistant\s+settings|(?:open|show)\s+(?:your|my)\s+settings", text, re.I):
            ui("heard", text)
            ui("settings", "")
            ui("answer", "Открыл окно настроек.")
            return
        if STOP_WORDS.search(text) and len(text.split()) <= 3:
            import waskills
            waskills.EXPECT["c"] = None
            waskills.PENDING["then"] = None
        if QUIET.match(text) and not brain.busy:              # the player only: a waiting message is not touched, whoever says it
            import music
            if not typed and getattr(ears, "fake", "") == "other" and not ((ears and ears.media) or music.fresh(3600)):
                ui("ignored", "(чужой голос) " + text)
                return
            if not (re.fullmatch(r"\W*(?:\w+\W+)?(?:пауза|тише)\W*", text, re.I) and (brain.draft or "тише" in text.lower()) and not ((ears and ears.media) or music.fresh(3600))):
                import router
                a = router.parse("сделай тише" if re.search(r"тише", text, re.I) else "выключи звук" if re.search(r"звук", text, re.I) else "останови музыку")
                if a:
                    ui("heard", text)
                    ui("answer", quick(text, a) or "Не получилось.")
                    telemetry.record(orig, "quiet", route="local")
                    return
        if not getattr(brain, "sending", None) and brain.draft and not brain.busy and draft_aside(text):
            telemetry.record(orig, "draft", route="draft")
            return
        if not brain.draft and not getattr(brain, "sending", None) and re.search(r"черновик", text, re.I) and READ.match(text):
            ui("heard", text)
            ui("answer", "Черновика нет. Кому и что написать?")
            brain.last_answer = time.time()
            return
        if not getattr(brain, "sending", None) and STOP_WORDS.search(text) and not re.search(r"mətn|olduğu|qaralama", text, re.I) and (brain.busy or mouth.busy or brain.draft or brain.pending_verb
                                         or len(re.findall(r"\w+", text)) <= 3):
            if brain.draft and not brain.busy:              # a typed draft waits: erase it, don't leave it
                try:
                    if draft_do("cancel"):
                        ui("answer", "Черновик удалён.")
                except Exception as e:
                    log(f"draft cancel failed: {e!r}")
            mouth.stop()
            brain.half = brain.ask_act = brain.pending_verb = None
            if not brain.busy:                              # nothing runs: no need to restart Claude
                brain.draft, brain.edit_wait, brain.last_text = None, False, ""
                ui("status", "Отменено")
            else:
                brain.stop()                                # local, no wake word, no Claude
            telemetry.record(orig, "stop", route="stop"); return
        if SILENT.match(text):
            mouth.stop(); mouth.enabled = False
            ui("answer", "Молчу. Скажи «говори», чтобы вернуть голос"); return
        vm = re.search(r"\bголос\w*\s+(ксени\w*|бая|баи|бай\w*|айдар\w*|евгени\w*|женя)", text, re.I)
        if vm:
            v = vm.group(1).lower()
            spk = "baya" if v.startswith("ба") else "aidar" if v.startswith("айд") else "eugene" if v.startswith(("евг", "жен")) else "xenia"
            open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "speaker.txt"), "w", encoding="utf-8").write(spk)
            mouth.enabled = True
            ui("answer", "Теперь я говорю этим голосом"); return
        if SPEAK.match(text):
            mouth.enabled = True
            ui("answer", "Хорошо, снова говорю"); return
        if brain.draft and re.search(r"\bкому\b.{0,12}\b(?:на)?пи(?:сал|шешь)|\bкому\s+(?:это|черновик)", text, re.I):
            who = brain.draft.get("title", "").replace("WhatsApp · ", "") or "открытый чат"
            ui("answer", f"Это черновик для: {who}. Ещё не отправлен. Отправить или отмена?")
            brain.draft["t"] = brain.last_answer = time.time()
            return
        going = getattr(brain, "sending", None)
        if going and (STOP_WORDS.search(text) or CANCEL.match(text) or HOLD.match(text) or re.match(r"^\W*(?:клод\W+)?(?:нет|стой|подожди|yox)\b", text, re.I)):
            won = going.cancel()
            brain.sending = None
            ui("heard", text)
            drop = bool(DELETE.search(text))
            if won and not drop:
                brain.draft = {**going.draft, "t": 0}          # kept, and read back before another try
            ui("answer", ("Остановил и удалил, ничего не отправлено." if drop else "Остановил, не отправлено. Черновик ждёт.") if won else "Не успел: сообщение уже ушло.")
            brain.last_answer = time.time()
            rest = re.sub(r"^\W*(?:(?:клод|нет|не|стой|стоп|подожди|погоди|yox|dur)(?!\w)\W*)+", "", text, flags=re.I)
            if not won or drop or len(rest.split()) < 2 or KEEP.search(text) or re.search(r"уточн|подума|провер|должен|сначала", rest, re.I):
                return
            text = rest                                        # «Стой, в восемь тридцать, исправь время»: the change itself
        aa, brain.ask_act = getattr(brain, "ask_act", None), None
        if aa and time.time() - aa[0] < 25 and YES.match(text):
            ui("heard", text)
            ui("answer", quick(text, aa[1]) or "Не получилось.")
            brain.last_answer = time.time()
            return
        if brain.draft and not brain.busy and draft_handle(text, typed):
            telemetry.record(orig, "draft", route="draft")
            return
        if not brain.draft and not brain.busy and SEND.match(text) and (WAKE.match(text) or time.time() - brain.last_answer < 60):
            import waskills
            ui("heard", text)
            brain.last_answer = time.time()
            ui("answer", "Сначала выбери, кому: " + ", ".join(waskills.choices()) + "?" if waskills.choices() else
               "Отправлять нечего: черновика нет. Кому и что написать?")
            return
        import fix, catalog, hearing
        text = re.sub(r"^\W*(?:хорошо|окей|ок|так|ну|слушай|давай)\W+(?=\w+\W)", lambda m: "" if WAKE.match(text[m.end():]) else m.group(0), text, flags=re.I)
        repaired = None if lang == "az" else hearing.correction(WAKE.sub("", text, count=1))
        if repaired:                                       # «не Вюрсель, а Vercel»: learn it and redo the last phrase
            log(f"corrected: {repaired}")
            text = "Клод, " + WAKE.sub("", repaired, count=1)
        text = re.sub(r"(?<!\w)(останови|выключи)(?:м|те)(?=\s+(?:музык|песн|видео))", r"\1", text, flags=re.I)      # «остановим музыку»
        text = fix.fix_verb(text)
        m = WAKE.match(text)
        media = not typed and ears is not None and ears.media
        if media and getattr(ears, "last_audio", None) is not None:
            try:
                import voiceprint
                if voiceprint.check(ears.last_audio)[0] == "owner":
                    media = False                          # music is on, but it is his voice: the usual rules
            except Exception as e:
                log(f"voiceprint failed: {e!r}")
        woke = m is not None
        loose = False
        if m is None and re.search(r"(?:точка|dot)\s+(?:ком|com|аз|az)\b", text, re.I):
            m = re.match(r"", text)                    # a spoken web address is always a command
        if m is None and lang == "az" and not media and azlang.CMD_END.search(text.strip()):
            m = re.match(r"", text)                    # «YouTube-u aç»: an Azerbaijani command verb at the end
        if m is None and HEAR_ME.search(text) and len(text.split()) <= 8:
            m = re.match(r"^\W*(?:вот\W+)?", text, re.I)    # «Вот, ты меня слышишь?» («Клод» misheard)
        if m is None and __import__("music").wish(text):
            m = re.match(r"", text)                    # «Семейное, приятное», «что-нибудь другое» while his music plays
        if m is None and media and __import__("music").fresh(120) and re.search(r"\w{4,}", text) and len(text.split()) <= 12 and not QUIET.match(text) and not COMMAND.match(text):
            m, loose = re.match(r"", text), True       # «Это энергично, ты считаешь?» over the song: only his sure voice, understanding decides
        if m is None and not media and __import__("music").describes(text) and len(text.split()) <= 30:
            m = re.match(r"", text)
        if m is None and COMMAND.match(text):
            m = re.match(r"^\W*(?:вот|ну|значит|так)?[\s,.!]*", text, re.I)   # command verb: no wake word needed
        if m:
            text = text[m.end():].strip()
            if not text:
                brain.last_answer = time.time()
                brain.called = time.time()                 # the next phrase is for me, whatever it is
                ui("status", "Да? Говорите…")
                chirp()
                return
        elif not typed and time.time() - getattr(brain, "called", 0) < 12 and re.search(r"\w{4,}|\w{2,}\W+\w{2,}", text):
            brain.called = 0                               # «Клод.» … «Привет!» in two phrases
        elif media and not (getattr(brain, "pending_verb", None) or brain.draft):
            ui("ignored", "(видео) " + text)               # a film or a song is talking, not he
            return
        elif not typed and lang == "az" and time.time() - brain.last_answer <= FOLLOW_UP \
                and azlang.QUESTION.search(text) and 2 <= len(re.findall(r"\w{2,}", text)) <= 10:
            pass                                       # an Azerbaijani question right after an answer
        elif not typed and time.time() - brain.last_answer <= FOLLOW_UP and not follow_ok(text) \
                and len(re.findall(r"\w{2,}", text)) >= 2 and not getattr(brain, "busy", False):
            loose = True                                   # right after an answer: maybe for me; only understanding may decide
        elif not typed and re.match(r"^\W*вот\W", text, re.I) and 3 <= len(re.findall(r"\w+", text)) <= 10 and not getattr(brain, "busy", False):
            loose = True                                   # «Клод» is often heard as «Вот»: only in his voice, and understanding decides
        elif not typed and time.time() - brain.last_answer > FOLLOW_UP:
            ui("ignored", text)
            log(f"ignored: age {time.time() - brain.last_answer:.1f}s, last «{(getattr(brain, 'last_text', '') or '')[-40:]}», pending {getattr(brain, 'pending_verb', None)}")
            brain.context = (time.time(), text)
            telemetry.record("", "ignored")
            return
        if not typed and not woke and not brain.draft and __import__("contacts").to_somebody(text):
            ui("ignored", "(не мне) " + text)              # «Айгюн, напиши мне адрес»: he asks Aygün, not the assistant
            return
        quiet = bool(QUIET.match(text))
        if quiet and m is None:
            woke = True
        if not typed and getattr(ears, "fake", "") == "other" and not quiet:
            ui("ignored", "(чужой голос) " + text)
            return
        if not typed and ears is not None and getattr(ears, "last_audio", None) is not None:
            try:
                import voiceprint
                verdict, sc, vec = voiceprint.check(ears.last_audio)
                if verdict == "other" and not STOP_WORDS.search(text) and not quiet:
                    log(f"voice: not the owner ({sc:.2f}) — ignored")
                    ui("ignored", "(чужой голос) " + text)
                    return
                if loose and verdict != "owner":
                    ui("ignored", "(не уверен, что мне) " + text)
                    ears.last_audio = None
                    return
                if woke and verdict in ("learning", "owner") and len(ears.last_audio) >= RATE \
                        and os.environ.get("VH_TEST") != "1":          # test voices must not become the owner
                    voiceprint.learn(vec)
                if verdict != "learning":
                    log(f"voice: {verdict} {sc:.2f}")
            except Exception as e:
                log(f"voiceprint failed: {e!r}")
            ears.last_audio = None
        import waskills
        if not woke and waskills.wants_text(text):
            ui("heard", orig)
            ui("answer", waskills.take_text(orig))
            brain.last_answer = time.time()
            return
        if waskills.expecting():
            import router
            if woke and router.parse(text):
                waskills.EXPECT["c"] = None                # he changed his mind: a new command
            else:
                msg = WAKE.sub("", orig, count=1).strip()
                ui("heard", msg)
                ui("answer", waskills.finish(msg))
                ui("status", "Черновик готов · «отправь» или «отмена»")
                brain.last_answer = time.time()
                return
        text = re.sub(r"\?\s+(?=\w)", ": ", text)       # STT puts «?» mid-phrase: «по-английски? Спасибо»
        if re.fullmatch(r"\W*(?:продолжай|продолжи|дальше|доделай|давай\s+дальше|davam\s+et|davam)\W*", text, re.I) \
                and time.time() - getattr(brain, "paused", 0) < 300 and getattr(brain, "last_task", None):
            brain.paused = 0
            task = brain.last_task[1].split("\n\n[Сейчас на экране")[0]
            brain.rec = {"asr": orig, "norm": "продолжи", "t0": time.time(), "tools": [], "fix": "resume"}
            brain.say(task + "\n\n(Ты начал это делать, но владелец перехватил мышь/клавиатуру, и тебя остановили. "
                             "Посмотри на экран и доделай с того места, где остановился. Что уже сделано — не повторяй.)")
            return
        brain.woke = woke
        if lang == "az":
            handle_az(text, orig)
            return
        if lang == "en" and not re.search(r"[а-яё]", text, re.I):
            handle_en(text, orig)
            return
        text, note = fix.normalize(text, catalog.resolve)
        if note:
            log(f"fixed: {note}")
        pv = getattr(brain, "pending_verb", None)
        if pv and time.time() - pv[0] < 10:
            text = f"{pv[1]}: {text}" if pv[1].lower().startswith("переведи") else f"{pv[1]} {text}"
        brain.pending_verb = None
        if re.fullmatch(r"\W*(открой|запусти|напиши|найди|зайди|перейди|покажи|включи)\W*", text, re.I):
            brain.pending_verb = (time.time(), text.strip(" .,!?"))
            brain.last_answer = time.time()
            ui("status", f"{text.strip(' .,!?').capitalize()} — что?")
            return
        if re.fullmatch(r"\W*переведи(?:\s+(?:это|мне))?\s+на\s+\w+(?:\s+язык)?\W*", text, re.I):   # no text yet: ask, stay in Russian
            brain.pending_verb = (time.time(), text.strip(" .,!?"))
            brain.last_answer = time.time()
            ui("answer", "Что перевести?")
            ui("status", "Переведи — что?")
            return
        ctx = getattr(brain, "context", None)
        extra = f"\n(перед этим владелец сказал: «{ctx[1]}»)" if ctx and time.time() - ctx[0] < 20 and not typed else ""
        brain.context = None
        if brain.busy:
            ui("ignored", "(занят) " + text); return
        ui("heard", text)
        hearing.LAST.update(text=text, t=time.time())
        t0 = time.time()
        try:
            import memory
            sorry = memory.complaint(text)
        except Exception:
            sorry = None
        if sorry:
            ui("answer", sorry)
            return
        if VISUAL.search(text):                            # camera, «покажи, куда нажать», drawing: only Claude can (see/camera/draw)
            log("route: visual → Claude")
            brain.rec = {"asr": orig, "norm": text, "t0": t0, "tools": [], "fix": note or ""}
            brain.say(text + extra + "\n(Это задача для глаз и рисования: используй see / camera / draw / paint, как в правилах.)")
            return
        import router
        act = None
        try:
            act = router.parse(spoken_domain(text))
        except Exception as e:
            log(f"router failed: {e!r}")
        # Rules act alone only when the meaning is certain. Free text for someone, words without «Клод» that could be
        # said to a person, and anything said while a draft waits go through understanding first.
        writes = act is not None and (act.kind == "compose" or act.kind == "x_wa" and act.text in ("write", "again"))
        if typed:
            sure = True
        elif __import__("music").describes(text):
            sure = False                                   # «включи музыку под настроение…»: what he feels needs understanding
        elif act is None or loose:
            sure = False
        elif brain.draft or getattr(brain, "half", None) or waskills.choices():
            sure = act.kind == "x_wa" and act.text == "choice"
        else:
            sure = not (act.kind == "compose" and act.app == "here") and (woke or not writes)
            if act.kind == "compose" and act.app == "whatsapp" and act.target and __import__("wa").available():
                sure = False                               # nobody of that name in the contacts: do not type it on the screen
            if sure and act.kind == "x_wa" and act.text == "write":
                try:                                       # «Камрану с работы …»: which one, and where the text starts
                    sure = waskills.pick(act.target) is not None and not re.search(r"\s\w{1,2}$", act.target)
                except waskills.Ambiguous:                 # one plain name: the contact search asks better by itself
                    sure = len(act.target.split()) == 1
                import contacts
                import nlu
                if nlu.FIX.search(text) or contacts.second_name(act.target, act.combo):
                    sure = False                           # «в семь, ой нет, в восемь»; «Лейле | Анбар товар приехал»
        if not sure:
            u = understand(text, orig, woke or bool(MINE.match(text)))
            if u in ("done", "ignored"):
                telemetry.record(orig if u == "done" else "", "nlu" if u == "done" else "ignored", norm=text, ms=(time.time() - t0) * 1000, fix=note or "")
                if u == "ignored":
                    ui("ignored", text)
                return
            if u == "off" and loose:
                return
            if u == "agent" and act is not None and act.kind != "compose":
                act = None
            if u == "off" and (writes or brain.draft):     # Claude is silent: never guess with people's messages
                if loose:
                    return
                ui("answer", "Не понял. Повтори, пожалуйста: кому и что написать?")
                brain.last_answer = time.time()
                return
        done = quick(text) if sure or u == "off" else None
        brain.last_text = ""
        if done:
            telemetry.record(orig, "local", norm=text, route=LAST["route"], ms=(time.time() - t0) * 1000,
                             result=done, ok=not LAST["fail"], fix=note or "")
            brain.last_answer = time.time()
            brain.last_text = done
            ui("answer", f"{done} · {time.time() - t0:.1f} с")
            if done.endswith("отправить?"):
                ui("status", "Черновик готов · «отправь» или «редактируй»")
            else:
                ui("status", "Готово")
            return
        brain.rec = {"asr": orig, "norm": text, "t0": t0, "tools": [], "fix": note or ""}
        head = early_step(text) if sure or u == "off" else None                      # «открой почту и прочитай…»: open it now, Claude does the rest
        if head:
            extra += f"\n(Первый шаг «{head[0]}» уже сделан сразу, без тебя: {head[1]}. Не повторяй его — делай остальное.)"
        import skills2
        rl = skills2.reply_lang()
        if rl != "ru":
            extra += {"en": "\n(Владелец просил говорить по-английски: ответь ТОЛЬКО по-английски, коротко.)",
                      "tr": "\n(Ответь ТОЛЬКО по-турецки, коротко.)",
                      "az": "\n(Ответь ТОЛЬКО по-азербайджански, коротко.)"}.get(rl, "")
        brain.say(text + extra)                      # earlier words only as a hint for Claude, never for quick()

    def toggle_mic():
        if ears:
            ears.paused = not ears.paused
            w.mic(not ears.paused)

    w = Widget(root, on_text=lambda t: threading.Thread(target=handle, args=(t, True), daemon=True).start(),
               on_mic=toggle_mic, on_stop=lambda: (mouth.stop(), brain.stop()))
    ears = Ears(lambda t: handle(t))
    threading.Thread(target=_heartbeat, args=(ears,), daemon=True).start()
    ears.mute = lambda: mouth.busy
    ears.on_barge = mouth.stop
    ears.on_start = lambda: None if mouth.busy else brain.prefetch()
    ears.dictating = lambda: bool(brain.edit_wait)
    try:
        import catalog
        catalog.prewarm()
    except Exception as e:
        log(f"prewarm failed: {e!r}")

    def targets():
        """hands.py tells us where it is about to click (UDP 47811)."""
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for _ in range(30):                     # the previous copy may still be closing after a restart
            try:
                sock.bind(("127.0.0.1", 47811)); break
            except OSError:
                time.sleep(1)
        else:
            return
        while True:
            data, _ = sock.recvfrom(65507)
            try:
                raw = data.decode("utf-8")
                import abort
                if time.time() - abort.last() < 2.0:           # just stopped: drop late reports/drafts
                    continue
                if raw.startswith('{"result"'):
                    ui_q.put(("early", json.loads(raw)["result"]))
                elif raw.startswith('{"overlay"'):
                    ui_q.put(("overlay", raw))
                elif raw.startswith('{"draft"'):
                    brain.draft = {**json.loads(raw), "t": time.time()}
                    brain.last_answer = time.time() + 40      # long window to say «отправь»
                    ui_q.put(("draft", raw))
                else:
                    ui_q.put(("target", raw))
            except Exception:
                pass
    threading.Thread(target=targets, daemon=True).start()

    def test_port():
        """Local test input (127.0.0.1:47812): {"wav": path} goes through the same STT as the
        microphone, {"text": ...} straight to handle(). For self-tests without a room/mic."""
        import socket, wave
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 47812))
        while True:
            data, _ = sock.recvfrom(8192)
            try:
                msg = json.loads(data.decode("utf-8"))
                if "reset" in msg:                         # a fresh situation for the next test case
                    import waskills
                    waskills.PENDING["then"] = waskills.EXPECT["c"] = waskills.LASTTO["c"] = None
                    waskills._save({})
                    if getattr(brain, "sending", None):
                        brain.sending.cancel()
                    brain.draft = brain.pending_verb = brain.context = brain.half = brain.asked = brain.ask_act = brain.sending = None
                    brain.edit_wait, brain.busy, brain.called, brain.last_text = False, False, 0, ""
                    brain.last_answer = time.time() - msg["reset"]
                    log("[reset]")
                    continue
                if "age" in msg:                           # a long silence
                    brain.last_answer -= msg["age"]
                    if brain.draft:
                        brain.draft["t"] = brain.draft.get("t", 0) - msg["age"]
                    log("[done]")
                    continue
                if "wav" in msg:
                    with wave.open(msg["wav"]) as w:
                        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
                    log(f"test wav {os.path.basename(msg['wav'])}")
                    ears.last_audio, ears.fake = None, ""
                    ears.begun += 1
                    ears.phrases.put(a)
                elif "text" in msg:
                    ears.last_audio = None                 # a typed test must not be judged by the previous voice
                    ears.fake = msg.get("voice", "")
                    log(f"test text: {msg['text']}")
                    import azlang, enlang
                    body = WAKE.sub("", msg["text"], count=1)
                    LANG["now"] = "az" if azlang.is_az_text(body) else "en" if enlang.is_en_text(msg["text"]) else "ru"
                    handle(msg["text"])
                    log("[done]")
            except Exception as e:
                log(f"test port: {e!r}")
                import traceback
                log(traceback.format_exc().strip()[-700:])

    import nlu
    mind = nlu.Mind(log)
    mind.warm()
    import extras
    extras.start(lambda t: ui("remind", t))
    import voiceprint
    voiceprint.start(log)
    import hearing
    hearing.start(log)
    import contacts
    contacts.start(log, lambda n: ui("status", f"WhatsApp подключён · знаю {n} контактов"))
    import skills3
    skills3.watch_clipboard()
    import bg
    bg.start(lambda t: ui("remind", t), log)
    import notify
    notify.start(lambda t: ui("remind", t), lambda: brain.busy or mouth.busy or bool(brain.draft), log)
    import azlang
    azlang.start(log)
    if not DRY and os.environ.get("VH_TEST") != "1":   # say plainly what is broken instead of staying silent
        try:
            import selfcheck
            selfcheck.start(LOG, lambda: ears, log, lambda t: ui("remind", t))
            selfcheck.nightly(LOG, lambda: brain.busy or mouth.busy, log)
        except Exception as e:
            log(f"selfcheck off: {e!r}")
        try:
            import onboarding
            onboarding.start(lambda t: ui("remind", t))
        except Exception as e:
            log(f"onboarding off: {e!r}")
    if os.environ.get("VH_TEST") == "1":            # self-test input only on demand, never in daily use
        threading.Thread(target=test_port, daemon=True).start()

    try:
        import keyboard
        keyboard.add_hotkey(STOP_KEY, lambda: (mouth.stop(), brain.stop()))

        def listen_now():                               # a key instead of «Клод»: the next phrase is for me
            brain.called = brain.last_answer = time.time()
            ui("status", "Слушаю…")
            try:
                chirp()
            except Exception:
                pass
        import personal as _p
        keyboard.add_hotkey(_p.get("listen_key", "ctrl+alt+space"), listen_now)

        esc_t = [0.0]

        def on_esc(_e):                                 # Esc twice within 0.6 s = stop, like F9
            now = time.time()
            if now - esc_t[0] < 0.6 and (getattr(brain, "busy", False) or getattr(mouth, "busy", False)):
                mouth.stop()
                brain.stop()
                ui("status", "Остановлен (Esc Esc)")
                esc_t[0] = 0.0
            else:
                esc_t[0] = now
        keyboard.on_press_key("esc", on_esc)
    except Exception as e:
        log(f"hotkey off: {e}")
    try:
        import guard

        def taken(why: str) -> None:
            if not (brain.busy and getattr(brain, "acting", False)):
                return
            log(f"owner took the {why}: stop")
            brain.stop()
            brain.paused = time.time()
            ui("answer", "Остановился — ты взял управление. Скажи «продолжай», и я доделаю.")
            ui("status", "Пауза")
        guard.start(lambda: brain.busy and getattr(brain, "acting", False), taken)
    except Exception as e:
        log(f"hotkey off: {e}")

    def open_connections():
        try:
            import connectors
            connectors.window(root, on_save=lambda: threading.Thread(target=brain.reload, daemon=True).start())
        except Exception as e:
            log(f"connections window failed: {e!r}")
    w.on_connect = open_connections

    def brief_plus(local: str) -> str:
        """The local morning brief, then Claude reads today's calendar and mail through the chosen connectors."""
        import azlang
        en = getattr(azlang, "LAST", "ru") == "en"
        task = ("Утренняя сводка. Уже сказано владельцу: «" + local + "». Через подключённые инструменты календаря и почты "
                "найди встречи на сегодня (время, с кем, о чём) и до 3 важных непрочитанных писем за последние 12 часов "
                "(от кого и о чём, одной фразой). Ничего не создавай, не отвечай и не удаляй. Ответь 2–4 короткими фразами" +
                (" по-английски." if en else " по-русски.") + " Если инструментов нет или пусто — так и скажи одной фразой.")
        threading.Thread(target=lambda: (time.sleep(0.3), brain.say(task)), daemon=True).start()
        return local + (" Checking your calendar and mail…" if en else " Сейчас посмотрю календарь и почту…")
    BRIEF_HOOK[:] = [brief_plus]

    def open_settings():
        try:
            import settings
            settings.window(root)
        except Exception as e:
            log(f"settings window failed: {e!r}")
    w.on_settings = open_settings

    def pump():
        while not ui_q.empty():
            kind, text = ui_q.get()
            if kind == "connect":
                open_connections()
                continue
            if kind == "settings":
                open_settings()
                continue
            if kind == "early":
                brain.spoke_early = True
                mouth.say(text)
                w.set("done", None, text)
                continue
            if kind == "draft":
                brain.spoke_early = True
                d = json.loads(text)
                import i18n
                mouth.say(i18n.localize("Черновик готов. Отправить?"))
                w.set("done", i18n.localize("Черновик готов"), i18n.localize("Черновик готов · «отправь» · «редактируй» · «отмена»"))
                w.bubble_until = time.time() + 120 if hasattr(w, "bubble_until") else 0
                w.add("answer", f"Черновик: «{d['draft'][:120]}»")
                continue
            if kind == "overlay":
                try:
                    if OVERLAY[0] is None:
                        import overlay
                        OVERLAY[0] = overlay.Overlay(root)
                    OVERLAY[0].draw(json.loads(text)["overlay"])
                except Exception as e:
                    log(f"overlay failed: {e!r}")
                continue
            if kind == "clear_overlay":
                if OVERLAY[0] is not None:
                    OVERLAY[0].clear()
                continue
            if kind == "target":
                if hasattr(w, "fly"):
                    msg = json.loads(text)
                    w.fly(msg["rect"], msg.get("label", ""))
                continue
            if kind == "status":
                st = ("think" if text.startswith("Думаю") else
                      "done" if text.startswith("Готово") else "idle")
                w.set(st, text)
            else:
                w.add(kind, text)
                if kind == "ignored" and w.state not in ("think", "act"):
                    w.set("idle", "Слушаю · «Клод» или «Брат»", "")
                if kind == "heard":
                    w.set("think", None, "«" + text + "»")
                elif kind == "act":
                    w.set("act", "Делаю…", text)
                elif kind == "remind":           # reminders always speak, whatever was said before
                    mouth.say(text)
                    w.set("done", None, text)
                elif kind == "answer":
                    if not getattr(brain, "spoke_early", False) or text.rstrip().endswith("?"):
                        mouth.say(text)          # result already said aloud: don't repeat Claude's recap
                    w.set("error" if text.startswith(("Ошибка", "Сбой")) else "done", None, text)
        if ears and ears.ready and not ears.paused and w.state in ("idle", "hear", "done"):
            if ears.hearing:
                w.level = ears.level
                if w.state != "hear":
                    w.set("hear", "Слышу…")
            elif w.state == "hear":
                w.set("idle", "Распознаю…")
        if OVERLAY[0] is not None:
            OVERLAY[0].tick()
        root.after(40, pump)
    pump()
    root.bind_all("<Escape>", lambda e: w.open and w.toggle())
    root.mainloop()
    if ears:
        ears.quit = True
    try:
        mouth.stop()
    except Exception:
        pass
    if brain.proc:
        brain.proc.kill()
    time.sleep(0.3)


if __name__ == "__main__":
    code = main()
    open(os.path.join(HERE, "stop.flag"), "w").close()      # closed on purpose: the watchdog must not restart it
    sys.exit(code)
