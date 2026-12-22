"""Daily review of voice-hands.log: where it did not understand, failed or was slow.

Run: .venv\\Scripts\\python.exe review.py [HH:MM-from]   → prints the report and writes review.md
"""
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
FAIL = re.compile(r"не получилось|не могу|не смог|не нашёл|не нашел|не удалось|ошибка|сбой|не вижу|не понял|"
                  r"не поняла|не знаю|✗|не открыл|не работает", re.I)
COMMANDISH = re.compile(r"\b(открой|закрой|включи|выключи|найди|напиши|покажи|сделай|поставь|перемотай|останови|"
                        r"громче|тише|прочитай|запомни|напомни|клод|брат|qardaş|klod)\w*", re.I)
COMPLAINT = re.compile(r"\bне\s+(?:то|так|туда|сработал\w*|понял\w*|работает)\b|неправильно|опять|ошиб", re.I)


def parse(since: str = "00:00"):
    turns, cur, starts = [], None, 0
    lines = open(os.path.join(HERE, "voice-hands.log"), encoding="utf-8", errors="replace").read().splitlines()
    # only the last day: from the last line whose time is earlier than the one before it (midnight) — or since
    day = []
    prev = "99:99"
    for ln in lines:
        m = re.match(r"(\d\d:\d\d):\d\d ", ln)
        if not m:
            continue
        if m.group(1) < prev and prev != "99:99" and prev[:2] == "23" and m.group(1)[:2] == "00":
            day = []
        prev = m.group(1)
        day.append(ln)
    for ln in day:
        m = re.match(r"(\d\d:\d\d:\d\d) (.*)$", ln)
        if not m or m.group(1)[:5] < since:
            continue
        t, rest = m.groups()
        if rest.startswith("=== start"):
            starts += 1
        if rest.startswith("[heard] "):
            cur = {"t": t, "q": rest[8:], "route": "", "acts": 0, "a": "", "a_t": ""}
            turns.append(cur)
        elif cur and rest.startswith("route: "):
            cur["route"] = rest[7:]
        elif cur and rest.startswith("macro: "):
            cur["route"] = "macro"
        elif cur and rest.startswith("[act] "):
            cur["acts"] += 1
        elif cur and rest.startswith("[answer] ") and not cur["a"]:
            cur["a"], cur["a_t"] = rest[9:], t
        elif rest.startswith("[ignored] "):
            turns.append({"t": t, "q": rest[10:], "ignored": True})
    return turns, starts


def secs(a: str, b: str) -> int:
    h1, m1, s1 = map(int, a.split(":"))
    h2, m2, s2 = map(int, b.split(":"))
    return (h2 * 3600 + m2 * 60 + s2) - (h1 * 3600 + m1 * 60 + s1)


def report(since: str = "00:00") -> str:
    turns, starts = parse(since)
    done = [x for x in turns if not x.get("ignored")]
    local = [x for x in done if x["route"]]
    claude = [x for x in done if not x["route"] and x["a"]]
    slow = [x for x in claude if x["a_t"] and secs(x["t"], x["a_t"]) >= 10]
    failed = [x for x in done if FAIL.search(x["a"] or "")]
    missed = [x for x in turns if x.get("ignored") and COMMANDISH.search(x["q"]) and len(x["q"].split()) >= 2]
    compl = [x for x in done if COMPLAINT.search(x["q"])]
    repeat = Counter(re.sub(r"\W+", " ", x["q"].lower()).strip() for x in claude)
    out = [f"# Разбор журнала (с {since})", "",
           f"Команд: {len(done)} — сразу сами: {len(local)}, через Claude: {len(claude)}; пропущено фраз: "
           f"{sum(1 for x in turns if x.get('ignored'))}; запусков программы: {starts}.", ""]
    if claude:
        ts = sorted(secs(x["t"], x["a_t"]) for x in claude if x["a_t"])
        if ts:
            out.append(f"Claude отвечал: медиана {ts[len(ts) // 2]} с, самый долгий {ts[-1]} с.\n")

    def sec(title, items, fmt):
        if items:
            out.append(f"## {title} ({len(items)})")
            out.extend("- " + fmt(x) for x in items[:15])
            out.append("")
    sec("Не получилось", failed, lambda x: f"{x['t']} «{x['q']}» → {x['a'][:110]}")
    sec("Жалобы владельца", compl, lambda x: f"{x['t']} «{x['q']}»")
    sec("Похоже на команду, но пропущено", missed, lambda x: f"{x['t']} «{x['q']}»")
    sec("Медленно (≥10 с)", slow, lambda x: f"{x['t']} «{x['q']}» — {secs(x['t'], x['a_t'])} с, действий {x['acts']}")
    rep = [(q, n) for q, n in repeat.most_common(10) if n >= 2]
    sec("Через Claude повторялось — кандидат в мгновенные", rep, lambda x: f"«{x[0]}» × {x[1]}")
    text = "\n".join(out)
    with open(os.path.join(HERE, "review.md"), "w", encoding="utf-8") as f:
        f.write(text)
    return text


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(sys.argv[1] if len(sys.argv) > 1 else "00:00"))
