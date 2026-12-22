"""Reads journal.db and says where to invest next; proposes (never applies) new rules.
Run: .venv\\Scripts\\python.exe analyzer.py   ->  prints a report and writes proposals.md"""
import collections
import json
import os
import re
import sqlite3
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "journal.db")


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))] if xs else 0


def main():
    if not os.path.exists(DB):
        print("Журнал пуст: ещё не было команд.")
        return
    c = sqlite3.connect(DB)
    rows = c.execute("SELECT ts,asr,norm,path,route,tools,ms,result,ok,fix FROM cmd ORDER BY ts").fetchall()
    by = collections.defaultdict(list)
    for r in rows:
        by[r[3]].append(r)
    out = [f"# Voice Hands — отчёт журнала ({time.strftime('%d.%m %H:%M')})", "",
           f"Всего записей: {len(rows)}"]
    for path in ("local", "claude", "draft", "ignored"):
        rs = by.get(path, [])
        ms = [r[6] for r in rs if r[6]]
        okn = sum(1 for r in rs if r[8] == 1)
        out.append(f"- {path}: {len(rs)}" + (f", p50 {pct(ms, .5)} мс, p95 {pct(ms, .95)} мс, успех {okn}/{len(rs)}" if ms else ""))
    acted = len(by.get("local", [])) + len(by.get("claude", []))
    if acted:
        out.append(f"\nДоля команд без Claude: {100 * len(by.get('local', [])) / acted:.0f}% (цель ≥ 85%)")

    # what Claude did that a local rule could do: single fast tool calls
    cand = collections.Counter()
    examples = {}
    for r in by.get("claude", []):
        try:
            tools = json.loads(r[5] or "[]")
        except ValueError:
            tools = []
        names = [list(t)[0] for t in tools]
        if 1 <= len(names) <= 3 and all(n in ("go", "open_chat", "write", "command", "chrome", "open", "keys") for n in names):
            key = " + ".join(f"{list(t)[0]}({', '.join(str(v) for v in list(t.values())[0].values())})" for t in tools)
            cand[key] += 1
            examples.setdefault(key, r[2] or r[1])
    out += ["", "## Кандидаты в локальные правила (Claude делал простое)"]
    for key, n in cand.most_common(10):
        out.append(f"- {n}× «{examples[key]}» → {key}")
    if not cand:
        out.append("- пока нет")

    # slow / failed
    out += ["", "## Самые медленные"]
    for r in sorted(rows, key=lambda r: -(r[6] or 0))[:8]:
        if r[6]:
            out.append(f"- {r[6]} мс [{r[3]}] «{r[2] or r[1]}» → {r[7][:60]}")
    out += ["", "## Неудачи"]
    fails = [r for r in rows if r[8] == 0]
    for r in fails[-10:]:
        out.append(f"- [{r[3]}] «{r[2] or r[1]}» → {r[7][:80]}")
    if not fails:
        out.append("- нет")

    # ASR fixes that happened, and ignored-rate
    fixes = collections.Counter(r[9] for r in rows if r[9])
    out += ["", "## Исправления распознавания"] + [f"- {n}× {f}" for f, n in fixes.most_common(10)] or ["- нет"]

    # top-5 where to invest, by total seconds lost
    lost = collections.Counter()
    for r in by.get("claude", []):
        lost["команды через Claude"] += (r[6] or 0) / 1000
    for r in by.get("local", []):
        if (r[4] or "").startswith("open_item(whatsapp") or "compose(whatsapp" in (r[4] or ""):
            lost["WhatsApp поиск чата"] += (r[6] or 0) / 1000
        elif (r[4] or "").startswith("open_item"):
            lost["чаты в приложениях (UIA)"] += (r[6] or 0) / 1000
        elif (r[4] or "").startswith("goto"):
            lost["открытие/переключение"] += (r[6] or 0) / 1000
    out += ["", "## Куда вкладывать время (секунд ожидания всего)"]
    out += [f"- {k}: {v:.0f} с" for k, v in lost.most_common(5)] or ["- мало данных"]

    text = "\n".join(out)
    open(os.path.join(HERE, "proposals.md"), "w", encoding="utf-8").write(
        text + "\n\n> Правила отсюда НЕ включаются сами: сначала тест в bench_router.py и одобрение.\n")
    print(text)


if __name__ == "__main__":
    main()
