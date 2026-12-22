"""Windows "hands" for Claude: an MCP server (stdio) that reads the foreground
window through UI Automation and clicks / types / presses keys.

Dangerous actions (send, delete, pay, publish, Enter in a messenger) ask the
owner in a topmost Yes/No box first.
"""
import ctypes
import os
import re
import subprocess
import time
import webbrowser
import builtins

try:
    import ctypes as _c
    _c.windll.shcore.SetProcessDpiAwareness(2)   # real pixels: same coordinates as the widget, exact hit-tests
except Exception:
    pass
import uiautomation as auto
auto.SetGlobalSearchTimeout(1.0)          # never wait 10 s for a control that is not there
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("hands")
_refs: dict[int, auto.Control] = {}
_refs_t = [0.0]                     # when THIS process last numbered the screen
SNAP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "last_screen.json")


def _ref(n: int):
    """Element n of the newest numbered screen — ours, or the one main.py attached to the
    command (another process: its controls are found again by position and name)."""
    import json
    try:
        import builtins
        with builtins.open(SNAP_FILE, encoding="utf-8") as f:
            snap = json.load(f)
    except Exception:
        snap = None
    if snap and snap.get("t", 0) > _refs_t[0] + 0.01 and str(n) in snap.get("items", {}):
        name, ctype, (l, t, w, h) = snap["items"][str(n)]
        try:
            c = auto.ControlFromPoint(l + w // 2, t + h // 2)
            def same(c):
                r = c.BoundingRectangle
                nm = (c.Name or "").strip().replace("\n", " ")[:80]
                box = abs(r.left - l) <= 3 and abs(r.top - t) <= 3 and abs(r.width() - w) <= 4 and abs(r.height() - h) <= 4
                return c.ControlTypeName == ctype and (box or (nm and nm[:40] == name[:40]))
            for _ in range(8):                        # the point may hit a child (text inside a button)
                if c is None:
                    break
                if same(c):
                    return c
                c = c.GetParentControl()
            # covered by an overlay or nested oddly: search the foreground window for that exact box
            win = auto.GetForegroundControl()
            top = (win.GetTopLevelControl() or win) if win else None
            if top is not None:
                import skills
                for c in skills.find_all(top, ctype):
                    try:
                        if same(c):
                            return c
                    except Exception:
                        continue
        except Exception:
            pass
        return None                                     # moved or gone: better nothing than a wrong click
    return _refs.get(n)

DANGER_WORDS = re.compile(
    r"send|отправ|göndər|delete|удал|\bsil\b|pay|оплат|ödə|buy|купить|satın|"
    r"publish|опублик|paylaş|post\b|submit|подтверд|təsdiq|erase|стереть",
    re.I,
)
CHAT_WINDOWS = re.compile(r"whatsapp|telegram|instagram|gmail|почта|outlook|messenger|mail|chatgpt|codex|^claude$", re.I)
INTERACTIVE = {
    "ButtonControl", "EditControl", "HyperlinkControl", "MenuItemControl",
    "ListItemControl", "TabItemControl", "CheckBoxControl", "RadioButtonControl",
    "ComboBoxControl", "TreeItemControl", "DocumentControl", "SplitButtonControl",
    "DataItemControl", "SliderControl",
}


def _point(ctrl, label: str = "") -> None:
    """Tell the widget where we are about to act, so «Клод» flies there first."""
    import json, socket
    try:
        r = ctrl.BoundingRectangle
        msg = {"rect": [r.left, r.top, r.width(), r.height()], "label": label[:60]}
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps(msg).encode(), ("127.0.0.1", 47811))
        time.sleep(0.15)                     # let the character arrive
        import eyes
        eyes.glide(r.left + r.width() // 2, r.top + r.height() // 2)   # visible cursor at the chosen speed
    except Exception:
        pass


def _report(text: str) -> None:
    """Show/speak an action's result at once, without waiting for Claude's closing sentence."""
    import json, socket
    try:
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps({"result": text}, ensure_ascii=False).encode("utf-8"), ("127.0.0.1", 47811))
    except Exception:
        pass


# Owner's choice 18.12: no Yes/No boxes. Set VH_CONFIRM=1 to bring them back.
ASK = os.environ.get("VH_CONFIRM") == "1"


def hold_draft(text: str = "") -> str:
    """Owner's rule 18.12: messages are never sent by themselves. The text stays
    typed in the field; Voice Hands waits for «отправь» / «редактируй» / «отмена»."""
    import json, socket
    try:
        fg = auto.GetForegroundControl()
        top = fg.GetTopLevelControl() if fg else None
        foc = auto.GetFocusedControl()
        r = foc.BoundingRectangle if foc else None
        if not text and foc is not None:
            try:
                text = foc.GetValuePattern().Value
            except Exception:
                text = ""
        msg = {"draft": text, "hwnd": top.NativeWindowHandle if top else 0,
               "title": top.Name if top else "",
               "x": (r.left + r.right) // 2 if r else 0, "y": (r.top + r.bottom) // 2 if r else 0}
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps(msg, ensure_ascii=False).encode("utf-8"), ("127.0.0.1", 47811))
    except Exception:
        pass
    return "Черновик набран и НЕ отправлен. Владелец сам скажет «отправь» или «редактируй». Ничего больше не нажимай, коротко скажи, что текст готов."


SEND_WORDS = re.compile(r"\bsend\b|отправ|göndər", re.I)
PAY_WORDS = re.compile(r"\bpay\b|оплат|ödə|\bbuy\b|купить|satın", re.I)


def _blocked(name: str) -> str | None:
    """What the code never lets Claude press, whatever it was asked or read on the screen: sending in a chat, paying."""
    if PAY_WORDS.search(name):
        return "Оплату и покупку нажимает только владелец сам. Остановись и скажи ему об этом."
    if SEND_WORDS.search(name) and CHAT_WINDOWS.search(_fg_title()):
        return hold_draft()
    return None


