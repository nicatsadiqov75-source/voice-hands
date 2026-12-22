"""One copy only: a second start.bat must not start a second assistant (double memory, two
assistants on one microphone). A named Windows mutex lives as long as the process."""
import ctypes

_held = []


def claim(name: str) -> bool:
    """True if this process is the only holder of `name`; keep running then, else exit."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    h = k.CreateMutexW(None, False, "Local\\" + name)
    if not h:
        return True                     # cannot tell: do not block the start
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k.CloseHandle(ctypes.c_void_p(h))
        return False
    _held.append(h)
    return True
