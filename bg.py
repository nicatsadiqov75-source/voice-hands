"""Big tasks in the background: «в фоне: найди лучшие цены на iPhone 17 в Баку».

A separate one-shot `claude -p` (Sonnet) works while the owner does other things. It does NOT touch the
screen (that belongs to the foreground assistant): it may search and read the web, read WhatsApp through the
bridge and read the owner's notes. The report goes to Desktop\\Отчёты Клода\\, and a short summary is said aloud.
"""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import threading
import time

import personal

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.expanduser("~"), "Desktop", "Отчёты Клода")
MODEL = os.environ.get("VH_BG_MODEL", "sonnet")
TOOLS = "WebSearch,WebFetch"
ALLOWED = TOOLS + ",mcp__hands__wa_read,mcp__hands__wa_new,mcp__hands__notes"
RUNNING: dict = {}          # id -> {"task", "t0", "proc"}
_say = print
_log = print

PROMPT = """Ты — фоновый помощник {owner}. Делаешь большую задачу, пока он занят другим.
Экран и мышь тебе НЕ доступны. Можно: искать и читать в интернете, читать WhatsApp (wa_read, wa_new), заметки (notes).
Ничего не отправляй и не покупай. Пиши по-русски.
Ответ — готовый отчёт в Markdown: первая строка — ГЛАВНЫЙ вывод одним предложением (его прочитают вслух),
дальше коротко по делу: пункты, цифры, ссылки на источники."""


def start(say, log=print) -> None:
    global _say, _log
    _say, _log = say, log


def _slug(s: str) -> str:
    return re.sub(r"[^\w\s-]", "", s)[:50].strip() or "задача"


def run(task: str) -> str:
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        return "✗ Claude Code не найден."
    if len(RUNNING) >= 3:
        return "Уже идут три фоновые задачи — дождись хотя бы одной."
    tid = str(int(time.time()))
    prompt_file = os.path.join(HERE, "bg_prompt.md")
    with open(prompt_file, "w", encoding="utf-8") as f:
        f.write(PROMPT.format(owner=personal.get("owner", "владельца")))
    try:
        import connectors
        ca = connectors.claude_args()
    except Exception:
        ca = {"strict": True, "allowed": [], "tools": [], "sources": "local"}
    cmd = [exe, "-p", task, "--output-format", "json", "--model", MODEL, "--tools", ",".join([TOOLS, *ca["tools"]]).strip(","),
           "--allowedTools", ",".join([ALLOWED, *ca["allowed"], *ca["tools"]]),
           *(["--strict-mcp-config"] if ca["strict"] else []), "--mcp-config", personal.write_mcp_config(),
           "--setting-sources", ca["sources"], *([] if ca["tools"] else ["--disable-slash-commands"]),
           "--system-prompt-file", prompt_file]

    def work():
        t0 = time.time()
        try:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=HERE,
                                 creationflags=0x08000000)          # no console window
            RUNNING[tid] = {"task": task, "t0": t0, "proc": p}
            out, err = p.communicate(timeout=30 * 60)
            data = json.loads(out.decode("utf-8", "replace") or "{}")
            text = (data.get("result") or "").strip()
            if not text or data.get("is_error"):
                raise RuntimeError((text or err.decode("utf-8", "replace"))[:200])
            os.makedirs(OUT, exist_ok=True)
            path = os.path.join(OUT, f"{dt.datetime.now():%Y-%m-%d %H-%M} {_slug(task)}.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# {task}\n\n{text}\n")
            first = re.sub(r"[#*_`>]", "", text.splitlines()[0]).strip()
            mins = max(1, round((time.time() - t0) / 60))
            _log(f"bg done in {mins} min: {task[:60]} -> {path}")
            _say(f"Фоновая задача готова. {first[:200]} Полный отчёт — на рабочем столе, в папке «Отчёты Клода».")
        except subprocess.TimeoutExpired:
            p.kill()
            _say(f"Фоновая задача «{task[:60]}» не уложилась в полчаса — остановил.")
        except Exception as e:
            _log(f"bg failed: {e!r}")
            _say(f"Фоновая задача «{task[:60]}» не получилась: {str(e)[:100]}")
        finally:
            RUNNING.pop(tid, None)

    threading.Thread(target=work, daemon=True).start()
    return f"Взял в работу в фоне: «{task[:80]}». Скажу, когда будет готово."


def status() -> str:
    if not RUNNING:
        return "Фоновых задач нет."
    return "В работе: " + "; ".join(f"«{r['task'][:50]}» — {int((time.time() - r['t0']) // 60)} мин"
                                    for r in RUNNING.values())


def stop_all() -> str:
    n = 0
    for r in list(RUNNING.values()):
        try:
            subprocess.run(["taskkill", "/PID", str(r["proc"].pid), "/T", "/F"], capture_output=True)
            n += 1
        except Exception:
            pass
    return f"Остановил фоновых задач: {n}." if n else "Фоновых задач нет."