def _confirm(what: str) -> bool:
    """Topmost Yes/No box. Returns True only if the owner clicks Yes."""
    if not ASK:
        return True
    MB_YESNO, MB_ICONWARNING, MB_TOPMOST, MB_SETFOREGROUND = 0x4, 0x30, 0x40000, 0x10000
    r = ctypes.windll.user32.MessageBoxW(
        0, f"Claude хочет сделать:\n\n{what}\n\nРазрешить?", "Voice Hands — подтверждение",
        MB_YESNO | MB_ICONWARNING | MB_TOPMOST | MB_SETFOREGROUND,
    )
    return r == 6  # IDYES


def _fg_title() -> str:
    try:
        return auto.GetForegroundControl().Name or ""
    except Exception:
        return ""


@mcp.tool()
def _own(hwnd) -> bool:
    """True if the window belongs to Voice Hands (main process), not to a real app."""
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    k = ctypes.windll.kernel32
    hp = k.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not hp:
        return False
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = ctypes.c_ulong(520)
        k.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n))
        return "voice-hands" in buf.value.lower()
    finally:
        k.CloseHandle(hp)


def _next_window():
    """First visible titled top-level window (z-order) that is not ours."""
    u = ctypes.windll.user32
    h = u.GetTopWindow(None)
    buf = ctypes.create_unicode_buffer(256)
    while h:
        if u.IsWindowVisible(h) and u.GetWindowTextW(h, buf, 256) and not _own(h) and buf.value not in ("Program Manager",):
            return h
        h = u.GetWindow(h, 2)            # GW_HWNDNEXT
    return None


def screen(max_items: int = 70) -> str:
    """Read the foreground window: its title and a numbered list of visible
    buttons, fields, links and list items. Call it before clicking, and again
    after anything changes. Numbers are valid until the next screen() call."""
    with auto.UIAutomationInitializerInThread():
        _refs.clear()
        _items: dict = {}
        win = auto.GetForegroundControl()
        if win is None:
            return "Нет активного окна."
        top = win.GetTopLevelControl() or win
        if top.ProcessId == os.getpid() or _own(top.NativeWindowHandle):
            # our own widget/panel is in front: describe the window under it instead
            nxt = _next_window()
            if nxt:
                top = auto.ControlFromHandle(nxt)
        import eyes
        if eyes.is_hidden(top.Name):
            return f"Окно {top.Name!r} владелец скрыл от помощника (Настройки → скрытые приложения). Не смотри и не трогай его."
        lines = [f"Окно: {top.Name!r}"]
        if top.ClassName == "Chrome_WidgetWin_1" and (top.Name or "").endswith("Google Chrome"):
            try:
                bar = top.EditControl(searchDepth=12, Name="Address and search bar")
                if not bar.Exists(0.2):
                    bar = top.EditControl(searchDepth=12, Name="Адресная строка и строка поиска")
                if bar.Exists(0.2):
                    lines.append(f"Chrome, адрес: {bar.GetValuePattern().Value}")
                else:
                    lines.append("Chrome")
            except Exception:
                lines.append("Chrome")
            try:
                import catalog
                tc = catalog._tabstrip(top.NativeWindowHandle)
                tabs = [t.Name for t in tc.GetChildren() if t.ControlTypeName == "TabItemControl"] if tc else []
                if tabs:
                    lines.append("Вкладки: " + " | ".join(x[:40] for x in tabs[:12]))
            except Exception:
                pass
        deadline = time.time() + 2.5
        n = 0
        root = top
        if top.ClassName == "Chrome_WidgetWin_1" and not (top.Name or "").endswith("Google Chrome"):
            try:
                import catalog
                catalog.wake(top)
            except Exception:
                pass
        if top.ClassName == "Chrome_WidgetWin_1" and (top.Name or "").endswith("Google Chrome"):
            # skip Chrome's own toolbar and extensions: list only the web page
            doc = None
            for c, _d in auto.WalkControl(top, maxDepth=12):
                if c.ControlTypeName == "DocumentControl" and c.Name and not c.IsOffscreen:
                    doc = c
                    break
            if doc is not None:
                root = doc
                lines.append("(ниже — элементы страницы; вкладки, адрес и назад — через keys: ctrl+t, ctrl+l, alt+Left)")
        kind_prev_names: list[str] = []
        try:
            import skills
            found = skills.find_all(root, *sorted(INTERACTIVE))      # native FindAll, ~10x faster
        except Exception:
            found = []
        walk = ((c, 0) for c in found) if found else auto.WalkControl(root, maxDepth=40)
        for ctrl, _depth in walk:
            if time.time() > deadline or n >= max_items:
                lines.append("…(список обрезан)")
                break
            try:
                if ctrl.ControlTypeName not in INTERACTIVE or ctrl.IsOffscreen:
                    continue
                name = (ctrl.Name or "").strip().replace("\n", " ")[:80]
                value = ""
                if ctrl.ControlTypeName == "EditControl":
                    try:
                        value = (ctrl.GetValuePattern().Value or "")[:60]
                    except Exception:
                        pass
                if not name and not value and ctrl.ControlTypeName != "EditControl":
                    continue
            except Exception:
                continue
            if name and kind_prev_names and any(name == p or (len(name) > 12 and name in p) for p in kind_prev_names[-3:]):
                continue                      # nested duplicate (lists in web pages)
            kind_prev_names.append(name)
            n += 1
            _refs[n] = ctrl
            try:
                r = ctrl.BoundingRectangle
                _items[str(n)] = [name, ctrl.ControlTypeName, [r.left, r.top, r.width(), r.height()]]
            except Exception:
                pass
            kind = ctrl.ControlTypeName.replace("Control", "")
            extra = f" = {value!r}" if value else ""
            zone = _zone(ctrl, top)
            lines.append(f"[{n}] {kind}: {name}{extra}" + (f"  ({zone})" if zone else ""))
        _refs_t[0] = time.time()
        try:
            import json
            tmp = SNAP_FILE + ".tmp"
            import builtins
            with builtins.open(tmp, "w", encoding="utf-8") as f:
                json.dump({"t": _refs_t[0], "pid": os.getpid(), "items": _items}, f, ensure_ascii=False)
            __import__('safefile').swap(tmp, SNAP_FILE)
        except Exception:
            pass
        return "\n".join(lines)


CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def _chrome_open(url: str, profile_dir: str = "Profile 1") -> None:
    """All web pages go to Google Chrome (never Edge), then Chrome is put in front."""
    if url and not re.match(r"^[a-z]+:", url):
        url = "https://" + url
    u = ctypes.windll.user32
    before = u.GetForegroundWindow()
    subprocess.Popen([CHROME_EXE, f"--profile-directory={profile_dir}"] + ([url] if url else []))
    end = time.time() + 4
    buf = ctypes.create_unicode_buffer(300)
    while time.time() < end:                       # Chrome brings its window up by itself: just wait for it
        time.sleep(0.05)
        h = u.GetForegroundWindow()
        u.GetWindowTextW(h, buf, 300)
        if buf.value.endswith("Google Chrome") and (h != before or time.time() > end - 3.2):
            return


def _zone(ctrl, top) -> str:
    """Where the element is inside the window: «вверху слева», «в центре»…"""
    try:
        r, t = ctrl.BoundingRectangle, top.BoundingRectangle
        fx = ((r.left + r.right) / 2 - t.left) / max(1, t.width())
        fy = ((r.top + r.bottom) / 2 - t.top) / max(1, t.height())
        v = "вверху" if fy < 0.2 else "внизу" if fy > 0.8 else ""
        h = "слева" if fx < 0.33 else "справа" if fx > 0.67 else ""
        return " ".join(x for x in (v, h) if x) or "в центре"
    except Exception:
        return ""


def _wait_new_window(before: set, timeout: float = 4.0) -> None:
    """After launching something, bring its new window to the front."""
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(0.25)
        for w in auto.GetRootControl().GetChildren():
            if w.Name and w.NativeWindowHandle not in before and not w.IsOffscreen:
                try:
                    w.SetActive(waitTime=0.05); w.SetFocus()
                except Exception:
                    pass
                time.sleep(0.3)
                return


def _after(msg: str) -> str:
    """Every action returns the fresh screen, so Claude needs no extra call."""
    return msg + "\n\n" + screen()


def _find(text: str):
    """Best visible element whose name matches text (exact > startswith > contains > fuzzy)."""
    import difflib
    want = text.lower().strip()
    best, score = None, 0.0
    win = auto.GetForegroundControl()
    top = (win.GetTopLevelControl() or win) if win else None
    if top is None:
        return None
    deadline = time.time() + 2.0
    for ctrl, _d in auto.WalkControl(top, maxDepth=40):
        if time.time() > deadline:
            break
        try:
            if ctrl.ControlTypeName not in INTERACTIVE or ctrl.IsOffscreen:
                continue
            name = (ctrl.Name or "").lower().strip()
        except Exception:
            continue
        if not name:
            continue
        sc = (1.0 if name == want else 0.9 if name.startswith(want) else 0.8 if want in name
              else difflib.SequenceMatcher(None, want, name).ratio() * 0.7)
        if sc > score:
            best, score = ctrl, sc
            if sc == 1.0:
                break
    return best if score >= 0.45 else None


def _press(ctrl) -> str:
    """Click that checks itself: scroll into view, make sure nothing covers the
    element (hit-test), otherwise press it through UIA patterns without the mouse."""
    try:
        if ctrl.IsOffscreen:
            try:
                ctrl.GetScrollItemPattern().ScrollIntoView(waitTime=0.1)
            except Exception:
                pass
        if not ctrl.IsEnabled:
            return "неактивна"
        r = ctrl.BoundingRectangle
        cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        hit = auto.ControlFromPoint(cx, cy)
        mine = False
        try:
            rid = ctrl.GetRuntimeId()
            c, k = hit, 0
            while c is not None and k < 6:                     # hit is the element or inside it
                if c.GetRuntimeId() == rid:
                    mine = True; break
                c, k = c.GetParentControl(), k + 1
        except Exception:
            mine = True
        if r.width() > 0 and mine:
            ctrl.Click(simulateMove=False, waitTime=0.1)
            return "мышь"
        for get in ("GetInvokePattern", "GetSelectionItemPattern", "GetTogglePattern", "GetExpandCollapsePattern"):
            try:
                pat = getattr(ctrl, get)()
                {"GetInvokePattern": lambda: pat.Invoke(waitTime=0.05),
                 "GetSelectionItemPattern": lambda: pat.Select(waitTime=0.05),
                 "GetTogglePattern": lambda: pat.Toggle(waitTime=0.05),
                 "GetExpandCollapsePattern": lambda: pat.Expand(waitTime=0.05)}[get]()
                return "без мыши"
            except Exception:
                continue
        ctrl.Click(simulateMove=False, waitTime=0.1)
        return "мышь (перекрыт?)"
    except Exception as e:
        return f"ошибка {e}"


