"""Keeps Voice Hands alive: restarts main.py when it crashed, hung, or its microphone loop stopped.
Started by start.bat. Writes what happened to watchdog.log. At most 6 restarts an hour (then it gives up
and says so in the log, so a broken install doesn't loop forever)."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, ".venv", "Scripts", "pythonw.exe")
BEAT = os.path.join(HERE, "heartbeat.json")
LOG = os.path.join(HERE, "watchdog.log")
STALE = 45          # s without a heartbeat = hung
MIC_STALE = 60      # s without a microphone block = deaf
START_GRACE = 90    # s for models to load after a start


def log(msg: str) -> None:
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def alive(pid: int) -> bool:
    import psutil
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE and "main.py" in " ".join(p.cmdline())
    except Exception:
        return False


def kill(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def start() -> int:
    try:
        os.remove(BEAT)
    except OSError:
        pass
    p = subprocess.Popen([PY, os.path.join(HERE, "main.py")], cwd=HERE)
    log(f"started main.py pid {p.pid}")
    return p.pid


def crash_tail() -> str:
    try:
        t = open(os.path.join(HERE, "crash.log"), encoding="utf-8", errors="replace").read()[-600:]
        return " | ".join(l for l in t.splitlines() if l.strip())[-300:]
    except OSError:
        return ""


def main() -> None:
    import single
    if not single.claim("VoiceHandsWatchdog"):
        log("another watchdog is already running: this one exits")
        return
    pid = start() if "--attach" not in sys.argv else 0
    started, restarts = time.time(), []
    if not pid:                                   # attach to an already running copy
        try:
            pid = json.load(open(BEAT))["pid"]
        except Exception:
            pid = start()
    while True:
        time.sleep(10)
        if os.path.exists(os.path.join(HERE, "stop.flag")):   # «выключись» / owner quit on purpose
            log("stop.flag — watchdog exits")
            os.remove(os.path.join(HERE, "stop.flag"))
            return
        why = ""
        if not alive(pid):
            why = "process gone. " + crash_tail()
        elif time.time() - started > START_GRACE:
            try:
                b = json.load(open(BEAT))
                if time.time() - b["t"] > STALE:
                    why = f"no heartbeat for {time.time() - b['t']:.0f} s (hung)"
                elif b.get("mic") and time.time() - b["mic"] > MIC_STALE:
                    why = f"microphone silent for {time.time() - b['mic']:.0f} s"
            except Exception:
                why = "no heartbeat file"
        if not why:
            continue
        restarts = [t for t in restarts if time.time() - t < 3600] + [time.time()]
        if len(restarts) > 6:
            log(f"giving up: {why} — 6 restarts in an hour, something is broken")
            return
        log(f"restart: {why}")
        kill(pid)
        time.sleep(2)
        pid, started = start(), time.time()


if __name__ == "__main__":
    main()
