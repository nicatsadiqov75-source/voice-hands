"""Connections window: let the assistant use what Claude Code and Codex already have.

- Claude Code MCP servers (~/.claude.json, user scope): loaded by Claude itself; we only allow the
  chosen ones (no secrets are copied).
- Codex MCP servers (~/.codex/config.toml): the chosen ones are added to this folder's mcp.json.
- Your own MCP servers: a command or a URL, added here.
- Claude Code skills and plugins (~/.claude/skills, installed plugins): one switch.

Choices live in connectors.json (git-ignored). Open with the «Подключения» button on the panel,
by voice («открой подключения» / «open connections») or: python connectors.py
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "connectors.json")
HOME = os.path.expanduser("~")
DEFAULT = {"claude_mcp": [], "codex_mcp": [], "custom": {}, "skills": False, "found": []}
SAFE = re.compile(r"[^A-Za-z0-9_-]")


def load() -> dict:
    try:
        with open(FILE, encoding="utf-8") as f:
            return {**DEFAULT, **json.load(f)}
    except (OSError, ValueError):
        return json.loads(json.dumps(DEFAULT))


def save(cfg: dict) -> None:
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ what is there
def claude_mcp() -> list[str]:
    """Servers of ~/.claude.json plus what «Найти всё» found last time (claude.ai connectors, plugins)."""
    names = set(load().get("found", []))
    try:
        with open(os.path.join(HOME, ".claude.json"), encoding="utf-8") as f:
            names |= set(json.load(f).get("mcpServers", {}))
    except (OSError, ValueError):
        pass
    return sorted(names, key=lambda n: (n.startswith(("claude.ai", "plugin:")), n.lower()))


def scan_claude() -> list[str]:
    """`claude mcp list`: every server Claude Code can reach that is connected (10–40 s, no model use)."""
    import shutil, subprocess
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        return []
    out = subprocess.run([exe, "mcp", "list"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    found = [m.group(1).strip() for m in re.finditer(r"^(.+?): .*?- ✔", out, re.M)]
    cfg = load()
    cfg["found"] = sorted(set(found))
    save(cfg)
    return found


def codex_mcp() -> dict:
    try:
        import tomllib
        with open(os.path.join(HOME, ".codex", "config.toml"), "rb") as f:
            return tomllib.load(f).get("mcp_servers", {})
    except Exception:
        return {}


def skills() -> list[tuple[str, str]]:
    out, root = [], os.path.join(HOME, ".claude", "skills")
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        desc = ""
        try:
            with open(os.path.join(root, name, "SKILL.md"), encoding="utf-8") as f:
                m = re.search(r"^description:\s*(.+)$", f.read(4000), re.M)
                desc = m.group(1).strip(" \"'")[:120] if m else ""
        except OSError:
            continue
        out.append((name, desc))
    return out


def plugins() -> list[str]:
    try:
        with open(os.path.join(HOME, ".claude", "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            d = json.load(f)
        return sorted(k.split("@")[0] for k in d.get("plugins", d))
    except (OSError, ValueError):
        return []


# ------------------------------------------------------------------ what Claude gets
def extra_servers() -> dict:
    """MCP servers to add to mcp.json: chosen Codex ones and the owner's own."""
    cfg, out = load(), {}
    cx = codex_mcp()
    for name in cfg["codex_mcp"]:
        s = cx.get(name)
        if not s:
            continue
        if s.get("url"):
            e = {"type": "http", "url": s["url"]}
            if s.get("bearer_token_env_var") and os.environ.get(s["bearer_token_env_var"]):
                e["headers"] = {"Authorization": "Bearer ${" + s["bearer_token_env_var"] + "}"}
            out[name] = e
        elif s.get("command"):
            out[name] = {"command": s["command"], "args": s.get("args", []), **({"env": s["env"]} if s.get("env") else {})}
    for name, s in cfg["custom"].items():
        out[name] = ({"type": "http", "url": s["url"]} if s.get("url") else
                     {"command": s["command"], "args": s.get("args", [])})
    return out


