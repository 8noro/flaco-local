"""Admin: creditos, usuarios, piezas de album, edicion de temas/albumes/artistas, jams."""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections import defaultdict
from pathlib import Path

from flask import jsonify, request

from .config import ADMINS, AUDIO_EXT, BETA_USERS, BONUS_MIN_TRACKS, CUST_USERS, MISSING_EXT, PTS_ALBUM, PTS_BASE, PTS_HIRES, log
from .db import _mdir, cache_dir, db
from .util import _links_clean, _wiki_clean, album_name_year, sort_key
from .meta import _dur_text, _upsert_missing
from .scanner import SCAN_LOCK, scan_library
from .settings import don_invalidate, don_state, is_admin
from .queries import TRACK_ORDER, TRACK_Q
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user, hash_pw, sess_cache_clear
from .twofa import _end_sessions, purge_user
from .inbox import notify, notify_role
from .jams import JAMS, JL, _set_user_jam
from .donations import APPROVE_LOCK, DonErr, reject_donation


# ---- creditos del admin: quedan como una donacion aprobada hecha por el propio usuario ----------
def credit_plan(con, uid, tids):
    """Lo que daria acreditar esas canciones a uid, en orden y sin escribir nada (mismas reglas que una donacion aprobada)."""
    rows, extra, had_bonus, seen = [], defaultdict(int), set(), set()
    for tid in tids:
        if tid in seen:
            continue
        seen.add(tid)
        tr = con.execute(TRACK_Q + " WHERE t.id=?", (tid,)).fetchone()
        if not tr:
            rows.append({"track_id": tid, "error": "La cancion ya no esta en la biblioteca"})
            continue
        base = {"track_id": tid, "title": tr["title"], "artist": tr["artist"], "album": tr["album"], "codec": tr["codec"]}
        taken = con.execute("SELECT user_name FROM donations WHERE status='approved' AND new_rel=? LIMIT 1", (tr["rel"],)).fetchone()
        if taken:
            rows.append(dict(base, error="Ya figura donada o acreditada a %s" % (taken["user_name"] or "otro usuario")))
            continue
        al = con.execute("SELECT path FROM albums WHERE id=?", (tr["album_id"],)).fetchone()
        ap = al["path"] if al else ""
        hires = 1 if ((tr["bits"] or 0) > 16 or (tr["sr"] or 0) > 48000) else 0
        pts, bonus = PTS_BASE + (PTS_HIRES if hires else 0), 0
        if ap and not ap.endswith("#singles"):
            n_tr = con.execute("SELECT COUNT(*) FROM tracks WHERE album_id=?", (tr["album_id"],)).fetchone()[0]
            mine = con.execute("SELECT COUNT(*) FROM donations WHERE user_id=? AND album_path=? AND status='approved' AND COALESCE(kind,'')<>'upgrade'", (uid, ap)).fetchone()[0] + extra[ap] + 1
            had = ap in had_bonus or con.execute("SELECT 1 FROM donations WHERE user_id=? AND album_path=? AND bonus>0", (uid, ap)).fetchone()
            if n_tr >= BONUS_MIN_TRACKS and mine * 2 > n_tr and not had:
                bonus = PTS_ALBUM
                had_bonus.add(ap)
        extra[ap] += 1
        rows.append(dict(base, pts=pts, bonus=bonus, hires=bool(hires), album_path=ap))
    return rows


def _credit_user(con, ref):
    ref = str(ref or "").strip()
    return con.execute("SELECT id,name FROM users WHERE id=? OR lower(name)=lower(?)", (ref, ref)).fetchone() if ref else None


def _int_in(v, default, hi=100000):
    try:
        return max(0, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


@app.get("/api/admin/credit/search")
def admin_credit_search():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"items": []})
    like = "%" + q + "%"
    con = db()
    rows = con.execute(TRACK_Q + " WHERE t.title LIKE ? OR a.name LIKE ? OR r.name LIKE ? ORDER BY r.name, a.name, t.disc, t.no LIMIT 80", (like, like, like)).fetchall()
    out = []
    for r in rows:
        dn = con.execute("SELECT user_name FROM donations WHERE status='approved' AND new_rel=? LIMIT 1", (r["rel"],)).fetchone()
        out.append({"id": r["id"], "title": r["title"], "artist": r["artist"], "album": r["album"], "album_id": r["album_id"], "codec": r["codec"],
                    "donor": (dn["user_name"] or "?") if dn else None})
    con.close()
    return _nostore(jsonify({"items": out}))


