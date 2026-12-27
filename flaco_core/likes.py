"""Me gusta e historial."""
from __future__ import annotations

import time

from flask import jsonify, request

from .db import db
from .queries import TRACK_Q, track_json
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user
from .account_profile import _rels


# ---- me gusta e historial --------------------------------------------------------------
@app.get("/api/likes")
def api_likes():
    u, con = current_user(), db()
    rows = con.execute(TRACK_Q + " JOIN likes l ON l.rel=t.rel WHERE l.user_id=? ORDER BY l.ts DESC", (u["id"],)).fetchall()
    con.close()
    out = {"ids": [r["id"] for r in rows]}
    if request.args.get("full"):
        out["tracks"] = [track_json(r) for r in rows]
    return _nostore(jsonify(out))


@app.post("/api/like")
def api_like():
    u, d, con = current_user(), _json(), db()
    rels = _rels(con, [d.get("track")])
    if not rels:
        con.close()
        return _err("Esa cancion ya no esta en la biblioteca", 404)
    if d.get("on"):
        con.execute("INSERT OR IGNORE INTO likes(user_id,rel,ts) VALUES(?,?,?)", (u["id"], rels[0], time.time()))
    else:
        con.execute("DELETE FROM likes WHERE user_id=? AND rel=?", (u["id"], rels[0]))
    con.commit()
    con.close()
    try:  # el motor de gustos aprende del me gusta (import diferido: taste se carga despues)
        from .taste import on_like
        on_like(u["id"], rels[0], bool(d.get("on")))
    except Exception:  # noqa: BLE001
        pass
    return jsonify({"ok": True})


@app.post("/api/played")
def api_played():
    u, d, con = current_user(), _json(), db()
    rels, now = _rels(con, [d.get("track")]), time.time()
    try:  # FLACo! Desktop manda la hora real de lo escuchado sin conexion (solo se acepta si es de los ultimos 30 dias)
        ts = float(d.get("ts"))
        if now - 30 * 86400 <= ts <= now:
            now = ts
    except (TypeError, ValueError):
        pass
    try:
        sec = max(0.0, min(float(d.get("sec")), 36000.0))
    except (TypeError, ValueError):
        sec = None
    if rels and d.get("upd"):  # el cliente informa el tiempo realmente escuchado de la ultima reproduccion
        if sec is not None:
            con.execute("UPDATE plays SET sec=? WHERE id=(SELECT id FROM plays WHERE user_id=? AND rel=? AND ts>? ORDER BY ts DESC LIMIT 1) "
                        "AND (sec IS NULL OR sec<?)", (sec, u["id"], rels[0], now - 43200, sec))
            con.commit()
    elif rels and not con.execute("SELECT 1 FROM plays WHERE user_id=? AND rel=? AND ts>?", (u["id"], rels[0], now - 60)).fetchone():
        con.execute("INSERT INTO plays(user_id,rel,ts,sec) VALUES(?,?,?,?)", (u["id"], rels[0], now, sec))
        con.commit()
        try:  # si venia de una recomendacion, esa fuente acierta
            from .taste import on_play
            on_play(u["id"], rels[0])
        except Exception:  # noqa: BLE001
            pass
    con.close()
    return jsonify({"ok": True})
