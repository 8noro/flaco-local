"""Perfil propio."""
from __future__ import annotations

import json
import re
import time

from flask import g, jsonify, request

from .config import ACCOUNTS, ADM_DIR, BETA, DONATE_MAX_MB, DONATE_MAX_PENDING, PTS_BASE, PTS_HIRES, PTS_LRC, PTS_TTML, PTS_UPGRADE, PTS_UPGRADE_HIRES, TOS_VERSION
from .db import db
from .settings import _tfa_state, don_invalidate, don_state, is_admin, is_admin_raw, is_beta, is_cust, settings_all, upg_all_on, upg_on
from .queries import TRACK_Q, track_json
from .flask_app import app
from .web import _nostore
from .fest import fest_json
from .accounts import _int, _json, current_user, fmt_code, new_code
from .admin_music import _friends_of, _signup_mode
from .inbox import user_unlocks


# ---- perfil -------------------------------------------------------------------------
def _me_json(con, u):
    from .images import img_v  # import diferido: images se carga despues
    st = {"likes": con.execute("SELECT COUNT(*) FROM likes WHERE user_id=?", (u["id"],)).fetchone()[0],
          "playlists": con.execute("SELECT COUNT(*) FROM playlists WHERE user_id=?", (u["id"],)).fetchone()[0],
          "plays": con.execute("SELECT COUNT(*) FROM plays WHERE user_id=?", (u["id"],)).fetchone()[0],
          "friends": len(_friends_of(u["id"], con))}
    dn = con.execute("SELECT COUNT(*) AS n, SUM(CASE WHEN status IN ('approved','rejected') AND seen=0 THEN 1 ELSE 0 END) AS news, "
                     "SUM(CASE WHEN status IN ('processing','pending') THEN 1 ELSE 0 END) AS pend FROM donations WHERE user_id=?", (u["id"],)).fetchone()
    ln = con.execute("SELECT SUM(CASE WHEN status IN ('approved','rejected') AND seen=0 THEN 1 ELSE 0 END) FROM lyrics_don WHERE user_id=?", (u["id"],)).fetchone()[0] or 0
    ln += con.execute("SELECT SUM(CASE WHEN status IN ('approved','rejected') AND seen=0 THEN 1 ELSE 0 END) FROM lyrics_tr WHERE user_id=?", (u["id"],)).fetchone()[0] or 0
    ds = don_state()
    return {"id": u["id"], "av": img_v("user", u["id"]), "admin": is_admin(u), "cust": is_cust(u), "beta": is_beta(u),
            "adm": bool(ADM_DIR) and is_admin(u),
            "tfa": {"enabled": bool(u["totp_on"]), "pending": _tfa_state(u) if is_admin_raw(u) else "ok"}, "lb_mode": u["lb_mode"] or "public", "points": ds["pts"].get(u["id"], 0),
            "don": {"n": dn["n"] or 0, "news": (dn["news"] or 0) + ln, "pending": dn["pend"] or 0, "max_pending": DONATE_MAX_PENDING,
                    "pts_lrc": PTS_LRC, "pts_ttml": PTS_TTML, "pts_new": PTS_BASE, "pts_new_hires": PTS_HIRES, "pts_up": PTS_UPGRADE, "pts_up_hires": PTS_UPGRADE_HIRES, "upg": bool(upg_on()), "upg_all": bool(upg_all_on()),
                    "blocked": bool(u["donate_blocked"])}, "name": u["name"], "code": fmt_code(u["code"]), "created": u["created"], "share_now": bool(u["share_now"]),
            "allow_req": bool(u["allow_req"] if u["allow_req"] is not None else 1), "settings": json.loads(u["settings"] or "{}"),
            "jam": u["jam"], "stats": st, "unlocks": user_unlocks(u),
            "nf": con.execute("SELECT COUNT(*) FROM notifs WHERE user_id=? AND seen=0", (u["id"],)).fetchone()[0]}


