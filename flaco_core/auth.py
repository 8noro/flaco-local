"""Registro, entrada y salida."""
from __future__ import annotations

import secrets
import sqlite3
import time

from flask import abort, jsonify

from .config import ACCOUNTS, UG, log
from .db import db
from .flask_app import app
from .accounts import CODE_LIKE, USER_RE, _DUMMY, _err, _json, _pw_problem, check_pw, client_ip, hash_pw, ip_key, new_code, new_session, rl_add, rl_over, set_session_cookie
from .admin_music import _invite, _signup_mode
from .api_v1 import _jerr


# ---- registro, entrada, salida ------------------------------------------------------
@app.post("/api/auth/register")
def auth_register():
    if _signup_mode() == "off":
        return _err("El registro esta cerrado", 403)
    d = _json()
    name, pw, ip = str(d.get("name") or "").strip(), str(d.get("password") or ""), ip_key(client_ip())
    if rl_over("reg:" + ip, 5, 3600):
        return _err("Demasiados registros desde esta conexion, proba mas tarde", 429)
    inv = _invite() if _signup_mode() == "code" else ""
    if inv and not secrets.compare_digest(str(d.get("invite") or "").encode(), inv.encode()):
        return _err("Codigo de invitacion incorrecto", 403)
    uid = name.lower()
    if UG:  # _FLACo!: un usuario que ya existe en FLACo! no se puede registrar de nuevo
        from .ug import parent_user  # import diferido: ug se carga despues
        if parent_user(uid):
            return _err("Ese usuario ya existe en FLACo!: entra con tu clave de siempre", 409)
    if not USER_RE.match(name):
        return _err("Usuario: 3 a 32 caracteres (letras, numeros, punto, guion y guion bajo)")
    if CODE_LIKE.match(uid):
        return _err("Ese formato esta reservado para codigos de amigo, agrega algo (un numero, un punto...)")
    bad = _pw_problem(pw, uid)
    if bad:
        return _err(bad)
    rl_add("reg:" + ip)
    con = db()
    try:
        con.execute("INSERT INTO users(id,name,created,pw,code) VALUES(?,?,?,?,?)", (uid, name, time.time(), hash_pw(pw), new_code(con)))
        con.commit()
    except sqlite3.IntegrityError:
        con.close()
        return _err("Ese usuario ya existe", 409)
    con.close()
    log.info("Registro: cuenta nueva %s desde %s", uid, ip)
    return set_session_cookie(jsonify({"ok": True, "user": {"id": uid, "name": name}}), new_session(uid))


@app.post("/api/auth/login")
def auth_login():
    from .twofa import _tfa_verify  # import diferido: twofa se carga despues
    from .inbox import notify  # import diferido: inbox se carga despues
    if not ACCOUNTS:
        abort(404)
    d = _json()
    uid, pw, key = str(d.get("name") or "").strip().lower(), str(d.get("password") or "")[:200], "login:" + ip_key(client_ip())
    ukey = "loginu:" + uid[:64]  # ademas del tope por IP, uno por cuenta (frena la fuerza bruta repartida en muchas IPs)
    if rl_over(key, 10, 600) or rl_over(ukey, 20, 600):
        return _err("Demasiados intentos, espera unos minutos", 429)
    con = db()
    row = con.execute("SELECT id,name,pw,banned,ban_reason,suspended_until,susp_reason,totp_on FROM users WHERE id=?", (uid,)).fetchone()
    con.close()
    if UG:  # _FLACo!: si la clave sirve en FLACo!, la cuenta se copia aca
        from .ug import login_sync  # import diferido: ug se carga despues
        row = login_sync(uid, pw, row)
    if "h" not in _DUMMY:
        _DUMMY["h"] = hash_pw("dummy")
    ok = check_pw(pw, row["pw"] if row else _DUMMY["h"])  # mismo costo exista o no el usuario
    if not (row and ok):
        rl_add(key)
        rl_add(ukey)
        log.warning("Login fallido: usuario %r desde %s", uid[:40], client_ip())
        return _err("Usuario o clave incorrectos", 401)
    if row["banned"]:
        return _jerr("Tu cuenta fue baneada" + (": " + row["ban_reason"] if row["ban_reason"] else ""), 403,
                     blocked={"kind": "ban", "reason": row["ban_reason"] or ""})  # blocked: la UI muestra el aviso de ban/suspensión
    if (row["suspended_until"] or 0) > time.time():
        return _jerr("Tu cuenta esta suspendida hasta el %s%s" % (time.strftime("%d/%m/%Y %H:%M", time.localtime(row["suspended_until"])),
                                                                 (" (" + row["susp_reason"] + ")") if row["susp_reason"] else ""), 403,
                     blocked={"kind": "suspend", "reason": row["susp_reason"] or "", "until": row["suspended_until"]})
    tf = False
    if row["totp_on"]:  # verificacion en dos pasos: la clave sola no alcanza
        code = str(d.get("code") or "").strip()[:24]
        if not code:
            return _jerr("Escribí el código de tu app de autenticación (o un código de recuperación)", 401, need_2fa=True)
        if rl_over("tfa:" + row["id"], 6, 600):
            return _err("Demasiados intentos con el código, espera unos minutos", 429)
        how = _tfa_verify(row["id"], code)
        if not how:
            rl_add("tfa:" + row["id"])
            rl_add(key)
            log.warning("Login: codigo 2FA incorrecto para %s desde %s", row["id"], client_ip())
            return _jerr("Código incorrecto", 401, need_2fa=True)
        tf = True
        if how == "recovery":
            log.warning("Login: %s entro con un codigo de recuperacion desde %s", row["id"], client_ip())
            notify(row["id"], "info", "Entraste con un código de recuperación", "Si no fuiste vos, cambiá tu clave y regenerá los códigos.", "")
    log.info("Login: %s desde %s%s", row["id"], client_ip(), " (2FA)" if tf else "")
    return set_session_cookie(jsonify({"ok": True, "user": {"id": row["id"], "name": row["name"]}}), new_session(row["id"], tf))
