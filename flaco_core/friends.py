"""Amigos."""
from __future__ import annotations

import time

from flask import jsonify

from .db import db
from .queries import TRACK_Q, _k, track_json
from .flask_app import app
from .web import _nostore
from .accounts import CODE_LIKE, USER_RE, _err, _json, current_user, fmt_code, norm_code, rl_add, rl_over
from .admin_music import _friends_of, _udict


# ---- amigos ----------------------------------------------------------------------
def _now_of(con, r):
    if not r["share_now"] or not r["now_track"]:
        return None
    t = con.execute(TRACK_Q + " WHERE t.id=?", (r["now_track"],)).fetchone()
    if not t:
        return None
    return {"track": track_json(t), "playing": bool(r["now_playing"]), "age": int(time.time() - (r["now_ts"] or 0)),
            "pos": round(_k(r, "now_pos") or 0, 1)}


@app.get("/api/friends")
def api_friends():
    from .jams import _live_jam  # import diferido: jams se carga despues
    u, con = current_user(), db()
    fr = _friends_of(u["id"], con)
    friends = []
    for fid in sorted(fr):
        r = con.execute("SELECT * FROM users WHERE id=?", (fid,)).fetchone()
        if r:
            friends.append(dict(_udict(r), jam=_live_jam(r), now=_now_of(con, r)))
    friends.sort(key=lambda f: (not (f["now"] and f["now"]["playing"] and f["now"]["age"] < 600), f["name"].lower()))
    inc = [_udict(con.execute("SELECT id,name FROM users WHERE id=?", (r["a"],)).fetchone()) for r in
           con.execute("SELECT a FROM friends WHERE b=? AND status='pending'", (u["id"],)) if con.execute("SELECT 1 FROM users WHERE id=?", (r["a"],)).fetchone()]
    out = [_udict(con.execute("SELECT id,name FROM users WHERE id=?", (r["b"],)).fetchone()) for r in
           con.execute("SELECT b FROM friends WHERE a=? AND status='pending'", (u["id"],)) if con.execute("SELECT 1 FROM users WHERE id=?", (r["b"],)).fetchone()]
    con.close()
    return _nostore(jsonify({"friends": friends, "incoming": inc, "outgoing": out, "me": u["id"], "code": fmt_code(u["code"])}))


def _find_user(con, s):
    """Busca por usuario o por codigo de amigo (XXXX-XXXX, con o sin guion)."""
    s = str(s or "").strip()
    if not s:
        return None
    if USER_RE.match(s) and not CODE_LIKE.match(s.lower()):
        r = con.execute("SELECT * FROM users WHERE id=?", (s.lower(),)).fetchone()
        if r:
            return r
    c = norm_code(s)
    return con.execute("SELECT * FROM users WHERE code=?", (c,)).fetchone() if len(c) == 8 else None


@app.post("/api/friends/add")
def api_friend_add():
    u, d, con = current_user(), _json(), db()
    try:
        if rl_over("fadd:" + u["id"], 20, 3600):
            return _err("Demasiados intentos, proba mas tarde", 429)
        rl_add("fadd:" + u["id"])
        t = _find_user(con, d.get("code"))
        if t and t["id"] == u["id"]:
            return _err("Ese eres vos")
        pending_in = bool(t and con.execute("SELECT 1 FROM friends WHERE a=? AND b=? AND status='pending'", (t["id"], u["id"])).fetchone())
        if not t or (t["allow_req"] == 0 and not pending_in):
            return _err("No encontre a nadie con ese codigo o usuario", 404)
        if t["id"] in _friends_of(u["id"], con):
            return _err("Ya son amigos")
        if pending_in:
            con.execute("UPDATE friends SET status='accepted' WHERE a=? AND b=?", (t["id"], u["id"]))
            msg = "accepted"
        else:
            con.execute("INSERT OR IGNORE INTO friends(a,b,status,ts) VALUES(?,?,'pending',?)", (u["id"], t["id"], time.time()))
            msg = "sent"
        con.commit()
        return jsonify({"ok": True, "status": msg, "name": t["name"]})
    finally:
        con.close()


@app.post("/api/friends/accept")
def api_friend_accept():
    u, d, con = current_user(), _json(), db()
    con.execute("UPDATE friends SET status='accepted' WHERE a=? AND b=? AND status='pending'", (str(d.get("id") or "").strip().lower(), u["id"]))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/friends/remove")
def api_friend_remove():
    u, d, con = current_user(), _json(), db()
    x = str(d.get("id") or "").strip().lower()
    con.execute("DELETE FROM friends WHERE (a=? AND b=?) OR (a=? AND b=?)", (u["id"], x, x, u["id"]))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.get("/api/user/<path:uid>")
def api_user(uid):
    from .public_profiles import _person_view  # import diferido: public_profiles se carga despues
    return _person_view(uid)
