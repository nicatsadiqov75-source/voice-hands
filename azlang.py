"""Azerbaijani: tell it apart from Russian, transcribe it (Whisper large-v3-turbo on the GPU),
turn simple Azerbaijani commands into the Russian ones the fast path knows, speak answers
in Azerbaijani (Edge voice, online).

Measured 18.12 on RTX 4050: detect 0.26 s, transcribe 0.3 s. Russian speech was never taken
for Azerbaijani on 12 test phrases; GigaAM answers Azerbaijani speech with Latin gibberish,
which is the second sign we use.
"""
import glob
import os
import re
import sys
import threading
import time

AZ_LETTERS = re.compile(r"[əğıöüşçƏĞİÖÜŞÇ]")
AZ_WORDS = re.compile(r"\b(?:aç|bağla|azalt|artır|qaldır|göstər|axtar|yaz|oxu|dayan|saxla|xatırlat|neçə|neçədir|nədir|nə|var|zəng|keç|qayıt|sil|səs\w*|saat|mənə|bunu|onu|indi|sonra|qardaş)\b", re.I)
BRANDS = re.compile(r"\b(?:youtube\w*|whats\s?app\w*|whatsup|what's up|google\w*|chrome|gmail|telegram|instagram|chatgpt|gpt|claude|cloud|клод|ok|okay|wi-?fi)\b", re.I)
WAKE_AZ = re.compile(r"^\W*(?:qardaş|qardas|gardash|qlod|klod|klot|klaud|claude|cloud|kləd|клод|брат)\b[\s,.!:—-]*", re.I)

RU_COMMON = re.compile(r"\b(?:запомни|напомни|моя|мои|будет|что|как|это|мне|меня|мой|моя|мою|на|в|и|не|у|с|по|для|ещё|еще|сделай|открой|"
                       r"покажи|скажи|найди|какой|какая|какие|где|когда|почему|сколько|можно|нужно|давай|"
                       r"пожалуйста|сейчас|сегодня|завтра|там|тут|здесь|все|всё|его|её|их|он|она|они|ты|я)\b", re.I)
AZ_IN_CYR = re.compile(r"(?:бахла|бағла|багла|азалт|артыр|ахтар|гёстяр|нечядир|сааты?\s+неч)", re.I)   # az words heard by the Russian model
HINT_AZ = ("Klod, YouTube-u aç. Sabah hava necə olacaq? Saat neçədir? Səsi azalt. Chrome-u bağla. "
           "WhatsApp-da Alinin çatını aç. Google-da axtar. Ekranda nə var?")
QUESTION = re.compile(r"\?|\b(?:necə|neçə|nə|hara|harada|kim|niyə|hansı|olacaq|varmı|edim|açım)\b", re.I)
HALLUCINATION = re.compile(r"izlədiyiniz|izlediğiniz|təşəkkürlər|abunə ol|abone ol|altyazı|subtitr", re.I)
CMD_END = re.compile(r"\b(?:aç|bağla|qoş|axtar|azalt|artır|qaldır|göstər|oxu|yaz|sil|dayan|xatırlat|keç|qayıt|kiçilt|böyüt)[.!]?$", re.I)
_model = [None]
LAST = "ru"                     # language of the phrase being handled (the voice follows it)
_lock = threading.Lock()
_log = print


def start(log=print) -> None:
    """Load Whisper in the background (≈4 s); until then everything is Russian."""
    global _log
    _log = log

    def load():
        try:
            for d in glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "*", "bin")):
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
            from faster_whisper import WhisperModel
            t0 = time.time()
            try:
                try:                                        # already on disk: do not ask the internet at every start
                    m = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16", local_files_only=True)
                except Exception:
                    m = WhisperModel("large-v3-turbo", device="cuda", compute_type="float16")
            except Exception as e:
                _log(f"az: no GPU ({e!r}), using small on CPU")
                m = WhisperModel("small", device="cpu", compute_type="int8")
            import numpy as np
            m.transcribe(np.zeros(16000, np.float32), language="az", beam_size=1)   # warm up
            m.detect_language(np.zeros(16000, np.float32))
            _model[0] = m
            _log(f"az ready ({time.time() - t0:.1f}s)")
        except Exception as e:
            _log(f"az off: {e!r}")
    threading.Thread(target=load, daemon=True).start()