@app.get("/api/me")
def api_me():
    u = current_user()
    out = {"accounts": ACCOUNTS, "signup": _signup_mode(), "user": None, "blocked": getattr(g, "_blocked", None),
           "maintenance": settings_all().get("maintenance") == "1", "tos": TOS_VERSION, "donate_max_mb": DONATE_MAX_MB,
           "beta": BETA, "beta_ok": (not BETA) or is_admin(u) or is_beta(u),
           "now": int(time.time() * 1000), "fest": fest_json(u)}
    if u:
        con = db()
        out["user"] = _me_json(con, u)
        con.close()
        out["via"] = "key" if getattr(g, "_kid", None) else "session"
        out["scope"] = g._kscope if getattr(g, "_kid", None) else "session"
    return _nostore(jsonify(out))


@app.post("/api/me")
def api_me_set():
    u, d, con = current_user(), _json(), db()
    if isinstance(d.get("name"), str) and d["name"].strip():
        con.execute("UPDATE users SET name=? WHERE id=?", (d["name"].strip()[:40], u["id"]))
    if isinstance(d.get("settings"), dict):
        cfg = dict(d["settings"])
        if cfg.get("theme") == "abyss" and "abyss" not in user_unlocks(u):  # el tema Abismo es un premio: no se activa sin desbloquearlo
            cfg["theme"] = "dark"
        con.execute("UPDATE users SET settings=? WHERE id=?", (json.dumps(cfg)[:8000], u["id"]))
    if "share_now" in d:
        con.execute("UPDATE users SET share_now=? WHERE id=?", (1 if d["share_now"] else 0, u["id"]))
    if "allow_req" in d:
        con.execute("UPDATE users SET allow_req=? WHERE id=?", (1 if d["allow_req"] else 0, u["id"]))
    if d.get("lb_mode") in ("public", "anonymous", "hidden"):
        con.execute("UPDATE users SET lb_mode=? WHERE id=?", (d["lb_mode"], u["id"]))
        don_invalidate()
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/me/code")
def api_me_code():
    u, con = current_user(), db()
    c = new_code(con)
    con.execute("UPDATE users SET code=? WHERE id=?", (c, u["id"]))
    con.commit()
    con.close()
    return jsonify({"ok": True, "code": fmt_code(c)})


@app.post("/api/me/history/clear")
def api_me_history_clear():
    u, con = current_user(), db()
    from .streaks import sync_days  # import diferido: streaks se carga despues
    sync_days(con, u["id"])  # la racha sobrevive al borrado del historial
    con.execute("DELETE FROM plays WHERE user_id=?", (u["id"],))
    for tb in ("rec_sig", "rec_log", "rec_arm"):  # lo que el motor de gustos aprendio de ese historial (saltos, aciertos por fuente)
        con.execute("DELETE FROM %s WHERE user_id=?" % tb, (u["id"],))
    con.commit()
    con.close()
    try:
        from .taste import invalidate  # import diferido: taste se carga despues
        invalidate(u["id"])
    except Exception:  # noqa: BLE001
        pass
    return jsonify({"ok": True})


@app.post("/api/me/now")
def api_now():
    u, d, con = current_user(), _json(), db()
    tid = _int(d.get("track"))
    try:
        pos = max(0.0, min(float(d.get("pos") or 0), 36000.0))
    except (TypeError, ValueError):
        pos = 0.0
    con.execute("UPDATE users SET now_track=?, now_ts=?, now_playing=?, now_pos=? WHERE id=?",
                (tid or None, time.time(), 1 if d.get("playing") else 0, pos, u["id"]))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.get("/api/tracks")
def api_tracks():
    ids = [int(x) for x in re.findall(r"\d+", request.args.get("ids", ""))][:500]
    if not ids:
        return jsonify([])
    con = db()
    rows = {r["id"]: r for r in con.execute(TRACK_Q + " WHERE t.id IN (%s)" % ",".join("?" * len(ids)), ids)}
    con.close()
    return _nostore(jsonify([track_json(rows[i]) for i in ids if i in rows]))


def _rels(con, ids):
    """ids de pista -> rutas (rel), conservando el orden y descartando las que no existen."""
    ids = [i for i in (_int(x) for x in ids) if i][:500]
    if not ids:
        return []
    m = {r["id"]: r["rel"] for r in con.execute("SELECT id,rel FROM tracks WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)}
    return [m[i] for i in ids if i in m]
