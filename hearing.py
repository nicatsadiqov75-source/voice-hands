"""Better hearing: speech/noise gate, a second recogniser for doubtful phrases, and words learned from the owner.
Everything stays on this PC. Audio is saved only in the explicit training mode («давай потренируемся»)."""
import json
import os
import re
import threading
import time
import wave
from difflib import SequenceMatcher

import numpy as np

import azlang
import fix

HERE = os.path.dirname(os.path.abspath(__file__))
DICT = os.path.join(HERE, "hearing_dict.json")          # {"heard": "meant"}, learned
TRAIN_DIR = os.path.join(HERE, "training")
RATE = 16000
_log = print
_lock = threading.Lock()
_morph = [None]
RAW = {"text": "", "t": 0.0}                             # the same phrase as the first recogniser heard it
LAST = {"text": "", "t": 0.0}                            # the last phrase he reacted to (for corrections)


def start(log=print) -> None:
    global _log
    _log = log

    def load():
        try:
            is_speech(np.zeros(RATE, np.float32))        # load the voice detector now, not on the first command
            known("привет")
            _log(f"hearing ready, learned words: {len(words())}")
        except Exception as e:
            _log(f"hearing off: {e!r}")
    threading.Thread(target=load, daemon=True).start()


# ---------------------------------------------------------------- speech or noise
def is_speech(audio: np.ndarray) -> bool:
    """Is there a human voice in it (Silero VAD, ~10 ms)? Knocks, hum and typing are not phrases."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    seg = get_speech_timestamps(audio, VadOptions(threshold=0.4, min_speech_duration_ms=90, min_silence_duration_ms=200))
    return sum(s["end"] - s["start"] for s in seg) >= 0.12 * RATE


_meter = threading.local()


def media_playing() -> bool:
    """Is a video or music sounding from the speakers right now? Then talk without «Клод» is not for me."""
    try:
        m = getattr(_meter, "m", None)
        if m is None or time.time() - _meter.t > 30:     # re-open now and then: headphones may have been plugged in
            import comtypes
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            dev = AudioUtilities.GetSpeakers()
            dev = getattr(dev, "_dev", dev)
            m = _meter.m = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None).QueryInterface(IAudioMeterInformation)
            _meter.t = time.time()
        peak = 0.0
        for _ in range(4):
            peak = max(peak, m.GetPeakValue())
            time.sleep(0.012)
        return peak > 0.01
    except Exception as e:
        if not getattr(_meter, "said", False):
            _meter.said = True
            _log(f"media meter off: {e!r}")
        return False


# ---------------------------------------------------------------- learned words
def words() -> dict:
    try:
        with open(DICT, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def known(w: str) -> bool:
    """An ordinary Russian word (then it is never replaced)."""
    if _morph[0] is None:
        import pymorphy3
        _morph[0] = pymorphy3.MorphAnalyzer()
    return _morph[0].word_is_known(w.lower())


def _norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower().replace("ё", "е")).strip()


def learn(heard: str, meant: str) -> bool:
    """Remember a mishearing. An ordinary word («письма») alone is refused: it would spoil normal speech."""
    h, m = _norm(heard), meant.strip(" .,!?«»\"")
    if len(h) < 3 or not m or h == _norm(m) or len(h.split()) > 4:
        return False
    if len(h.split()) == 1 and re.fullmatch(r"[а-я]+", h) and known(h):
        return False
    with _lock:
        d = words()
        d[h] = m
        while len(d) > 300:
            d.pop(next(iter(d)))
        tmp = DICT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        __import__('safefile').swap(tmp, DICT)
    _log(f"learned word: «{h}» = «{m}»")
    return True


def forget_all() -> int:
    n = len(words())
    if n:
        os.remove(DICT)
    return n


def apply(text: str) -> str:
    """Put the learned words in place of the misheard ones (whole words only)."""
    for h, m in words().items():
        text = re.sub(r"(?<!\w)" + r"[\s,.\-]+".join(map(re.escape, h.split())) + r"(?!\w)", lambda _: m, text, flags=re.I)
    return text


GLOSSARY = ["Vercel", "Supabase", "GitHub", "YouTube", "Google", "Gmail", "ChatGPT", "WhatsApp", "Telegram", "Instagram",
            "TikTok", "Facebook", "Chrome", "Codex", "Meta Ads", "Figma", "Notion"]


def _names() -> list[str]:
    import personal
    extra = personal.get("hearing_words", [])
    return list(dict.fromkeys(GLOSSARY + list(extra)))


def repair(text: str) -> str:
    """A word no dictionary knows («Версель») that sounds like a name I know → that name."""
    def one(m):
        w = m.group(0)
        for n in _names():                               # «Эльноре» = «Лейле»: о/а sound the same in a contact's name
            s, e = n[:-1], len(n) - 1
            if n[-1] in "ая" and len(n) >= 6 and len(n) <= len(w) <= len(n) + 1 and w[:e].lower() != s.lower() \
                    and fix.phon(w[:e]) == fix.phon(s):
                return s + w[e:]
        if len(w) < 5 or re.fullmatch(r"[a-z]+", w, re.I) and w.lower() in {n.lower() for n in _names()}:
            return w
        if re.fullmatch(r"[а-яё]+", w, re.I) and known(w):
            return w
        best, r = None, 0.0
        for n in _names():
            if " " in n:
                continue
            k = azlang.agree(w, n)
            if k > r and azlang.agree(w[:2], n[:2]) == 1:
                best, r = n, k
        return best if best and r >= 0.66 else w
    text = re.sub(r"(?i)\b(открой|напиши|найди|включи|закрой|проверь|покажи|запусти|отправь|ответь),\s+", r"\1 ", text)
    text = re.sub(r"(?i)\b((?:напиши|отправь|ответь)\s+[А-ЯЁ][а-яё]{4,})и(?=[,.\s]+что\b)", r"\1е", text)
    text = re.sub(r"(?i)\bсколько\s+врем(?=\W|$)", "сколько времени", text)
    text = re.sub(r"\b(?:meta|мета)[\s-]*(?:ads|адс|эдс)\b", "Meta Ads", text, flags=re.I)
    return re.sub(r"[^\W\d_]+", one, text)


# ---------------------------------------------------------------- second recogniser
def _prompt(base: str) -> str:
    # not the contacts' names: Azerbaijani names here made Whisper worse on his voice (14 → 9 of 15, 19.12)
    return base + " " + ", ".join(_names()) + "."


AZ_WORD = re.compile(r"(?:salam|сал[аa]м|sa[ğg] ?ol|b[əe]li|yox|yaxşı|yaxsi|necəsən|necesen)(?:\s+\w+)?", re.I)


def confident(text: str, lp: float, is_command) -> bool:
    """The fast recogniser is sure and the phrase is a plain known command: no second opinion needed."""
    return lp > -0.09 and not re.search(r"[a-z]", text, re.I) and is_command(text)


def second(audio: np.ndarray, base_prompt: str) -> tuple[str, float]:
    """Whisper large-v3-turbo in Russian with my vocabulary (~0.3 s on the GPU)."""
    m = azlang._model[0]
    if m is None:
        return "", -9.0
    with azlang._lock:
        seg, _ = m.transcribe(audio, language="ru", beam_size=3, without_timestamps=True, temperature=0.0,
                              initial_prompt=_prompt(base_prompt), condition_on_previous_text=False, max_new_tokens=120)
        seg = list(seg)
    return " ".join(s.text for s in seg).strip(), (min(s.avg_logprob for s in seg) if seg else -9.0)


def refine(text: str, lp: float, audio: np.ndarray, base_prompt: str, is_command, wake) -> str:
    """The best reading of a Russian phrase; '' when the two recognisers heard nothing in common."""
    if AZ_WORD.fullmatch(text.strip(" .!?,")):
        return text                                        # «Salam.» is a greeting, not a misheard Russian word
    first = apply(text)
    if confident(first, lp, is_command):
        return repair(first)
    if first != text and lp > -0.3:                      # I know this mishearing of his: no guessing needed
        return repair(first)
    plain = not re.search(r"[a-z]", first, re.I) and all(known(w) for w in re.findall(r"[а-яё]+", first, re.I))
    if plain and (lp > -0.06 or lp > -0.16 and is_command(first)):
        return repair(first)                             # ordinary words heard clearly
    t0 = time.time()
    w, wlp = second(audio, base_prompt)
    if not w:
        return repair(first)
    a = azlang.agree(text, w)
    if a >= 0.5 and wlp > -0.6:
        out = w
    elif lp < -0.3 and a < 0.4 and not wake.match(first):
        out = ""                                         # mumbling, TV, noise: better silence than a wrong guess
    else:
        out = first
    _log(f"second {time.time() - t0:.2f}s lp={lp:.2f}/{wlp:.2f} agree={a:.2f}: «{w}» → «{out}»")
    return repair(apply(out))


# ---------------------------------------------------------------- «не Вюрсель, а Vercel»
CORRECT = re.compile(r"^\W*(?:нет\W+)?(?:не\s+(?P<bad>[\w\s-]{3,40}?)\W+а\s+(?P<good>[\w\s.-]{2,40}?)"
                     r"|(?:нет\W+)?я\s+(?:же\s+)?(?:сказал|говорил|говорю|имел\s+в\s+виду)\s+(?P<good2>[\w\s.-]{2,40}?))\W*$", re.I)


def correction(text: str) -> str | None:
    """Learn from a correction and return the previous phrase repaired, or None."""
    m = CORRECT.match(text)
    if not m or not LAST["text"] or time.time() - LAST["t"] > 60:
        return None
    good = (m.group("good") or m.group("good2")).strip()
    ws = re.findall(r"\w+", LAST["text"])
    n = len(good.split())
    if len(good.split()) > 3 or not ws:
        return None
    cands = [" ".join(ws[i:i + k]) for k in {max(1, n - 1), n, n + 1} for i in range(len(ws) - k + 1)]
    ref = m.group("bad") or good
    best = max(cands, key=lambda c: azlang.agree(c, ref), default="")
    if azlang.agree(best, ref) < (0.6 if m.group("bad") else 0.45) or _norm(best) == _norm(good):
        return None
    learn(best, good)
    return re.sub(r"(?<!\w)" + r"\W+".join(map(re.escape, best.split())) + r"(?!\w)", lambda _: good, LAST["text"], count=1)


# ---------------------------------------------------------------- training: he reads, I compare
PHRASES = ["Клод, открой YouTube", "Клод, какая погода в Баку", "Клод, открой WhatsApp", "Клод, сделай тише",
           "Клод, открой Vercel", "Клод, останови музыку", "Клод, открой ChatGPT", "Клод, поставь таймер на десять минут",
           "Клод, открой Supabase", "Клод, прочитай новые письма", "Клод, закрой вкладку", "Клод, перемотай вперёд"]
TRAIN = {"on": False, "i": 0, "ok": 0, "new": [], "t": 0.0, "tries": 0}


def phrases() -> list[str]:
    import personal
    return PHRASES + list(personal.get("training_phrases", []))


def train_start() -> str:
    TRAIN.update(on=True, i=0, ok=0, new=[], t=time.time(), tries=0)
    return _ask()


def training() -> bool:
    if TRAIN["on"] and time.time() - TRAIN["t"] > 60:    # he walked away: listen normally again
        TRAIN["on"] = False
    return TRAIN["on"]


def _ask() -> str:
    p = phrases()
    return f"Прочитай вслух ({TRAIN['i'] + 1} из {len(p)}): «{p[TRAIN['i']]}»"


def _same(a: str, b: str) -> bool:
    num = {"десять": "10"}
    f = lambda s: " ".join(num.get(w, w) for w in _norm(s).split()[1:])     # after the wake word
    return f(a) == f(b) or _norm(a) == _norm(b)


def diff(heard: str, meant: str) -> list[tuple[str, str]]:
    """[(heard words, meant words)] where the two phrases differ."""
    a, b = heard.split(), meant.split()
    sm = SequenceMatcher(None, [_norm(x) for x in a], [_norm(x) for x in b], autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace" or j1 == 0:                   # the wake word has its own list of mishearings
            continue
        h = _norm(" ".join(a[i1:i2]))
        if " " not in h and re.fullmatch(r"[а-я]+", h) and known(h):
            if i1 < 2 or _norm(a[i1 - 1]) != _norm(b[j1 - 1]):
                continue
            i1, j1 = i1 - 1, j1 - 1                      # an ordinary word counts only after the same neighbour:
        out.append((" ".join(a[i1:i2]), " ".join(b[j1:j2])))    # «письма отверстий» = «письма от Vercel»
    return out


def train_step(heard: str, raw: str, audio: np.ndarray) -> str:
    """One read phrase: compare, learn, save the recording, ask for the next one."""
    TRAIN["t"] = time.time()
    if re.search(r"\b(?:стоп|хватит|отмена|закончи)\b", heard, re.I):
        return _finish()
    want = phrases()[TRAIN["i"]]
    if max(azlang.agree(heard, want), azlang.agree(raw, want)) < 0.45 and TRAIN["tries"] < 2:
        TRAIN["tries"] += 1                              # room talk or a cough, not the phrase
        return "Ещё раз. " + _ask()
    good = _same(heard, want)
    TRAIN["ok"] += good
    if not good:
        for h, m in diff(heard, want) + diff(raw, want):
            if learn(h, m):
                TRAIN["new"].append(m.split()[-1])
    try:
        if os.environ.get("VH_TEST") != "1":             # he is reading for me: the best sample of his voice there is
            import voiceprint
            voiceprint.learn(voiceprint.check(audio)[2])
    except Exception as e:
        _log(f"training voice failed: {e!r}")
    try:
        os.makedirs(TRAIN_DIR, exist_ok=True)
        name = os.path.join(TRAIN_DIR, f"{time.strftime('%Y%m%d-%H%M%S')}-{TRAIN['i']:02d}")
        with wave.open(name + ".wav", "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        with open(name + ".json", "w", encoding="utf-8") as f:
            json.dump({"want": want, "heard": heard, "raw": raw, "ok": bool(good)}, f, ensure_ascii=False)
    except Exception as e:
        _log(f"training save failed: {e!r}")
    TRAIN["i"] += 1
    TRAIN["tries"] = 0
    return _finish() if TRAIN["i"] >= len(phrases()) else ("Верно. " if good else "Запомнил. ") + _ask()


def _finish() -> str:
    TRAIN["on"] = False
    new = list(dict.fromkeys(TRAIN["new"]))
    return f"Тренировка закончена: сразу понял {TRAIN['ok']} из {TRAIN['i']}." + (f" Выучил: {', '.join(new)}." if new else "")


def parse(t: str) -> str | None:
    if re.fullmatch(r"(?:давай\s+)?(?:потренируем(?:ся)?|тренировка(?:\s+слуха)?|начни\s+тренировку|учись\s+(?:меня\s+)?(?:слышать|понимать)(?:\s+меня)?|настрой\s+слух)", t):
        return "train"
    if re.fullmatch(r"(?:какие|что)\s+(?:слова\s+)?ты\s+выучил(?:\s+слова)?", t):
        return "words"
    if re.fullmatch(r"забудь\s+(?:все\s+)?выученные\s+слова", t):
        return "forget"
    return None