def _latin_share(text: str) -> float:
    t = WAKE_AZ.sub("", BRANDS.sub(" ", text))
    lat = len(re.findall(r"[a-zəğıöüşç]", t, re.I))
    cyr = len(re.findall(r"[а-яё]", t, re.I))
    return lat / (lat + cyr) if lat + cyr else 0.0


_FOLD = str.maketrans({"ə": "e", "ş": "s", "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ü": "u", "q": "k", "x": "h", "w": "v",
                       **dict(zip("абвгдеёжзийклмнопрстуфхцчшщыэюя", "abvgdeojziiklmnoprstufhccssieua")), "ь": "", "ъ": ""})


def agree(a: str, b: str) -> float:
    """0…1: do the two recognisers' texts sound alike (letters folded to plain Latin)?"""
    from difflib import SequenceMatcher
    x, y = (re.sub(r"[^a-z]", "", re.sub(r"c(?=[eiy])", "s", t.lower()).translate(_FOLD).replace("g", "k")) for t in (a, b))
    return SequenceMatcher(None, x, y).ratio() if x and y else 0.0


def decide(giga_text: str, audio, ru_is_command) -> tuple[str, str]:
    """('ru', giga_text) or ('az', azerbaijani_text). `audio` = float32 16 kHz (unscaled).
    `ru_is_command(text)` says whether the Russian text is a known local command (then no Whisper)."""
    m = _model[0]
    if m is None or not giga_text.strip():
        return "ru", giga_text
    if _latin_share(giga_text) < 0.3 and (ru_is_command(giga_text) or
                                          (len(RU_COMMON.findall(giga_text)) >= 2 or RU_COMMON.search(giga_text)
                                           and len(re.findall(r"[а-яё]{2,}", giga_text, re.I)) >= 3)
                                          and not AZ_IN_CYR.search(giga_text)):
        return "ru", giga_text                         # clearly Russian: stay fast, no Whisper
    t0 = time.time()
    with _lock:
        _, _, probs = m.detect_language(audio)
        d = dict(probs)
        p_az = d.get("az", 0) + d.get("tr", 0)
        p_ru = d.get("ru", 0) + d.get("uk", 0) + d.get("be", 0)
        lat = _latin_share(giga_text)
        secs = len(audio) / 16000
        if lat < 0.3:                                  # GigaAM heard Russian letters: transcribe only if surely az
            maybe = (secs >= 1.3 and p_az > 0.6 and p_az > 3 * p_ru) or bool(AZ_IN_CYR.search(giga_text))
        else:
            maybe = p_az > p_ru or (lat > 0.5 and p_ru < 0.9) or bool(AZ_IN_CYR.search(giga_text))
        p_en = d.get("en", 0)
        if p_en > 0.6 and p_en > 3 * p_ru and p_en > 2 * p_az and secs >= 0.6:   # English: same Whisper, English text
            import enlang
            segs, _ = m.transcribe(audio, language="en", beam_size=3, without_timestamps=True,
                                   initial_prompt=enlang.HINT_EN, condition_on_previous_text=False)
            en = " ".join(s.text for s in segs).strip()
            ok = en and not enlang.HALLUCINATION.search(en) and enlang.looks_english(en)
            _log(f"lang p_en={p_en:.2f} p_ru={p_ru:.2f} -> {'en' if ok else 'ru'} ({time.time() - t0:.2f}s): {en}")
            if ok:
                return "en", en
            return "ru", giga_text
        if not maybe:
            _log(f"lang ru (p_az={p_az:.2f} p_ru={p_ru:.2f} latin={lat:.2f}, {time.time() - t0:.2f}s)")
            return "ru", giga_text
        segs, _ = m.transcribe(audio, language="az", beam_size=3, without_timestamps=True,
                               initial_prompt=HINT_AZ, condition_on_previous_text=False)
        az = " ".join(s.text for s in segs).strip()
    marked = bool(AZ_LETTERS.search(az) or AZ_WORDS.search(az))
    if agree(giga_text, az) < (0.55 if p_az < 0.5 else 0.35):     # language unsure and the two recognisers heard different
        is_az = False                                  # things = noise (18.12: «Səsi azalt» lowered the volume 4×)
    elif HALLUCINATION.search(az):
        is_az = False                                  # Whisper's «thanks for watching» from noise
    elif lat < 0.3:                                    # GigaAM heard Russian letters: be strict
        is_az = (secs >= 1.3 and p_az > 0.6 and p_az > 3 * p_ru and marked) or \
                (bool(AZ_IN_CYR.search(giga_text)) and bool(AZ_LETTERS.search(az)) and bool(CMD_END.search(az.strip(" .!?"))))
    else:
        is_az = p_az > p_ru or (lat > 0.5 and marked) or (bool(AZ_IN_CYR.search(giga_text)) and bool(AZ_LETTERS.search(az)) and bool(CMD_END.search(az.strip(" .!?"))))
    _log(f"lang p_az={p_az:.2f} p_ru={p_ru:.2f} latin={lat:.2f} agree={agree(giga_text, az):.2f} -> {'az' if is_az else 'ru'} "
         f"({time.time() - t0:.2f}s): {az}")
    return ("az", az) if is_az else ("ru", giga_text)


