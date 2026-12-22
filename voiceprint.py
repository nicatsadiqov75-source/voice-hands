"""Knows the owner's voice: commands in another voice (TV, guests, videos) are ignored.

Learns by itself, no recording session: every command that starts with the wake word («Клод, …») and is at
least 1 s long adds a sample (up to 60). Until 15 samples are collected nothing is blocked.
check(audio) → "owner" | "other" | "unsure" | "learning".
«забудь мой голос» resets (voiceprint.npy deleted); personal.json "voice_lock": false turns it off.
Model: WeSpeaker ResNet34 (sherpa-onnx), 75 ms per phrase on CPU.
"""
import os
import threading

import numpy as np

import personal

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, "models", "spk_wespeaker_resnet34.onnx")
STORE = os.path.join(HERE, "voiceprint.npy")
NEED, KEEP = 15, 60
OWNER, OTHER = 0.52, 0.42           # cosine to the owner's mean voice
_ex = None
_lock = threading.Lock()


def enabled() -> bool:
    return personal.get("voice_lock", True) and os.path.exists(MODEL)


def _extractor():
    global _ex
    if _ex is None:
        import sherpa_onnx
        _ex = sherpa_onnx.SpeakerEmbeddingExtractor(
            sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=MODEL, num_threads=2))
    return _ex


def start(log=print) -> None:
    """Load the model in the background (it takes ~15 s): a command must never wait for it."""
    def load():
        import time
        t0 = time.time()
        try:
            _extractor()
            log(f"voiceprint ready ({time.time() - t0:.1f}s), samples {samples()}")
        except Exception as e:
            log(f"voiceprint off: {e!r}")
    if enabled():
        threading.Thread(target=load, daemon=True).start()


def loud(a: np.ndarray, rate: int = 16000, db: float = 15.0) -> np.ndarray:
    """Only the loud pieces, joined. In the pauses the room is heard, and the model weighs a quiet frame like a loud one:
    with people talking behind him his score fell from 0.84 to 0.34, on the loud pieces it stays at 0.69 (tests/voice_bench.py)."""
    n = rate // 40
    m = len(a) // n
    if m < 20:
        return a
    e = 10 * np.log10((a[:m * n].reshape(m, n) ** 2).mean(1) + 1e-9)
    keep = np.convolve(e > np.percentile(e, 95) - db, np.ones(3), "same") > 0
    out = a[:m * n].reshape(m, n)[keep].ravel()
    return out if len(out) >= rate * 0.5 else a


def embed(audio: np.ndarray, rate: int = 16000) -> np.ndarray:
    audio = loud(audio, rate)
    s = _extractor().create_stream()
    s.accept_waveform(rate, audio.astype(np.float32))
    s.input_finished()
    v = np.array(_extractor().compute(s), dtype=np.float32)
    return v / (np.linalg.norm(v) or 1.0)


def _load() -> np.ndarray:
    try:
        return np.load(STORE)
    except Exception:
        return np.zeros((0, 256), dtype=np.float32)


def samples() -> int:
    return len(_load())


def score(v: np.ndarray) -> float | None:
    bank = _load()
    if len(bank) < NEED:
        return None
    mean = bank.mean(axis=0)
    mean /= np.linalg.norm(mean) or 1.0
    # best of: the mean voice, or the 3 closest samples (a cold, a whisper, a loud room)
    top = np.sort(bank @ v)[-3:].mean()
    return float(max(mean @ v, top))


def check(audio: np.ndarray, rate: int = 16000, least: float = 1.0) -> tuple[str, float, np.ndarray | None]:
    if _ex is None or not enabled() or len(audio) < rate * least:      # shorter ones are not told apart reliably
        return "learning", 0.0, None
    v = embed(audio, rate)
    s = score(v)
    if s is None:
        return "learning", 0.0, v
    return ("owner" if s >= OWNER else "other" if s < OTHER else "unsure"), s, v


def learn(v: np.ndarray | None) -> None:
    if v is None:
        return
    with _lock:
        bank = _load()
        if len(bank) and bank.shape[1] != len(v):
            bank = bank[:0]
        np.save(STORE, np.vstack([bank, v[None, :]])[-KEEP:])


def forget() -> str:
    try:
        os.remove(STORE)
    except OSError:
        pass
    return "Забыл твой голос. Буду заново учиться по командам с «Клод»."
