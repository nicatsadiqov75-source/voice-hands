"""Self-update from GitHub: «Клод, обновись» / “Claude, update yourself”.

Works only in an installed copy (it has the VERSION file written by the release build). Downloads
the latest code, replaces the program files and keeps every personal file (personal.json,
contacts, voiceprint, logs…: they are never in the download). Then the watchdog restarts it.
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
VER = os.path.join(HERE, "VERSION")
KEEP = {"personal.json", "knowledge.md", "connectors.json", "apps.json", "speaker.txt", "onboarded.flag"}


def _read(text: str) -> dict:
    return dict(l.split("=", 1) for l in text.splitlines() if "=" in l)


def local() -> dict:
    try:
        return _read(open(VER, encoding="utf-8").read())
    except OSError:
        return {}


def remote(repo: str) -> dict:
    url = f"https://raw.githubusercontent.com/{repo}/main/VERSION"
    with urllib.request.urlopen(url, timeout=10) as r:
        return _read(r.read().decode("utf-8"))


def check() -> tuple[str, str]:
    """(state, text): state = "dev" | "latest" | "new" | "error"."""
    me = local()
    if not me.get("repo"):
        return "dev", "Это рабочая копия без файла VERSION — обновлять нечего."
    try:
        there = remote(me["repo"])
    except Exception as e:
        return "error", f"Не смог проверить обновления: {e.__class__.__name__}."
    if there.get("version", "") <= me.get("version", ""):
        return "latest", f"У тебя последняя версия ({me.get('version')})."
    return "new", there.get("version", "")


def update(log=print) -> str:
    state, info = check()
    if state != "new":
        return info
    repo = local()["repo"]
    url = f"https://github.com/{repo}/archive/refs/heads/main.zip"
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    tmp = tempfile.mkdtemp(prefix="vh_update_")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp)
        src = os.path.join(tmp, os.listdir(tmp)[0])
        old_req = open(os.path.join(HERE, "requirements.txt"), encoding="utf-8").read() if os.path.exists(os.path.join(HERE, "requirements.txt")) else ""
        n = 0
        for root, _, files in os.walk(src):
            rel = os.path.relpath(root, src)
            for f in files:
                if f in KEEP and rel == ".":
                    continue
                dst_dir = os.path.join(HERE, rel) if rel != "." else HERE
                os.makedirs(dst_dir, exist_ok=True)
                shutil.copy2(os.path.join(root, f), os.path.join(dst_dir, f))
                n += 1
        new_req = open(os.path.join(HERE, "requirements.txt"), encoding="utf-8").read()
        if new_req != old_req:
            log("update: installing new requirements")
            subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "-q", "-r",
                            os.path.join(HERE, "requirements.txt")], cwd=HERE, creationflags=0x08000000, timeout=900)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"update: {n} files to version {info}")
    return f"Обновил до версии {info}. Перезапускаюсь."


if __name__ == "__main__":
    print(update())
