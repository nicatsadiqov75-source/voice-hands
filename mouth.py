"""Voice for Хэнди: local Piper (ru_RU irina), ~0.1 s per phrase once loaded.
Speaks in its own thread, so actions never wait for speech. While it talks,
the microphone ignores sound (otherwise it would hear itself)."""
import os
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd

HERE = os.path.dirname(os.path.abspath(__file__))
VOICE = os.environ.get("VH_VOICE", os.path.join(HERE, "..", "piper-voices", "ru_RU-irina-medium.onnx"))
SILERO = next((p for p in (os.path.join(HERE, "models", "silero_v5_ru.pt"), os.path.join(HERE, "models", "silero_v4_ru.pt"))
               if os.path.exists(p)), os.path.join(HERE, "models", "silero_v4_ru.pt"))
SPEAKER_FILE = os.path.join(HERE, "speaker.txt")       # xenia | baya | kseniya | aidar | eugene


def speaker() -> str:
    try:
        return open(SPEAKER_FILE, encoding="utf-8").read().strip() or "aidar"
    except OSError:
        return "aidar"


def short(text: str) -> str:
    """What is worth saying aloud: the first sentence, without technical bits."""
    t = re.sub(r"\s·\s[\d.]+\s?с\b", "", text)              # « · 0.3 с»
    t = re.sub(r"https?://\S+|\b[\w.-]+\.(com|az|ru|io|me)\b\S*", lambda m: m.group(0).split("//")[-1].split("/")[0], t)
    t = re.sub(r"[«»\"*_`#]", "", t)
    if t.startswith("\u2063"):                               # a message read aloud: all of it
        return t.strip("\u2063 ")[:420]
    t = re.split(r"(?<=[.!?])\s", t.strip())[0]
    return t[:140]


WORDS = {"whatsapp": "ватсап", "chrome": "хром", "google": "гугл", "youtube": "ютуб", "gmail": "джимейл",
         "codex": "кодекс", "claude": "клод", "telegram": "телеграм", "chatgpt": "чат джи пи ти", "gpt": "джи пи ти",
         "brand": "бренд", "instagram": "инстаграм", "ok": "окей",
         "windows": "виндоус", "word": "ворд", "excel": "эксель", "meta": "мета", "ai": "эй ай", "web": "веб",
         "email": "имейл", "pdf": "пэ дэ эф"}
WORDS.update(__import__("personal").get("pronounce", {}))
_LAT = dict(zip("abcdefghijklmnopqrstuvwxyz", ["а", "б", "к", "д", "е", "ф", "г", "х", "и", "дж", "к", "л", "м", "н", "о",
                                                  "п", "к", "р", "с", "т", "у", "в", "в", "кс", "й", "з"]))


def speakable(t: str) -> str:
    """Silero reads only Cyrillic: numbers, times, symbols and Latin become Russian words."""
    from num2words import num2words
    t = re.sub(r"\b(\d)\s?[DdДд]\b", lambda m: m.group(1) + " дэ", t)
    t = re.sub(r"[^\w\s.,!?:;%+×*/=«»()\-—–]", " ", t)                     # emoji etc.
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", lambda m: f"{int(m.group(1))} {m.group(2) if m.group(2) != '00' else 'ноль ноль'}", t)
    for a, b in (("×", " умножить на "), ("*", " умножить на "), ("=", " равно "), ("+", " плюс "), ("%", " процентов"),
                 ("/", " из "), ("—", ", "), ("–", " ")):
        t = t.replace(a, b)
    t = re.sub(r"(?<![\w])-(?=\d)", " минус ", t)
    t = re.sub(r"(?<=\d)[ ,](?=\d{3}\b)", "", t)                              # 1 000 / 1,000
    t = re.sub(r"\d+(?:[.,]\d+)?", lambda m: num2words(float(m.group(0).replace(",", ".")) if re.search(r"[.,]", m.group(0)) else int(m.group(0)), lang="ru"), t)
    t = re.sub(r"[A-Za-z]+", lambda m: WORDS.get(m.group(0).lower()) or "".join(_LAT.get(c, "") for c in m.group(0).lower()), t)
    t = re.sub(r"\s+", " ", t).strip(" ,")
    return t or "Готово"


