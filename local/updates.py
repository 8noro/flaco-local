"""Comprobación de actualizaciones contra version.json del repositorio."""
import json
import re
import threading
import time

from . import DEV_VERSION, VERSION, net

URL = "https://raw.githubusercontent.com/8noro/flaco-local/main/version.json"
REPO_URL = "https://github.com/8noro/flaco-local"
TTL = 300.0

_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()


def _nums(v):
    return tuple(int(n) for n in re.findall(r"\d+", str(v or "")))


def _fetch():
    raw = net.get(URL, timeout=8)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("formato inválido en version.json")
    return {
        "version": str(data.get("version") or ""),
        "dev_version": str(data.get("dev_version") or ""),
        "updated": str(data.get("updated") or ""),
    }


def check(developer_mode=False, force=False):
    """Comprueba si hay una versión nueva (estable, o de desarrollo si developer_mode=True)."""
    now = time.monotonic()
    with _lock:
        if not force and _cache["data"] is not None and (now - _cache["at"]) < TTL:
            remote = _cache["data"]
        else:
            try:
                remote = _fetch()
            except Exception as e:
                return {
                    "ok": False,
                    "error": str(e),
                    "developer_mode": bool(developer_mode),
                    "current": {"version": VERSION, "dev_version": DEV_VERSION},
                    "repo_url": REPO_URL,
                }
            _cache["at"] = now
            _cache["data"] = remote

    rel_up = _nums(remote["version"]) > _nums(VERSION)
    dev_up = bool(developer_mode) and _nums(remote["dev_version"]) > _nums(DEV_VERSION)
    return {
        "ok": True,
        "developer_mode": bool(developer_mode),
        "current": {"version": VERSION, "dev_version": DEV_VERSION},
        "latest": remote,
        "update_available": rel_up or dev_up,
        "channel": "dev" if (dev_up and not rel_up) else "stable",
        "repo_url": REPO_URL,
    }
