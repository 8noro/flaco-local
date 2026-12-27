"""Developer Mode solo para quien puede escribir en el repositorio.

Se entra con GitHub (inicio de sesión de dispositivo): la app muestra un código, se ingresa en github.com y se
consulta el permiso de esa cuenta. No hay contraseña propia ni secreto en la app: el Client ID es público.
Ojo: esto corre en la PC de cada uno, así que frena a quien usa la app, no a quien le edita el código.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

from . import VERSION, config

# Client ID de la GitHub App del proyecto (con "Device Flow" activado e instalada en el repo).
# Es público. Vacío = nadie puede activar Developer Mode.
CLIENT_ID = "Iv23liVN4JqDqDFfV5tF"
REPO = "8noro/flaco-local"
GH = "https://github.com"
API = "https://api.github.com"
TTL = 300.0                      # cada cuánto se vuelve a preguntar el permiso
TTL_ERROR = 60.0

JOB = {"running": False, "code": "", "url": "", "error": ""}
_lock = threading.RLock()        # el token de refresco sirve una sola vez: de a uno
_cache = {"at": 0.0, "ttl": 0.0, "login": ""}
_attempt = 0                     # cancelar = cambiar de número


def _call(url, data=None, token=None):
    headers = {"User-Agent": "FLACo-Local/" + VERSION, "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=8) as r:
        out = json.loads(r.read(1 << 20).decode("utf-8"))
    if not isinstance(out, dict):
        raise ValueError("GitHub respondió algo inesperado")
    return out


def _file():
    return config.CONFIG_DIR / "github.json"


def _read():
    try:
        d = json.loads(_file().read_text("utf-8"))
        return d if isinstance(d, dict) and d.get("access") else None
    except (OSError, ValueError):
        return None


def _write(reply):
    config.ensure_dirs()
    d = {"access": reply["access_token"], "refresh": reply.get("refresh_token", ""),
         "expires": time.time() + int(reply["expires_in"]) if reply.get("expires_in") else 0}
    tmp = _file().with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, _file())


def _forget():
    _file().unlink(missing_ok=True)
    _cache.update(at=0.0, ttl=0.0, login="")


def signed_in():
    return bool(CLIENT_ID) and _read() is not None


def _token():
    d = _read()
    if d and d.get("expires") and time.time() > d["expires"] - 60:
        r = _call(GH + "/login/oauth/access_token",
                  {"client_id": CLIENT_ID, "grant_type": "refresh_token", "refresh_token": d.get("refresh", "")})
        if "access_token" not in r:
            if r.get("error") == "bad_refresh_token":
                _forget()
            return ""
        _write(r)
        return r["access_token"]
    return d["access"] if d else ""


def check(fresh=False):
    """El usuario de GitHub si hoy tiene permiso de escritura, o "". Ante cualquier duda, ""."""
    with _lock:
        if not signed_in():
            return ""
        if not fresh and time.monotonic() - _cache["at"] < _cache["ttl"]:
            return _cache["login"]
        login, ttl = "", TTL
        try:
            token = _token()
            if token:
                name = str(_call(API + "/user", token=token)["login"])
                url = f"{API}/repos/{REPO}/collaborators/{urllib.parse.quote(name, safe='')}/permission"
                if _call(url, token=token).get("permission") in ("admin", "write"):
                    login = name
        except urllib.error.HTTPError as e:
            if e.code == 401:                    # sesión revocada en GitHub
                _forget()
        except (OSError, ValueError, KeyError):
            ttl = TTL_ERROR                      # sin conexión
        _cache.update(at=time.monotonic(), ttl=ttl, login=login)
        return login


def enabled(fresh=False):
    """Developer Mode de verdad: elegido en Ajustes y con permiso comprobado."""
    return bool(config.load()["developer_mode"]) and bool(check(fresh))


def _set_mode(on):
    cfg = config.load()
    cfg["developer_mode"] = on
    config.save(cfg)


def _poll(mine, device, interval, expires):
    end = time.monotonic() + expires
    error = "El código venció: probá de nuevo"
    while time.monotonic() < end:
        time.sleep(interval)
        if mine != _attempt:
            return
        try:
            r = _call(GH + "/login/oauth/access_token",
                      {"client_id": CLIENT_ID, "device_code": device,
                       "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        except (OSError, ValueError):
            continue
        if "access_token" in r:
            with _lock:
                if mine != _attempt:
                    return
                _write(r)
                if check(fresh=True):
                    _set_mode(True)
                    error = ""
                else:
                    _forget()
                    error = "No pude confirmar que esa cuenta tenga permiso de escritura en el proyecto"
            break
        if r.get("error") == "slow_down":
            interval = int(r.get("interval") or interval + 5)
        elif r.get("error") != "authorization_pending":
            error = "Cancelaste el acceso en GitHub" if r.get("error") == "access_denied" else \
                    f"GitHub rechazó el pedido ({r.get('error')})"
            break
    if mine == _attempt:
        JOB.update(running=False, code="", error=error)


def login():
    """Pide el código y queda esperando en segundo plano. Devuelve un error o ""."""
    global _attempt
    if not CLIENT_ID:
        return "Developer Mode todavía no está configurado en esta versión"
    with _lock:
        if JOB["running"]:
            return ""
        try:
            r = _call(GH + "/login/device/code", {"client_id": CLIENT_ID})
            device, code, url = r["device_code"], r["user_code"], r["verification_uri"]
        except (OSError, ValueError, KeyError) as e:
            return f"No pude hablar con GitHub ({e})"
        if not url.startswith(GH + "/"):
            return "GitHub respondió una dirección inesperada"
        _attempt += 1
        JOB.update(running=True, code=code, url=url, error="")
    threading.Thread(target=_poll, daemon=True,
                     args=(_attempt, device, int(r.get("interval") or 5), int(r.get("expires_in") or 900))).start()
    webbrowser.open(url)
    return ""


def cancel():
    global _attempt
    with _lock:
        _attempt += 1
        JOB.update(running=False, code="", error="")


def logout():
    cancel()
    with _lock:
        _forget()
        _set_mode(False)


def register(app):
    from flask import jsonify

    @app.post("/_local/api/dev/login")
    def dev_login():
        err = login()
        return (jsonify({"error": err}), 409) if err else jsonify(JOB)

    @app.get("/_local/api/dev/job")
    def dev_job():
        return jsonify(JOB)

    @app.post("/_local/api/dev/cancel")
    def dev_cancel():
        cancel()
        return jsonify({"ok": True})

    @app.post("/_local/api/dev/logout")
    def dev_logout():
        logout()
        return jsonify({"ok": True})
