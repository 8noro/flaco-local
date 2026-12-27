"""Playlists."""
from __future__ import annotations

import re
import time

from flask import abort, jsonify

from .db import db
from .queries import TRACK_Q, track_json
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user
from .admin_music import _friends_of
from .account_profile import _rels


# ---- playlists ---------------------------------------------------------------------------
def _pl_get(con, pid, uid, write=False):
    pl = con.execute("SELECT * FROM playlists WHERE id=?", (pid,)).fetchone()
    if not pl:
        abort(404)
    if pl["user_id"] == uid:
        return pl
    if write or not pl["shared"] or pl["user_id"] not in _friends_of(uid, con):
        abort(403)
    return pl


def _pl_tracks(con, pid):
    q = TRACK_Q.replace("SELECT t.*,", "SELECT t.*, pt.id AS row,") + " JOIN playlist_tracks pt ON pt.rel=t.rel WHERE pt.playlist_id=? ORDER BY pt.pos"
    return [dict(track_json(r), row=r["row"]) for r in con.execute(q, (pid,))]


def _pl_summary(con, r):
    from .images import img_v  # import diferido: images se carga despues
    n = con.execute("SELECT COUNT(*) FROM playlist_tracks pt JOIN tracks t ON t.rel=pt.rel WHERE pt.playlist_id=?", (r["id"],)).fetchone()[0]
    first = con.execute("SELECT t.album_id FROM playlist_tracks pt JOIN tracks t ON t.rel=pt.rel WHERE pt.playlist_id=? ORDER BY pt.pos LIMIT 1", (r["id"],)).fetchone()
    covs = []
    for x in con.execute("SELECT t.album_id FROM playlist_tracks pt JOIN tracks t ON t.rel=pt.rel WHERE pt.playlist_id=? ORDER BY pt.pos", (r["id"],)):
        if x["album_id"] not in covs:
            covs.append(x["album_id"])
            if len(covs) >= 4:
                break
    return {"id": r["id"], "name": r["name"], "shared": bool(r["shared"]), "n": n, "owner": r["user_id"], "cover": first["album_id"] if first else None, "covs": covs,
            "descr": r["descr"] or "", "color": r["color"] or "", "img": img_v("pl", r["id"])}


@app.get("/api/playlists")
def api_playlists():
    u, con = current_user(), db()
    mine = [_pl_summary(con, r) for r in con.execute("SELECT * FROM playlists WHERE user_id=? ORDER BY updated DESC", (u["id"],))]
    fr = _friends_of(u["id"], con)
    theirs = []
    if fr:
        names = {r["id"]: r["name"] for r in con.execute("SELECT id,name FROM users WHERE id IN (%s)" % ",".join("?" * len(fr)), list(fr))}
        for r in con.execute("SELECT * FROM playlists WHERE shared=1 AND user_id IN (%s) ORDER BY updated DESC" % ",".join("?" * len(fr)), list(fr)):
            s = _pl_summary(con, r)
            s["owner_name"] = names.get(r["user_id"], r["user_id"])
            theirs.append(s)
    con.close()
    return _nostore(jsonify({"mine": mine, "friends": theirs}))


def _pl_append(con, pid, rels, skip_dups=True):
    have = {r["rel"] for r in con.execute("SELECT rel FROM playlist_tracks WHERE playlist_id=?", (pid,))} if skip_dups else set()
    pos = con.execute("SELECT COALESCE(MAX(pos),-1) FROM playlist_tracks WHERE playlist_id=?", (pid,)).fetchone()[0] + 1
    added = 0
    for rel in rels:
        if rel in have:
            continue
        con.execute("INSERT INTO playlist_tracks(playlist_id,rel,pos) VALUES(?,?,?)", (pid, rel, pos))
        have.add(rel)
        pos += 1
        added += 1
    con.execute("UPDATE playlists SET updated=? WHERE id=?", (time.time(), pid))
    return added


@app.post("/api/playlists")
def api_playlist_new():
    u, d, con = current_user(), _json(), db()
    name = str(d.get("name") or "").strip()[:80]
    if not name:
        con.close()
        return _err("Poné un nombre")
    cur = con.execute("INSERT INTO playlists(user_id,name,shared,created,updated) VALUES(?,?,0,?,?)", (u["id"], name, time.time(), time.time()))
    pid = cur.lastrowid
    _pl_append(con, pid, _rels(con, d.get("tracks") or []), skip_dups=False)
    con.commit()
    con.close()
    return jsonify({"id": pid})


@app.get("/api/playlist/<int:pid>")
def api_playlist(pid):
    u, con = current_user(), db()
    pl = _pl_get(con, pid, u["id"])
    owner = con.execute("SELECT id,name FROM users WHERE id=?", (pl["user_id"],)).fetchone()
    out = {"playlist": dict(_pl_summary(con, pl), owner_name=owner["name"] if owner else pl["user_id"]),
           "tracks": _pl_tracks(con, pid), "mine": pl["user_id"] == u["id"]}
    con.close()
    return _nostore(jsonify(out))


@app.post("/api/playlist/<int:pid>")
def api_playlist_edit(pid):
    u, d, con = current_user(), _json(), db()
    _pl_get(con, pid, u["id"], write=True)
    if isinstance(d.get("name"), str) and d["name"].strip():
        con.execute("UPDATE playlists SET name=? WHERE id=?", (d["name"].strip()[:80], pid))
    if "shared" in d:
        con.execute("UPDATE playlists SET shared=? WHERE id=?", (1 if d["shared"] else 0, pid))
    if "descr" in d:
        con.execute("UPDATE playlists SET descr=? WHERE id=?", (str(d.get("descr") or "").strip()[:300] or None, pid))
    if "color" in d:
        c = str(d.get("color") or "").strip()
        con.execute("UPDATE playlists SET color=? WHERE id=?", (c if re.match(r"^#[0-9a-fA-F]{6}$", c) else None, pid))
    con.execute("UPDATE playlists SET updated=? WHERE id=?", (time.time(), pid))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.delete("/api/playlist/<int:pid>")
def api_playlist_del(pid):
    from .images import img_remove  # import diferido: images se carga despues
    u, con = current_user(), db()
    _pl_get(con, pid, u["id"], write=True)
    con.execute("DELETE FROM playlist_tracks WHERE playlist_id=?", (pid,))
    con.execute("DELETE FROM playlists WHERE id=?", (pid,))
    con.commit()
    con.close()
    img_remove("pl", pid)
    return jsonify({"ok": True})


@app.post("/api/playlist/<int:pid>/add")
def api_playlist_add(pid):
    u, d, con = current_user(), _json(), db()
    _pl_get(con, pid, u["id"], write=True)
    added = _pl_append(con, pid, _rels(con, d.get("tracks") or []))
    con.commit()
    con.close()
    return jsonify({"ok": True, "added": added})


@app.post("/api/playlist/<int:pid>/remove")
def api_playlist_remove(pid):
    u, d, con = current_user(), _json(), db()
    _pl_get(con, pid, u["id"], write=True)
    con.execute("DELETE FROM playlist_tracks WHERE playlist_id=? AND id=?", (pid, _int(d.get("row"))))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/playlist/<int:pid>/order")
def api_playlist_order(pid):
    u, d, con = current_user(), _json(), db()
    _pl_get(con, pid, u["id"], write=True)
    for pos, row in enumerate(_int(x) for x in (d.get("rows") or [])):
        con.execute("UPDATE playlist_tracks SET pos=? WHERE playlist_id=? AND id=?", (pos, pid, row))
    con.commit()
    con.close()
    return jsonify({"ok": True})