def claude_args() -> dict:
    """How the Claude process must start: {"strict": bool, "allowed": [...], "tools": [...], "sources": str}."""
    cfg = load()
    allowed = [f"mcp__{SAFE.sub('_', n)}__*" for n in cfg["claude_mcp"] + cfg["codex_mcp"] + list(cfg["custom"])]
    return {"strict": not cfg["claude_mcp"],                 # Claude's own servers load only without --strict-mcp-config
            "allowed": allowed,
            "tools": ["Skill"] if cfg["skills"] else [],
            "sources": "user,local" if cfg["skills"] else "local"}


def has(*words: str) -> list[str]:
    """Chosen Claude connectors whose names contain one of `words` («calendar», «gmail»…)."""
    cfg = load()
    return [n for n in cfg["claude_mcp"] + cfg["codex_mcp"] + list(cfg["custom"]) if any(w in n.lower() for w in words)]


def summary() -> str:
    cfg = load()
    n = len(cfg["claude_mcp"]) + len(cfg["codex_mcp"]) + len(cfg["custom"])
    return f"{n} MCP" + (", скиллы и плагины Claude" if cfg["skills"] else "")


# ------------------------------------------------------------------ window
BG, CARD, FG, DIM, ACC = "#16161b", "#202027", "#e4e4e7", "#8b8b94", "#d97757"


