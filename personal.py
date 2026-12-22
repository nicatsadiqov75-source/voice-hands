"""Personal settings live in personal.json (not in the code, not on GitHub).

A new user copies personal.example.json → personal.json (install.bat does it) and edits it:
name, Chrome profiles, own sites and places, words for the speech recognizer, pronunciations,
extra lines for the assistant's instructions.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
_cache = {}


def load() -> dict:
    if not _cache:
        for name in ("personal.json", "personal.example.json"):
            p = os.path.join(HERE, name)
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    _cache.update(json.load(f))
                _cache["_file"] = name
                break
    return _cache


def get(key: str, default=None):
    return load().get(key, default)


def places() -> dict:
    """spoken names → (url, title words), added to the built-in places."""
    return {k: (v[0], v[1]) for k, v in get("places", {}).items()}


def profiles() -> dict:
    return get("chrome_profiles", {"main": "Default"})


def default_profile() -> str:
    return get("default_profile", next(iter(profiles()), "main"))


def write_mcp_config() -> str:
    """mcp.json with this folder's absolute paths (so the folder can live anywhere)."""
    import sys
    py = os.path.join(HERE, ".venv", "Scripts", "python.exe")
    if not os.path.exists(py):
        py = sys.executable.replace("pythonw.exe", "python.exe")
    cfg = {"mcpServers": {"hands": {"command": py.replace("\\", "/"),
                                    "args": [os.path.join(HERE, "hands.py").replace("\\", "/")]}}}
    try:                                        # Codex and own MCP servers chosen in the Connections window
        import connectors
        cfg["mcpServers"].update({k: v for k, v in connectors.extra_servers().items() if k != "hands"})
    except Exception:
        pass
    path = os.path.join(HERE, "mcp.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    return path
