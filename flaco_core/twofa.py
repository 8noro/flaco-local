"""Verificacion en dos pasos (TOTP, RFC 6238)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import struct
import time
from urllib.parse import quote

from flask import g, jsonify, request

from .config import ADMIN_2FA, BRAND, SID_COOKIE, log
from .db import db
from .meta import lyr_cleanup
from .settings import don_invalidate, is_admin_raw
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, _pw_problem, check_pw, client_ip, current_user, hash_pw, rl_add, rl_over, sess_cache_clear


# ---- verificacion en dos pasos (TOTP, RFC 6238: 6 digitos, 30 s, SHA-1; compatible con Google Authenticator, Aegis, 1Password...) ----
_RC_ALPHA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _totp(secret, step, digits=6):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digits)).zfill(digits)


def _totp_match(secret, last_step, code, now=None):
    """Paso de 30 s al que corresponde el codigo (con +-1 paso de reloj) o None. Un paso ya usado no vuelve a valer (anti-replay)."""
    cur = int((time.time() if now is None else now) // 30)
    hit = None
    for st in (cur - 1, cur, cur + 1):
        if st > last_step and hmac.compare_digest(_totp(secret, st), code):
            hit = st
    return hit


def _rc_norm(c):
    return re.sub(r"[^A-Z0-9]", "", str(c).upper())


def _rc_hash(c):
    return hashlib.sha256(_rc_norm(c).encode()).hexdigest()


def _rc_new():
    codes = ["".join(secrets.choice(_RC_ALPHA) for _ in range(8)) for _ in range(8)]
    return ["%s-%s" % (c[:4], c[4:]) for c in codes]


def _tfa_verify(uid, code, pending=False):
    """'totp' | 'recovery' | None. pending=True valida contra el secreto recien generado (todavia sin activar). Un codigo TOTP no se acepta
    dos veces y uno de recuperacion se gasta (los dos con UPDATE condicional: dos pedidos a la vez no lo usan los dos)."""
    code = str(code or "").strip()
    con = db()
    try:
        r = con.execute("SELECT totp,totp_on,totp_step,rcodes FROM users WHERE id=?", (uid,)).fetchone()
        if not r or not r["totp"] or bool(r["totp_on"]) == pending:
            return None
        digits = re.sub(r"[\s-]", "", code)
        if re.fullmatch(r"\d{6}", digits):
            st = _totp_match(r["totp"], r["totp_step"] or 0, digits)
            if st is None:
                return None
            cur = con.execute("UPDATE users SET totp_step=? WHERE id=? AND COALESCE(totp_step,0)<?", (st, uid, st))
            con.commit()
            return "totp" if cur.rowcount == 1 else None
        if pending or not re.fullmatch(r"[A-Z0-9]{8}", _rc_norm(code)):
            return None
        lst = json.loads(r["rcodes"] or "[]")
        h = _rc_hash(code)
        if h not in lst:
            return None
        cur = con.execute("UPDATE users SET rcodes=? WHERE id=? AND rcodes=?", (json.dumps([x for x in lst if x != h]), uid, r["rcodes"]))
        con.commit()
        return "recovery" if cur.rowcount == 1 else None
    finally:
        con.close()


def _tfa_user():
    """(usuario, error): hace falta una sesion con cookie (no una API key) y la clave, con el mismo tope de intentos que cambiar la clave."""
    u, d = current_user(), _json()
    if not u or not getattr(g, "_stok", None):
        return None, _err("Entra con tu cuenta", 401)
    return (u, d), None


@app.get("/api/auth/2fa")
def tfa_status():
    u = current_user()
    if not u or not getattr(g, "_stok", None):
        return _err("Entra con tu cuenta", 401)
    n = len(json.loads(u["rcodes"] or "[]")) if u["totp_on"] else 0
    return _nostore(jsonify({"enabled": bool(u["totp_on"]), "recovery_left": n, "session_ok": bool(getattr(g, "_stfa", False)),
                             "required": ADMIN_2FA == "on" and is_admin_raw(u), "admin": is_admin_raw(u)}))


@app.post("/api/auth/2fa/setup")
def tfa_setup():
    """Paso 1: con la clave, genera un secreto nuevo (sin activar). Devuelve el secreto, el enlace otpauth:// y, si esta instalado `segno`, el QR."""
    r, bad = _tfa_user()
    if bad:
        return bad
    u, d = r
    if u["totp_on"]:
        return _err("Ya está activada: desactivala primero si queres cambiar de app", 409)
    if rl_over("pw:" + u["id"], 8, 600):
        return _err("Demasiados intentos, espera unos minutos", 429)
    if not check_pw(str(d.get("password") or "")[:200], u["pw"]):
        rl_add("pw:" + u["id"])
        return _err("La clave no coincide", 401)
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    con = db()
    con.execute("UPDATE users SET totp=?, totp_on=0, totp_step=0, rcodes=NULL WHERE id=?", (secret, u["id"]))
    con.commit()
    con.close()
    uri = "otpauth://totp/%s:%s?secret=%s&issuer=%s&algorithm=SHA1&digits=6&period=30" % (quote(BRAND), quote(u["id"]), secret, quote(BRAND))
    out = {"secret": secret, "uri": uri}
    try:  # opcional: pip install segno
        import segno
        out["qr"] = segno.make(uri, error="m").svg_inline(scale=5, border=2, dark="#000", light="#fff")
    except Exception:  # noqa
        pass
    return _nostore(jsonify(out))


