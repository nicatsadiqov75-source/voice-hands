"""The owner takes the controls → the agent stops.

Low-level mouse/keyboard hooks see every input; our own automation (keyboard, mouse_event,
uiautomation clicks) comes marked «injected», SetCursorPos makes no events at all — so what is
left is the human. While `armed()` is true, a real click, wheel, key press or a big mouse move
calls `on_user()` once.
"""
import ctypes
import ctypes.wintypes as W
import threading
import time

_u = ctypes.windll.user32
HOOK = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, W.WPARAM, W.LPARAM)
_u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, W.WPARAM, W.LPARAM]
_u.CallNextHookEx.restype = ctypes.c_ssize_t
_u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOK, ctypes.c_void_p, W.DWORD]
_u.SetWindowsHookExW.restype = ctypes.c_void_p


class _MS(ctypes.Structure):
    _fields_ = [("pt", W.POINT), ("data", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ctypes.c_void_p)]


class _KB(ctypes.Structure):
    _fields_ = [("vk", W.DWORD), ("scan", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ctypes.c_void_p)]


MOVE_PX = 150                      # a nudge of the mouse is not «taking over»
IGNORE_VK = {0x78}                 # F9 = the stop key, handled elsewhere
_st = {"armed": lambda: False, "on_user": lambda why: None, "start": None, "fired": 0.0}


def _fire(why: str) -> None:
    if time.time() - _st["fired"] < 3:
        return
    _st["fired"] = time.time()
    threading.Thread(target=_st["on_user"], args=(why,), daemon=True).start()


def _mouse(n, w, l):
    try:
        if n >= 0 and _st["armed"]():
            m = ctypes.cast(l, ctypes.POINTER(_MS)).contents
            if not m.flags & 1:                                   # LLMHF_INJECTED
                if w in (0x201, 0x204, 0x207, 0x20A, 0x20E):      # clicks, wheel
                    _fire("мышь")
                elif w == 0x200:
                    s = _st["start"]
                    if s is None:
                        _st["start"] = (m.pt.x, m.pt.y)
                    elif abs(m.pt.x - s[0]) + abs(m.pt.y - s[1]) > MOVE_PX:
                        _fire("мышь")
        elif not _st["armed"]():
            _st["start"] = None
    except Exception:
        pass
    return _u.CallNextHookEx(None, n, w, l)


def _key(n, w, l):
    try:
        if n >= 0 and w in (0x100, 0x104) and _st["armed"]():
            k = ctypes.cast(l, ctypes.POINTER(_KB)).contents
            if not (k.flags >> 4) & 1 and k.vk not in IGNORE_VK:   # LLKHF_INJECTED
                _fire("клавиатура")
    except Exception:
        pass
    return _u.CallNextHookEx(None, n, w, l)


_refs = []


def start(armed, on_user) -> None:
    _st["armed"], _st["on_user"] = armed, on_user

    def loop():
        mh, kh = HOOK(_mouse), HOOK(_key)
        _refs.extend([mh, kh])
        _u.SetWindowsHookExW(14, mh, None, 0)
        _u.SetWindowsHookExW(13, kh, None, 0)
        msg = W.MSG()
        while _u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            _u.TranslateMessage(ctypes.byref(msg))
            _u.DispatchMessageW(ctypes.byref(msg))
    threading.Thread(target=loop, daemon=True).start()