# ---------------------------------------------------------------- commands
_N = {"bir": 1, "iki": 2, "üç": 3, "dörd": 4, "beş": 5, "on": 10, "on beş": 15, "iyirmi": 20, "otuz": 30,
      "qırx": 40, "əlli": 50, "yarım": 30}


def to_russian(t: str) -> str | None:
    """A simple Azerbaijani command as the Russian phrase the fast path knows, or None."""
    q = t.strip().strip(" .!?,").lower()
    q = re.sub(r"[,.!?]", "", q)
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"\bs[əe]s(?:[iıəe])?\b", "səsi", q)            # «Sese», «Cessy» → səsi
    q = re.sub(r"\bc[əe]ss?[iy]\b", "səsi", q)
    q = re.sub(r"\bn[iəe]ç[əe]dir\b", "neçədir", q)
    q = re.sub(r"\bxatırla(?:dı|t|tın)\b", "xatırlat", q)
    if re.search(r"\bhava\b", q):
        if re.search(r"\bsabah", q):
            return "погода завтра"
        if re.search(r"\bhəftə", q):
            return "погода на неделю"
        return "какая погода"
    m = re.search(r"\b(dollar|avro|euro|rubl|lirə|lira)\w*\s+(?:məzənnəsi|kursu|neçədir|nə\s*qədərdir)", q)
    if m:
        return "курс " + {"dollar": "доллара", "avro": "евро", "euro": "евро", "rubl": "рубля", "lirə": "лиры", "lira": "лиры"}[m.group(1)]
    if re.fullmatch(r"(?:dayan|dur|stop|bəsdir|sus|saxla)", q):
        return "стоп"
    if re.fullmatch(r"(?:saat neçədir|saat nəçədir|vaxt neçədir|saat neçə)", q):
        return "который час"
    if re.fullmatch(r"(?:bu gün )?(?:ayın neçəsidir|tarix nədir|bu gün nədir)", q):
        return "какое сегодня число"
    if re.fullmatch(r"səsi? (?:azalt|az et|yavaş et)|daha yavaş|yavaş", q):
        return "тише"
    if re.fullmatch(r"səsi? (?:artır|qaldır|ucalt)|daha ucadan|ucadan", q):
        return "громче"
    m = re.fullmatch(r"səsi? (\d{1,3})(?: et| qoy| elə)?", q)
    if m:
        return f"громкость {m.group(1)}"
    if re.fullmatch(r"(?:fasilə|pauza)(?: ver| et)?|(?:musiqini|videonu) (?:saxla|dayandır)", q):
        return "пауза"
    if re.fullmatch(r"(?:aşağı|aşağıya)(?: sürüşdür| düş)?", q):
        return "прокрути вниз"
    if re.fullmatch(r"(?:yuxarı|yuxarıya)(?: sürüşdür| qalx)?", q):
        return "прокрути вверх"
    if re.fullmatch(r"geri(?: qayıt)?", q):
        return "назад"
    if re.fullmatch(r"(?:ekran şəklini çək|skrinşot(?: çək| et)?)", q):
        return "сделай скриншот"
    if re.fullmatch(r"(?:hamısını|bütün pəncərələri) (?:gizlət|kiçilt)|masaüstünü göstər", q):
        return "сверни все окна"
    if re.fullmatch(r"(?:kompüteri|ekranı) (?:kilidlə|bağla)", q):
        return "заблокируй компьютер"
    m = re.fullmatch(r"(\S+(?: \S+)?) (?:dəqiqə(?:dən)?|dəqiqədən) sonra (.+?) (?:xatırlat|yadıma sal)", q)
    if m:
        n = m.group(1) if m.group(1).isdigit() else str(_N.get(m.group(1), 0) or "")
        if n:
            return f"напомни через {n} минут {m.group(2)}"
    m = re.fullmatch(r"(\S+) dəqiqəlik taymer(?: qoy)?|taymeri? (\S+) dəqiqəyə qoy", q)
    if m:
        w = m.group(1) or m.group(2)
        n = w if w.isdigit() else str(_N.get(w, 0) or "")
        if n:
            return f"таймер на {n} минут"
    q = re.sub(r"^(?:google|[qg]o[qgb]\w*?)(?:[-'’]?d[aə]|\w*d[aə])\s+(?=.+ (?:axtar|tap)$)", "", q)   # «Google-da», misheard «Qoqlevdə»
    m = re.fullmatch(r"(?:google[\w-]*\s+)?(.+?) (?:axtar|tap)", q)
    if m and len(m.group(1).split()) <= 6 and not re.search(r"\b(?:fayl|qovluq|sənəd)\b", m.group(1)):
        return f"загугли {m.group(1)}"
    m = re.fullmatch(r"(.+?) (?:bağla)", q)
    if m and len(m.group(1).split()) <= 2:
        return f"закрой {_noun(m.group(1))}"
    m = re.fullmatch(r"(.+?) (?:aç|göstər)", q)
    if m and len(m.group(1).split()) <= 2 and not re.search(r"çat|söhbət|mesaj", m.group(1)):
        return f"открой {_noun(m.group(1))}"
    return None