@app.post("/api/auth/2fa/enable")
def tfa_enable():
    """Paso 2: con un codigo de la app confirma que quedo bien configurada, activa el 2FA y entrega los codigos de recuperacion (una sola vez)."""
    r, bad = _tfa_user()
    if bad:
        return bad
    u, d = r
    if u["totp_on"]:
        return _err("Ya está activada", 409)
    if rl_over("tfa:" + u["id"], 6, 600):
        return _err("Demasiados intentos con el código, espera unos minutos", 429)
    if _tfa_verify(u["id"], d.get("code"), pending=True) != "totp":
        rl_add("tfa:" + u["id"])
        return _err("Código incorrecto: revisá la hora del celular y probá con el siguiente", 401)
    codes = _rc_new()
    con = db()
    con.execute("UPDATE users SET totp_on=1, rcodes=? WHERE id=?", (json.dumps([_rc_hash(c) for c in codes]), u["id"]))
    con.execute("UPDATE sessions SET tfa=1 WHERE tok=?", (g._stok,))
    con.commit()
    con.close()
    _end_sessions(uid=u["id"], keep=request.cookies.get(SID_COOKIE))  # las demas sesiones (abiertas sin 2FA) se cierran
    log.info("2FA activado para %s desde %s", u["id"], client_ip())
    return _nostore(jsonify({"ok": True, "recovery": codes}))


def _tfa_proof(u, d):
    """Clave + (codigo TOTP o de recuperacion): lo que piden desactivar y regenerar. (True, None) o (False, respuesta de error)."""
    if rl_over("pw:" + u["id"], 8, 600) or rl_over("tfa:" + u["id"], 6, 600):
        return False, _err("Demasiados intentos, espera unos minutos", 429)
    if not check_pw(str(d.get("password") or "")[:200], u["pw"]):
        rl_add("pw:" + u["id"])
        return False, _err("La clave no coincide", 401)
    if not _tfa_verify(u["id"], d.get("code")):
        rl_add("tfa:" + u["id"])
        return False, _err("Código incorrecto", 401)
    return True, None


