"""Admin Music: biblioteca personal del admin, quien la ve y que se puede hacer ahi."""
from __future__ import annotations

import re
import sqlite3
import threading

from flask import abort, g, jsonify, request

from .config import ACCOUNTS, ADMINS, ADM_DIR, ADM_OFF, CUST_USERS, INVITE, SIGNUP
from .db import _TL, db
from .scanner import SCAN_ADM, scan_adm_library
from .settings import is_admin, settings_all
from .flask_app import app
from .web import _nostore
from .accounts import BETA_OPEN_EQ, BETA_OPEN_PRE, current_user


# ---- Admin Music: quien puede verla y que se puede hacer ahi --------------------------------------------------------------
# Un pedido es de Admin Music si trae la cabecera X-Adm: 1 o un id >= ADM_OFF (ruta, ?track=, ?id=, o track/id en el JSON). Solo una SESION
# de admin pasa (para cualquier otro es un 404, como si no existiera). Adentro solo se puede explorar y escuchar: nada se guarda en cuentas
# (ni plays, ni likes, ni playlists, ni "escuchando ahora", ni jams, ni donaciones), asi la musica personal no deja rastro publico.
_ADM_GET_OK = ("/api/artists", "/api/albums", "/api/artist/", "/api/album/", "/api/track/", "/api/search", "/api/lyrics/", "/api/cover/",
               "/api/plan", "/api/tx-status", "/api/random", "/s/")


def _adm_wanted():
    if request.headers.get("X-Adm") == "1":
        return True
    for m in re.finditer(r"\d{10,}", request.path):
        if int(m.group()) >= ADM_OFF:
            return True
    for k in ("track", "id", "album", "artist"):
        v = request.args.get(k) or ""
        if v.isdigit() and int(v) >= ADM_OFF:
            return True
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        b = request.get_json(silent=True)
        if isinstance(b, dict):
            for k in ("track", "id", "tid"):
                v = b.get(k)
                if isinstance(v, (int, str)) and str(v).isdigit() and int(v) >= ADM_OFF:
                    return True
    return False


@app.before_request
def _adm_gate():
    from .api_v1 import _jerr  # import diferido: api_v1 se carga despues
    if ADM_DIR is None or request.method == "OPTIONS" or not _adm_wanted():
        return None
    u = current_user()
    if u is None or not is_admin(u) or getattr(g, "_kid", None):  # sin sesion de admin (ni con API key): no existe
        abort(404)
    p = request.path
    if request.method == "POST" and p in ("/api/played", "/api/me/now"):
        if p == "/api/me/now":  # lo que suena en Admin Music no se cuenta ni se muestra: y tampoco queda el tema anterior como "ahora"
            con = db()
            con.execute("UPDATE users SET now_track=NULL, now_playing=0 WHERE id=?", (u["id"],))
            con.commit()
            con.close()
        return jsonify({"ok": True, "adm": True})
    if (request.method in ("GET", "HEAD") and p.startswith(_ADM_GET_OK)) or (request.method == "POST" and p == "/api/prepare"):
        g.adm = True
        return None
    return _jerr("Admin Music es privada: esto no se puede guardar ni compartir desde acá", 403)


@app.get("/api/adm/status")
def api_adm_status():
    u = current_user()
    if ADM_DIR is None or u is None or not is_admin(u) or getattr(g, "_kid", None):
        abort(404)
    n = {"artists": 0, "albums": 0, "tracks": 0}
    try:
        _TL.admscan = True
        con = db()
        n = {"artists": con.execute("SELECT COUNT(*) FROM artists").fetchone()[0], "albums": con.execute("SELECT COUNT(*) FROM albums").fetchone()[0],
             "tracks": con.execute("SELECT COUNT(*) FROM tracks WHERE missing=0").fetchone()[0]}
        con.close()
    except sqlite3.Error:
        pass
    finally:
        _TL.admscan = False
    return _nostore(jsonify({"dir": str(ADM_DIR), "scan": SCAN_ADM, "counts": n}))


@app.post("/api/adm/rescan")
def api_adm_rescan():
    u = current_user()
    if ADM_DIR is None or u is None or not is_admin(u) or getattr(g, "_kid", None):
        abort(404)
    threading.Thread(target=scan_adm_library, daemon=True).start()
    return jsonify({"ok": True})


def _beta_open(p):
    if p in BETA_OPEN_EQ:
        return True
    if p == "/api/me" and request.method == "GET":
        return True
    return p.startswith(BETA_OPEN_PRE)


def _friends_of(uid, con):
    rows = con.execute("SELECT a,b FROM friends WHERE status='accepted' AND (a=? OR b=?)", (uid, uid)).fetchall()
    return {r["b"] if r["a"] == uid else r["a"] for r in rows}


def _udict(r):
    from .images import img_v  # import diferido: images se carga despues
    ks = r.keys()
    adm = r["id"] in ADMINS or ("is_admin" in ks and bool(r["is_admin"]))
    cust = (not adm) and (r["id"] in CUST_USERS or ("is_cust" in ks and bool(r["is_cust"])))
    return {"id": r["id"], "name": r["name"], "admin": adm, "cust": cust, "av": img_v("user", r["id"])}


def _invite():
    st = settings_all()
    return st["invite"] if "invite" in st else INVITE


def _signup_mode():
    if not ACCOUNTS:
        return "off"
    ov = settings_all().get("signup")
    if ov in ("open", "code", "off"):
        return "off" if (ov == "code" and not _invite()) else ov
    return "off" if SIGNUP == "off" else ("code" if INVITE else "open")
