"""Letras de internet, solo cuando FLACo! no encuentra .lrc, letra incrustada ni donada.

Para sumar otra API: una funcion f(tema, cfg) que devuelva {"synced": ...} o
{"plain": ...} (o None), y agregala en providers().
"""
import hashlib
import json
import time
import urllib.error
import urllib.parse

from . import config, net

RETRY_AFTER = 7 * 86400

def _lrclib(track, cfg):
    if not cfg["lrclib"]:
        return None
    base = "https://lrclib.net/api/"
    q = {"artist_name": track["artist"], "track_name": track["title"]}
    hit = None
    if track["dur"]:
        try:
            hit = json.loads(net.get(base + "get?" + urllib.parse.urlencode(
                {**q, "album_name": track["album"], "duration": round(track["dur"])})))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    if not hit:
        found = json.loads(net.get(base + "search?" + urllib.parse.urlencode(q)))
        close = [r for r in found if not track["dur"] or abs((r.get("duration") or 0) - track["dur"]) <= 4]
        close.sort(key=lambda r: not r.get("syncedLyrics"))
        hit = close[0] if close else None
    return {"synced": hit.get("syncedLyrics"), "plain": hit.get("plainLyrics")} if hit else None

def _dig(obj, path):
    for part in path.split("."):
        if isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj if isinstance(obj, str) else None

def _custom(track, cfg):
    c = cfg["custom_api"]
    if not (c["enabled"] and c["url"]):
        return None
    url = c["url"]
    for k in ("artist", "title", "album", "duration"):
        v = round(track["dur"] or 0) if k == "duration" else track[k]
        url = url.replace("{" + k + "}", urllib.parse.quote(str(v), safe=""))
    headers = {c["header_name"]: c["header_value"]} if c["header_name"] else {}
    data = json.loads(net.get(url, headers))
    return {"synced": _dig(data, c["synced_field"]), "plain": _dig(data, c["plain_field"])}

def providers(cfg):
    order = [_lrclib, _custom]
    return order[::-1] if cfg["custom_api"]["first"] else order

def get(track):
    """track: dict con artist, title, album, dur. Devuelve el texto (LRC o plano) o None."""
    cfg = config.load()
    if not (cfg["lrclib"] or cfg["custom_api"]["enabled"]):
        return None
    key = hashlib.sha1(f"{track['artist']}\0{track['title']}\0{round(track['dur'] or 0)}".encode()).hexdigest()
    cache = config.DATA_DIR / "lyrics" / f"{key}.json"
    try:
        c = json.loads(cache.read_text("utf-8"))
        if c.get("text") or time.time() - c.get("at", 0) < RETRY_AFTER:
            return c.get("text")
    except (OSError, ValueError):
        pass
    plain, errors = None, False
    for fn in providers(cfg):
        try:
            r = fn(track, cfg)
        except Exception as e:      # sin internet o API caida: probamos la otra
            print(f"letras: {fn.__name__[1:]}: {e}")
            errors = True
            continue
        if r and r.get("synced"):
            return _store(cache, r["synced"])
        if r and r.get("plain"):
            plain = plain or r["plain"]
    if plain:
        return _store(cache, plain)
    if not errors:
        _write(cache, {"at": time.time()})
    return None

def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")

def _store(cache, text):
    _write(cache, {"text": text})
    return text
