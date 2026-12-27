"""Rutas y ajustes (config.json)."""
import json
import os
import sys
import threading
from pathlib import Path

def _xdg(var, default):
    return Path(os.environ.get(var) or Path.home() / default) / "flaco-local"

if sys.platform == "win32":
    _roaming = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    _local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    CONFIG_DIR = _roaming / "flaco-local"
    DATA_DIR = _local / "flaco-local" / "data"
    CACHE_DIR = _local / "flaco-local" / "cache"
else:
    CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
    DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share")
    CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")

DEFAULTS = {
    "folders": [],
    "lrclib": True,          # buscar letras en lrclib.net
    "archive_url": "https://flacoarchive.surge.sh/api",   # Archivo FLACo! (índice TXT)
    "replaygain": False,     # emparejar volumen con las etiquetas ReplayGain
    "close_to_tray": True,   # cerrar la ventana la deja sonando en la bandeja
    "developer_mode": False, # recibir también actualizaciones de desarrollo
    "api": {                 # API local (ver API.md). 7391 la usa FLACo! Desktop
        "enabled": True,
        "port": 7392,
        "origins": [],       # páginas web que pueden hablarle (avanzado)
    },
    "custom_api": {          # tu propia API de letras (ver README)
        "enabled": False,
        "url": "",           # con {artist} {title} {album} {duration}
        "header_name": "",
        "header_value": "",
        "synced_field": "syncedLyrics",
        "plain_field": "plainLyrics",
        "first": False,      # probarla antes que LRCLIB
    },
}

_lock = threading.Lock()

def _file():
    return CONFIG_DIR / "config.json"

def ensure_dirs():
    for d in (CONFIG_DIR, DATA_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)

def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        saved = json.loads(_file().read_text("utf-8"))
    except FileNotFoundError:
        return cfg
    except (OSError, ValueError) as e:
        print(f"aviso: no pude leer {_file()}: {e}")
        return cfg
    for k, v in saved.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg

def save(cfg):
    with _lock:
        ensure_dirs()
        tmp = _file().with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # puede tener tu clave de API
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, _file())
