"""Cuentas y sesiones, rate limit, CSRF, mantenimiento y acceso a la beta."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time

from flask import Response, abort, g, jsonify, request

from .config import ACCOUNTS, ALLOW_DIRECT, API_KEYS_ON, AUD_CACHE_S, BETA, CSRF_ON, CUST_RE, PUBLIC_URL, PW_MIN, SID_COOKIE
from .pages import BETA_HTML, MAINT_HTML
from .db import db
from .settings import _tfa_state, is_admin, is_admin_raw, is_beta, is_cust, settings_all
from .flask_app import app, esc
from .web import base_url
from .stream import _admin_guard, _ip_private


# ----------------------------------------------------------------------------
# Cuentas. Un unico sistema de identidad: usuario + contrasena (sin mail) con sesion por cookie.
# Sin cuenta se puede explorar y escuchar; me gusta, playlists, amigos, jams, historial y recomendaciones piden cuenta.
#   id     = usuario en minusculas (inmutable; es la llave de todo)
#   name   = nombre visible (editable)
#   code   = codigo de amigo aleatorio (XXXX-XXXX, regenerable). Para agregar amigos sirven el codigo O el usuario.
# Me gusta, playlists e historial se guardan por RUTA del archivo (rel), no por id de pista:
# asi sobreviven a un re-escaneo o a un NAS desmontado.
# ----------------------------------------------------------------------------
USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
CODE_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sin I, O, 0, 1
CODE_LIKE = re.compile(r"^[a-hj-np-z2-9]{8}$")  # un usuario no puede parecerse a un codigo (evita suplantaciones)
SESSION_DAYS = 180
_RL = {}
_RL_LOCK = threading.Lock()
_DUMMY = {}


def _json():
    d = request.get_json(silent=True)  # exige Content-Type JSON: un formulario ajeno no puede hacer POST
    return d if isinstance(d, dict) else {}


def _err(msg, code=400):
    return jsonify({"error": msg}), code


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


_RL_PERSIST = ("login:", "loginu:", "reg:", "pw:", "aud:", "audS:", "audT:", "audB:", "tfa:")  # claves que sobreviven a un reinicio (viven en SQLite)
_RL_N = [0]


def _rl_p(key):
    return key.startswith(_RL_PERSIST)


def rl_sum(key, window):
    """Suma de pesos dentro de la ventana (para claves persistentes; las demas no tienen peso)."""
    try:
        con = db()
        v = con.execute("SELECT COALESCE(SUM(w),0) FROM rl WHERE k=? AND ts>?", (key, time.time() - window)).fetchone()[0]
        con.close()
        return float(v or 0)
    except sqlite3.Error:
        return 0.0


def _rl_recent(key, window):
    try:
        con = db()
        rows = con.execute("SELECT ts,w FROM rl WHERE k=? AND ts>? ORDER BY ts", (key, time.time() - window)).fetchall()
        con.close()
        return [(r[0], r[1]) for r in rows]
    except sqlite3.Error:
        return []


def rl_over(key, limit, window):
    if _rl_p(key):
        try:
            con = db()
            n = con.execute("SELECT COUNT(*) FROM rl WHERE k=? AND ts>?", (key, time.time() - window)).fetchone()[0]
            con.close()
            return n >= limit
        except sqlite3.Error:
            pass  # sin base: cae a la memoria
    now = time.time()
    with _RL_LOCK:
        hits = [t for t in _RL.get(key, []) if now - t < window]
        _RL[key] = hits
        if len(_RL) > 4000:
            for k in [k for k, v in _RL.items() if not v or now - v[-1] > 3600]:
                _RL.pop(k, None)
        return len(hits) >= limit


def rl_add(key, w=1):
    if _rl_p(key):
        try:
            con = db()
            con.execute("INSERT INTO rl(k,ts,w) VALUES(?,?,?)", (key, time.time(), w))
            _RL_N[0] += 1
            if _RL_N[0] % 200 == 0:
                con.execute("DELETE FROM rl WHERE ts<?", (time.time() - 172800,))
            con.commit()
            con.close()
            return
        except sqlite3.Error:
            pass
    with _RL_LOCK:
        _RL.setdefault(key, []).append(time.time())


def ip_key(ip):
    """Clave para limites y topes: las IPv6 se agrupan por su /64 (con direcciones temporales cada pedido puede salir de una IP distinta)."""
    import ipaddress
    try:
        a = ipaddress.ip_address((ip or "").split("%")[0])
        if a.version == 6:
            a = a.ipv4_mapped or a
        if a.version == 6:
            return str(ipaddress.ip_network("%s/64" % a, strict=False).network_address) + "/64"
        return str(a)
    except ValueError:
        return ip or "?"


def client_ip():
    peer = request.remote_addr or "?"
    if not _ip_private(peer):  # llego directo (puerto abierto): esas cabeceras las puede escribir cualquiera
        return peer
    xf = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return request.headers.get("CF-Connecting-IP") or xf or peer


_PW_COMMON = {"123456", "1234567", "12345678", "123456789", "1234567890", "12341234", "11111111", "123123", "123123123", "987654321", "000000",
              "111111", "password", "password1", "passw0rd", "qwerty", "qwerty123", "qwertyuiop", "asdfghjkl", "abc123", "iloveyou", "admin",
              "letmein", "contraseña", "contrasena", "flaco", "flaco123", "flaco1234", "música", "musica", "musica123"}


def _pw_problem(pw, uid=""):
    """Mensaje si la clave nueva es debil (o None). Las claves ya existentes no se tocan."""
    if len(pw) < PW_MIN:
        return "La clave debe tener al menos %d caracteres" % PW_MIN
    if len(pw) > 200:
        return "La clave es demasiado larga (maximo 200)"
    low = pw.lower()
    if low in _PW_COMMON or len(set(pw)) == 1 or (uid and low == str(uid).lower()):
        return "Esa clave es demasiado facil de adivinar: elegi otra"
    return None


def hash_pw(pw, salt=None):
    salt = salt or os.urandom(16)
    if hasattr(hashlib, "scrypt"):
        try:
            h = hashlib.scrypt(pw.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32)
            return "scrypt$%s$%s" % (salt.hex(), h.hex())
        except (ValueError, MemoryError):
            pass
    return "pbkdf2$%s$%s" % (salt.hex(), hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240000, 32).hex())


def check_pw(pw, stored):
    try:
        kind, salt, want = (stored or "").split("$")
        salt = bytes.fromhex(salt)
        if kind == "scrypt":
            got = hashlib.scrypt(pw.encode(), salt=salt, n=1 << 14, r=8, p=1, dklen=32).hex()
        else:
            got = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240000, 32).hex()
        return hmac.compare_digest(got, want)
    except Exception:  # noqa
        return False


def new_code(con):
    for _ in range(50):
        c = "".join(secrets.choice(CODE_ALPHA) for _ in range(8))
        if not con.execute("SELECT 1 FROM users WHERE code=?", (c,)).fetchone():
            return c
    raise RuntimeError("no pude generar un codigo de amigo")


def fmt_code(c):
    return (c[:4] + "-" + c[4:]) if c and len(c) == 8 else (c or "")


def norm_code(s):
    return re.sub(r"[\s-]", "", str(s or "")).upper()


def client_family(ua=None):
    """«Familia» del cliente: navegador + sistema, SIN versiones del navegador (una actualizacion no debe romper la sesion).
    Ej.: 'chrome|win10.0', 'firefox|linux', 'safari|ios'. Se guarda al iniciar sesion y se exige igual en los pedidos de audio:
    una cookie copiada a un script con otro User-Agent (otro sistema u otro navegador) deja de servir para bajar audio.
    Ojo: es una barrera contra cookies copiadas con un UA distinto, no contra quien copia tambien el UA exacto."""
    ua = request.headers.get("User-Agent", "") if ua is None else ua
    if not ua:
        return "none|none"
    m = re.search(r"Windows NT (\d+(?:\.\d+)?)", ua)
    if m:
        osf = "win" + m.group(1)
    elif re.search(r"iPhone|iPad|iPod|CPU (?:iPhone )?OS ", ua):
        osf = "ios"
    elif "Android" in ua:
        osf = "android"
    elif "CrOS" in ua:
        osf = "cros"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        osf = "mac"
    elif "Linux" in ua or "X11" in ua:
        osf = "linux"
    else:
        osf = "other"
    if re.search(r"Edg(?:e|A|iOS)?/", ua):
        br = "edge"
    elif "OPR/" in ua or "Opera" in ua:
        br = "opera"
    elif "SamsungBrowser/" in ua:
        br = "samsung"
    elif "Firefox/" in ua or "FxiOS/" in ua:
        br = "firefox"
    elif "Chrome/" in ua or "CriOS/" in ua:
        br = "chrome"
    elif "Safari/" in ua:
        br = "safari"
    else:
        m = re.match(r"[A-Za-z][A-Za-z0-9_-]{0,19}", ua)
        br = (m.group(0) if m else "other").lower()
    return "%s|%s" % (br, osf)


def new_session(uid, tfa=False):
    """Sesion nueva. tfa=True solo cuando se paso la verificacion en dos pasos en este mismo inicio de sesion."""
    tok = secrets.token_urlsafe(32)
    con = db()
    con.execute("DELETE FROM sessions WHERE created < ?", (time.time() - SESSION_DAYS * 86400,))
    con.execute("INSERT INTO sessions(tok,user_id,created,seen,cf,tfa) VALUES(?,?,?,?,?,?)",
                (hashlib.sha256(tok.encode()).hexdigest(), uid, time.time(), time.time(), client_family(), 1 if tfa else 0))
    con.commit()
    con.close()
    return tok


def _https_request():
    """True si el visitante entro por https aunque el servidor vea http (tunel/proxy): X-Forwarded-Proto, CF-Visitor u OS_PUBLIC_URL."""
    if base_url().startswith("https") or PUBLIC_URL.startswith("https"):
        return True
    try:
        return (json.loads(request.headers.get("CF-Visitor") or "{}").get("scheme") or "") == "https"
    except ValueError:
        return False


def set_session_cookie(resp, tok):
    resp.set_cookie(SID_COOKIE, tok, max_age=SESSION_DAYS * 86400, httponly=True, samesite="Lax", secure=_https_request())
    return resp


def _acct_state(r):
    """True si la cuenta se puede usar; si esta baneada o suspendida deja el motivo en g._blocked."""
    if r["banned"]:
        g._blocked = {"kind": "ban", "reason": r["ban_reason"] or ""}
        return False
    if (r["suspended_until"] or 0) > time.time():
        g._blocked = {"kind": "suspend", "reason": r["susp_reason"] or "", "until": r["suspended_until"]}
        return False
    return True


# Cache de unos segundos de la fila sesion+usuario, SOLO para pedidos de audio: un hi-res baja por trozos de 1 MiB y cada trozo es un pedido
# nuevo. Cerrar sesion (o cerrar las de una cuenta) la vacia al instante; un baneo o una suspension tardan hasta OS_AUD_CACHE_S en notarse en el audio.
_SESS_C = {}
_AUD_PATHS = ("/s/", "/wiimc/s/", "/api/stream/")


def sess_cache_clear():
    _SESS_C.clear()


def current_user():
    """Fila de `users` de la sesion (cookie) o de la API key del pedido, o None (sin cuenta)."""
    from .api_v1 import _hash_key, _key_supplied, _key_touch  # import diferido: api_v1 se carga despues
    if hasattr(g, "_user"):
        return g._user
    u = None
    key = _key_supplied() if API_KEYS_ON else ""
    if key:  # una key explicita manda sobre la cookie; si no sirve, no se cae a la cookie
        g._keyerr = True
        if ACCOUNTS:
            con = db()
            r = con.execute("SELECT u.*, k.id AS k_id, k.scope AS k_scope FROM api_keys k JOIN users u ON u.id=k.user_id WHERE k.hash=?",
                            (_hash_key(key),)).fetchone()
            if r:
                g._keyerr = False
                if _acct_state(r):
                    u = r
                    g._kid, g._kscope = r["k_id"], r["k_scope"]
                    _key_touch(con, r["k_id"])
            con.close()
    else:
        tok = request.cookies.get(SID_COOKIE)
        if tok and ACCOUNTS:
            th = hashlib.sha256(tok.encode()).hexdigest()
            ttl = AUD_CACHE_S if request.path.startswith(_AUD_PATHS) else 0
            now, r = time.time(), None
            hit = _SESS_C.get(th) if ttl else None
            if hit and now - hit[0] < ttl:
                r = hit[1]
            else:
                con = db()
                r = con.execute("SELECT u.*, s.created AS s_created, s.cf AS s_cf, s.tfa AS s_tfa FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.tok=?",
                                (th,)).fetchone()
                con.close()
                if ttl and r is not None:
                    if len(_SESS_C) > 2000:
                        _SESS_C.clear()
                    _SESS_C[th] = (now, r)
            if r and time.time() - r["s_created"] < SESSION_DAYS * 86400 and _acct_state(r):
                u = r
                g._stok, g._scf, g._sc = th, r["s_cf"], r["s_created"]  # sesion ligada al cliente / antiguedad
                g._stfa = bool(r["s_tfa"])  # la sesion paso la verificacion en dos pasos
    g._user = u
    return u


# Todo lo que guarda o muestra datos de una cuenta exige sesion (el resto: explorar y escuchar, abierto)
SOCIAL_PREFIXES = ("/api/likes", "/api/like", "/api/played", "/api/playlist", "/api/friends", "/api/user/", "/api/jam", "/api/recs", "/api/me/",
                   "/api/donat", "/api/leaderboard", "/api/stats", "/api/rate", "/api/feedback", "/api/profile", "/api/keys", "/api/notifs")
# En mantenimiento solo pasan los admins y estas rutas (el login, para que un admin pueda entrar, y lo basico de la PWA)
MAINT_OPEN = ("/healthz", "/api/time", "/api/auth/login", "/api/auth/logout", "/api/me", "/icon-", "/manifest.webmanifest", "/sw.js", "/admin")
# En beta la UI (/) carga igual para poder entrar; el resto (biblioteca, stream, social) exige betatester o admin.
BETA_OPEN_EQ = {"/healthz", "/api/time", "/api/auth/login", "/api/auth/logout", "/api/auth/register", "/", "/manifest.webmanifest", "/sw.js", "/api/docs", "/api/openapi.json"}
BETA_OPEN_PRE = ("/icon-", "/admin", "/api/admin", "/share/", "/api/device/code", "/api/device/poll")


def maint_msg():
    return settings_all().get("maint_msg") or "Estamos haciendo tareas de mantenimiento. Volvemos en un rato."


@app.before_request
def _gate():
    from .admin_music import _beta_open  # import diferido: admin_music se carga despues
    from .api_v1 import _jerr, _key_policy, _key_supplied  # import diferido: api_v1 se carga despues
    p = request.path
    if request.method == "OPTIONS":
        return None
    if CSRF_ON and request.method in ("POST", "PUT", "PATCH", "DELETE") and not _key_supplied():
        # CSRF: un pedido que cambia datos y llega de OTRO sitio (lo dice el navegador en Sec-Fetch-Site, que una pagina no puede falsificar) no se atiende;
        # sin esa cabecera (navegadores viejos) se compara el Origin con el host.
        sfs, org = (request.headers.get("Sec-Fetch-Site") or "").lower(), request.headers.get("Origin") or ""
        if sfs == "cross-site" or (not sfs and org and org != "null" and re.sub(r"^https?://", "", org).split("/")[0] != request.host):
            return _jerr("Pedido desde otro sitio: no permitido", 403)
    raw = request.environ.get("PATH_INFO", p)  # request.path ya quita las barras iniciales: //s/... pasaba sin verse
    if "//" in raw and raw.lstrip("/").startswith(("s/", "wiimc/s/", "api/stream")):  # no se aceptan variantes de la ruta del audio
        abort(404)
    if ALLOW_DIRECT != "any" and not _ip_private(request.remote_addr or "") and not request.environ.get("flaco.trusted"):
        abort(403)  # llego por un puerto abierto desde una IP publica, sin pasar por el tunel
    kp = _key_policy(p)  # API key: valida, limita el ritmo y aplica el permiso (2.1)
    if kp is not None:
        return kp
    if settings_all().get("maintenance") == "1" and not p.startswith(MAINT_OPEN):
        if not is_admin(current_user()):
            if p == "/":
                return Response(MAINT_HTML.replace("{{MSG}}", esc(maint_msg())), 503, mimetype="text/html", headers={"Cache-Control": "no-store", "Retry-After": "300"})
            return jsonify({"error": maint_msg(), "maintenance": True}), 503
    if BETA and not _beta_open(p):
        u = current_user()
        if not (is_admin(u) or is_beta(u)):
            msg = ("Entrá con una cuenta de betatester." if u is None
                   else "Tu cuenta no es betatester. Pedile a un administrador que te marque.")
            if request.method == "GET" and not p.startswith("/api") and not p.startswith("/s/"):
                return Response(BETA_HTML.replace("{{MSG}}", esc(msg)), 403, mimetype="text/html",
                                headers={"Cache-Control": "no-store"})
            return jsonify({"error": msg, "beta": True}), 403
    if p.startswith("/api/admin"):
        u = current_user()
        if u is None:
            return _err("Entra con tu cuenta", 401)
        if is_admin_raw(u):  # 2FA: el rol solo cuenta con una sesion que paso la verificacion en dos pasos
            stt = _tfa_state(u)
            if stt == "login":
                return _jerr("Volvé a entrar con el código de verificación en dos pasos", 401, need_2fa=True)
            if stt == "setup":
                return _jerr("Los administradores tienen que activar la verificación en dos pasos", 403, need_2fa_setup=True)
        if not is_admin(u) and not (is_cust(u) and CUST_RE.match(p)):
            return _err("Solo para administradores", 403)
        if is_admin(u):
            bad = _admin_guard(u)
            if bad is not None:
                return bad
        return None
    if p.startswith(SOCIAL_PREFIXES) or (p == "/api/me" and request.method == "POST"):
        if current_user() is None:
            return _err("Entra con tu cuenta", 401)
    return None