@app.get("/api/admin/credit/album/<int:alid>")
def admin_credit_album(alid):
    con = db()
    rows = con.execute(TRACK_Q + " WHERE t.album_id=?" + TRACK_ORDER, (alid,)).fetchall()
    out = []
    for r in rows:
        dn = con.execute("SELECT user_name FROM donations WHERE status='approved' AND new_rel=? LIMIT 1", (r["rel"],)).fetchone()
        out.append({"id": r["id"], "title": r["title"], "artist": r["artist"], "album": r["album"], "album_id": r["album_id"], "codec": r["codec"],
                    "donor": (dn["user_name"] or "?") if dn else None})
    con.close()
    return _nostore(jsonify({"items": out}))


@app.post("/api/admin/credit/preview")
def admin_credit_preview():
    d = _json()
    con = db()
    try:
        u = _credit_user(con, d.get("user_id"))
        if not u:
            return _err("No existe ese usuario", 404)
        tids = [int(x) for x in (d.get("track_ids") or []) if str(x).isdigit()][:300]
        return _nostore(jsonify({"user": {"id": u["id"], "name": u["name"]}, "items": credit_plan(con, u["id"], tids)}))
    finally:
        con.close()


@app.post("/api/admin/credit")
def admin_credit():
    d, me = _json(), current_user()
    items = [i for i in (d.get("items") or []) if isinstance(i, dict) and str(i.get("track_id", "")).isdigit()][:300]
    note = str(d.get("note") or "").strip()[:300]
    if not items:
        return _err("No hay canciones para acreditar")
    done, skipped, total = 0, [], 0
    with APPROVE_LOCK:
        con = db()
        try:
            u = _credit_user(con, d.get("user_id"))
            if not u:
                return _err("No existe ese usuario", 404)
            plan = {r["track_id"]: r for r in credit_plan(con, u["id"], [int(i["track_id"]) for i in items])}
            now = time.time()
            for it in items:
                tid = int(it["track_id"])
                p = plan.get(tid)
                if not p or p.get("error"):
                    skipped.append({"track_id": tid, "error": (p or {}).get("error") or "No se pudo acreditar"})
                    continue
                tr = con.execute("SELECT * FROM tracks WHERE id=?", (tid,)).fetchone()
                pts, bonus = _int_in(it.get("points"), p["pts"]), _int_in(it.get("bonus"), p["bonus"])
                con.execute("INSERT INTO donations(user_id,user_name,track_id,track_rel,title,artist,album,album_path,orig_codec,status,filename,size,dur,"
                            "created,reviewed,reviewer,points,bonus,hires,new_rel,seen,credit,note) "
                            "VALUES(?,?,?,?,?,?,?,?,?,'approved','',0,?,?,?,?,?,?,?,?,0,1,?)",
                            (u["id"], u["name"], tid, tr["rel"], p["title"], p["artist"], p["album"], p["album_path"], p["codec"], tr["dur"] or 0,
                             now, now, me["id"], pts + bonus, bonus, 1 if p["hires"] else 0, tr["rel"], note or None))
                done += 1
                total += pts + bonus
            if done:
                notify(u["id"], "credit", "Te acreditaron %d canción%s" % (done, "" if done == 1 else "es"), "+%d puntos de parte de un administrador." % total,
                       "#/donations", con=con)
            con.commit()
        finally:
            con.close()
    don_invalidate()
    log.info("Credito de %s a %s: %d canciones, +%d pts", me["id"], u["id"], done, total)
    return jsonify({"ok": True, "credited": done, "points": total, "skipped": skipped, "user": u["name"]})


@app.post("/api/admin/credit/<int:did>/revert")
def admin_credit_revert(did):
    con = db()
    r = con.execute("SELECT id FROM donations WHERE id=? AND credit=1 AND status='approved'", (did,)).fetchone()
    if not r:
        con.close()
        return _err("Ese credito no existe o ya no se puede revertir", 404)
    con.execute("DELETE FROM donations WHERE id=?", (did,))
    con.commit()
    con.close()
    don_invalidate()
    return jsonify({"ok": True})