def local_ok(act) -> bool:
    """Run an Azerbaijani command locally only when the mapping is surely right."""
    if act is None:
        return False
    if act.kind == "goto":
        import catalog
        return bool(catalog.resolve(act.target))
    return act.kind in ("say", "volume", "keys", "search", "close_app", "x_remind", "x_keys", "x_shot",
                        "x_lock", "x_bright", "x_folder", "x_battery", "x_list", "x_clear", "x_weather", "x_rate", "x_calc", "x_coin", "x_rand")


def _noun(w: str) -> str:
    """«YouTube-u», «WhatsApp-ı», «Chrome-u», «Alinin çatını» → the bare name."""
    w = re.sub(r"[-'’](?:u|ü|ı|i|nu|nü|nı|ni|yu|yü|yı|yi|da|də|dan|dən)\b", "", w)
    w = re.sub(r"\b(\w+?)(?:nu|nü|nı|ni)$", r"\1", w)
    return w.strip()


def answer_ru_to_az(text: str) -> str:
    """Short local results («Громкость 40») said in Azerbaijani."""
    t = text.strip()
    rules = [
        (r"^Сейчас (\d\d:\d\d)$", r"Saat \1"),
        (r"^Громкость (\d+)$", r"Səs \1"),
        (r"^Яркость (\d+)$", r"Parlaqlıq \1"),
        (r"^(?:Открыл|Переключился на) (.+)$", r"\1 açıldı"),
        (r"^Закрыл (.+)$", r"\1 bağlandı"),
        (r"^Ищу в Google: (.+)$", r"Google-da axtarıram: \1"),
        (r"^Ищу на YouTube: (.+)$", r"YouTube-da axtarıram: \1"),
        (r"^Напомню через (.+?): (.+)$", r"\1 sonra xatırladacağam: \2"),
        (r"^Таймер на (.+)$", r"Taymer \1"),
        (r"^Заряд (\d+)%.*$", r"Batareya \1 faiz"),
        (r"^Bir (\S+) — ([\d,]+) маната.*$", r"Bir \1 \2 manat"),
    ]
    w = re.match(r"^В (\S+) (сейчас|завтра) (?:от )?([+-]?\d+)°(?: до ([+-]?\d+)°)?, ([^,.]+)", t)
    if w:
        city = {"Баку": "Bakıda"}.get(w.group(1), w.group(1) + "da")
        when = "indi" if w.group(2) == "сейчас" else "sabah"
        temp = f"{w.group(3)} dərəcə" if not w.group(4) else f"{w.group(3)}-dən {w.group(4)} dərəcəyə qədər"
        sky = {"ясно": "açıq", "облачно": "buludlu", "пасмурно": "tutqun", "переменная облачность": "dəyişkən buludlu",
               "дымка": "dumanlı", "туман": "duman", "смог": "dumanlı", "дождь": "yağış", "небольшой дождь": "az yağış",
               "ливень": "leysan", "снег": "qar", "гроза": "ildırım"}.get(w.group(5).strip(), "")
        return f"{city} {when} {temp}" + (f", {sky}." if sky else ".")
    t = re.sub(r"^Один (доллар|евро|рубль|лира)", lambda m: "Bir " + {"доллар": "dollar", "евро": "avro", "рубль": "rubl", "лира": "lirə"}[m.group(1)], t)
    for a, b in rules:
        if re.match(a, t):
            return re.sub(a, b, t).replace(" мин", " dəqiqə").replace(" с", " saniyə")
    return "Oldu."


