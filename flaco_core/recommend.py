"""Recomendaciones: Para vos, mixes, radio y lo que cada cuenta le va ensenando al motor (el motor vive en taste.py)."""
from __future__ import annotations

from flask import jsonify, request

from .config import log
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user, rl_add, rl_over
from . import taste


def _ids(s, cap):
    out = []
    for x in (s or "").split(","):
        x = x.strip()
        if x.isdigit():
            out.append(int(x))
        if len(out) >= cap:
            break
    return out


# ---- Para vos --------------------------------------------------------------------------------------
@app.get("/api/recs")
def api_recs():
    uid = current_user()["id"]
    try:
        out = taste.recommend(uid)
    except Exception:  # noqa: BLE001 - un fallo del motor no puede dejar la pagina de inicio rota
        log.exception("taste.recommend fallo")
        out = {"tracks": [], "albums": [], "learn": {"events": 0, "level": 0}}
    return _nostore(jsonify(out))


@app.get("/api/recs/mixes")
def api_recs_mixes():
    uid = current_user()["id"]
    try:
        mx = taste.mixes(uid)
        out = [{"id": m["id"], "title": m["title"], "sub": m["sub"], "kind": m["kind"], "tracks": taste.tracks_json(m["tids"])} for m in mx]
    except Exception:  # noqa: BLE001
        log.exception("taste.mixes fallo")
        out = []
    return _nostore(jsonify({"mixes": [m for m in out if m["tracks"]]}))


# ---- radio (seguir con musica parecida) --------------------------------------------------------------
@app.get("/api/recs/radio")
def api_recs_radio():
    u, a = current_user(), request.args
    if rl_over("radio:" + u["id"], 240, 3600):
        return _err("Demasiados pedidos de radio, espera un rato", 429)
    rl_add("radio:" + u["id"])
    n = max(5, min(_int(a.get("n"), 25), 60))
    last, ex = _ids(a.get("last"), 5), set(_ids(a.get("exclude"), 400))
    if a.get("track"):
        kind, keys = "track", [_int(a.get("track"))]
    elif a.get("artist"):
        kind, keys = "artist", [_int(a.get("artist"))]
    elif a.get("album"):
        kind, keys = "album", [_int(a.get("album"))]
    else:
        kind, keys = "taste", []
    try:
        tids = taste.radio(u["id"], kind, keys, n=n, exclude=ex, last=last)
        tracks = taste.tracks_json(tids)
    except Exception:  # noqa: BLE001
        log.exception("taste.radio fallo")
        tracks = []
    return _nostore(jsonify({"tracks": tracks}))


# ---- lo que la cuenta le ensena al motor -------------------------------------------------------------
@app.post("/api/recs/skip")
def api_recs_skip():
    """El cliente avisa cuando se deja un tema antes de que cuente como reproduccion (menos de 30 s o de la mitad)."""
    u, d = current_user(), _json()
    if rl_over("recsig:" + u["id"], 900, 3600):
        return jsonify({"ok": True, "skipped": True})
    rl_add("recsig:" + u["id"])
    try:
        ok = taste.on_skip(u["id"], _int(d.get("track")), d.get("sec"))
    except Exception:  # noqa: BLE001
        log.exception("taste.on_skip fallo")
        ok = False
    return jsonify({"ok": True, "saved": bool(ok)})


@app.post("/api/recs/hide")
def api_recs_hide():
    """'No me interesa': un tema o un artista deja de aparecer en recomendaciones, mixes y radio (on=false lo devuelve)."""
    u, d = current_user(), _json()
    on = d.get("on", True) not in (False, 0, "0", "false")
    if d.get("artist") is not None:
        ok = taste.set_hidden(u["id"], "artist", _int(d.get("artist")), on)
    elif d.get("track") is not None:
        ok = taste.set_hidden(u["id"], "track", _int(d.get("track")), on)
    else:
        return _err("Falta el tema o el artista")
    return jsonify({"ok": bool(ok)})


@app.get("/api/recs/profile")
def api_recs_profile():
    try:
        out = taste.profile_summary(current_user()["id"])
    except Exception:  # noqa: BLE001
        log.exception("taste.profile_summary fallo")
        return _err("No pude armar tu perfil de gustos", 500)
    return _nostore(jsonify(out))


@app.post("/api/recs/reset")
def api_recs_reset():
    taste.reset_learning(current_user()["id"])
    return jsonify({"ok": True})