@app.get("/api/admin/users")
def admin_users():
    q = (request.args.get("q") or "").strip()
    con = db()
    rows = con.execute(
        "SELECT u.id,u.name,u.created,u.banned,u.ban_reason,u.suspended_until,u.susp_reason,u.is_admin,u.donate_blocked,u.lb_mode,u.pts_adj,u.is_beta,u.is_cust,"
        "(SELECT COUNT(*) FROM secrets_found sf WHERE sf.user_id=u.id) AS secs,(SELECT COUNT(*) FROM likes l WHERE l.user_id=u.id) AS likes,(SELECT COUNT(*) FROM plays p WHERE p.user_id=u.id) AS plays,"
        "(SELECT COUNT(*) FROM donations d WHERE d.user_id=u.id) AS dons,(SELECT COUNT(*) FROM donations d WHERE d.user_id=u.id AND d.status='approved') AS dok,"
        "(SELECT MAX(seen) FROM sessions s WHERE s.user_id=u.id) AS last FROM users u WHERE (?='' OR u.id LIKE ? OR u.name LIKE ?) "
        "ORDER BY u.created DESC LIMIT 500", (q, "%" + q + "%", "%" + q + "%")).fetchall()
    con.close()
    pts = don_state()["pts"]
    now = time.time()
    return _nostore(jsonify([{"id": r["id"], "name": r["name"], "created": r["created"], "banned": bool(r["banned"]), "ban_reason": r["ban_reason"] or "",
                              "suspended": (r["suspended_until"] or 0) > now, "suspended_until": r["suspended_until"] or 0, "susp_reason": r["susp_reason"] or "",
                              "admin": r["id"] in ADMINS or bool(r["is_admin"]), "admin_env": r["id"] in ADMINS, "donate_blocked": bool(r["donate_blocked"]),
                              "beta": r["id"] in BETA_USERS or bool(r["is_beta"]) or r["id"] in ADMINS or bool(r["is_admin"]),
                              "beta_env": r["id"] in BETA_USERS, "cust": r["id"] in CUST_USERS or bool(r["is_cust"]), "cust_env": r["id"] in CUST_USERS,
                              "lb_mode": r["lb_mode"] or "public", "secrets": r["secs"], "likes": r["likes"], "plays": r["plays"], "donations": r["dons"], "approved": r["dok"],
                              "points": pts.get(r["id"], 0), "pts_adj": int(r["pts_adj"] or 0), "last": r["last"]} for r in rows]))


