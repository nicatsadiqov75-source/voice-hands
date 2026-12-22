"""Emergency stop shared by every process: main writes the moment of «стоп» into
abort.flag; hands.py / executor check it before each click or keystroke."""
import os
import time

FLAG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "abort.flag")


def trip() -> None:
    with open(FLAG, "w") as f:
        f.write(repr(time.time()))


def last() -> float:
    try:
        return float(open(FLAG).read())
    except Exception:
        return 0.0


def since(t0: float) -> bool:
    """True if «стоп» was said after t0 — then do nothing more."""
    return last() > t0