@mcp.tool()
def do(steps: list[str]) -> str:
    """Run several actions in ONE call (fast). Each step is a string:
    'click:<button text>'  'click:#<number from screen list>'  'ocr:<visible text>'
    'type:<text>'  'enter'  'keys:<combo>'  'scroll:down|up'  'go:<place name>'
    'focus:<window title part>'  'open:<app or url>'  'wait:<seconds>'.
    Example: ["click:Поиск", "type:погода Баку", "enter"].
    Returns what happened and the fresh screen."""
    log = []
    import abort
    t0 = time.time()
    with auto.UIAutomationInitializerInThread():
        for st in steps:
            if abort.since(t0):
                log.append("остановлено владельцем"); break
            kind, _, arg = st.partition(":")
            kind = kind.strip().lower()
            if kind == "click" and re.fullmatch(r"\s*#?\d+\s*", arg):      # number from the screen list
                ctrl = _ref(int(arg.strip(" #")))
                if ctrl is None:
                    log.append(f"нет элемента #{arg.strip()} — остановился"); break
                name = ctrl.Name or ctrl.ControlTypeName
                if _blocked(name):
                    log.append(_blocked(name)); break
                if DANGER_WORDS.search(name) and not _confirm(f"нажать «{name}»"):
                    log.append("владелец запретил"); break
                _point(ctrl, name)
                how = _press(ctrl)
                time.sleep(0.35)
                if how == "неактивна" or how.startswith("ошибка"):
                    log.append(f"«{name}» не нажалась ({how}) — остановился"); break
                log.append(f"нажал «{name}»")
            elif kind in ("ocr", "click_text"):
                import vision
                if DANGER_WORDS.search(arg):
                    log.append(f"«{arg}» — опасная кнопка, не нажимаю"); break
                r = vision.click_text(arg, point=_vis_point)
                log.append(r)
                if not r.startswith("Нажал"):
                    break
                time.sleep(0.35)
            elif kind == "scroll":
                a2 = (arg or "down").strip().lower()
                auto.WheelUp(5) if a2.startswith(("up", "вверх")) else auto.WheelDown(5)
                log.append(f"прокрутил {a2}"); time.sleep(0.25)
            elif kind == "go":
                import catalog
                got = catalog.goto(arg.strip())
                log.append(got[0] if got else f"не нашёл «{arg}» — остановился")
                if not got:
                    break
                time.sleep(0.4)
            elif kind == "focus":
                log.append(focus(arg)[:60])
            elif kind == "click":
                ctrl = _find(arg)
                if ctrl is None:
                    import vision                              # last resort: read the screen
                    if DANGER_WORDS.search(arg):
                        log.append(f"не нашёл «{arg}» — остановился"); break
                    r = vision.click_text(arg, point=_vis_point)
                    if r.startswith("Нажал"):
                        log.append(r + " (по OCR)"); time.sleep(0.35); continue
                    log.append(f"не нашёл «{arg}»: {r} — остановился")
                    break
                name = ctrl.Name or arg
                if _blocked(name):
                    log.append(_blocked(name)); break
                if DANGER_WORDS.search(name) and not _confirm(f"нажать «{name}» в окне «{_fg_title()}»"):
                    log.append("владелец запретил"); break
                _point(ctrl, name)
                how = _press(ctrl)
                time.sleep(0.35)
                if how == "неактивна" or how.startswith("ошибка"):
                    log.append(f"«{name}» не нажалась ({how}) — остановился"); break
                log.append(f"нажал «{name}»")
            elif kind == "type":
                auto.SetClipboardText(arg)
                auto.SendKeys("{Ctrl}v", waitTime=0.1)
                log.append("набрал текст")
            elif kind == "enter":
                if CHAT_WINDOWS.search(_fg_title()):
                    log.append(hold_draft()); break
                auto.SendKeys("{Enter}", waitTime=0.3)
                log.append("Enter")
            elif kind == "keys" and "{enter}" in arg.lower() and CHAT_WINDOWS.search(_fg_title()):
                log.append(hold_draft()); break
            elif kind == "keys":
                auto.SendKeys(arg, waitTime=0.15)
                log.append(f"клавиши {arg}")
            elif kind == "open":
                _open_plain(arg)
                log.append(f"открыл {arg}")
            elif kind == "wait":
                time.sleep(min(5.0, float(arg or 1)))
    return _after("; ".join(log))


def _open_plain(target: str) -> None:
    if re.match(r"^(https?://|www\.)", target, re.I) or re.fullmatch(r"[\w.-]+\.(com|az|ru|net|org|io|me|ai|app)(/\S*)?", target, re.I):
        _chrome_open(target)
    elif target.lower().strip() in ("chrome", "хром", "браузер", "browser", "интернет"):
        _chrome_open("")
    else:
        before = {w.NativeWindowHandle for w in auto.GetRootControl().GetChildren()}
        os.startfile(target)
        _wait_new_window(before)


@mcp.tool()
def play(query: str) -> str:
    """Play music or a video on YouTube: searches and starts the first result.
    Use it for «включи песню/музыку X». If he named no song or singer («какую-нибудь», «хорошую», «другое», «на свой вкус»),
    pass his own words: the song is then chosen by his taste. NEVER invent a song or a singer yourself."""
    import urllib.parse
    import music
    plain = music.wish(query) or music.wish("включи музыку " + query)
    v = music.pick(query) if plain or not query.strip() else music.named(query)
    if v:
        return music.show(v)
    try:
        builtins.open(os.path.join(HERE, "music_last.txt"), "w", encoding="utf-8").write(query)
    except OSError:
        pass
    _chrome_open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    words = [w.lower() for w in re.findall(r"\w+", query) if len(w) > 2][:4] or [query.lower()]
    end = time.time() + 9
    with auto.UIAutomationInitializerInThread():
        import skills
        while time.time() < end:
            time.sleep(0.4)
            win = auto.GetForegroundControl()
            top = (win.GetTopLevelControl() or win) if win else None
            title = (top.Name or "").lower() if top else ""
            if "youtube" not in title or not any(w in title for w in words):
                continue                                # still the old page
            vids = []
            for c in skills.find_all(top, "HyperlinkControl"):
                try:
                    if c.AutomationId == "video-title" and c.Name:
                        vids.append(c)
                except Exception:
                    continue
            # YouTube is a single-page app: the title changes before the old results are replaced,
            # so take a result that matches the request; only late in the wait accept the first one
            hit = next((c for c in vids if sum(w in c.Name.lower() for w in words) >= min(2, len(words))), None)
            if hit is None and time.time() > end - 2.5:
                hit = next((c for c in vids if not c.IsOffscreen), None)
            if hit is not None:
                _point(hit, hit.Name[:50])
                _press(hit)
                return f"Включил: {hit.Name[:80]}"
    return "Открыл поиск на YouTube, но первое видео не нашёл — нажми сам или скажи «нажми первое видео»."