@app.post("/api/admin/user/<path:uid>")
def admin_user_action(uid):
    me, d = current_user(), _json()
    act = str(d.get("action") or "")
    con = db()
    t = con.execute("SELECT * FROM users WHERE id=?", (uid.strip().lower(),)).fetchone()
    if not t:
        con.close()
        return _err("No existe ese usuario", 404)
    protected = is_admin(t) and t["id"] != me["id"]
    if act in ("ban", "suspend", "delete", "reset_password", "block_donations", "reset_2fa") and protected:
        con.close()
        return _err("Es admin: primero quitale el rol de admin" if t["id"] not in ADMINS else "Ese admin viene de OS_ADMINS: no se toca desde el panel", 403)
    if act in ("ban", "suspend", "delete") and t["id"] == me["id"]:
        con.close()
        return _err("No puedes hacerte eso a vos mismo", 400)
    if act == "reset_2fa" and t["id"] == me["id"]:  # sin clave ni codigo: una sesion robada podria quitarse el 2FA; para eso esta «Desactivar» en Seguridad
        con.close()
        return _err("El 2FA propio se desactiva desde Seguridad (pide la clave y un código)", 400)
    reason = str(d.get("reason") or "").strip()[:200]
    out = {"ok": True}
    if act == "ban":
        con.execute("UPDATE users SET banned=1, ban_reason=? WHERE id=?", (reason, uid))
    elif act == "unban":
        con.execute("UPDATE users SET banned=0, ban_reason=NULL WHERE id=?", (uid,))
    elif act == "suspend":
        days = max(0.01, min(float(d.get("days") or 1), 3650))
        con.execute("UPDATE users SET suspended_until=?, susp_reason=? WHERE id=?", (time.time() + days * 86400, reason, uid))
    elif act == "unsuspend":
        con.execute("UPDATE users SET suspended_until=0, susp_reason=NULL WHERE id=?", (uid,))
    elif act == "reset_password":
        tmp = secrets.token_urlsafe(9)
        con.execute("UPDATE users SET pw=? WHERE id=?", (hash_pw(tmp), uid))
        out["password"] = tmp
    elif act == "reset_2fa":  # perdio el celular y los codigos de recuperacion: se quita el 2FA y se cierran sus sesiones (a un admin se le quita por CLI)
        con.execute("UPDATE users SET totp=NULL, totp_on=0, totp_step=0, rcodes=NULL WHERE id=?", (t["id"],))
        con.execute("DELETE FROM sessions WHERE user_id=?", (t["id"],))
        sess_cache_clear()
        log.warning("2FA de %s restablecido por %s", t["id"], me["id"])
    elif act in ("make_admin", "remove_admin"):
        if t["id"] in ADMINS:
            con.close()
            return _err("Ese admin viene de OS_ADMINS", 400)
        con.execute("UPDATE users SET is_admin=? WHERE id=?", (1 if act == "make_admin" else 0, uid))
        if bool(t["is_admin"]) != (act == "make_admin"):
            notify_role(con, uid, "admin", act == "make_admin")
    elif act in ("block_donations", "unblock_donations"):
        con.execute("UPDATE users SET donate_blocked=? WHERE id=?", (1 if act == "block_donations" else 0, uid))
    elif act in ("make_beta", "remove_beta"):
        if t["id"] in BETA_USERS:
            con.close()
            return _err("Ese betatester viene de OS_BETA_USERS", 400)
        con.execute("UPDATE users SET is_beta=? WHERE id=?", (1 if act == "make_beta" else 0, uid))
        if bool(t["is_beta"]) != (act == "make_beta"):
            notify_role(con, uid, "beta", act == "make_beta")
    elif act in ("make_cust", "remove_cust"):
        if t["id"] in CUST_USERS:
            con.close()
            return _err("Ese personalizador viene de OS_CUSTOMIZERS", 400)
        con.execute("UPDATE users SET is_cust=? WHERE id=?", (1 if act == "make_cust" else 0, uid))
        if bool(t["is_cust"]) != (act == "make_cust"):
            notify_role(con, uid, "cust", act == "make_cust")
    elif act == "adjust_points":
        mode = str(d.get("mode") or "delta").strip().lower()
        try:
            val = int(d.get("points"))
        except (TypeError, ValueError):
            con.close()
            return _err("points debe ser un entero")
        if mode not in ("delta", "set"):
            con.close()
            return _err("mode debe ser delta o set")
        if abs(val) > 1000000:
            con.close()
            return _err("Valor fuera de rango")
        try:
            cur_adj = int(t["pts_adj"] or 0)
        except (KeyError, IndexError):
            cur_adj = 0
        ds = don_state()
        total_now = int(ds["pts"].get(uid, 0))
        earned = total_now - cur_adj
        if mode == "delta":
            new_adj = cur_adj + val
        else:
            new_adj = val - earned
        con.execute("UPDATE users SET pts_adj=? WHERE id=?", (new_adj, uid))
        out["pts_adj"] = new_adj
        out["points"] = earned + new_adj
        out["earned"] = earned
        log.info("Admin %s ajusto puntos de %s: mode=%s val=%s -> total=%s (adj=%s)", me["id"], uid, mode, val, out["points"], new_adj)
    elif act == "clear_secrets":
        from .streaks import clear_secrets
        out["cleared"] = clear_secrets(con, uid)
        log.info("Admin %s limpio los secretos de %s (%s)", me["id"], uid, out["cleared"])
    elif act == "delete":
        con.close()
        purge_user(uid)
        return jsonify(out)
    else:
        con.close()
        return _err("Accion desconocida")
    con.commit()
    con.close()
    if act in ("ban", "suspend", "reset_password"):
        _end_sessions(uid=uid)
    don_invalidate()
    return jsonify(out)


@app.post("/api/admin/secrets/clear-all")
def admin_secrets_clear_all():
    """Limpia los secretos de TODAS las cuentas. Pide escribir LIMPIAR para no dispararlo por error."""
    me, d = current_user(), _json()
    if str(d.get("confirm") or "") != "LIMPIAR":
        return _err("Falta la confirmación", 400)
    from .streaks import clear_secrets_all
    con = db()
    try:
        users, n = clear_secrets_all(con)
        con.commit()
    finally:
        con.close()
    log.info("Admin %s limpio los secretos de todas las cuentas: %s cuentas, %s secretos", me["id"], users, n)
    return jsonify({"ok": True, "users": users, "secrets": n})


