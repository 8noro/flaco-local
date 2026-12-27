"""Letras donadas (.lrc / .ttml)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from flask import abort, jsonify, request

from .config import LYR_MAX_KB, LYR_MAX_PENDING, PTS_LRC, PTS_TTML, TOS_VERSION, log
from .db import _mdir, db
from .meta import _lyr_dir, get_lyrics, has_lyrics, lyr_cleanup, lyrics_check, lyrics_from_bytes
from .settings import don_invalidate
from .queries import TRACK_Q, get_track, src_ext
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user, rl_add, rl_over
from .inbox import notify
from .donations import DonErr


# ---- letras donadas (.lrc / .ttml) --------------------------------------------------------
def _lyr_row_json(r, admin=False):
    out = {"id": r["id"], "status": r["status"], "reason": r["reason"] or "", "title": r["title"], "artist": r["artist"], "album": r["album"],
           "fmt": r["fmt"], "filename": r["filename"], "created": r["created"], "reviewed": r["reviewed"], "points": r["points"] or 0,
           "seen": bool(r["seen"])}
    if admin:
        out.update(user_id=r["user_id"], user_name=r["user_name"], track_id=r["track_id"], size=r["size"], reviewer=r["reviewer"],
                   tos_version=r["tos_version"], tos_ts=r["tos_ts"], check=json.loads(r["check_json"] or "{}"))
    return out


@app.post("/api/donate-lyrics/<int:tid>")
def api_donate_lyrics(tid):
    u = current_user()
    if u["donate_blocked"]:
        return _err("El administrador bloqueo tus donaciones", 403)
    if rl_over("lyd:" + u["id"], 20, 3600):
        return _err("Demasiados envios seguidos, proba mas tarde", 429)
    tr = get_track(tid)
    if not tr:
        return _err("Esa cancion ya no esta en la biblioteca", 404)
    if tr["instr"]:
        return _err("Esta cancion esta marcada como «Sin letra» (instrumental): no se pueden donar letras ni traducciones", 409)
    f = request.files.get("file")
    if not f:
        return _err("Falta el archivo")
    if request.form.get("tos") != "1" or request.form.get("tos_version") != TOS_VERSION:
        return _err("Tenes que aceptar los terminos y condiciones vigentes (recarga la pagina si cambiaron)")
    name = Path(f.filename or "").name[:200]
    ext = Path(name).suffix.lower()
    if ext not in (".lrc", ".ttml"):
        return _err("Solo se aceptan archivos .lrc o .ttml")
    fmt = ext[1:]
    raw = f.read(LYR_MAX_KB * 1024 + 1)
    if len(raw) > LYR_MAX_KB * 1024:
        return _err("El archivo supera el maximo de %d KB" % LYR_MAX_KB, 413)
    try:
        chk = lyrics_check(raw, fmt, tr["dur"] or 0)
    except ValueError as e:
        return _err(str(e))
    con = db()
    try:
        if con.execute("SELECT COUNT(*) FROM lyrics_don WHERE user_id=? AND status='pending'", (u["id"],)).fetchone()[0] >= LYR_MAX_PENDING:
            return _err("Ya tenes %d letras pendientes: espera a que se revisen" % LYR_MAX_PENDING, 429)
        if con.execute("SELECT 1 FROM lyrics_don WHERE user_id=? AND track_rel=? AND status IN ('pending','approved')", (u["id"], tr["rel"])).fetchone():
            return _err("Ya donaste una letra para esta cancion (pendiente o aprobada)", 409)
        cur = con.execute("INSERT INTO lyrics_don(user_id,user_name,track_id,track_rel,title,artist,album,fmt,filename,size,status,check_json,"
                          "tos_version,tos_ts,created,seen) VALUES(?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,1)",
                          (u["id"], u["name"], tid, tr["rel"], tr["title"], tr["artist"], tr["album"], fmt, name, len(raw), json.dumps(chk),
                           TOS_VERSION, time.time(), time.time()))
        lid = cur.lastrowid
        try:
            _lyr_dir().mkdir(exist_ok=True)
            (_lyr_dir() / ("%d.%s" % (lid, fmt))).write_bytes(raw)
        except OSError as e:
            con.execute("DELETE FROM lyrics_don WHERE id=?", (lid,))
            con.commit()
            return _err("No pude guardar el archivo: %s" % e, 500)
        con.commit()
    finally:
        con.close()
    rl_add("lyd:" + u["id"])
    return jsonify({"ok": True, "id": lid, "lines": chk["timed"], "words": chk["words"], "warnings": chk["warnings"]})


@app.post("/api/donate-lyrics/<int:lid>/cancel")
def api_lyrics_cancel(lid):
    u, con = current_user(), db()
    r = con.execute("SELECT id FROM lyrics_don WHERE id=? AND user_id=? AND status='pending'", (lid, u["id"])).fetchone()
    if not r:
        con.close()
        return _err("No se puede cancelar esa letra", 404)
    con.execute("DELETE FROM lyrics_don WHERE id=?", (lid,))
    con.commit()
    con.close()
    lyr_cleanup(lid)
    return jsonify({"ok": True})


def approve_lyrics(lid, admin_id):
    con = db()
    try:
        d = con.execute("SELECT * FROM lyrics_don WHERE id=?", (lid,)).fetchone()
        if not d:
            raise DonErr("No existe esa letra", 404)
        if d["status"] != "pending":
            raise DonErr("Esa letra no esta pendiente", 409)
        p = _lyr_dir() / ("%d.%s" % (lid, d["fmt"]))
        if not p.is_file():
            raise DonErr("Falta el archivo de la letra en el disco", 409)
        try:
            lyrics_check(p.read_bytes(), d["fmt"], 0)
        except ValueError as e:
            raise DonErr("El archivo ya no es valido: %s" % e, 409)
        if not con.execute("SELECT 1 FROM tracks WHERE rel=?", (d["track_rel"],)).fetchone():
            raise DonErr("La cancion ya no esta en la biblioteca (rechaza la letra)", 409)
        pts = PTS_TTML if d["fmt"] == "ttml" else PTS_LRC
        con.execute("UPDATE lyrics_don SET status='approved', reviewed=?, reviewer=?, points=?, seen=0, reason=NULL WHERE id=?",
                    (time.time(), admin_id, pts, lid))
        con.execute("UPDATE tracks SET lyr=1 WHERE rel=?", (d["track_rel"],))
        notify(d["user_id"], "approved", "Letra aprobada: %s" % (d["title"] or "canción"), "+%d puntos" % pts, "#/donations", con=con)
        con.commit()
    finally:
        con.close()
    don_invalidate()
    log.info("Letra %s aprobada por %s: %s (+%d pts)", lid, admin_id, d["track_rel"], pts)
    return {"ok": True, "points": pts}


def _lyr_flag(con, rel):
    """Despues de revocar una letra: recalcula si la cancion sigue teniendo letra."""
    if not con.execute("SELECT 1 FROM lyrics_don WHERE track_rel=? AND status='approved' LIMIT 1", (rel,)).fetchone():
        con.execute("UPDATE tracks SET lyr=? WHERE rel=?", (has_lyrics(_mdir() / rel), rel))


def close_lyrics(lid, admin_id, reason, revoke):
    con = db()
    try:
        d = con.execute("SELECT status,track_rel,user_id,title FROM lyrics_don WHERE id=?", (lid,)).fetchone()
        if not d:
            raise DonErr("No existe esa letra", 404)
        if d["status"] != ("approved" if revoke else "pending"):
            raise DonErr("Esa letra ya fue resuelta" if not revoke else "Esa letra no esta aprobada", 409)
        why = (reason or "").strip()[:300] or "Sin motivo indicado"
        con.execute("UPDATE lyrics_don SET status=?, reason=?, reviewed=?, reviewer=?, seen=0 WHERE id=?",
                    ("revoked" if revoke else "rejected", why, time.time(), admin_id, lid))
        notify(d["user_id"], "rejected", "Letra %s: %s" % ("retirada" if revoke else "rechazada", d["title"] or "canción"), "Motivo: " + why, "#/donations", con=con)
        if revoke:
            _lyr_flag(con, d["track_rel"])
        con.commit()
    finally:
        con.close()
    lyr_cleanup(lid)
    don_invalidate()
    return {"ok": True}


@app.get("/api/admin/lyrics")
def admin_lyrics():
    st = request.args.get("status") or "pending"
    q = (request.args.get("q") or "").strip()
    wh, args = [], []
    if st != "all":
        wh.append("status=?")
        args.append(st)
    if q:
        wh.append("(title LIKE ? OR artist LIKE ? OR album LIKE ? OR user_id LIKE ? OR user_name LIKE ?)")
        args += ["%" + q + "%"] * 5
    con = db()
    rows = con.execute("SELECT * FROM lyrics_don" + (" WHERE " + " AND ".join(wh) if wh else "") + " ORDER BY created DESC LIMIT 300", args).fetchall()
    cnt = {r["status"]: r["n"] for r in con.execute("SELECT status, COUNT(*) AS n FROM lyrics_don GROUP BY status")}
    con.close()
    return _nostore(jsonify({"items": [_lyr_row_json(r, True) for r in rows], "counts": cnt}))


@app.get("/api/admin/lyrics/<int:lid>")
def admin_lyric(lid):
    con = db()
    r = con.execute("SELECT * FROM lyrics_don WHERE id=?", (lid,)).fetchone()
    if not r:
        con.close()
        abort(404)
    tr = con.execute(TRACK_Q + " WHERE t.rel=?", (r["track_rel"],)).fetchone()
    if not tr and r["track_id"]:
        tr = con.execute(TRACK_Q + " WHERE t.id=?", (r["track_id"],)).fetchone()
    con.close()
    out = _lyr_row_json(r, True)
    out["dur"] = tr["dur"] if tr else None
    out["audio"] = "/s/%d/source.%s" % (tr["id"], src_ext(tr)) if tr else None
    p = _lyr_dir() / ("%d.%s" % (lid, r["fmt"]))
    try:
        raw = p.read_bytes()
        out["check"] = lyrics_check(raw, r["fmt"], (tr["dur"] if tr else 0) or 0)
        ly = lyrics_from_bytes(raw, r["fmt"])
        out["lyrics"] = {"synced": ly["synced"], "lines": ly["lines"][:2000]}
    except (OSError, ValueError) as e:
        out["error"] = "No se puede leer el archivo: %s" % e
    cur = get_lyrics(tr) if tr else None
    out["current"] = {"n": len(cur["lines"]), "synced": cur["synced"], "donated": bool(cur.get("credit"))} if cur and cur["lines"] else None
    return _nostore(jsonify(out))


@app.post("/api/admin/lyrics/<int:lid>/approve")
def admin_lyric_approve(lid):
    try:
        return jsonify(approve_lyrics(lid, current_user()["id"]))
    except DonErr as e:
        return _err(e.msg, e.code)


@app.post("/api/admin/lyrics/<int:lid>/reject")
def admin_lyric_reject(lid):
    try:
        return jsonify(close_lyrics(lid, current_user()["id"], str(_json().get("reason") or ""), False))
    except DonErr as e:
        return _err(e.msg, e.code)


@app.post("/api/admin/lyrics/<int:lid>/revoke")
def admin_lyric_revoke(lid):
    try:
        return jsonify(close_lyrics(lid, current_user()["id"], str(_json().get("reason") or ""), True))
    except DonErr as e:
        return _err(e.msg, e.code)
