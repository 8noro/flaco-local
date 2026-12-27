"""Traducciones de letras donadas."""
from __future__ import annotations

import json
import time
from pathlib import Path

from flask import abort, jsonify, request

from .config import LANGS, LYR_MAX_KB, LYR_MAX_PENDING, PTS_LRC, PTS_TTML, TOS_VERSION
from .db import db
from .meta import _lyr_dir, get_lyrics, lyr_credit, lyrics_check, lyrics_from_bytes
from .settings import don_invalidate
from .queries import TRACK_Q, get_track
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user, rl_add, rl_over
from .inbox import notify
from .donations import DonErr
from .lyrics_don import _lyr_row_json


# ---- traducciones de letras donadas (.lrc / .ttml con el mismo formato que las letras) ---------
def _tr_path(lid, fmt):
    return _lyr_dir() / ("tr_%d.%s" % (lid, fmt))


def tr_cleanup(lid):
    for e in ("lrc", "ttml"):
        try:
            _tr_path(lid, e).unlink()
        except OSError:
            pass


def _tr_row_json(r, admin=False):
    out = _lyr_row_json(r, admin)
    out["lang"] = r["lang"]
    out["lang_name"] = LANGS.get(r["lang"], r["lang"])
    return out


@app.get("/api/lyrics/<int:tid>/tr")
def api_lyrics_tr(tid):
    tr = get_track(tid)
    if not tr:
        abort(404)
    if tr["instr"]:
        return _nostore(jsonify({"items": []}))
    con = db()
    rows = con.execute("SELECT id,fmt,lang,user_id FROM lyrics_tr WHERE track_rel=? AND status='approved' ORDER BY reviewed DESC, id DESC", (tr["rel"],)).fetchall()
    items, seen = [], set()
    for r in rows:
        if r["lang"] in seen:
            continue
        seen.add(r["lang"])
        try:
            ly = lyrics_from_bytes(_tr_path(r["id"], r["fmt"]).read_bytes(), r["fmt"])
        except Exception:  # noqa
            continue
        lines = [{"t": x["t"], "text": x["text"]} for x in ly["lines"] if x.get("t") is not None and x["text"].strip()]
        if lines:
            items.append({"lang": r["lang"], "name": LANGS.get(r["lang"], r["lang"]), "lines": lines, "credit": lyr_credit(con, r["user_id"])})
    con.close()
    return _nostore(jsonify({"items": items}))


@app.post("/api/donate-translation/<int:tid>")
def api_donate_tr(tid):
    u = current_user()
    if u["donate_blocked"]:
        return _err("El administrador bloqueo tus donaciones", 403)
    if rl_over("trd:" + u["id"], 20, 3600):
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
    lang = str(request.form.get("lang") or "").strip().lower()
    if lang not in LANGS:
        return _err("Elegi el idioma de la traduccion")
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
        if con.execute("SELECT COUNT(*) FROM lyrics_tr WHERE user_id=? AND status='pending'", (u["id"],)).fetchone()[0] >= LYR_MAX_PENDING:
            return _err("Ya tenes %d traducciones pendientes: espera a que se revisen" % LYR_MAX_PENDING, 429)
        if con.execute("SELECT 1 FROM lyrics_tr WHERE user_id=? AND track_rel=? AND lang=? AND status IN ('pending','approved')", (u["id"], tr["rel"], lang)).fetchone():
            return _err("Ya donaste una traduccion a ese idioma para esta cancion (pendiente o aprobada)", 409)
        cur = con.execute("INSERT INTO lyrics_tr(user_id,user_name,track_id,track_rel,title,artist,album,lang,fmt,filename,size,status,check_json,"
                          "tos_version,tos_ts,created,seen) VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending',?,?,?,?,1)",
                          (u["id"], u["name"], tid, tr["rel"], tr["title"], tr["artist"], tr["album"], lang, fmt, name, len(raw), json.dumps(chk),
                           TOS_VERSION, time.time(), time.time()))
        lid = cur.lastrowid
        try:
            _lyr_dir().mkdir(exist_ok=True)
            _tr_path(lid, fmt).write_bytes(raw)
        except OSError as e:
            con.execute("DELETE FROM lyrics_tr WHERE id=?", (lid,))
            con.commit()
            return _err("No pude guardar el archivo: %s" % e, 500)
        con.commit()
    finally:
        con.close()
    rl_add("trd:" + u["id"])
    return jsonify({"ok": True, "id": lid, "lines": chk["timed"], "warnings": chk["warnings"]})


@app.post("/api/donate-translation/<int:lid>/cancel")
def api_tr_cancel(lid):
    u, con = current_user(), db()
    r = con.execute("SELECT id FROM lyrics_tr WHERE id=? AND user_id=? AND status='pending'", (lid, u["id"])).fetchone()
    if not r:
        con.close()
        return _err("No se puede cancelar esa traduccion", 404)
    con.execute("DELETE FROM lyrics_tr WHERE id=?", (lid,))
    con.commit()
    con.close()
    tr_cleanup(lid)
    return jsonify({"ok": True})