@app.post("/api/admin/album/<int:alid>/cover")
def admin_album_cover(alid):
    from .images import _read_image, img_v, save_image  # import diferido: images se carga despues
    con = db()
    ok = con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone()
    con.close()
    if not ok:
        return _err("Ese álbum no existe", 404)
    data, err = _read_image()
    if err:
        return err
    if not save_image("alc", alid, data, "square", 1000):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "v": img_v("alc", alid)})


@app.delete("/api/admin/album/<int:alid>/cover")
def admin_album_cover_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alc", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/back")
def admin_album_back(alid):
    # contraportada (la ve el visor 3D de portadas); la suben admins y personalizadores
    from .images import _read_image, img_v, save_image  # import diferido: images se carga despues
    con = db()
    ok = con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone()
    con.close()
    if not ok:
        return _err("Ese álbum no existe", 404)
    data, err = _read_image()
    if err:
        return err
    if not save_image("alb", alid, data, "fit", 1600):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "v": img_v("alb", alid)})


@app.delete("/api/admin/album/<int:alid>/back")
def admin_album_back_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alb", alid)
    return jsonify({"ok": True})


def _album_piece_put(kind, alid):
    # piezas del vinilo del visor 3D (galleta y funda interior): misma logica que la contraportada
    from .images import _read_image, img_v, save_image  # import diferido: images se carga despues
    con = db()
    ok = con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone()
    con.close()
    if not ok:
        return _err("Ese álbum no existe", 404)
    data, err = _read_image()
    if err:
        return err
    if not save_image(kind, alid, data, "square", 1000):
        return _err("No pude procesar esa imagen")
    if kind in ("alf", "alf2"):  # si se sube una funda, el album la tiene: se descarta la marca «sin funda»
        from .pendientes import clear_marks  # import diferido: pendientes se carga despues
        clear_marks("album", alid, ["nosleeve"])
    return jsonify({"ok": True, "v": img_v(kind, alid)})


@app.post("/api/admin/album/<int:alid>/disc")
def admin_album_disc(alid):
    # galleta del vinilo (imagen cuadrada: el visor la recorta en circulo); la suben admins y personalizadores
    return _album_piece_put("ald", alid)


@app.delete("/api/admin/album/<int:alid>/disc")
def admin_album_disc_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("ald", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/sleeve")
def admin_album_sleeve(alid):
    # funda interior de papel del vinilo; la suben admins y personalizadores
    return _album_piece_put("alf", alid)


@app.delete("/api/admin/album/<int:alid>/sleeve")
def admin_album_sleeve_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alf", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/center")
def admin_album_center(alid):
    # centro (etiqueta) del vinilo, lado A
    return _album_piece_put("alm", alid)


@app.delete("/api/admin/album/<int:alid>/center")
def admin_album_center_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alm", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/center2")
def admin_album_center2(alid):
    # centro (etiqueta) del vinilo, lado B
    return _album_piece_put("alm2", alid)


@app.delete("/api/admin/album/<int:alid>/center2")
def admin_album_center2_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alm2", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/sleeve2")
def admin_album_sleeve2(alid):
    # funda interior del vinilo, lado B
    return _album_piece_put("alf2", alid)


@app.delete("/api/admin/album/<int:alid>/sleeve2")
def admin_album_sleeve2_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alf2", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/cdart")
def admin_album_cdart(alid):
    # cara impresa del CD
    return _album_piece_put("alcd", alid)


@app.delete("/api/admin/album/<int:alid>/cdart")
def admin_album_cdart_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alcd", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/cdbook")
def admin_album_cdbook(alid):
    # interior del cuadernillo (adentro de la tapa del jewel case)
    return _album_piece_put("alcb", alid)


@app.delete("/api/admin/album/<int:alid>/cdbook")
def admin_album_cdbook_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alcb", alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/cdinlay")
def admin_album_cdinlay(alid):
    # lamina de la bandeja, debajo del CD
    return _album_piece_put("alci", alid)


@app.delete("/api/admin/album/<int:alid>/cdinlay")
def admin_album_cdinlay_del(alid):
    from .images import img_remove  # import diferido: images se carga despues
    img_remove("alci", alid)
    return jsonify({"ok": True})


def _name_ok(v, mx):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    return v if len(v) <= mx and not re.search(r"[\x00-\x1f<>]", v) else None


def _after_reset():
    threading.Thread(target=scan_library, daemon=True).start()


def _fname_safe(v, mx=120):
    v = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(v or "")).strip(" .")
    return v[:mx].strip(" .") or "sin titulo"