@app.post("/api/auth/2fa/disable")
def tfa_disable():
    r, bad = _tfa_user()
    if bad:
        return bad
    u, d = r
    if not u["totp_on"]:
        return _err("No está activada", 409)
    ok_, bad = _tfa_proof(u, d)
    if not ok_:
        return bad
    con = db()
    con.execute("UPDATE users SET totp=NULL, totp_on=0, totp_step=0, rcodes=NULL WHERE id=?", (u["id"],))
    con.commit()
    con.close()
    log.warning("2FA desactivado para %s desde %s", u["id"], client_ip())
    return jsonify({"ok": True})


@app.post("/api/auth/2fa/recovery")
def tfa_recovery():
    """Genera codigos de recuperacion nuevos (los anteriores dejan de valer)."""
    r, bad = _tfa_user()
    if bad:
        return bad
    u, d = r
    if not u["totp_on"]:
        return _err("Primero activá la verificación en dos pasos", 409)
    ok_, bad = _tfa_proof(u, d)
    if not ok_:
        return bad
    codes = _rc_new()
    con = db()
    con.execute("UPDATE users SET rcodes=? WHERE id=?", (json.dumps([_rc_hash(c) for c in codes]), u["id"]))
    con.commit()
    con.close()
    return _nostore(jsonify({"ok": True, "recovery": codes}))


def _end_sessions(uid=None, tok=None, keep=None):
    sess_cache_clear()  # el cache de sesion del audio no tiene que sobrevivir a un cierre de sesion
    con = db()
    if tok:
        con.execute("DELETE FROM sessions WHERE tok=?", (hashlib.sha256(tok.encode()).hexdigest(),))
    elif uid:
        if keep:
            con.execute("DELETE FROM sessions WHERE user_id=? AND tok<>?", (uid, hashlib.sha256(keep.encode()).hexdigest()))
        else:
            con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    con.commit()
    con.close()


@app.post("/api/auth/logout")
def auth_logout():
    tok = request.cookies.get(SID_COOKIE)
    if tok:
        _end_sessions(tok=tok)
    resp = jsonify({"ok": True})
    resp.delete_cookie(SID_COOKIE)
    return resp


@app.post("/api/auth/logout_all")
def auth_logout_all():
    u = current_user()
    if not u:
        return _err("Entra con tu cuenta", 401)
    _end_sessions(uid=u["id"])
    resp = jsonify({"ok": True})
    resp.delete_cookie(SID_COOKIE)
    return resp


@app.post("/api/auth/password")
def auth_password():
    u, d = current_user(), _json()
    if not u:
        return _err("Entra con tu cuenta", 401)
    if rl_over("pw:" + u["id"], 8, 600):
        return _err("Demasiados intentos, espera unos minutos", 429)
    new = str(d.get("new") or "")
    if not check_pw(str(d.get("old") or "")[:200], u["pw"]):
        rl_add("pw:" + u["id"])
        return _err("La clave actual no coincide", 401)
    bad = _pw_problem(new, u["id"])
    if bad:
        return _err(bad.replace("La clave debe", "La clave nueva debe"))
    con = db()
    con.execute("UPDATE users SET pw=? WHERE id=?", (hash_pw(new), u["id"]))
    con.commit()
    con.close()
    _end_sessions(uid=u["id"], keep=request.cookies.get(SID_COOKIE))  # cierra las demas sesiones
    return jsonify({"ok": True})