@mcp.tool()
def windows() -> str:
    """List open top-level windows."""
    with auto.UIAutomationInitializerInThread():
        out = []
        for w in auto.GetRootControl().GetChildren():
            if w.Name and not w.IsOffscreen:
                out.append(f"- {w.Name}")
        return "\n".join(out[:40]) or "Окон нет."


@mcp.tool()
def focus(title_part: str) -> str:
    """Bring a window to the front by part of its title. Returns its screen."""
    with auto.UIAutomationInitializerInThread():
        for w in auto.GetRootControl().GetChildren():
            if w.Name and title_part.lower() in w.Name.lower():
                w.SetActive(waitTime=0.05)
                w.SetFocus()
                time.sleep(0.2)
                return _after(f"Открыто окно: {w.Name}")
        return f"Окно с «{title_part}» не найдено."


@mcp.tool()
def open(target: str) -> str:
    """Open an app, file, folder or URL and bring it to the front. Returns the
    fresh screen. Examples: 'chrome', 'notepad',
    'explorer', 'https://web.whatsapp.com', a folder path."""
    with auto.UIAutomationInitializerInThread():
        before = {w.NativeWindowHandle for w in auto.GetRootControl().GetChildren()}
        if re.match(r"^(https?://|www\.)", target, re.I) or re.fullmatch(r"[\w.-]+\.(com|az|ru|net|org|io|me|ai|app)(/\S*)?", target, re.I):
            _chrome_open(target)
        elif target.lower().strip() in ("chrome", "хром", "браузер", "browser", "google chrome", "интернет"):
            _chrome_open("")
        else:
            try:
                os.startfile(target)
            except OSError:
                subprocess.Popen(["cmd", "/c", "start", "", target], shell=False)
            _wait_new_window(before)
        return _after(f"Открыто: {target}")


@mcp.tool()
def click(n: int, double: bool = False, right: bool = False) -> str:
    """Click element number n from the last screen list. Returns the fresh
    screen (new numbers)."""
    with auto.UIAutomationInitializerInThread():
        ctrl = _ref(n)
        if ctrl is None:
            return "Этой кнопки больше нет на месте (экран изменился) — вызови screen()."
        name = ctrl.Name or ctrl.ControlTypeName
        if _blocked(name):
            return _blocked(name)
        if DANGER_WORDS.search(name) and not _confirm(f"нажать «{name}» в окне «{_fg_title()}»"):
            return "Владелец запретил это действие. Остановись и сообщи."
        _point(ctrl, name)
        try:
            if right:
                ctrl.RightClick(simulateMove=False, waitTime=0.1)
            elif double:
                ctrl.DoubleClick(simulateMove=False, waitTime=0.1)
            else:
                how = _press(ctrl)
                if how == "неактивна" or how.startswith("ошибка"):
                    return f"Не получилось нажать «{name}»: {how}"
        except Exception as e:
            return f"Не получилось нажать: {e}"
        time.sleep(0.4)
        return _after(f"Нажато: {name}")


@mcp.tool()
def type(text: str, n: int = 0, enter: bool = False) -> str:
    """Type text (any language) into element n from screen(), or into the
    focused field when n=0. enter=True presses Enter after typing."""
    with auto.UIAutomationInitializerInThread():
        if n:
            ctrl = _ref(n)
            if ctrl is None:
                return "Этой кнопки больше нет на месте (экран изменился) — вызови screen()."
            _point(ctrl, ctrl.Name or "поле")
            ctrl.Click(simulateMove=False, waitTime=0.1)
            time.sleep(0.15)
        auto.SetClipboardText(text)
        auto.SendKeys("{Ctrl}v", waitTime=0.1)
        if enter and CHAT_WINDOWS.search(_fg_title()):
            return hold_draft(text)
        if enter:
            auto.SendKeys("{Enter}", waitTime=0.2)
        return "Набрано" + (" и отправлено Enter" if enter else "")


@mcp.tool()
def keys(combo: str) -> str:
    """Press keys. Syntax: '{Ctrl}l', '{Ctrl}{Shift}t', '{Alt}{F4}', '{Enter}',
    '{Tab}', '{Esc}', '{Down}', '{Win}d'."""
    if "{enter}" in combo.lower() and CHAT_WINDOWS.search(_fg_title()):
        with auto.UIAutomationInitializerInThread():
            return hold_draft()
    if re.search(r"\{alt\}\{f4\}", combo, re.I) and not _confirm(f"закрыть «{_fg_title()}»"):
        return "Владелец запретил."
    with auto.UIAutomationInitializerInThread():
        auto.SendKeys(combo, waitTime=0.1)
    return f"Нажато {combo}"


@mcp.tool()
def scroll(direction: str = "down", amount: int = 5) -> str:
    """Scroll the window under the mouse: direction 'up' or 'down'."""
    with auto.UIAutomationInitializerInThread():
        if direction == "up":
            auto.WheelUp(amount)
        else:
            auto.WheelDown(amount)
    return f"Прокрутил {direction}"


HERE = os.path.dirname(os.path.abspath(__file__))
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
import personal
PROFILES = personal.profiles()                     # personal.json


def _sections() -> list[tuple[str, str]]:
    out = []
    for name in ("knowledge.md", "learned.md"):
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            continue
        text = builtins.open(path, encoding="utf-8").read()
        for part in re.split(r"(?m)^## ", text):
            if part.strip():
                title, _, body = part.partition("\n")
                out.append((title.strip(), body.strip()))
    return out