def approve_tr(lid, admin_id):
    con = db()
    try:
        d = con.execute("SELECT * FROM lyrics_tr WHERE id=?", (lid,)).fetchone()
        if not d:
            raise DonErr("No existe esa traduccion", 404)
        if d["status"] != "pending":
            raise DonErr("Esa traduccion no esta pendiente", 409)
        p = _tr_path(lid, d["fmt"])
        if not p.is_file():
            raise DonErr("Falta el archivo en el disco", 409)
        try:
            lyrics_check(p.read_bytes(), d["fmt"], 0)
        except ValueError as e:
            raise DonErr("El archivo ya no es valido: %s" % e, 409)
        if not con.execute("SELECT 1 FROM tracks WHERE rel=?", (d["track_rel"],)).fetchone():
            raise DonErr("La cancion ya no esta en la biblioteca (rechaza la traduccion)", 409)
        pts = PTS_TTML if d["fmt"] == "ttml" else PTS_LRC
        con.execute("UPDATE lyrics_tr SET status='approved', reviewed=?, reviewer=?, points=?, seen=0, reason=NULL WHERE id=?", (time.time(), admin_id, pts, lid))
        notify(d["user_id"], "approved", "Traducción aprobada: %s" % (d["title"] or "canción"), "+%d puntos" % pts, "#/donations", con=con)
        con.commit()
    finally:
        con.close()
    don_invalidate()
    return {"ok": True, "points": pts}


def close_tr(lid, admin_id, reason, revoke):
    con = db()
    try:
        d = con.execute("SELECT status,user_id,title FROM lyrics_tr WHERE id=?", (lid,)).fetchone()
        if not d:
            raise DonErr("No existe esa traduccion", 404)
        if d["status"] != ("approved" if revoke else "pending"):
            raise DonErr("Esa traduccion ya fue resuelta" if not revoke else "Esa traduccion no esta aprobada", 409)
        why = (reason or "").strip()[:300] or "Sin motivo indicado"
        con.execute("UPDATE lyrics_tr SET status=?, reason=?, reviewed=?, reviewer=?, seen=0 WHERE id=?",
                    ("revoked" if revoke else "rejected", why, time.time(), admin_id, lid))
        notify(d["user_id"], "rejected", "Traducción %s: %s" % ("retirada" if revoke else "rechazada", d["title"] or "canción"), "Motivo: " + why, "#/donations", con=con)
        con.commit()
    finally:
        con.close()
    tr_cleanup(lid)
    don_invalidate()
    return {"ok": True}


@app.get("/api/admin/translations")
def admin_translations():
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
    rows = con.execute("SELECT * FROM lyrics_tr" + (" WHERE " + " AND ".join(wh) if wh else "") + " ORDER BY created DESC LIMIT 300", args).fetchall()
    cnt = {r["status"]: r["n"] for r in con.execute("SELECT status, COUNT(*) AS n FROM lyrics_tr GROUP BY status")}
    con.close()
    return _nostore(jsonify({"items": [_tr_row_json(r, True) for r in rows], "counts": cnt}))


@app.get("/api/admin/translations/<int:lid>")
def admin_translation(lid):
    con = db()
    r = con.execute("SELECT * FROM lyrics_tr WHERE id=?", (lid,)).fetchone()
    if not r:
        con.close()
        abort(404)
    tr = con.execute(TRACK_Q + " WHERE t.rel=?", (r["track_rel"],)).fetchone()
    con.close()
    out = _tr_row_json(r, True)
    try:
        raw = _tr_path(lid, r["fmt"]).read_bytes()
        out["check"] = lyrics_check(raw, r["fmt"], (tr["dur"] if tr else 0) or 0)
        ly = lyrics_from_bytes(raw, r["fmt"])
        out["lines"] = [{"t": x["t"], "text": x["text"]} for x in ly["lines"][:2000]]
    except (OSError, ValueError) as e:
        out["error"] = "No se puede leer el archivo: %s" % e
    cur = get_lyrics(tr) if tr else None
    out["orig"] = [{"t": x["t"], "text": x["text"]} for x in cur["lines"][:2000]] if cur and cur["synced"] else []
    return _nostore(jsonify(out))


@app.post("/api/admin/translations/<int:lid>/approve")
def admin_tr_approve(lid):
    try:
        return jsonify(approve_tr(lid, current_user()["id"]))
    except DonErr as e:
        return _err(e.msg, e.code)


@app.post("/api/admin/translations/<int:lid>/reject")
def admin_tr_reject(lid):
    try:
        return jsonify(close_tr(lid, current_user()["id"], str(_json().get("reason") or ""), False))
    except DonErr as e:
        return _err(e.msg, e.code)


@app.post("/api/admin/translations/<int:lid>/revoke")
def admin_tr_revoke(lid):
    try:
        return jsonify(close_tr(lid, current_user()["id"], str(_json().get("reason") or ""), True))
    except DonErr as e:
        return _err(e.msg, e.code)
