"""Bandeja de notificaciones y desbloqueos."""
from __future__ import annotations

import time

from flask import jsonify, request

from .config import log
from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import _int, _json, current_user


# ---- bandeja de notificaciones y desbloqueos -------------------------------------------------------
NOTIF_MAX = 100
# Desbloqueables (premios por encontrar cosas escondidas): clave -> aviso que llega a la bandeja
UNLOCKS = {
    "abyss": {"title": "¡Desbloqueaste el tema Abismo!",
              "body": "Encontraste la puerta escondida. Como premio, el tema Abismo (más oscuro que medianoche) ya está en Ajustes → Apariencia.",
              "link": "theme:abyss"},
}
ROLE_MSG = {
    "admin": ("Ahora sos administrador", "Te dieron permisos de administración: ya podés entrar al panel.", "/admin",
              "Ya no sos administrador", "Te quitaron los permisos de administración."),
    "beta": ("Sos betatester", "Ya podés entrar a la instancia beta y probar las novedades antes que nadie.", "",
             "Ya no sos betatester", "Te quitaron el acceso a la instancia beta."),
    "cust": ("Sos Personalizador", "Ahora podés editar la descripción, foto y banner de artistas, y la fecha y portada de álbumes.", "",
             "Ya no sos Personalizador", "Te quitaron los permisos de personalización."),
}


def notify(uid, kind, title, body="", link="", con=None):
    """Agrega un aviso a la bandeja de un usuario (kind: unlock | role | approved | rejected | credit | info). Se conservan los ultimos NOTIF_MAX."""
    if not uid:
        return
    own = con is None
    try:
        if own:
            con = db()
        con.execute("INSERT INTO notifs(user_id,kind,title,body,link,ts,seen) VALUES(?,?,?,?,?,?,0)",
                    (uid, kind, str(title)[:160], str(body or "")[:400], str(link or "")[:120], time.time()))
        con.execute("DELETE FROM notifs WHERE user_id=? AND id NOT IN (SELECT id FROM notifs WHERE user_id=? ORDER BY id DESC LIMIT ?)",
                    (uid, uid, NOTIF_MAX))
        if own:
            con.commit()
    except Exception:  # noqa
        log.debug("notify fallo", exc_info=True)
    finally:
        if own and con is not None:
            con.close()


def notify_role(con, uid, role, on):
    m = ROLE_MSG[role]
    notify(uid, "role", m[0] if on else m[3], m[1] if on else m[4], m[2] if on else "", con=con)


def user_unlocks(u):
    try:
        return [k for k in (u["unlocks"] or "").split(",") if k in UNLOCKS]
    except (KeyError, IndexError, TypeError):
        return []


def unlock(uid, key):
    """Desbloquea `key` para el usuario y le avisa en la bandeja. Devuelve True solo la primera vez."""
    if key not in UNLOCKS:
        return False
    con = db()
    try:
        r = con.execute("SELECT unlocks FROM users WHERE id=?", (uid,)).fetchone()
        if not r:
            return False
        cur = [k for k in (r["unlocks"] or "").split(",") if k]
        if key in cur:
            return False
        cur.append(key)
        con.execute("UPDATE users SET unlocks=? WHERE id=?", (",".join(cur), uid))
        m = UNLOCKS[key]
        notify(uid, "unlock", m["title"], m["body"], m["link"], con=con)
        con.commit()
        return True
    finally:
        con.close()


@app.get("/api/notifs")
def api_notifs():
    u, con = current_user(), db()
    if request.args.get("count") == "1":  # sondeo liviano para el puntito
        n = con.execute("SELECT COUNT(*) FROM notifs WHERE user_id=? AND seen=0", (u["id"],)).fetchone()[0]
        con.close()
        return _nostore(jsonify({"unread": n}))
    rows = con.execute("SELECT id,kind,title,body,link,ts,seen FROM notifs WHERE user_id=? ORDER BY id DESC LIMIT ?", (u["id"], NOTIF_MAX)).fetchall()
    con.close()
    return _nostore(jsonify({"items": [{"id": r["id"], "kind": r["kind"], "title": r["title"], "body": r["body"] or "", "link": r["link"] or "",
                                        "ts": r["ts"], "read": bool(r["seen"])} for r in rows],
                             "unread": sum(1 for r in rows if not r["seen"])}))


@app.post("/api/notifs/read")
def api_notifs_read():
    u, d, con = current_user(), _json(), db()
    ids = [i for i in (_int(x) for x in (d.get("ids") or []) if x is not None) if i]
    if d.get("all") or not ids:
        con.execute("UPDATE notifs SET seen=1 WHERE user_id=?", (u["id"],))
    else:
        con.execute("UPDATE notifs SET seen=1 WHERE user_id=? AND id IN (%s)" % ",".join("?" * len(ids)), [u["id"]] + ids)
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/notifs/delete")
def api_notifs_delete():
    u, d, con = current_user(), _json(), db()
    if d.get("all"):
        con.execute("DELETE FROM notifs WHERE user_id=?", (u["id"],))
    else:
        con.execute("DELETE FROM notifs WHERE user_id=? AND id=?", (u["id"], _int(d.get("id"))))
    con.commit()
    con.close()
    return jsonify({"ok": True})