def purge_user(uid):
    """Borra la cuenta y sus datos. Los FLAC donados se quedan en la biblioteca (el donante pasa a figurar como eliminado);
    las donaciones pendientes se descartan. El id viejo se renombra para que un usuario nuevo con el mismo nombre no herede nada."""
    from .jams import JAMS, JL  # import diferido: jams se carga despues
    from .donations import don_cleanup  # import diferido: donations se carga despues
    from .images import img_remove  # import diferido: images se carga despues
    from .translations import tr_cleanup  # import diferido: translations se carga despues
    with JL:
        for code, j in list(JAMS.items()):
            if uid in j["members"]:
                j["members"].pop(uid, None)
                if not j["members"]:
                    JAMS.pop(code, None)
                elif j["host"] == uid:
                    j["host"] = next(iter(j["members"]))
                    j["v"] += 1
    con = db()
    pend = [r["id"] for r in con.execute("SELECT id FROM donations WHERE user_id=? AND status IN ('processing','pending')", (uid,))]
    con.execute("DELETE FROM donations WHERE user_id=? AND status IN ('processing','pending')", (uid,))
    con.execute("DELETE FROM notifs WHERE user_id=?", (uid,))
    con.execute("UPDATE donations SET user_id=? WHERE user_id=?", ("x:%s:%d" % (uid, int(time.time())), uid))
    lpend = [r["id"] for r in con.execute("SELECT id FROM lyrics_don WHERE user_id=? AND status='pending'", (uid,))]
    con.execute("DELETE FROM lyrics_don WHERE user_id=? AND status='pending'", (uid,))
    con.execute("UPDATE lyrics_don SET user_id=? WHERE user_id=?", ("x:%s:%d" % (uid, int(time.time())), uid))
    tpend = [r["id"] for r in con.execute("SELECT id FROM lyrics_tr WHERE user_id=? AND status='pending'", (uid,))]
    con.execute("DELETE FROM lyrics_tr WHERE user_id=? AND status='pending'", (uid,))
    con.execute("UPDATE lyrics_tr SET user_id=? WHERE user_id=?", ("x:%s:%d" % (uid, int(time.time())), uid))
    plids = [r["id"] for r in con.execute("SELECT id FROM playlists WHERE user_id=?", (uid,))]
    con.execute("DELETE FROM playlist_tracks WHERE playlist_id IN (SELECT id FROM playlists WHERE user_id=?)", (uid,))
    for sql in ("DELETE FROM playlists WHERE user_id=?", "DELETE FROM likes WHERE user_id=?", "DELETE FROM plays WHERE user_id=?",
                "DELETE FROM sessions WHERE user_id=?", "DELETE FROM api_keys WHERE user_id=?", "DELETE FROM users WHERE id=?"):
        con.execute(sql, (uid,))
    con.execute("DELETE FROM friends WHERE a=? OR b=?", (uid, uid))
    for t in ("ratings", "comments", "feedback", "rec_sig", "rec_log", "rec_arm", "rec_hide", "infractions", "streak_days", "badges", "secrets_found", "secret_unlocks", "secret_flags", "event_seen"):
        con.execute("DELETE FROM %s WHERE user_id=?" % t, (uid,))
    con.commit()
    con.close()
    img_remove("user", uid)
    img_remove("ub", uid)
    for p_ in plids:
        img_remove("pl", p_)
    for did in pend:
        don_cleanup(did)
    for lid in lpend:
        lyr_cleanup(lid)
    for lid in tpend:
        tr_cleanup(lid)
    don_invalidate()


@app.post("/api/auth/verify")
def auth_verify():
    """Comprueba la clave sin hacer nada mas (primer paso del tramite de baja de cuenta). Comparte el limite de intentos con borrar y cambiar clave."""
    u, d = current_user(), _json()
    if not u:
        return _err("Entra con tu cuenta", 401)
    if rl_over("pw:" + u["id"], 8, 600):
        return _err("Demasiados intentos, espera unos minutos", 429)
    if not check_pw(str(d.get("password") or "")[:200], u["pw"]):
        rl_add("pw:" + u["id"])
        return _err("La clave no coincide", 401)
    return jsonify({"ok": True})


@app.post("/api/auth/delete")
def auth_delete():
    u, d = current_user(), _json()
    if not u:
        return _err("Entra con tu cuenta", 401)
    if rl_over("pw:" + u["id"], 8, 600):
        return _err("Demasiados intentos, espera unos minutos", 429)
    if not check_pw(str(d.get("password") or "")[:200], u["pw"]):
        rl_add("pw:" + u["id"])
        return _err("La clave no coincide", 401)
    purge_user(u["id"])
    resp = jsonify({"ok": True})
    resp.delete_cookie(SID_COOKIE)
    return resp
