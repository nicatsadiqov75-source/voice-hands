"""Settings window: edit personal.json without touching JSON.

Open with the «Настройки» button on the panel, by voice («настройки помощника» / «assistant settings»)
or: python settings.py. Keys it does not show are kept as they are.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "personal.json")
EXAMPLE = os.path.join(HERE, "personal.example.json")
SPEAKERS = ["aidar", "eugene", "baya", "xenia", "kseniya"]
BG, CARD, FG, DIM, ACC = "#16161b", "#202027", "#e4e4e7", "#8b8b94", "#d97757"


def load() -> dict:
    for p in (FILE, EXAMPLE):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return {}


def save(data: dict) -> None:
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, FILE)
    try:
        import personal
        personal._cache.clear()                       # the running assistant sees the new values at once
    except Exception:
        pass


# ---- the text forms of the structured keys (one item per line)
def lines_kv(d: dict, sep=" = ") -> str:
    return "\n".join(f"{k}{sep}{v}" for k, v in d.items())


def parse_kv(text: str, sep="=") -> dict:
    out = {}
    for line in text.splitlines():
        if sep in line:
            k, v = line.split(sep, 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def places_text(p: dict) -> str:
    return "\n".join(f"{k} = {v[0]}" for k, v in p.items())


def parse_places(text: str, old: dict) -> dict:
    out = {}
    for k, url in parse_kv(text).items():
        title = (old.get(k) or [None, [k.split("|")[0].strip().title()]])[1]
        out[k] = [url, title]
    return out


def modes_text(m: dict) -> str:
    return "\n".join(f"{k}: {', '.join(v)}" for k, v in m.items())


def parse_modes(text: str) -> dict:
    return {k: [x.strip() for x in v.split(",") if x.strip()] for k, v in parse_kv(text, ":").items()}


def speaker_now() -> str:
    try:
        return open(os.path.join(HERE, "speaker.txt"), encoding="utf-8").read().strip() or "aidar"
    except OSError:
        return "aidar"


def window(parent=None, on_save=None) -> None:
    import tkinter as tk
    from tkinter import ttk
    d = load()
    win = tk.Toplevel(parent) if parent else tk.Tk()
    win.title("Voice Hands — Настройки / Settings")
    win.configure(bg=BG)
    win.geometry("720x820")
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
    win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-e.delta // 120, "units"))

    def label(text, sub=""):
        tk.Label(body, text=text, bg=BG, fg=ACC, font=("Segoe UI Semibold", 11), anchor="w").pack(fill="x", padx=16, pady=(12, 0))
        if sub:
            tk.Label(body, text=sub, bg=BG, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left",
                     wraplength=640).pack(fill="x", padx=16)

    def entry(value):
        e = tk.Entry(body, bg=CARD, fg=FG, insertbackground=FG, bd=0, font=("Segoe UI", 10))
        e.insert(0, value or "")
        e.pack(fill="x", padx=16, pady=3, ipady=5)
        return e

    def box(value, h=4):
        t = tk.Text(body, height=h, bg=CARD, fg=FG, insertbackground=FG, bd=0, font=("Consolas", 10), wrap="none")
        t.insert("1.0", value or "")
        t.pack(fill="x", padx=16, pady=3)
        return t

    label("Твоё имя / Your name")
    e_owner = entry(d.get("owner", ""))
    label("Как к тебе обращаться", "Пример: «Алекс — владелец, обращайся на ты».")
    e_note = entry(d.get("owner_note", ""))

    label("Голос / Voice", "Русский голос Silero и голоса Edge для английского и азербайджанского.")
    row = tk.Frame(body, bg=BG)
    row.pack(fill="x", padx=16, pady=3)
    v_spk = tk.StringVar(value=speaker_now())
    tk.Label(row, text="Русский:", bg=BG, fg=FG).pack(side="left")
    ttk.Combobox(row, textvariable=v_spk, values=SPEAKERS, width=10, state="readonly").pack(side="left", padx=6)
    tk.Label(row, text="English:", bg=BG, fg=FG).pack(side="left", padx=(12, 0))
    e_en = tk.Entry(row, bg=CARD, fg=FG, insertbackground=FG, bd=0, width=30)
    e_en.insert(0, d.get("voice_en", "en-US-AndrewMultilingualNeural"))
    e_en.pack(side="left", padx=6, ipady=3)
    row2 = tk.Frame(body, bg=BG)
    row2.pack(fill="x", padx=16, pady=3)
    tk.Label(row2, text="Azərbaycan:", bg=BG, fg=FG).pack(side="left")
    e_az = tk.Entry(row2, bg=CARD, fg=FG, insertbackground=FG, bd=0, width=30)
    e_az.insert(0, d.get("voice_az", "en-US-BrianMultilingualNeural"))
    e_az.pack(side="left", padx=6, ipady=3)

    label("Профили Chrome", "Одна строка — одно имя = папка профиля (из chrome://version, «Profile Path»). Пример: work = Profile 1")
    t_prof = box(lines_kv(d.get("chrome_profiles", {"main": "Default"})), 3)
    label("Профиль по умолчанию")
    e_defp = entry(d.get("default_profile", "main"))

    label("Мои сайты", "Как ты их называешь = адрес. Синонимы через |. Пример: работа|crm = https://crm.example.com")
    t_places = box(places_text(d.get("places", {})), 5)

    label("Режимы (сценарии одной фразой)",
          "Название: что сделать, через запятую — сайты, программы или команды. "
          "Пример: рабочий: почту, ватсап, не беспокой, включи спокойную музыку. Скажи «включи рабочий режим».")
    t_modes = box(modes_text(d.get("modes", {})), 4)

    label("Имена в WhatsApp", "Как ты называешь человека = как он записан. Пример: жена = Anna")
    t_alias = box(lines_kv(d.get("whatsapp_aliases", {})), 3)
    label("Важные люди", "Сообщения от них помощник прочитает сразу. Через запятую.")
    e_notify = entry(", ".join(d.get("notify_from", [])))

    label("Утренняя сводка", "Время (ЧЧ:ММ): после него при первом действии помощник скажет сводку. «Доброе утро» — в любое время.")
    e_brief = entry(d.get("brief_time", "09:00"))

    label("Мышь и клавиши", "Скорость мыши: fast — мгновенно, balanced — видно движение, deliberate — медленно и наглядно. "
          "Клавиша «слушай» — нажми и говори без «Клод». Стоп: F9 или Esc два раза.")
    row3 = tk.Frame(body, bg=BG)
    row3.pack(fill="x", padx=16, pady=3)
    v_speed = tk.StringVar(value=d.get("mouse_speed", "fast"))
    tk.Label(row3, text="Скорость:", bg=BG, fg=FG).pack(side="left")
    ttk.Combobox(row3, textvariable=v_speed, values=["fast", "balanced", "deliberate"], width=11, state="readonly").pack(side="left", padx=6)
    tk.Label(row3, text="Клавиша «слушай»:", bg=BG, fg=FG).pack(side="left", padx=(12, 0))
    e_key = tk.Entry(row3, bg=CARD, fg=FG, insertbackground=FG, bd=0, width=16)
    e_key.insert(0, d.get("listen_key", "ctrl+alt+space"))
    e_key.pack(side="left", padx=6, ipady=3)

    label("Скрытые приложения", "Окна с этими словами в названии помощник не видит и не трогает (на снимках они чёрные). Через запятую. Пример: банк, KeePass, 1Password")
    e_hidden = entry(", ".join(d.get("hidden_apps", [])))

    label("Слова для распознавания", "Редкие слова и названия, которые он должен слышать правильно, через запятую.")
    e_hint = entry(d.get("stt_hint", ""))

    label("Подсказка для Claude", "Свободный текст: что ему стоит знать о тебе и твоих делах.")
    t_prompt = box(d.get("prompt", ""), 3)

    def do_save():
        new = dict(d)
        new.update({
            "owner": e_owner.get().strip(), "owner_note": e_note.get().strip(),
            "voice_en": e_en.get().strip(), "voice_az": e_az.get().strip(),
            "chrome_profiles": parse_kv(t_prof.get("1.0", "end")) or {"main": "Default"},
            "default_profile": e_defp.get().strip() or "main",
            "places": parse_places(t_places.get("1.0", "end"), d.get("places", {})),
            "modes": parse_modes(t_modes.get("1.0", "end")),
            "whatsapp_aliases": parse_kv(t_alias.get("1.0", "end")),
            "notify_from": [x.strip() for x in e_notify.get().split(",") if x.strip()],
            "brief_time": e_brief.get().strip() or "09:00",
            "stt_hint": e_hint.get().strip(),
            "mouse_speed": v_speed.get(), "listen_key": e_key.get().strip() or "ctrl+alt+space",
            "hidden_apps": [x.strip() for x in e_hidden.get().split(",") if x.strip()],
            "prompt": t_prompt.get("1.0", "end").strip(),
        })
        save(new)
        with open(os.path.join(HERE, "speaker.txt"), "w", encoding="utf-8") as f:
            f.write(v_spk.get())
        status.configure(text="Сохранено. Имя и подсказка для Claude применятся после перезапуска.")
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