class Mouth:
    def __init__(self, ears_ref=lambda: None, log=print):
        self.enabled = os.environ.get("VH_SPEAK", "1") != "0"
        self.engine = ""
        self.voice = None
        self.rate = 22050
        self.q: queue.Queue[str] = queue.Queue()
        self.speaking_until = 0.0
        self.ears_ref, self.log = ears_ref, log
        self._stop = threading.Event()
        threading.Thread(target=self._load, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def _synth(self, text: str) -> np.ndarray:
        try:
            import azlang
            import skills2
            latin = not re.search(r"[а-яё]", text, re.I)
            if latin and getattr(azlang, "LAST", "ru") == "en" and not azlang.is_az_text(text):
                return azlang.synth(re.sub(r"\s*·\s*[\d.,]+\s*с$", "", text), self.rate, voice=azlang.VOICE_EN)
            if azlang.is_az_text(text) or (latin and (getattr(azlang, "LAST", "ru") == "az" or skills2.reply_lang() != "ru")):
                return azlang.synth(re.sub(r"\s*·\s*[\d.,]+\s*с$", "", text), self.rate)
        except Exception as e:
            self.log(f"az voice failed: {e!r}")
        if self.engine == "silero":
            import torch
            text = speakable(text)
            with torch.no_grad():
                a = self.voice.apply_tts(text=text, speaker=speaker(), sample_rate=self.rate)
                return a.numpy() if hasattr(a, "numpy") else np.asarray(a, dtype=np.float32)
        return np.concatenate([c.audio_float_array for c in self.voice.synthesize(text)])

    def _load(self):
        if os.path.exists(SILERO):
            try:
                t0 = time.time()
                import torch
                torch.set_num_threads(4)
                m = torch.package.PackageImporter(SILERO).load_pickle("tts_models", "model")
                m.to("cpu")
                self.engine, self.rate = "silero", 24000
                m.apply_tts(text="Готово.", speaker=speaker(), sample_rate=24000)     # warm up
                self.voice = m
                self.log(f"voice ready: silero {os.path.basename(SILERO)[7:9]} {speaker()} ({time.time() - t0:.1f}s)")
                return
            except Exception as e:
                self.log(f"silero off: {e!r}")
        try:
            t0 = time.time()
            self.engine = "piper"
            try:
                from piper_tts import PiperVoice          # piper >= 2
            except ImportError:
                from piper import PiperVoice
            v = PiperVoice.load(VOICE)
            self.rate = v.config.sample_rate
            list(v.synthesize("Готово."))                 # warm up: first call is slow
            self.voice = v
            self.log(f"voice ready ({time.time() - t0:.1f}s)")
        except Exception as e:
            self.log(f"voice off: {e!r}")

    def say(self, text: str) -> None:
        if not self.enabled or not text:
            return
        while not self.q.empty():                         # only the latest matters
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.q.put(short(text))

    def stop(self) -> None:
        self._stop.set()
        sd.stop()

    @property
    def busy(self) -> bool:
        return time.time() < self.speaking_until

    def _loop(self):
        while True:
            text = self.q.get()
            for _ in range(600):                          # still loading: say it when ready, don't drop it
                if self.voice is not None or not self.q.empty():
                    break
                time.sleep(0.1)
            if self.voice is None or not text:
                continue
            try:
                audio = self._synth(text)
                audio = (audio * 0.9).astype(np.float32)
                dur = len(audio) / self.rate
                self._stop.clear()
                self.speaking_until = time.time() + dur + 0.35     # + room echo
                sd.play(audio, self.rate)
                end = time.time() + dur
                while time.time() < end and not self._stop.is_set():
                    time.sleep(0.03)
                if self._stop.is_set():
                    sd.stop()
                    self.speaking_until = time.time() + 0.2
            except Exception as e:
                self.log(f"speak error: {e!r}")