@mcp.tool()
def notes(topic: str = "") -> str:
    """Owner's knowledge base: programs, browser profiles, sites, folders,
    projects/clients, pipelines, rules. Call with a keyword (e.g. 'проекты',
    'почта', 'профили', 'правила', 'рилс'). Empty topic = list of sections.
    Check it before any task about his projects, accounts or messages."""
    secs = _sections()
    if not topic.strip():
        return "Разделы: " + "; ".join(t for t, _ in secs)
    words = [w for w in re.findall(r"\w+", topic.lower()) if len(w) > 2]
    scored = []
    for t, b in secs:
        tl, bl = t.lower(), b.lower()
        score = sum(5 * (w in tl) + bl.count(w) for w in words)
        if score:
            scored.append((score, t, b))
    scored.sort(reverse=True)
    if not scored:
        return "Ничего не нашёл. Разделы: " + "; ".join(t for t, _ in secs)
    return "\n\n".join(f"## {t}\n{b}" for _, t, b in scored[:3])[:6000]


@mcp.tool()
def learn_command(phrase: str, steps: list[str]) -> str:
    """Teach yourself a voice command: next time the owner says `phrase` it runs `steps`
    instantly, without you. Use when he says «когда я говорю X — делай Y» / «запомни команду».
    steps = do() syntax: go:place, focus:title, click:Name, ocr:text, keys:ctrl+t, scroll:down,
    wait:1, open:app. Never use click:#N (numbers change) or type: (text changes)."""
    if not steps or any(str(x).lower().startswith(("click:#", "type:")) for x in steps):
        return "Нельзя: шаги с click:#N или type: каждый раз разные. Используй имена кнопок."
    import memory
    memory.teach(phrase, {"name": "do", "input": {"steps": list(steps)}})
    return f"Выучил: «{phrase}»."


@mcp.tool()
def forget_command(phrase: str) -> str:
    """Forget a learned voice command («забудь команду X»)."""
    import memory
    return "Забыл." if memory.forget(phrase) else "Такой выученной команды нет."


@mcp.tool()
def remember(fact: str) -> str:
    """Save a lasting fact about the owner so you know it after restarts: people and who they are
    («Лейла — жена»), preferences («любит Nujabes», «по утрам кофе»), his projects, his corrections
    («нет, Тураль — это бухгалтер»), and anything he asks to remember. Call it YOURSELF, without being
    asked, whenever such a fact comes up. Never save passwords, codes, card numbers."""
    path = os.path.join(HERE, "learned.md")
    new = not os.path.exists(path)
    with builtins.open(path, "a", encoding="utf-8") as f:
        if new:
            f.write("## Запомнено со слов владельца\n")
        f.write(f"- {time.strftime('%d.%m.%Y')}: {fact.strip()}\n")
    return "Запомнил."


@mcp.tool()
def chrome(url: str = "", profile: str = "") -> str:
    """Open a URL in Google Chrome in a given profile (names: see notes("профили");
    empty = the owner's main profile)."""
    profile = profile or personal.default_profile()
    with auto.UIAutomationInitializerInThread():
        before = {w.NativeWindowHandle for w in auto.GetRootControl().GetChildren()}
        _chrome_open(url, PROFILES.get(profile.lower().strip(), "Profile 1"))
        return _after(f"Chrome ({profile}): {url or 'новое окно'}")


def _value(ctrl) -> str:
    try:
        return ctrl.GetValuePattern().Value or ""
    except Exception:
        return ""


def _front(hwnd: int) -> bool:
    """Bring the window to the front for real and confirm it (Windows may refuse)."""
    u = ctypes.windll.user32
    if u.GetForegroundWindow() == hwnd:
        return True
    try:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)
        u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)     # Alt tap unlocks SetForegroundWindow
        u.SetForegroundWindow(hwnd)
    except Exception:
        pass
    end = time.time() + 1.0
    while time.time() < end:
        if u.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