@app.post("/api/admin/album/<int:alid>/missing")
def admin_album_missing_add(alid):
    """Crea «NN - Titulo.missing» en la carpeta del album y lo anota como tema faltante (se puede donar)."""
    j = _json()
    title = _name_ok(j.get("title"), 200)
    if not title:
        return _err("Titulo invalido (obligatorio, maximo 200 caracteres, sin < >)")
    no = max(0, min(_int(j.get("no")), 999))
    disc = max(0, min(_int(j.get("disc")), 99))
    dur = _dur_text(j.get("dur"))
    con = db()
    al = con.execute("SELECT path FROM albums WHERE id=?", (alid,)).fetchone()
    con.close()
    if not al:
        return _err("Ese album no existe", 404)
    rp = al["path"][:-len("#singles")] if al["path"].endswith("#singles") else al["path"]
    try:
        d = (_mdir() / rp).resolve()
        d.relative_to(_mdir().resolve())
    except (OSError, ValueError):
        return _err("La carpeta del album no es valida", 400)
    if not d.is_dir():
        return _err("No encuentro la carpeta del album en el disco", 404)
    base = ("%02d - %s" % (no, _fname_safe(title))) if no else _fname_safe(title)
    f = d / (base + MISSING_EXT)
    if any((d / (base + e)).exists() for e in AUDIO_EXT):
        return _err("Ya hay un archivo de audio con ese nombre en el album", 409)
    body = "title: %s\n" % title + ("no: %d\n" % no if no else "") + ("disc: %d\n" % disc if disc > 1 else "") + ("dur: %d:%02d\n" % (dur // 60, dur % 60) if dur else "")
    try:
        with open(str(f), "x", encoding="utf-8") as fh:
            fh.write(body)
    except FileExistsError:
        return _err("Ya existe un tema faltante con ese nombre", 409)
    except OSError as e:
        return _err("No pude escribir en la biblioteca (permisos / montaje de solo lectura?): %s" % e, 500)
    tid = None
    if SCAN_LOCK.acquire(timeout=30):  # sin escaneo en curso: queda anotado ya; si no, lo toma el proximo escaneo
        try:
            con = db()
            n = con.execute("SELECT COALESCE(MAX(ord),0)+1 FROM tracks WHERE album_id=?", (alid,)).fetchone()[0]
            rel = _upsert_missing(con, alid, f, n, time.time())
            con.commit()
            tid = con.execute("SELECT id FROM tracks WHERE rel=?", (rel,)).fetchone()["id"]
            con.close()
        finally:
            SCAN_LOCK.release()
    log.info("Tema faltante agregado por %s: %s", (current_user() or {})["id"], f)
    return jsonify({"ok": True, "id": tid, "file": f.name, "pending_scan": tid is None})


@app.delete("/api/admin/track/<int:tid>/missing")
def admin_track_missing_del(tid):
    """Quita un tema de los faltantes: borra el .missing y rechaza las donaciones pendientes de ese tema."""
    u = current_user()
    con = db()
    tr = con.execute("SELECT id,rel,missing FROM tracks WHERE id=?", (tid,)).fetchone()
    if not tr or not tr["missing"]:
        con.close()
        return _err("Ese tema no esta marcado como faltante", 404)
    pend = [r["id"] for r in con.execute("SELECT id FROM donations WHERE track_rel=? AND status IN ('pending','processing')", (tr["rel"],))]
    con.close()
    for did in pend:
        try:
            reject_donation(did, u["id"], "El tema se quito de la lista de faltantes")
        except DonErr:
            pass
    try:
        (_mdir() / tr["rel"]).unlink()
    except FileNotFoundError:
        pass
    except OSError as e:
        return _err("No pude borrar el archivo .missing: %s" % e, 500)
    con = db()
    con.execute("DELETE FROM tracks WHERE id=? AND missing=1", (tid,))
    con.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")
    con.execute("DELETE FROM album_discs WHERE album_id NOT IN (SELECT id FROM albums)")
    try:
        con.execute("DELETE FROM album_formats WHERE album_id NOT IN (SELECT id FROM albums)")
    except Exception:
        pass
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/admin/track/<int:tid>")
def admin_track_edit(tid):
    j = _json()
    if "instr" in j:  # marcar / desmarcar «Sin letra» (instrumental). Persiste al reescanear (el upsert no toca la columna)
        v = 1 if j.get("instr") in (True, 1, "1", "true") else 0
        con = db()
        if not con.execute("SELECT 1 FROM tracks WHERE id=?", (tid,)).fetchone():
            con.close()
            return _err("Esa cancion no existe", 404)
        con.execute("UPDATE tracks SET instr=? WHERE id=?", (v, tid))
        con.commit()
        con.close()
        return jsonify({"ok": True, "instr": bool(v)})
    if "title" not in j:
        return _err("Falta el titulo")
    con = db()
    if not con.execute("SELECT 1 FROM tracks WHERE id=?", (tid,)).fetchone():
        con.close()
        return _err("Esa cancion no existe", 404)
    raw = str(j.get("title") or "").strip()
    if not raw:  # vacio = volver al titulo de los tags (se relee en el proximo escaneo)
        con.execute("UPDATE tracks SET tset=0,mtime=0 WHERE id=?", (tid,))
        con.commit()
        con.close()
        _after_reset()
        return jsonify({"ok": True, "reset": True})
    t = _name_ok(raw, 200)
    if not t:
        con.close()
        return _err("Titulo invalido (maximo 200 caracteres, sin < >)")
    con.execute("UPDATE tracks SET title=?,tset=1,rmk='' WHERE id=?", (t, tid))
    con.commit()
    con.close()
    return jsonify({"ok": True, "title": t})


@app.post("/api/admin/album/<int:alid>")
def admin_album_edit(alid):
    j = _json()
    sets, vals, out = [], [], {"ok": True}
    if "name" in j:
        raw = str(j.get("name") or "").strip()
        if raw:
            n = _name_ok(raw, 120)
            if not n:
                return _err("Nombre invalido (maximo 120 caracteres, sin < >)")
            sets += ["name=?", "nset=?"]
            vals += [n, 1]
        else:  # vacio = volver al nombre de la carpeta
            c0 = db()
            r0 = c0.execute("SELECT path FROM albums WHERE id=?", (alid,)).fetchone()
            c0.close()
            if not r0:
                return _err("Ese album no existe", 404)
            p0 = r0["path"]
            n = album_name_year("Sueltas" if p0.endswith("#singles") else Path(p0).name)[0]
            sets += ["name=?", "nset=?"]
            vals += [n, 0]
        out["name"] = n
    if "date" in j:
        date = str(j.get("date") or "").strip()
        if date and not re.match(r"^\d{4}(-\d{2}(-\d{2})?)?$", date):
            return _err("Fecha inválida: usá AAAA, AAAA-MM o AAAA-MM-DD")
        # con fecha manual el escaneo ya no la pisa; vacia = vuelve a leerla de los tags
        sets += ["date=?", "date_set=?"]
        vals += [date or None, 1 if date else 0]
        out["date"] = date
        # las listas muestran la columna year: se mantiene alineada con la fecha (si no, quedaba el año de la carpeta)
        if date:
            year = date[:4]
        else:  # vacia = vuelve al año del nombre de la carpeta
            c1 = db()
            r1 = c1.execute("SELECT path FROM albums WHERE id=?", (alid,)).fetchone()
            c1.close()
            year = None
            if r1:
                p1 = r1["path"]
                year = None if p1.endswith("#singles") else album_name_year(Path(p1).name)[1]
        sets.append("year=?")
        vals.append(year)
        out["year"] = year or ""
    if "descr" in j:
        d = str(j.get("descr") or "").strip()[:1500]
        sets.append("descr=?")
        vals.append(d or None)
        out["descr"] = d
    if "wiki" in j:
        w, e = _wiki_clean(j.get("wiki"))
        if e:
            return _err(e)
        sets.append("wiki=?")
        vals.append(w)
        out["wiki"] = w or ""
    if "section" in j:
        sc = re.sub(r"\s+", " ", str(j.get("section") or "")).strip()
        if len(sc) > 40 or "<" in sc or ">" in sc:
            return _err("El nombre de la sección puede tener hasta 40 caracteres y no puede llevar < ni >")
        sets.append("section=?")
        vals.append(sc or None)
        out["section"] = sc
    if "ingames" in j:  # album normal que ademas sale en Explorar > Juegos (games.py); no lo esconde ni lo saca de ningun lado
        g = bool(j.get("ingames"))
        sets.append("ingames=?")
        vals.append("1" if g else None)
        out["ingames"] = g
    if "links" in j:
        ls, e = _links_clean(j.get("links"))
        if e:
            return _err(e)
        sets.append("links=?")
        vals.append(json.dumps(ls, ensure_ascii=False) if ls else None)
        out["links"] = ls
    con = db()
    if not con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone():
        con.close()
        return _err("Ese álbum no existe", 404)
    if sets:
        con.execute("UPDATE albums SET " + ",".join(sets) + " WHERE id=?", vals + [alid])
        con.commit()
    con.close()
    from .pendientes import clear_marks  # import diferido: pendientes se carga despues
    clear_marks("album", alid, [f for f in ("name", "date", "wiki") if f in j] + (["nowiki"] if out.get("wiki") else []))  # lo editado a mano ya cuenta solo; si se vacia, vuelve a revisarse (y un enlace nuevo deja sin efecto «no tiene Wikipedia»)
    return jsonify(out)


@app.post("/api/admin/artist/<int:aid>")
def admin_artist_edit(aid):
    j = _json()
    sets, vals, out = [], [], {"ok": True}
    if "name" in j:
        c0 = db()
        r0 = c0.execute("SELECT name,fname FROM artists WHERE id=?", (aid,)).fetchone()
        if not r0:
            c0.close()
            return _err("Ese artista no existe", 404)
        raw = str(j.get("name") or "").strip()
        n = _name_ok(raw, 80) if raw else (r0["fname"] or r0["name"])  # vacio = nombre de la carpeta
        if not n:
            c0.close()
            return _err("Nombre invalido (maximo 80 caracteres, sin < >)")
        if c0.execute("SELECT 1 FROM artists WHERE name=? AND id<>?", (n, aid)).fetchone():
            c0.close()
            return _err("Ya existe otro artista con ese nombre")
        old = r0["name"]
        sets += ["name=?", "sort=?"]
        vals += [n, sort_key(n)]
        out["name"] = n
        if old != n:  # los artistas fijados en perfiles se guardan por nombre: se actualizan
            for u0 in c0.execute("SELECT id,profile FROM users WHERE profile LIKE ?", ("%" + json.dumps(old, ensure_ascii=False)[1:-1] + "%",)).fetchall():
                try:
                    p0 = json.loads(u0["profile"] or "{}")
                except ValueError:
                    continue
                fa = p0.get("fav_artists")
                if isinstance(fa, list) and old in fa:
                    p0["fav_artists"] = [n if x == old else x for x in fa]
                    c0.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(p0, ensure_ascii=False), u0["id"]))
            c0.commit()
        c0.close()
    if "bio" in j:
        bio = str(j.get("bio") or "").strip()[:1500]
        sets.append("bio=?")
        vals.append(bio or None)
        out["bio"] = bio
    if "wiki" in j:
        w, e = _wiki_clean(j.get("wiki"))
        if e:
            return _err(e)
        sets.append("wiki=?")
        vals.append(w)
        out["wiki"] = w or ""
    con = db()
    if not con.execute("SELECT 1 FROM artists WHERE id=?", (aid,)).fetchone():
        con.close()
        return _err("Ese artista no existe", 404)
    if sets:
        con.execute("UPDATE artists SET " + ",".join(sets) + " WHERE id=?", vals + [aid])
        con.commit()
    con.close()
    return jsonify(out)


@app.post("/api/admin/rescan")
def admin_rescan():
    threading.Thread(target=scan_library, daemon=True).start()
    return jsonify({"ok": True})


@app.post("/api/admin/clear_cache")
def admin_clear_cache():
    n = freed = 0
    for p in (cache_dir() / "r").rglob("*"):
        if p.is_file() and p.suffix != ".part":
            try:
                sz = p.stat().st_size
                p.unlink()
                n += 1
                freed += sz
            except OSError:
                pass
    return jsonify({"ok": True, "files": n, "bytes": freed})


@app.get("/api/admin/jams")
def admin_jams():
    with JL:
        out = [{"code": j["code"], "host": j["host"], "members": [v["name"] for v in j["members"].values()], "queue": len(j["queue"]),
                "playing": j["playing"], "idle": int(time.time() - j["last"])} for j in JAMS.values()]
    return _nostore(jsonify(out))


@app.post("/api/admin/jam/<code>/close")
def admin_jam_close(code):
    with JL:
        j = JAMS.pop(code.upper(), None)
        members = list(j["members"]) if j else []
    for m in members:
        _set_user_jam(m, None)
    return jsonify({"ok": bool(j)})
