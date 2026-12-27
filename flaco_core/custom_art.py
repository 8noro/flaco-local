"""Portadas personalizadas de playlists y piezas de album."""
from __future__ import annotations

import re

from flask import abort, jsonify, request, send_file

from .db import db
from .flask_app import app
from .accounts import _err, current_user, rl_add, rl_over
from .playlists import _pl_get
from .shapes import shape_file, shaped_ids, shape_meta
from .images import _read_image, _send_img, img_remove, img_v, save_image


# ----------------------------------------------------------------------------
# Tanda 3b: playlists personalizadas, perfiles y traducciones de letras donadas
# ----------------------------------------------------------------------------
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@app.post("/api/playlist/<int:pid>/cover")
def api_playlist_cover(pid):
    u, con = current_user(), db()
    try:
        _pl_get(con, pid, u["id"], write=True)
    finally:
        con.close()
    if rl_over("img:" + u["id"], 12, 600):
        return _err("Demasiados cambios seguidos, espera unos minutos", 429)
    rl_add("img:" + u["id"])
    data, err = _read_image()
    if err:
        return err
    if not save_image("pl", pid, data, "square", 640):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "img": img_v("pl", pid)})


@app.delete("/api/playlist/<int:pid>/cover")
def api_playlist_cover_del(pid):
    u, con = current_user(), db()
    try:
        _pl_get(con, pid, u["id"], write=True)
    finally:
        con.close()
    img_remove("pl", pid)
    return jsonify({"ok": True})


@app.get("/api/plcover/<int:pid>")
def api_plcover(pid):
    return _send_img("pl", pid)


@app.get("/api/backcover/<int:alid>")
def api_backcover(alid):
    return _send_img("alb", alid)


@app.get("/api/disc/<int:alid>")
def api_disc(alid):
    return _send_img("ald", alid)


@app.get("/api/sleeve/<int:alid>")
def api_sleeve(alid):
    return _send_img("alf", alid)


@app.get("/api/center/<int:alid>")
def api_center(alid):
    return _send_img("alm", alid)


@app.get("/api/center2/<int:alid>")
def api_center2(alid):
    return _send_img("alm2", alid)


@app.get("/api/sleeve2/<int:alid>")
def api_sleeve2(alid):
    return _send_img("alf2", alid)


@app.get("/api/cdart/<int:alid>")
def api_cdart(alid):
    return _send_img("alcd", alid)


@app.get("/api/cdbook/<int:alid>")
def api_cdbook(alid):
    return _send_img("alcb", alid)


@app.get("/api/cdinlay/<int:alid>")
def api_cdinlay(alid):
    return _send_img("alci", alid)


@app.get("/api/shape/<int:alid>/<side>")
def api_shape(alid, side):
    """Frente / dorso troquelado de una tapa con forma (ver shapes.py)."""
    p = shape_file(alid, side)
    if not p:
        abort(404)
    return send_file(p, mimetype="image/png", max_age=86400)


@app.get("/api/shapes")
def api_shapes():
    """Ids de albumes con tapa con forma (la interfaz les saca el fondo y la sombra cuadrada)."""
    from .secret_albums import hidden_album_ids  # import diferido: secret_albums se carga despues
    hid, ids = set(hidden_album_ids()), shaped_ids()
    if request.args.get("meta"):
        return jsonify({str(i): shape_meta(i) for i in ids if i not in hid})
    return jsonify([i for i in ids if i not in hid])