# ---------------------------------------------------------------- voice
VOICE_AZ = os.environ.get("VH_AZ_VOICE") or __import__("personal").get("voice_az", "en-US-BrianMultilingualNeural")


VOICE_EN = os.environ.get("VH_EN_VOICE") or __import__("personal").get("voice_en", "en-US-AndrewMultilingualNeural")


def synth(text: str, rate: int = 24000, voice: str | None = None):
    """Azerbaijani speech as float32 mono at `rate` (Edge voice, needs internet)."""
    import asyncio, tempfile, subprocess, wave
    import numpy as np
    import edge_tts
    d = tempfile.mkdtemp(prefix="vh_az_")
    mp3, wav = os.path.join(d, "a.mp3"), os.path.join(d, "a.wav")
    asyncio.run(asyncio.wait_for(edge_tts.Communicate(text, voice or VOICE_AZ, rate="+8%").save(mp3), timeout=6))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", mp3, "-ar", str(rate), "-ac", "1", wav],
                   check=True, creationflags=0x08000000)
    w = wave.open(wav)
    a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    w.close()
    for f in (mp3, wav):
        try:
            os.remove(f)
        except OSError:
            pass
    os.rmdir(d)
    return a


def is_az_text(text: str) -> bool:
    return len(AZ_LETTERS.findall(text)) >= 2 or (bool(AZ_LETTERS.search(text)) and len(text) < 25)