def draft_box(d: dict):
    """The exact field that holds this draft, focused, with its window in front — or None.
    Nothing is ever typed or deleted by coordinates alone."""
    hwnd, want = d.get("hwnd") or 0, (d.get("draft") or "").strip()
    if not hwnd or not ctypes.windll.user32.IsWindow(hwnd):
        return None
    win = auto.ControlFromHandle(hwnd)
    import skills
    boxes = skills.find_all(win, "EditControl", "DocumentControl")
    key = want[:25]
    box = next((b for b in boxes if key and key in _value(b)), None)
    if box is None and not want and d.get("x") and d.get("y"):          # replace_draft: the field at x,y of THIS window
        for b in boxes:
            r = b.BoundingRectangle
            if r.left <= d["x"] <= r.right and r.top <= d["y"] <= r.bottom:
                box = b; break
    if box is None or not _front(hwnd):
        return None
    try:
        box.SetFocus()
        r = box.BoundingRectangle
        auto.Click((r.left + r.right) // 2, min(r.bottom - 6, (r.top + r.bottom) // 2), waitTime=0.08)
    except Exception:
        return None
    return box


def _put_into(hwnd: int, x: int, y: int, text: str, old: str = "") -> None:
    box = draft_box({"hwnd": hwnd, "draft": old, "x": x, "y": y})
    if box is None:
        raise RuntimeError("черновик не найден")
    auto.SendKeys("{Ctrl}a", waitTime=0.03)
    auto.SetClipboardText(text)
    auto.SendKeys("{Ctrl}v", waitTime=0.15)


@mcp.tool()
def replace_draft(hwnd: int, x: int, y: int, text: str) -> str:
    """Replace the waiting (unsent) draft with new text. hwnd/x/y come from the
    owner's edit request. The new text also stays unsent."""
    with auto.UIAutomationInitializerInThread():
        try:
            _put_into(hwnd, x, y, text)
        except RuntimeError:
            return "Поле с черновиком не найдено — ничего не менял. Скажи владельцу."
        hold_draft(text)
    return "Черновик заменён и не отправлен. Коротко скажи владельцу новый текст."


def _vis_point(x, y, w, h, label):
    import json, socket
    try:
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps({"rect": [x - w // 2, y - h // 2, w, h], "label": label[:60]}).encode(), ("127.0.0.1", 47811))
        time.sleep(0.15)
    except Exception:
        pass


@mcp.tool()
def look(query: str = "") -> str:
    """See the front window with OCR (for games, pictures, canvas — where screen() shows
    no buttons). Without query: all text lines with positions. With query: where it is."""
    import vision
    lines, dt = vision.read_screen()
    if query:
        hits = vision.find_text(query, lines)
        if not hits:
            return f"«{query}» на экране не видно (OCR {dt:.2f} с)."
        return "\n".join(f"«{t[:50]}» в точке ({(b[0]+b[2])//2},{(b[1]+b[3])//2}) совпадение {sc:.2f}" for sc, t, b in hits[:6])
    return f"OCR {dt:.2f} с:\n" + "\n".join(f"({(l['box'][0]+l['box'][2])//2},{(l['box'][1]+l['box'][3])//2}) {l['text'][:70]}" for l in lines[:80])


@mcp.tool()
def click_text(query: str) -> str:
    """Click visible text found by OCR — only when it is unambiguous. For things
    screen()/click can't reach. Never for «Отправить»/«Оплатить» and similar."""
    import vision
    if _blocked(query):
        return _blocked(query)
    if DANGER_WORDS.search(query) and not _confirm(f"нажать «{query}»"):
        return "Владелец запретил это действие."
    r = vision.click_text(query, point=_vis_point)
    time.sleep(0.3)
    return _after(r)


@mcp.tool()
def command(text: str) -> str:
    """Run one simple everyday command exactly as the owner would say it, by the fast
    local executor: «открой ватсап», «открой чат Тураль», «напиши Тураль: привет»
    (draft), «закрой вкладку», «прокрути вниз», «найди погоду в Баку». Split a long
    request into such commands. Returns what happened or «не понял»."""
    import router, executor
    a = router.parse(text)
    if a is None:
        return "Не понял эту команду — сделай её другими инструментами."
    r = executor.run(a)
    if not r:
        return "Не получилось — сделай другими инструментами."
    _report(r.replace(executor.FAIL, ""))
    return _after(r)


@mcp.tool()
def go(name: str) -> str:
    """Go to anything by its everyday name: a site («мой сайт», «ватсап», «почта»,
    «реклама», «ютуб», any domain), an app («гпт»/«кодекс», «клод», «ворд»),
    a folder («рилсы», «проекты», a project folder name). An already open
    tab/window is reused, nothing is opened twice. Returns the fresh screen."""
    import catalog
    got = catalog.goto(name)
    if not got:
        return f"Не знаю, что такое «{name}». Посмотри notes() или открой через open()."
    _report(got[0])
    return _after(got[0])


@mcp.tool()
def open_chat(app: str, item: str) -> str:
    """Open a chat / project / item by its visible name inside an app or site:
    open_chat("кодекс", "3D Баку"), open_chat("клод", "Voice Hands"),
    open_chat("ватсап", "Tural"). Returns the fresh screen."""
    import catalog, skills
    if catalog.resolve(app) and "whatsapp" in str(catalog.resolve(app)):
        r = skills.wa_open_chat(item)
    else:
        r = catalog.open_item(app, item)
    if r:
        _report(r)
    return _after(r or f"«{item}» в {app} не нашёл — смотри экран и выбери сам.")


@mcp.tool()
def write(app: str, text: str, send: bool = False) -> str:
    """Type text into the main input of an app/site (ChatGPT/Codex, Claude,
    the open WhatsApp chat…) and press Enter if send."""
    import catalog, skills
    if catalog.resolve(app) and "whatsapp" in str(catalog.resolve(app)):
        r = skills.wa_send(text)
    else:
        r = catalog.write_in(app, text, False)
    return (r + "\n" + "Черновик ждёт «отправь».") if r else _after("Поле ввода не нашёл.")


@mcp.tool()
def wa_read(chat: str, n: int = 5) -> str:
    """WhatsApp WITHOUT the screen (fast, ~0.1 s): last n messages of a chat by contact name («Али», «Лейла»).
    Use this first for anything about WhatsApp messages; only if it says the bridge is off, use the screen."""
    import wa
    if not wa.available():
        return "Мост WhatsApp выключен — работай через экран (WhatsApp в Chrome)."
    import waskills
    try:
        c = waskills.pick(chat)
    except waskills.Ambiguous as e:
        return f"Несколько подходящих контактов: {e}. Спроси владельца, какой из них, и вызови снова с полным именем."
    if not c:
        return f"Чат «{chat}» не найден."
    msgs = wa.last(c[0], max(1, min(int(n), 20)))
    return f"Чат {c[1]}:\n" + "\n".join(f"{m['time']} {'я' if m['from_me'] else c[1]}: {m['text']}" for m in msgs)


@mcp.tool()
def wa_new(minutes: int = 120) -> str:
    """WhatsApp WITHOUT the screen: incoming personal messages of the last N minutes, by chat."""
    import wa
    if not wa.available():
        return "Мост WhatsApp выключен — работай через экран."
    msgs = wa.new_since(time.time() - int(minutes) * 60)
    if not msgs:
        return "Новых личных сообщений нет."
    return "\n".join(f"{m['time']} {m['name']}: {m['text'][:200]}" for m in msgs[-25:])


@mcp.tool()
def wa_draft(chat: str, text: str) -> str:
    """WhatsApp WITHOUT clicks: prepare a message to a contact. It is NOT sent: the owner hears it and says
    «отправь» (then it goes through the bridge) or «редактируй»/«отмена». Use instead of typing in WhatsApp."""
    import json as _j, socket, wa
    if not wa.available():
        return "Мост WhatsApp выключен — набери черновик через экран, как обычно (type_draft)."
    import waskills
    try:
        c = waskills.pick(chat)
    except waskills.Ambiguous as e:
        return f"Черновик НЕ создан: несколько подходящих контактов: {e}. Спроси владельца, какой, и вызови снова с полным именем."
    if not c:
        return f"Чат «{chat}» не найден — уточни имя у владельца."
    msg = {"draft": text, "jid": c[0], "title": f"WhatsApp · {c[1]}", "hwnd": 0}
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(_j.dumps(msg, ensure_ascii=False).encode("utf-8"),
                                                            ("127.0.0.1", 47811))
    return f"Черновик для {c[1]} готов и НЕ отправлен. Скажи владельцу одной строкой: «{c[1]}: {text}. Отправить?»"


# ------------------------------------------------------------------ eyes, camera, drawing (Skydive-like)
from mcp.server.mcpserver import Image as _Image


def _udp(msg: dict) -> None:
    import json as _j, socket
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(_j.dumps(msg, ensure_ascii=False).encode("utf-8"),
                                                            ("127.0.0.1", 47811))


@mcp.tool()
def see():
    """A PICTURE of the whole screen (all monitors), for what screen() can't read: pictures, games, canvases,
    maps, video, charts, design apps. Coordinates in the picture are what pointer(), draw(space="image") and
    paint(space="image") take. Windows the owner hid are black."""
    import eyes
    data, size = eyes.screen_jpeg()
    return [_Image(data=data, format="jpeg"), f"Снимок экрана {size} px. Координаты — в пикселях этого снимка."]


@mcp.tool()
def camera():
    """A photo from the webcam: «посмотри на меня», «как я выгляжу», «что у меня в руках», «нарисуй меня».
    Describe kindly and briefly. Never store or send the photo anywhere."""
    import eyes
    try:
        return [_Image(data=eyes.camera_jpeg(), format="jpeg"), "Кадр с веб-камеры."]
    except Exception as e:
        return f"Камера недоступна: {e}. Скажи владельцу проверить, что камера подключена и не занята другой программой."


@mcp.tool()
def pointer(x: int, y: int, action: str = "click") -> str:
    """Act at a point of the last see() picture: action = click | double | right | move. For things that have
    no number in screen() (canvas, game, picture). Prefer numbered clicks when they exist."""
    import eyes
    sx, sy = eyes.to_screen(x, y)
    _vis_point(sx, sy, 40, 40, action)
    eyes.glide(sx, sy)
    ctypes.windll.user32.SetCursorPos(sx, sy)
    time.sleep(0.05)
    if action == "move":
        return f"Курсор в ({x},{y})."
    down, up = (0x0008, 0x0010) if action == "right" else (0x0002, 0x0004)
    for _ in range(2 if action == "double" else 1):
        ctypes.windll.user32.mouse_event(down, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(up, 0, 0, 0, 0)
        time.sleep(0.06)
    return f"Нажал ({action}) в ({x},{y})."


@mcp.tool()
def draw(shapes: list[dict], clear: bool = False, ttl: int = 0, space: str = "image") -> str:
    """Draw ON TOP of the screen without touching anything — to SHOW: «покажи, куда нажать», «объясни, что тут»,
    «нарисуй схему». shapes: {"type": "circle", "x", "y", "r"} | {"type": "rect", "x", "y", "w", "h"} |
    {"type": "arrow"|"line", "x", "y", "x2", "y2"} | {"type": "text", "x", "y", "text", "size"} |
    {"type": "path", "points": [[x, y], ...]}; optional "color" (red, green, blue, yellow, orange, white, purple)
    and "width". space="image" = coordinates of the last see() picture; "screen" = real screen pixels (screen()).
    clear=True first removes old drawings; ttl = seconds until they vanish (0 = until «убери пометки»)."""
    import eyes
    conv = []
    for s in shapes[:60]:
        s = dict(s)
        if space == "image":
            for kx, ky in (("x", "y"), ("x2", "y2")):
                if kx in s and ky in s:
                    s[kx], s[ky] = eyes.to_screen(s[kx], s[ky])
            for k in ("r", "w", "h"):
                if k in s:
                    s[k] = int(s[k] * eyes.VIEW["k"])
            if "points" in s:
                s["points"] = [list(eyes.to_screen(p[0], p[1])) for p in s["points"]]
        conv.append(s)
    _udp({"overlay": {"shapes": conv, "clear": clear, "ttl": ttl}})
    return f"Нарисовал поверх экрана: {len(conv)} фигур. Пометки остаются, пока владелец не скажет «убери пометки»." if not ttl else f"Нарисовал {len(conv)} фигур на {ttl} с."


@mcp.tool()
def clear_drawings() -> str:
    """Remove everything draw() put on the screen."""
    _udp({"overlay": {"clear": True, "shapes": []}})
    return "Пометки убраны."


@mcp.tool()
def paint(strokes: list[list[list[float]]], box: list[int], space: str = "image") -> str:
    """Draw WITH THE MOUSE inside a drawing app (Paint, Excalidraw, Photoshop canvas…): box=[x, y, w, h] is the
    canvas area (in see() picture coordinates when space="image"); each stroke is a list of [x, y] points in
    0..1000 inside the box. Choose the pen/colour in the app first (click its tools). For a portrait: outline,
    then eyes, nose, mouth, hair; 15–60 strokes, smooth curves of 10–40 points each."""
    import abort, eyes
    if space == "image":
        x, y = eyes.to_screen(box[0], box[1])
        w, h = int(box[2] * eyes.VIEW["k"]), int(box[3] * eyes.VIEW["k"])
    else:
        x, y, w, h = box
    t0 = time.time()
    n = eyes.strokes((x, y, w, h), strokes, stop=lambda: abort.since(t0))
    return f"Нарисовал мышью {n} из {len(strokes)} линий." + (" Остановлен владельцем." if n < len(strokes) and abort.since(t0) else "")


if __name__ == "__main__":
    mcp.run()
