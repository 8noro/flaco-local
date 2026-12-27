#!/usr/bin/env python3
"""Puente para el widget FLACo! Media.

  flaco.py status                  -> imprime el estado en JSON
  flaco.py toggle|next|prev        -> controles básicos
  flaco.py seek <segundos>
  flaco.py volume <0..1>
  flaco.py voldelta <+-0.05>
  flaco.py like|shuffle|repeat     -> solo con la API de FLACo!

Si la API local de FLACo! Local o de FLACo! Desktop responde, usa esa. Si no, usa playerctl (MPRIS).
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
APPS = ("flaco-local", "flaco-desktop")     # si no suena ninguna, gana la primera que tenga un tema
SEP = "|||"
FMT = SEP.join([
    "{{status}}", "{{artist}}", "{{title}}", "{{album}}",
    "{{mpris:artUrl}}", "{{position}}", "{{mpris:length}}", "{{volume}}",
])
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # sin proxy


def api_conf(app):
    try:
        with open(os.path.join(CONFIG, app, "api.json")) as f:
            d = json.load(f)
        return d["url"].rstrip("/"), d["token"]
    except Exception:
        return None


def api_call(conf, path, method="GET", body=None, timeout=1.0):
    url, token = conf
    data = None
    if method == "POST":
        data = json.dumps(body if body is not None else {}).encode()
    req = urllib.request.Request(
        url + path, data=data, method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with _opener.open(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": e.code}
    except Exception:
        return None


def api_playing_status():
    """(app, conexión, estado) de la que está sonando; si no, de la primera con un tema."""
    found = []
    for app in APPS:
        conf = api_conf(app)
        s = conf and api_call(conf, "/v1/status")
        if s and s.get("ok") and s.get("ready") and s.get("id"):
            found.append((app, conf, s))
    return next((f for f in found if f[2].get("playing")), found[0] if found else None)


def num(x, default=0.0):
    try:
        return float(x)
    except Exception:
        return default


def mpris():
    try:
        out = subprocess.run(
            ["playerctl", "metadata", "--format", FMT],
            capture_output=True, text=True, timeout=1.5,
        ).stdout.strip()
    except Exception:
        return None
    if not out:
        return None
    p = (out.split(SEP) + [""] * 8)[:8]
    return {
        "playing": p[0] == "Playing",
        "artist": p[1], "title": p[2], "album": p[3], "cover": p[4],
        "pos": num(p[5]) / 1e6, "dur": num(p[6]) / 1e6,
        "vol": num(p[7], 1.0),
    }


def status():
    m = mpris()
    found = api_playing_status()
    if found:
        app, conf, s = found
        pos = num(s.get("pos"))
        dur = num(s.get("dur"))
        if s.get("playing") and s.get("at"):
            pos += max(0.0, time.time() * 1000 - num(s["at"])) / 1000
        if dur > 0:
            pos = min(pos, dur)
        # La carátula de la API pide sesión: uso la de MPRIS si es el mismo tema,
        # o si MPRIS vino sin título (pasa con FLACo! Desktop a veces)
        cover = ""
        if app == "flaco-local" and s.get("cover"):
            # el widget no puede mandar cabeceras: el token va en la dirección (todo queda en tu PC).
            # «t» cambia con el disco, para que no quede la tapa anterior
            cover = "%s?token=%s&t=%s" % (s["cover"], conf[1], s.get("id"))
        elif m and m["cover"] and (not m["title"] or m["title"] == s.get("title")):
            cover = m["cover"]
        out = {
            "src": "api", "playing": bool(s.get("playing")),
            "title": s.get("title", ""), "artist": s.get("artist", ""),
            "album": s.get("album", ""), "cover": cover,
            "pos": pos, "dur": dur, "vol": num(s.get("vol"), 1.0),
            "liked": bool(s.get("liked")), "shuffle": bool(s.get("shuffle")),
            "repeat": int(num(s.get("repeat"))),
        }
    elif m:
        out = {"src": "mpris", "liked": None, "shuffle": None, "repeat": None}
        out.update(m)
    else:
        out = {"src": "none"}
    print(json.dumps(out))


def run_playerctl(*args):
    try:
        subprocess.run(["playerctl", *args], timeout=2)
    except Exception:
        pass


def ctl(act, val=None):
    found = api_playing_status()
    if found:
        conf = found[1]
        if act in ("toggle", "next", "prev", "like", "shuffle", "repeat"):
            api_call(conf, "/v1/" + act, "POST", {})
        elif act == "seek":
            api_call(conf, "/v1/seek", "POST", {"position": num(val)})
        elif act == "volume":
            api_call(conf, "/v1/volume", "POST", {"volume": max(0.0, min(1.0, num(val)))})
        elif act == "voldelta":
            api_call(conf, "/v1/volume", "POST", {"delta": num(val)})
        return
    # Sin API: solo lo que MPRIS entiende
    if act == "toggle":
        run_playerctl("play-pause")
    elif act == "next":
        run_playerctl("next")
    elif act == "prev":
        run_playerctl("previous")
    elif act == "seek":
        run_playerctl("position", str(num(val)))
    elif act == "volume":
        run_playerctl("volume", str(max(0.0, min(1.0, num(val)))))
    elif act == "voldelta":
        d = num(val)
        run_playerctl("volume", "%.2f%s" % (abs(d), "+" if d > 0 else "-"))


def main():
    if len(sys.argv) < 2:
        return
    act = sys.argv[1]
    if act == "status":
        status()
    else:
        ctl(act, sys.argv[2] if len(sys.argv) > 2 else None)


if __name__ == "__main__":
    main()