def window(parent=None, on_save=None) -> None:
    import tkinter as tk
    cfg = load()
    win = tk.Toplevel(parent) if parent else tk.Tk()
    win.title("Voice Hands — Подключения / Connections")
    win.configure(bg=BG)
    win.geometry("720x760")
    win.attributes("-topmost", True)

    canvas = tk.Canvas(win, bg=BG, highlightthickness=0)
    bar = tk.Scrollbar(win, orient="vertical", command=canvas.yview)
    body = tk.Frame(canvas, bg=BG)
    body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    item = canvas.create_window((0, 0), window=body, anchor="nw")
    canvas.bind("<Configure>", lambda e: canvas.itemconfig(item, width=e.width))
    canvas.configure(yscrollcommand=bar.set)
    canvas.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units"))

    def title(text, sub=""):
        tk.Label(body, text=text, bg=BG, fg=ACC, font=("Segoe UI Semibold", 12), anchor="w").pack(fill="x", padx=16, pady=(14, 0))
        if sub:
            tk.Label(body, text=sub, bg=BG, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left",
                     wraplength=640).pack(fill="x", padx=16)

    def check(text, on, sub=""):
        v = tk.BooleanVar(value=on)
        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", padx=16, pady=2)
        tk.Checkbutton(row, text=text, variable=v, bg=CARD, fg=FG, selectcolor=BG, activebackground=CARD,
                       activeforeground=FG, font=("Segoe UI", 10), anchor="w").pack(side="left", padx=6, pady=3)
        if sub:
            tk.Label(row, text=sub, bg=CARD, fg=DIM, font=("Segoe UI", 8)).pack(side="right", padx=8)
        return v

    title("MCP-серверы и коннекторы Claude Code",
          "Уже подключены в Claude Code (и коннекторы claude.ai). Отметь, какие может использовать голосовой помощник.")
    cm_box = tk.Frame(body, bg=BG)
    cm_box.pack(fill="x")
    cm = {}

    def fill_cm():
        for w_ in cm_box.winfo_children():
            w_.destroy()
        cm.clear()
        for n in claude_mcp():
            v = tk.BooleanVar(value=n in cfg["claude_mcp"])
            tk.Checkbutton(cm_box, text=n, variable=v, bg=CARD, fg=FG, selectcolor=BG, activebackground=CARD,
                           activeforeground=FG, font=("Segoe UI", 10), anchor="w").pack(fill="x", padx=16, pady=1)
            cm[n] = v
        if not cm:
            tk.Label(cm_box, text="— пока пусто: нажми «Найти всё в Claude Code»", bg=BG, fg=DIM).pack(anchor="w", padx=22)
    fill_cm()
    scan_row = tk.Frame(body, bg=BG)
    scan_row.pack(fill="x", padx=16, pady=4)
    scan_note = tk.Label(scan_row, text="", bg=BG, fg=DIM, font=("Segoe UI", 9))

    def scan():
        import threading
        scan_note.configure(text="Ищу… (до минуты)")

        def run():
            try:
                found = scan_claude()
                msg = f"Найдено подключённых: {len(found)}"
            except Exception as e:
                msg = f"Не получилось: {e!r}"[:80]
            win.after(0, lambda: (fill_cm(), scan_note.configure(text=msg)))
        threading.Thread(target=run, daemon=True).start()
    tk.Button(scan_row, text="Найти всё в Claude Code", command=scan, bg=CARD, fg=FG, bd=0, padx=10).pack(side="left")
    tk.Button(scan_row, text="Отметить все", command=lambda: [v.set(True) for v in cm.values()],
              bg=CARD, fg=FG, bd=0, padx=10).pack(side="left", padx=6)
    scan_note.pack(side="left", padx=6)

    title("MCP-серверы Codex", "Из ~/.codex/config.toml — будут добавлены помощнику.")
    xm = {n: check(n, n in cfg["codex_mcp"], "url" if s.get("url") else "command") for n, s in codex_mcp().items()}
    if not xm:
        tk.Label(body, text="— Codex не найден или без MCP", bg=BG, fg=DIM).pack(anchor="w", padx=22)

    title("Свои MCP-серверы", "Имя и команда (например: npx -y @modelcontextprotocol/server-filesystem C:/Users) или URL (https://…/mcp).")
    own = {n: check(n, True, (s.get("url") or s.get("command", ""))[:40]) for n, s in cfg["custom"].items()}
    add = tk.Frame(body, bg=BG)
    add.pack(fill="x", padx=16, pady=4)
    e_name = tk.Entry(add, width=14, bg=CARD, fg=FG, insertbackground=FG, bd=0)
    e_cmd = tk.Entry(add, bg=CARD, fg=FG, insertbackground=FG, bd=0)
    e_name.insert(0, "имя")
    e_name.pack(side="left", ipady=4)
    e_cmd.pack(side="left", fill="x", expand=True, padx=6, ipady=4)
    added = {}

    def add_one():
        n, c = SAFE.sub("_", e_name.get().strip()), e_cmd.get().strip()
        if not n or n == "имя" or not c:
            return
        added[n] = {"url": c} if c.startswith("http") else {"command": c.split()[0], "args": c.split()[1:]}
        own[n] = check(n, True, c[:40])
        e_cmd.delete(0, "end")
    tk.Button(add, text="Добавить", command=add_one, bg=ACC, fg="white", bd=0, padx=10).pack(side="right")

    sk, pl = skills(), plugins()
    title("Скиллы и плагины Claude Code",
          f"Найдено скиллов: {len(sk)}, плагинов: {len(pl)}. Включить — помощник сможет ими пользоваться "
          "(загружает твои настройки Claude Code, первый ответ может стать чуть медленнее).")
    v_sk = check("Разрешить скиллы и плагины", cfg["skills"])
    lst = tk.Text(body, height=8, bg=CARD, fg=DIM, bd=0, font=("Segoe UI", 8), wrap="word")
    lst.insert("1.0", "\n".join([f"• {n} — {d}" for n, d in sk] + [f"⧉ плагин: {p}" for p in pl]) or "—")
    lst.configure(state="disabled")
    lst.pack(fill="x", padx=16, pady=4)

    def do_save():
        new = {"found": load().get("found", []), "claude_mcp": [n for n, v in cm.items() if v.get()],
               "codex_mcp": [n for n, v in xm.items() if v.get()],
               "custom": {n: s for n, s in {**cfg["custom"], **added}.items() if own.get(n) and own[n].get()},
               "skills": bool(v_sk.get())}
        save(new)
        status.configure(text="Сохранено. Помощник перезапускает Claude с новыми подключениями.")
        if on_save:
            on_save()

    foot = tk.Frame(body, bg=BG)
    foot.pack(fill="x", padx=16, pady=14)
    tk.Button(foot, text="Сохранить", command=do_save, bg=ACC, fg="white", bd=0, padx=16, pady=6,
              font=("Segoe UI Semibold", 10)).pack(side="left")
    status = tk.Label(foot, text="", bg=BG, fg=DIM, font=("Segoe UI", 9))
    status.pack(side="left", padx=10)
    if not parent:
        win.mainloop()


if __name__ == "__main__":
    window()
