"""Views, puntajes y comentarios por tema."""
from __future__ import annotations

from flask import abort, jsonify, request

from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import client_ip, current_user, rl_add, rl_over


# ---- views, puntajes y comentarios por tema --------------------------------------------------
@app.post("/api/view/<int:tid>")
def api_view(tid):
    # el cliente avisa a los 30 s de reproduccion (o a 3/4 del tema si dura menos de 30 s); abierto a quien no tiene cuenta
    ip = client_ip()
    d = request.get_json(silent=True) or {}
    u = current_user() if d.get("off") else None
    if u:  # FLACo! Desktop: vistas de temas escuchados SIN conexion, ya agrupadas por tema. No pasan por el anti-repeticion por IP
        try:   # (si no, al volver la conexion se perderian casi todas); tienen su propio tope por cuenta.
            n = max(1, min(int(d.get("n", 1)), 200))
        except (TypeError, ValueError):
            n = 1
        if rl_over("viewoff:" + u["id"], 300, 3600):
            return jsonify({"error": "demasiadas"}), 429
        rl_add("viewoff:" + u["id"])
        con = db()
        r = con.execute("SELECT rel FROM tracks WHERE id=?", (tid,)).fetchone()
        if r:
            con.execute("INSERT INTO views(rel,n) VALUES(?,?) ON CONFLICT(rel) DO UPDATE SET n=n+?", (r["rel"], n, n))
            con.commit()
        con.close()
        return jsonify({"ok": True, "n": n})
    if rl_over("viewip:" + ip, 150, 60) or rl_over("view:%s:%d" % (ip, tid), 1, 25):
        return jsonify({"ok": True, "dup": True})
    rl_add("viewip:" + ip)
    rl_add("view:%s:%d" % (ip, tid))
    con = db()
    r = con.execute("SELECT rel FROM tracks WHERE id=?", (tid,)).fetchone()
    if r:
        con.execute("INSERT INTO views(rel,n) VALUES(?,1) ON CONFLICT(rel) DO UPDATE SET n=n+1", (r["rel"],))
        con.commit()
    con.close()
    return jsonify({"ok": True})


@app.get("/api/track/<int:tid>/info")
def api_track_info(tid):
    con = db()
    tr = con.execute("SELECT rel FROM tracks WHERE id=?", (tid,)).fetchone()
    if not tr:
        con.close()
        abort(404)
    rel = tr["rel"]
    v = con.execute("SELECT n FROM views WHERE rel=?", (rel,)).fetchone()
    con.close()
    return _nostore(jsonify({"views": v["n"] if v else 0}))


