"""Perfiles publicos."""
from __future__ import annotations

import json
import re

from flask import abort, jsonify

from .db import db
from .settings import is_admin
from .queries import TRACK_Q, track_json
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user, rl_add, rl_over
from .admin_music import _friends_of, _udict
from .account_profile import _rels
from .playlists import _pl_summary
from .friends import _now_of
from .jams import _live_jam
from .images import _read_image, _send_img, img_remove, img_v, save_image
from .custom_art import HEX_RE


# ---- perfiles ------------------------------------------------------------------------------
def _prof_load(r):
    try:
        p = json.loads(r["profile"] or "{}")
    except (ValueError, TypeError):
        p = {}
    return p if isinstance(p, dict) else {}


def _prof_clean(d, old):
    from urllib.parse import urlparse
    p = dict(old)
    if "bio" in d:
        p["bio"] = str(d.get("bio") or "").strip()[:300]
    if "pron" in d:
        p["pron"] = str(d.get("pron") or "").strip()[:30]
    if "color" in d:
        c = str(d.get("color") or "").strip()
        p["color"] = c if HEX_RE.match(c) else ""
    if isinstance(d.get("links"), list):
        out = []
        for x in d["links"][:6]:
            if not isinstance(x, dict):
                continue
            url = str(x.get("u") or "").strip()[:200]
            if not url:
                continue
            if not re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
                url = "https://" + url
            if not re.match(r"^https?://[^\s]+$", url, re.I):
                continue
            host = urlparse(url).netloc.replace("www.", "")
            if not host:
                continue
            out.append({"n": (str(x.get("n") or "").strip()[:24] or host[:24]), "u": url})
        p["links"] = out
    return p


def _prof_allowed(con, viewer, t):
    if viewer["id"] == t["id"] or is_admin(viewer):
        return True
    vis = t["pvis"] or "friends"
    if vis == "all":
        return True
    if vis == "friends":
        return t["id"] in _friends_of(viewer["id"], con)
    return False


def _person_view(uid):
    """Pagina de persona unica (#/user/<id>): perfil (segun pvis) + parte de amigo (jam, ahora suena, playlists) solo para amigos."""
    u, con = current_user(), db()
    t = con.execute("SELECT * FROM users WHERE id=?", (uid.lower(),)).fetchone()
    if not t or t["banned"]:
        con.close()
        abort(404)
    me = t["id"] == u["id"]
    friend = me or t["id"] in _friends_of(u["id"], con)
    base = dict(_udict(t), created=t["created"], vis=t["pvis"] or "friends", me=me, friend=friend)
    if friend:
        base["jam"] = None if me else _live_jam(t)
        base["now"] = _now_of(con, t)
        base["playlists"] = [_pl_summary(con, p) for p in con.execute("SELECT * FROM playlists WHERE user_id=? AND (shared=1 OR user_id=?) ORDER BY updated DESC", (t["id"], u["id"]))]
    if not _prof_allowed(con, u, t):
        con.close()
        base["locked"] = True
        return _nostore(jsonify(base))
    p = _prof_load(t)
    tracks, arts = [], []
    for rel in (p.get("fav_tracks") or [])[:5]:
        r = con.execute(TRACK_Q + " WHERE t.rel=?", (rel,)).fetchone()
        if r:
            tracks.append(track_json(r))
    for nm in (p.get("fav_artists") or [])[:5]:
        r = con.execute("SELECT r.id,r.name,(SELECT COUNT(*) FROM albums a WHERE a.artist_id=r.id) AS albums FROM artists r WHERE r.name=?", (nm,)).fetchone()
        if r:
            arts.append({"id": r["id"], "name": r["name"], "albums": r["albums"], "img": img_v("artist", r["id"])})
    con.close()
    base.update(banner=img_v("ub", t["id"]), bio=p.get("bio", ""), pron=p.get("pron", ""), color=p.get("color", ""),
                links=p.get("links") or [], fav_tracks=tracks, fav_artists=arts)
    return _nostore(jsonify(base))


@app.get("/api/profile/<path:uid>")
def api_profile(uid):
    return _person_view(uid)


@app.post("/api/me/profile")
def api_me_profile():
    u, d, con = current_user(), _json(), db()
    p = _prof_clean(d, _prof_load(u))
    con.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(p, ensure_ascii=False), u["id"]))
    if d.get("pvis") in ("friends", "all", "none"):
        con.execute("UPDATE users SET pvis=? WHERE id=?", (d["pvis"], u["id"]))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/me/pin")
def api_me_pin():
    u, d, con = current_user(), _json(), db()
    try:
        p = _prof_load(u)
        kind = d.get("kind")
        if kind == "track":
            rels = _rels(con, [d.get("id")])
            if not rels:
                return _err("Esa canción ya no está en la biblioteca", 404)
            key, val = "fav_tracks", rels[0]
        elif kind == "artist":
            r = con.execute("SELECT name FROM artists WHERE id=?", (_int(d.get("id")),)).fetchone()
            if not r:
                return _err("Ese artista no existe", 404)
            key, val = "fav_artists", r["name"]
        else:
            return _err("Tipo inválido")
        lst = [x for x in (p.get(key) or []) if x != val]
        if d.get("on"):
            if len(lst) >= 5:
                return _err("Ya fijaste 5: quita alguno antes")
            lst.append(val)
        p[key] = lst
        con.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(p, ensure_ascii=False), u["id"]))
        con.commit()
        return jsonify({"ok": True})
    finally:
        con.close()


@app.post("/api/me/banner")
def api_me_banner():
    u = current_user()
    if rl_over("img:" + u["id"], 12, 600):
        return _err("Demasiados cambios seguidos, espera unos minutos", 429)
    rl_add("img:" + u["id"])
    data, err = _read_image()
    if err:
        return err
    if not save_image("ub", u["id"], data, "banner", 640):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "v": img_v("ub", u["id"])})


@app.delete("/api/me/banner")
def api_me_banner_del():
    img_remove("ub", current_user()["id"])
    return jsonify({"ok": True})


@app.get("/api/ubanner/<path:uid>")
def api_ubanner(uid):
    u = current_user()
    if not u:
        abort(401)
    con = db()
    t = con.execute("SELECT * FROM users WHERE id=?", (uid.lower(),)).fetchone()
    ok = bool(t) and _prof_allowed(con, u, t)
    con.close()
    if not ok:
        abort(404)
    return _send_img("ub", uid.lower())
