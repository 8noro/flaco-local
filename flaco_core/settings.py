"""Ajustes del sitio, roles (admin/beta/personalizador) y estado de las donaciones de FLAC."""
from __future__ import annotations

import sqlite3
import threading
import time
from collections import defaultdict

from flask import g, has_request_context

from .config import ADMINS, ADMIN_2FA, BETA_USERS, CUST_USERS, FLAC_AUDIT_VER, UG
from .db import _adm_active, db


# ----------------------------------------------------------------------------
# Ajustes del sitio, admins y estado de las donaciones de FLAC
# ----------------------------------------------------------------------------
_SET = {"ts": 0.0, "d": {}}


def settings_all():
    now = time.time()
    if now - _SET["ts"] < 3:
        return _SET["d"]
    try:
        con = db()
        d = {r["k"]: r["v"] for r in con.execute("SELECT k,v FROM settings")}
        con.close()
    except sqlite3.Error:
        return _SET["d"]
    _SET.update(ts=now, d=d)
    return d


def set_setting(k, v):
    con = db()
    if v is None:
        con.execute("DELETE FROM settings WHERE k=?", (k,))
    else:
        con.execute("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
    con.commit()
    con.close()
    _SET["ts"] = 0.0


def is_admin_raw(u):
    """Tiene el rol de admin (OS_ADMINS o users.is_admin), sin mirar la verificacion en dos pasos."""
    return bool(u) and (u["id"] in ADMINS or bool(u["is_admin"]))


def _tfa_state(u):
    """Estado de la verificacion en dos pasos de ESTA sesion para esta cuenta: 'ok', 'login' (la cuenta tiene 2FA y la sesion no la paso:
    p. ej. se abrio por otro camino) o 'setup' (OS_ADMIN_2FA=on y todavia no la activo). Solo aplica a la sesion con cookie de la misma cuenta
    (las API keys no abren el panel; fuera de un pedido, como al avisar a los admins, no hay sesion que mirar)."""
    if not has_request_context():
        return "ok"
    me = getattr(g, "_user", None)
    if not getattr(g, "_stok", None) or me is None or me["id"] != u["id"]:
        return "ok"
    if me["totp_on"]:
        return "ok" if getattr(g, "_stfa", False) else "login"
    return "setup" if ADMIN_2FA == "on" else "ok"


def is_admin(u):
    """Admin de verdad: el rol y, si la cuenta tiene 2FA (o OS_ADMIN_2FA=on la exige), que esta sesion la haya pasado."""
    return is_admin_raw(u) and _tfa_state(u) == "ok"


def is_cust(u):
    """Admin, OS_CUSTOMIZERS o users.is_cust: puede personalizar artistas y albumes (los admins siempre)."""
    if not u:
        return False
    if is_admin(u) or u["id"] in CUST_USERS:
        return True
    try:
        return bool(u["is_cust"])
    except (KeyError, IndexError):
        return False


def is_beta(u):
    """Admin, OS_BETA_USERS o users.is_beta. En el proceso live no se usa para bloquear."""
    if not u:
        return False
    if UG:
        return True  # _FLACo!: cualquier cuenta valida entra
    if is_admin(u) or u["id"] in BETA_USERS:
        return True
    try:
        return bool(u["is_beta"])
    except (KeyError, IndexError):
        return False


_DON = {"ts": 0.0, "map": {}, "board": [], "pts": {}, "cnt": {}, "lcnt": {}, "tcnt": {}, "rank": {}}
_DON_L = threading.Lock()


def don_invalidate():
    _DON["ts"] = 0.0


def don_state():
    """Puntos, ranking visible y quien dono cada archivo (cache de 30 s, se invalida al aprobar / cambiar privacidad)."""
    now = time.time()
    if now - _DON["ts"] < 30:
        return _DON
    with _DON_L:
        if time.time() - _DON["ts"] < 30:
            return _DON
        con = db()
        try:
            users = {r["id"]: r for r in con.execute("SELECT id,name,lb_mode,banned,is_admin,pts_adj FROM users")}
            rows = con.execute("SELECT user_id,new_rel,points,reviewed FROM donations WHERE status='approved' ORDER BY reviewed").fetchall()
            lrows = con.execute("SELECT user_id,points,reviewed FROM lyrics_don WHERE status='approved'").fetchall()
            trows = con.execute("SELECT user_id,points,reviewed FROM lyrics_tr WHERE status='approved'").fetchall()
            try:
                vrows = con.execute("SELECT user_id,points,ts FROM videoclip_don WHERE status='approved' AND points>0").fetchall()
            except sqlite3.OperationalError:  # la tabla la crea videoclips.py
                vrows = []
        finally:
            con.close()
        pts, cnt, first = defaultdict(int), defaultdict(int), {}
        for r in rows:
            u = users.get(r["user_id"])
            if not u or u["banned"]:
                continue
            pts[r["user_id"]] += r["points"] or 0
            cnt[r["user_id"]] += 1
            first.setdefault(r["user_id"], r["reviewed"] or 0)
        lcnt = defaultdict(int)
        for r in lrows:  # letras aprobadas: suman puntos pero no cuentan como FLACs
            u = users.get(r["user_id"])
            if not u or u["banned"]:
                continue
            pts[r["user_id"]] += r["points"] or 0
            lcnt[r["user_id"]] += 1
            first[r["user_id"]] = min(first.get(r["user_id"], 9e18), r["reviewed"] or 0)
        tcnt = defaultdict(int)
        for r in trows:  # traducciones aprobadas: suman puntos
            u = users.get(r["user_id"])
            if not u or u["banned"]:
                continue
            pts[r["user_id"]] += r["points"] or 0
            tcnt[r["user_id"]] += 1
            first[r["user_id"]] = min(first.get(r["user_id"], 9e18), r["reviewed"] or 0)
        for r in vrows:  # videoclips aprobados: suman puntos
            u = users.get(r["user_id"])
            if not u or u["banned"]:
                continue
            pts[r["user_id"]] += r["points"]
            first[r["user_id"]] = min(first.get(r["user_id"], 9e18), r["ts"] or 0)
        for uid, u in users.items():  # ajuste manual del admin
            if u["banned"]:
                continue
            adj = int(u["pts_adj"] or 0)
            if adj:
                pts[uid] += adj
                first.setdefault(uid, 0)
        order = sorted(pts, key=lambda x: (-pts[x], first[x], x))
        board, rank_of = [], {}
        for pos, uid in enumerate(order, 1):  # anonimo: solo aparece (como "Anonimo") si esta entre los 10 primeros
            mode = users[uid]["lb_mode"] or "public"
            if mode == "public":
                board.append({"id": uid, "name": users[uid]["name"], "points": pts[uid], "n": cnt[uid], "l": lcnt[uid], "t": tcnt[uid], "anon": False,
                              "admin": uid in ADMINS or bool(users[uid]["is_admin"])})
            elif mode == "anonymous" and pos <= 10:
                board.append({"id": uid, "name": None, "points": pts[uid], "n": cnt[uid], "l": lcnt[uid], "t": tcnt[uid], "anon": True})
        for i, e in enumerate(board, 1):
            e["rank"] = i
            if not e["anon"]:
                rank_of[e["id"]] = i
        mp = {}
        for r in rows:  # ordenadas por fecha: la ultima gana
            u = users.get(r["user_id"])
            if not u:
                mp[r["new_rel"]] = {"by": None, "anon": False, "deleted": True, "ts": r["reviewed"], "rank": None}
            else:
                anon = (u["lb_mode"] or "public") != "public"
                mp[r["new_rel"]] = {"by": None if anon else u["name"], "anon": anon, "deleted": False, "ts": r["reviewed"],
                                    "rank": None if anon else rank_of.get(r["user_id"])}
        _DON.update(ts=time.time(), map=mp, board=board, pts=dict(pts), cnt=dict(cnt), lcnt=dict(lcnt), tcnt=dict(tcnt), rank=rank_of)
    return _DON


def don_info(rel):
    return don_state()["map"].get(rel)


# ---- mejora de FLACs falsos (fakeflac.py) ------------------------------------------------------------------------
# Un FLAC se puede «mejorar» con una donacion cuando el admin lo marco como falso o cuando la auditoria lo juzgo «sospechoso» (y el admin no lo
# marco como bueno). Una auditoria vieja (el archivo cambio o cambio la version del analisis) no cuenta.
_UPG_SQL = ("SELECT t.rel FROM tracks t LEFT JOIN flac_audit f ON f.rel=t.rel AND f.ver=? AND f.mtime IS t.mtime LEFT JOIN flac_mark m ON m.rel=t.rel "
            "WHERE t.missing=0 AND t.codec='FLAC' AND (m.mark='fake' OR (m.mark IS NULL AND f.verdict='sospechoso'))")
_UPG = {"ts": 0.0, "s": frozenset()}


def upg_on():
    return not UG and settings_all().get("upg_on", "1") != "0"


def upg_invalidate():
    _UPG["ts"] = 0.0
    _TOP["ts"] = 0.0


def upg_rels():
    """Archivos (rel) de la biblioteca publica que se pueden mejorar donando un FLAC bueno (cache de 15 s). Vacio si el admin apago las mejoras."""
    if not upg_on() or _adm_active():
        return frozenset()
    now = time.time()
    if now - _UPG["ts"] < 15:
        return _UPG["s"]
    try:
        con = db()
        try:
            s = frozenset(r[0] for r in con.execute(_UPG_SQL, (FLAC_AUDIT_VER,)))
        finally:
            con.close()
    except sqlite3.Error:
        return _UPG["s"]
    _UPG.update(ts=now, s=s)
    return s


def upg_ok(rel):
    """Lo mismo para un solo archivo, sin cache (lo usa la donacion para no aceptar algo que dejo de ser mejorable)."""
    if not upg_on():
        return False
    con = db()
    try:
        return con.execute(_UPG_SQL + " AND t.rel=?", (FLAC_AUDIT_VER, rel)).fetchone() is not None
    finally:
        con.close()


# ---- mejora de CUALQUIER FLAC (3.5) -------------------------------------------------------------------------------
# Ademas de los FLAC falsos, cualquiera puede donar una version MEJOR de un FLAC bueno: de calidad CD (16 bit / <= 48 kHz) a hi-res VERDADERO. «Verdadero» = lo midio
# el analisis (bits que de verdad se usan, contenido real por encima de 22 kHz), no lo que dice el encabezado del archivo. Un FLAC que ya es hi-res verdadero
# (veredicto «ok» con >16 bits reales o >48 kHz) no tiene mejora posible: es el «techo» (top). Lo demas (sin auditar, dudoso, CD) se puede intentar y el servidor
# decide al verificar la donacion (fakeflac.tier_of / donations.quality_gate).
_TOP_SQL = ("SELECT t.rel FROM tracks t JOIN flac_audit f ON f.rel=t.rel AND f.ver=? AND f.mtime IS t.mtime LEFT JOIN flac_mark m ON m.rel=t.rel "
            "WHERE t.missing=0 AND t.codec='FLAC' AND m.mark IS NOT 'fake' AND (t.sr>48000 OR t.bits>16) AND "
            "((m.mark='ok') OR (f.verdict='ok' AND (t.bits<=16 OR f.eff_bits>16)))")
_TOP = {"ts": 0.0, "s": frozenset()}


def upg_all_on():
    return upg_on() and settings_all().get("upg_all", "1") != "0"


def upg_top_rels():
    """FLAC que ya son hi-res verdadero segun la auditoria (o segun el admin): no hay una version mejor para donar. Cache de 15 s (upg_invalidate lo refresca)."""
    if not upg_on() or _adm_active():
        return frozenset()
    now = time.time()
    if now - _TOP["ts"] < 15:
        return _TOP["s"]
    try:
        con = db()
        try:
            s = frozenset(r[0] for r in con.execute(_TOP_SQL, (FLAC_AUDIT_VER,)))
        finally:
            con.close()
    except sqlite3.Error:
        return _TOP["s"]
    _TOP.update(ts=now, s=s)
    return s


def upg_allowed(rel):
    """(ok, motivo) para donar sobre un FLAC de la biblioteca. Chequeo barato (no mide audio): la verificacion de verdad la hace la donacion al procesarse."""
    if not upg_on():
        return False, "El administrador apagó las mejoras de FLAC"
    if rel in upg_top_rels():
        return False, "Ese tema ya es hi-res verdadero según el análisis: no hay una versión mejor que donar"
    if upg_ok(rel) or upg_all_on():
        return True, ""
    return False, "Esa canción ya es FLAC: solo se pueden mejorar los que parecen falsos"
