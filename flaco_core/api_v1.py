"""API publica v1: API keys, CORS, emparejado de dispositivos, OpenAPI y /api/docs."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time

from flask import Response, abort, g, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import ACCOUNTS, API_KEYS_ON, API_RPM, BRAND, VERSION, XANY
from .pages import API_DOCS_HTML, NOTFOUND_HTML, PAIR_HTML, _DOCS
from .db import db
from .queries import TRACK_ORDER, TRACK_Q, X_COND, get_track, track_json, src_ext
from .quality import options_for, LADDER_BY_ID, LOSSY_GROUPS
from .flask_app import app
from .web import _nostore, _private, base_url
from .api_library import _counts
from .stream import stream
from .accounts import SOCIAL_PREFIXES, _err, _int, _json, client_ip, current_user, rl_add, rl_over
from .admin_music import _udict


# ----------------------------------------------------------------------------
# API publica v1 (2.1 «The API is calling...»): API keys con permisos, CORS, /api/v1/*, OpenAPI y /api/docs
# ----------------------------------------------------------------------------
_KEY_SEEN = {}  # id de key -> [ultimo guardado, pedidos sin guardar]
_KEY_LOCK = threading.Lock()
KEY_BLOCKED = ("/api/admin", "/api/auth", "/api/keys", "/api/rescan", "/api/device/approve")  # nunca con una key (ni de un admin): hace falta la sesion
KEY_OPEN_POST = ("/api/prepare", "/api/st/report")  # POST que no tocan datos de la cuenta: valen con una key de solo lectura
KEY_MAX = 10


def _jerr(msg, code, **extra):
    resp = jsonify(dict(error=msg, **extra))
    resp.status_code = code
    return resp


def _hash_key(k):
    return hashlib.sha256(k.encode()).hexdigest()


def _key_supplied():
    """La API key del pedido: `Authorization: Bearer flk_...`, `X-API-Key` o `?api_key=` (esta ultima solo en GET, para <audio>, <img> y M3U)."""
    h = request.headers.get("Authorization", "")
    if h[:7].lower() == "bearer " and h[7:].strip().startswith("flk_"):
        return h[7:].strip()
    k = request.headers.get("X-API-Key", "").strip()
    if k:
        return k
    if request.method in ("GET", "HEAD"):
        return (request.args.get("api_key") or "").strip()
    return ""


def _key_touch(con, kid):
    """Cuenta el uso de la key; escribe en la base como mucho una vez por minuto."""
    now = time.time()
    with _KEY_LOCK:
        s = _KEY_SEEN.setdefault(kid, [0.0, 0])
        s[1] += 1
        if now - s[0] < 60:
            return
        n, s[0], s[1] = s[1], now, 0
    try:
        con.execute("UPDATE api_keys SET last_used=?, uses=uses+? WHERE id=?", (now, n, kid))
        con.commit()
    except sqlite3.Error:
        pass


def _key_policy(p):
    """Desde _gate: si el pedido trae una API key, la valida, limita el ritmo y aplica el permiso. Devuelve una respuesta de error o None."""
    if not (API_KEYS_ON and (p.startswith("/api") or p.startswith("/s/"))) or not _key_supplied():
        return None
    if current_user() is None:
        if getattr(g, "_blocked", None):
            return _jerr("Esta cuenta esta bloqueada", 403, blocked=g._blocked)
        resp = _jerr("API key invalida o revocada", 401)
        resp.headers["WWW-Authenticate"] = 'Bearer realm="flaco"'
        return resp
    kid = g._kid
    if not p.startswith("/s/"):  # el audio por trozos (Range) no cuenta
        if rl_over("key:%d" % kid, API_RPM, 60):
            resp = _jerr("Demasiados pedidos con esta API key (maximo %d por minuto)" % API_RPM, 429)
            resp.headers["Retry-After"] = "10"
            return resp
        rl_add("key:%d" % kid)
    if p.startswith(KEY_BLOCKED):
        return _jerr("Esta ruta no se puede usar con una API key: entra con tu sesion", 403)
    if g._kscope != "write" and request.method not in ("GET", "HEAD", "OPTIONS") and p not in KEY_OPEN_POST:
        return _jerr("Esta API key es de solo lectura", 403)
    return None


@app.after_request
def _api_headers(resp):
    """CORS solo para quien usa una API key (y sus preflight); nunca con credenciales, asi que las cookies de la web siguen protegidas."""
    p = request.path
    if API_KEYS_ON and (p.startswith("/api") or p.startswith("/s/")) and request.headers.get("Origin"):
        if request.method == "OPTIONS" or _key_supplied():
            h = resp.headers
            h["Access-Control-Allow-Origin"] = "*"
            h["Access-Control-Allow-Headers"] = "Authorization, X-API-Key, Content-Type, Range"
            h["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
            h["Access-Control-Expose-Headers"] = "Content-Range, Accept-Ranges, Content-Length, Retry-After, X-Total-Count, X-Flaco-Quality"
            h["Access-Control-Max-Age"] = "86400"
    return resp


@app.after_request
def _sec_headers(resp):
    """Endurecimiento barato que no rompe la UI (que usa scripts y estilos en linea, asi que no hay script-src): sin MIME sniffing, sin
    embeber la app en otro sitio, sin <object>/<base> inyectados y sin permisos de sensores."""
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Content-Security-Policy", "frame-ancestors 'self'; object-src 'none'; base-uri 'self'")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    return resp


@app.errorhandler(HTTPException)
def _http_err(e):
    """En /api los errores de Flask (404, 405...) tambien salen como JSON {"error": ...}."""
    if request.path.startswith("/api") and e.code and e.code >= 400:
        msg = {400: "Pedido invalido", 401: "Entra con tu cuenta", 403: "No permitido", 404: "No encontrado",
               405: "Metodo no permitido"}.get(e.code) or e.name
        return _jerr(msg, e.code)
    if e.code == 404 and not request.path.startswith(("/s/", "/_fc/", "/wiimc")):
        return Response(NOTFOUND_HTML, 404, mimetype="text/html", headers={"Cache-Control": "no-store"})
    return e


class _V1Path:
    """/api/v1/<x> es lo mismo que /api/<x>: la v1 queda fija y la web puede seguir usando /api/."""

    def __init__(self, inner):
        self.inner = inner

    def __call__(self, environ, start_response):
        p = environ.get("PATH_INFO", "")
        if p == "/api/v1" or p.startswith("/api/v1/"):
            environ["PATH_INFO"] = "/api" + p[7:]
        return self.inner(environ, start_response)


app.wsgi_app = _V1Path(app.wsgi_app)


# ---- administrar las keys (solo con sesion) ------------------------------------------
@app.get("/api/keys")
def api_keys_list():
    u, con = current_user(), db()
    rows = con.execute("SELECT id,name,prefix,scope,created,last_used,uses FROM api_keys WHERE user_id=? ORDER BY id DESC", (u["id"],)).fetchall()
    con.close()
    return _nostore(jsonify({"keys": [dict(r) for r in rows], "max": KEY_MAX, "enabled": API_KEYS_ON}))


@app.post("/api/keys")
def api_keys_new():
    u, d = current_user(), _json()
    if not API_KEYS_ON:
        return _err("Las API keys estan desactivadas en este servidor", 403)
    name = re.sub(r"[<>\x00-\x1f]", "", str(d.get("name") or "")).strip()[:40] or "Sin nombre"
    scope = d.get("scope")
    if scope not in ("read", "write"):
        return _err("Elegi el permiso: read (solo lectura) o write (lectura y escritura)")
    if rl_over("keynew:" + u["id"], 20, 3600):
        return _err("Demasiadas keys nuevas, proba mas tarde", 429)
    con = db()
    if con.execute("SELECT COUNT(*) FROM api_keys WHERE user_id=?", (u["id"],)).fetchone()[0] >= KEY_MAX:
        con.close()
        return _err("Maximo %d API keys: revoca alguna antes de crear otra" % KEY_MAX)
    rl_add("keynew:" + u["id"])
    key = "flk_" + secrets.token_urlsafe(30)
    cur = con.execute("INSERT INTO api_keys(user_id,name,prefix,hash,scope,created) VALUES(?,?,?,?,?,?)",
                      (u["id"], name, key[:8], _hash_key(key), scope, time.time()))
    con.commit()
    kid = cur.lastrowid
    con.close()
    return _nostore(jsonify({"id": kid, "key": key, "name": name, "prefix": key[:8], "scope": scope}))


@app.delete("/api/keys/<int:kid>")
def api_keys_del(kid):
    u, con = current_user(), db()
    n = con.execute("DELETE FROM api_keys WHERE id=? AND user_id=?", (kid, u["id"])).rowcount
    con.commit()
    con.close()
    if not n:
        return _err("Esa key no existe", 404)
    return jsonify({"ok": True})


# ---- Emparejar un dispositivo (consola, TV) sin teclear la contrasena ---------------------------------------
# La consola pide un codigo (POST /api/device/code), lo muestra en pantalla y consulta (GET /api/device/poll) mientras
# la persona entra a /pair con su sesion y lo aprueba: ahi se crea una API key propia del dispositivo y la consola la recibe UNA vez.
_DEV = {}  # codigo -> {secret, exp, name, state, key, scope, uname}
_DEV_LOCK = threading.Lock()
DEV_TTL = 600
_DEV_ALPHA = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin 0/O/1/I/L: se lee bien desde el sillon


def _dev_gc(now):
    for c in [c for c, v in _DEV.items() if v["exp"] < now]:
        _DEV.pop(c, None)


@app.post("/api/device/code")
def api_device_code():
    if not (API_KEYS_ON and ACCOUNTS):
        return _err("Las API keys estan desactivadas en este servidor", 403)
    ip = client_ip()
    if rl_over("devcode:" + ip, 20, 3600):
        return _err("Demasiados codigos pedidos, proba mas tarde", 429)
    rl_add("devcode:" + ip)
    name = re.sub(r"[<>\x00-\x1f]", "", str(_json().get("name") or "")).strip()[:30] or "Dispositivo"
    now = time.time()
    with _DEV_LOCK:
        _dev_gc(now)
        if len(_DEV) >= 500:
            return _err("Servidor ocupado, proba en un minuto", 503)
        code = ""
        for _ in range(20):
            code = "".join(secrets.choice(_DEV_ALPHA) for _ in range(8))
            if code not in _DEV:
                break
        secret = secrets.token_hex(16)
        _DEV[code] = {"secret": secret, "exp": now + DEV_TTL, "name": name, "state": "pending", "key": "", "scope": "", "uname": ""}
    return _nostore(jsonify({"code": code[:4] + "-" + code[4:], "device": secret, "expires_in": DEV_TTL, "interval": 3, "path": "/pair"}))


@app.get("/api/device/poll")
def api_device_poll():
    ip = client_ip()
    if rl_over("devpoll:" + ip, 120, 60):
        return _err("Demasiados pedidos", 429)
    rl_add("devpoll:" + ip)
    dev = (request.args.get("device") or "").strip().encode("utf-8", "ignore")
    now = time.time()
    with _DEV_LOCK:
        _dev_gc(now)
        for code, v in list(_DEV.items()):
            if hmac.compare_digest(v["secret"].encode(), dev):
                if v["state"] == "approved":
                    out = {"status": "approved", "key": v["key"], "scope": v["scope"], "name": v["uname"]}
                    _DEV.pop(code, None)  # la key se entrega una sola vez
                    return _nostore(jsonify(out))
                return _nostore(jsonify({"status": "pending", "expires_in": max(0, int(v["exp"] - now))}))
    return _nostore(jsonify({"status": "expired"}))


@app.post("/api/device/approve")
def api_device_approve():
    u, d = current_user(), _json()
    if u is None:
        return _err("Entra con tu cuenta", 401)
    if getattr(g, "_kid", None):
        return _err("Hace falta la sesion, no una API key", 403)
    if rl_over("devappr:" + u["id"], 10, 60):
        return _err("Demasiados intentos, espera un minuto", 429)
    rl_add("devappr:" + u["id"])
    code = re.sub(r"[^A-Z0-9]", "", str(d.get("code") or "").upper())
    scope = d.get("scope") or "write"
    if scope not in ("read", "write"):
        return _err("Elegi el permiso: read (solo lectura) o write (lectura y escritura)")
    if rl_over("keynew:" + u["id"], 20, 3600):
        return _err("Demasiadas keys nuevas, proba mas tarde", 429)
    with _DEV_LOCK:
        _dev_gc(time.time())
        v = _DEV.get(code)
        if not v or v["state"] != "pending":
            return _err("Codigo invalido o vencido", 404)
        v["state"] = "claiming"  # nadie mas puede aprobar el mismo codigo mientras se crea la key
    con = db()
    try:
        if con.execute("SELECT COUNT(*) FROM api_keys WHERE user_id=?", (u["id"],)).fetchone()[0] >= KEY_MAX:
            with _DEV_LOCK:
                v["state"] = "pending"
            return _err("Maximo %d API keys: revoca alguna en Mi cuenta antes de emparejar otro dispositivo" % KEY_MAX)
        rl_add("keynew:" + u["id"])
        key = "flk_" + secrets.token_urlsafe(30)
        con.execute("INSERT INTO api_keys(user_id,name,prefix,hash,scope,created) VALUES(?,?,?,?,?,?)",
                    (u["id"], v["name"], key[:8], _hash_key(key), scope, time.time()))
        con.commit()
    except Exception:  # noqa
        with _DEV_LOCK:
            v["state"] = "pending"
        raise
    finally:
        con.close()
    with _DEV_LOCK:
        v.update(state="approved", key=key, scope=scope, uname=str(u["name"] or ""))
    return _nostore(jsonify({"ok": True, "device": v["name"], "scope": scope}))




@app.get("/pair")
def pair_page():
    return Response(PAIR_HTML, mimetype="text/html", headers={"Cache-Control": "no-store"})


# ---- endpoints pensados para integrar ---------------------------------------------------
@app.get("/api", strict_slashes=False)
def api_index():
    u, b = current_user(), base_url()
    con = db()
    c = _counts(con)
    con.close()
    out = {"name": BRAND, "version": VERSION, "api": "v1", "base": b + "/api/v1", "docs": b + "/api/docs",
           "openapi": b + "/api/v1/openapi.json",
           "auth": {"enabled": bool(API_KEYS_ON and ACCOUNTS), "header": "Authorization: Bearer flk_...",
                    "alternatives": ["X-API-Key: flk_...", "?api_key=flk_... (solo GET: sirve para <audio>, <img> y listas M3U)"],
                    "get_a_key": "Mi cuenta -> API y apps externas"},
           "rate_limit": {"per_minute": API_RPM}, "counts": c, "user": None}
    if u:
        via = "key" if getattr(g, "_kid", None) else "session"
        out["user"] = dict(_udict(u), via=via, scope=g._kscope if via == "key" else "session")
    return _nostore(jsonify(out))


@app.get("/api/list/tracks")
def api_list_tracks():
    lim = max(1, min(_int(request.args.get("limit"), 100), 500))
    off = max(0, _int(request.args.get("offset"), 0))
    order = {"title": "t.title COLLATE NOCASE", "recent": "a.added DESC, t.id DESC",
             "views": "COALESCE(views,0) DESC, t.id", "artist": "r.sort, a.year, a.name, t.disc, t.no, t.ord"}.get(request.args.get("sort"), "t.id")
    wh, args = [], []
    for k, col in (("artist", "r.id"), ("album", "a.id")):
        if request.args.get(k):
            wh.append(col + "=?")
            args.append(_int(request.args.get(k)))
    q = (request.args.get("q") or "").strip()
    if q:
        wh.append("t.title LIKE ? ESCAPE '\\'")
        args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if request.args.get("hires") in ("1", "true"):
        wh.append("(t.sr>44100 OR t.bits>16)")
    if XANY:  # el contenido extra y la musica de juegos no entran en la biblioteca
        wh.append(X_COND)
    w = (" WHERE " + " AND ".join(wh)) if wh else ""
    con = db()
    total = con.execute("SELECT COUNT(*) FROM tracks t JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id" + w, args).fetchone()[0]
    rows = con.execute(TRACK_Q + w + " ORDER BY " + order + " LIMIT ? OFFSET ?", args + [lim, off]).fetchall()
    con.close()
    resp = _nostore(jsonify({"total": total, "limit": lim, "offset": off, "items": [track_json(r) for r in rows]}))
    resp.headers["X-Total-Count"] = str(total)
    return resp


@app.get("/api/random")
def api_random():
    n = max(1, min(_int(request.args.get("n"), 10), 50))
    w = " WHERE (t.sr>44100 OR t.bits>16)" if request.args.get("hires") in ("1", "true") else ""
    if XANY:  # el contenido extra y la musica de juegos no salen al azar
        w += (" AND " if w else " WHERE ") + X_COND
    con = db()
    # TRACK_Q calcula vistas y puntajes por cada tema: se sortean primero los ids (sin eso) y solo para esos se arma la fila.
    ids = [r[0] for r in con.execute("SELECT t.id FROM (SELECT * FROM tracks WHERE missing=0) t" + (" JOIN albums a ON a.id=t.album_id" if XANY else "") + w + " ORDER BY RANDOM() LIMIT ?", (n,))]
    rows = {r["id"]: r for r in con.execute(TRACK_Q + " WHERE t.id IN (%s)" % ",".join("?" * len(ids)), ids)} if ids else {}
    con.close()
    return _nostore(jsonify([track_json(rows[i]) for i in ids if i in rows]))


@app.get("/api/stream/<int:tid>")
def api_stream(tid):
    """Un solo URL por tema: /api/stream/<id>?q=source|flac16|mp3_320|...  (o max_kbps=N para la mejor calidad que entre)."""
    qid = (request.args.get("q") or "").strip()
    mk = _int(request.args.get("max_kbps"), 0)
    if not qid and mk > 0:
        tr = get_track(tid)
        if not tr:
            abort(404)
        opts = options_for(tr)
        fit = [o for o in opts if o["kbps"] <= mk]
        qid = (max(fit, key=lambda o: o["score"]) if fit else min(opts, key=lambda o: o["kbps"]))["id"]
    qid = qid or "source"
    resp = stream(tid, qid, "bin")
    resp.headers["X-Flaco-Quality"] = qid
    return resp


def _q_ok(q):
    """Calidades validas en un .m3u: (source, FLAC 16 bits, MP3, AAC y Opus)."""
    return q in ("source", "flac16") or (q in LADDER_BY_ID and LADDER_BY_ID[q]["group"] in LOSSY_GROUPS)


def stream_url(tr, qid):
    if qid == "source":
        return "/s/%d/source.%s" % (tr["id"], src_ext(tr))
    return "/s/%d/%s.%s" % (tr["id"], qid, LADDER_BY_ID[qid]["ext"])


def _m3u(rows, name):
    q = request.args.get("q") or "source"
    if not _q_ok(q):
        q = "source"
    key = request.args.get("api_key") or ""  # solo si la pidieron con la key en la URL (el reproductor no puede mandar headers)
    b = base_url()
    clean = lambda s: re.sub(r"[\r\n]+", " ", str(s or ""))
    out = ["#EXTM3U", "#PLAYLIST:" + clean(name)]
    for r in rows:
        out.append("#EXTINF:%d,%s - %s" % (round(r["dur"] or 0), clean(r["artist"]), clean(r["title"])))
        out.append(b + stream_url(r, q) + (("?api_key=" + key) if key else ""))
    fn = re.sub(r"[^\w.-]+", "_", clean(name))[:60] or "lista"
    return Response("\n".join(out) + "\n", mimetype="audio/x-mpegurl", headers={"Content-Disposition": 'attachment; filename="%s.m3u"' % fn, "Cache-Control": "no-store"})


@app.get("/api/m3u/album/<int:alid>")
def api_m3u_album(alid):
    u = current_user()
    if not u:  # antes era publico: cualquiera obtenia las URLs directas de todo el album
        return _jerr("Entra con tu cuenta o usa una API key", 401)
    if rl_over("m3u:" + u["id"], 20, 3600):
        return _jerr("Demasiadas listas M3U, proba mas tarde", 429)
    rl_add("m3u:" + u["id"])
    con = db()
    al = con.execute("SELECT name FROM albums WHERE id=?", (alid,)).fetchone()
    if not al:
        con.close()
        abort(404)
    rows = con.execute(TRACK_Q + " WHERE a.id=?" + TRACK_ORDER, (alid,)).fetchall()
    con.close()
    return _m3u(rows, al["name"])


@app.get("/api/m3u/playlist/<int:pid>")
def api_m3u_playlist(pid):
    from .playlists import _pl_get  # import diferido: playlists se carga despues
    u = current_user()
    if not u:
        return _jerr("Entra con tu cuenta o usa una API key", 401)
    con = db()
    pl = _pl_get(con, pid, u["id"])
    rows = con.execute(TRACK_Q + " JOIN playlist_tracks pt ON pt.rel=t.rel WHERE pt.playlist_id=? ORDER BY pt.pos", (pid,)).fetchall()
    con.close()
    return _m3u(rows, pl["name"])


@app.get("/api/m3u/likes")
def api_m3u_likes():
    u = current_user()
    if not u:
        return _jerr("Entra con tu cuenta o usa una API key", 401)
    con = db()
    rows = con.execute(TRACK_Q + " JOIN likes l ON l.rel=t.rel WHERE l.user_id=? ORDER BY l.ts DESC", (u["id"],)).fetchall()
    con.close()
    return _m3u(rows, "Me gusta")


# ---- OpenAPI + documentacion -------------------------------------------------------------
# Formato por linea:  METODO ruta-de-Flask | Grupo | Resumen | parametros de query | campos del cuerpo JSON
# Parametros: nombre[!]:tipo:descripcion;...   (tipo: s texto, i entero, n numero, b si/no, a lista; ! = obligatorio)
# Las rutas que no estan aqui salen igual en la documentacion (se arman solas desde Flask), solo que con un resumen generico.
_DOC_SKIP = ("/api/admin", "/api/auth", "/api/keys", "/api/rescan", "/api/st/", "/api/docs", "/api/openapi.json")
_DOC_BIN = re.compile(r"/(stream|cover|m3u|banner|avatar|plcover|backcover|disc|center[2-4]?|sleeve2?|gate|cdart2?|cdbook|cdinlay|bookpage|ubanner)(/|$)")
_DOC_T = {"s": "string", "i": "integer", "n": "number", "b": "boolean", "a": "array"}


def _doc_fields(spec):
    out = []
    for it in (spec or "").split(";"):
        m = re.match(r"^\s*(\w+)(!?):?([sinba]):(.*)$", it)  # nombre[!][:]tipo:descripcion
        if m:
            out.append((m.group(1), bool(m.group(2)), _DOC_T[m.group(3)], m.group(4).strip()))
    return out


def _openapi():
    b = base_url()
    docs = {}
    for ln in _DOCS.strip().splitlines():
        f = [x.strip() for x in ln.split(" | ")]
        if len(f) >= 3:
            docs[f[0]] = f[1:]
    paths = {}
    for rule in sorted(app.url_map.iter_rules(), key=lambda x: x.rule):
        r = rule.rule
        if not r.startswith("/api") or r.startswith(_DOC_SKIP):
            continue
        for m in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            d = docs.get(m + " " + r)
            tag = d[0] if d else (r.split("/")[2].capitalize() if r.count("/") >= 2 else "Servidor")
            params = []
            for conv, name in re.findall(r"<(?:(\w+):)?(\w+)>", r):
                params.append({"name": name, "in": "path", "required": True, "schema": {"type": "integer" if conv == "int" else "string"}})
            for n, req, t, desc in _doc_fields(d[2] if d and len(d) > 2 else ""):
                params.append({"name": n, "in": "query", "required": req, "description": desc, "schema": {"type": t}})
            op = {"tags": [tag], "summary": (d[1] if d else rule.endpoint.replace("api_", "").replace("_", " ")),
                  "operationId": m.lower() + "_" + re.sub(r"\W+", "_", r[5:]).strip("_"),
                  "parameters": params, "responses": {"200": {"description": "OK"}, "401": {"description": "Falta la key o la sesion"},
                                                       "403": {"description": "Sin permiso (por ejemplo, key de solo lectura)"},
                                                       "429": {"description": "Demasiados pedidos"}},
                  "x-scope": "write" if (m != "GET" and r not in KEY_OPEN_POST) else "read",
                  "x-auth": bool(r.startswith(SOCIAL_PREFIXES) or r.startswith(("/api/m3u/likes", "/api/m3u/playlist")))}
            if _DOC_BIN.search(r):
                op["x-binary"] = True
            body = _doc_fields(d[3] if d and len(d) > 3 else "")
            if body:
                op["requestBody"] = {"required": True, "content": {"application/json": {"schema": {
                    "type": "object", "required": [n for n, req, _t, _d in body if req],
                    "properties": {n: {"type": t, "description": desc} for n, _r, t, desc in body}}}}}
            paths.setdefault(re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", r[4:]) or "/", {})[m.lower()] = op
    return {"openapi": "3.0.3",
            "info": {"title": BRAND + " API", "version": VERSION,
                     "description": "API de " + BRAND + ". Crea una API key en Mi cuenta y mandala como `Authorization: Bearer flk_...`. "
                                    "Keys de solo lectura: explorar, buscar y escuchar. Keys de lectura y escritura: ademas me gusta, playlists, amigos, jams... "
                                    "Las rutas de administracion y de cuenta (clave, sesiones, borrar cuenta) no se pueden usar con una key. "
                                    "Limite: %d pedidos por minuto por key. Los errores son JSON {\"error\": \"...\"}." % API_RPM},
            "servers": [{"url": b + "/api/v1"}],
            "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"},
                                               "apiKeyHeader": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
                                               "apiKeyQuery": {"type": "apiKey", "in": "query", "name": "api_key"}}},
            "security": [{"bearer": []}, {"apiKeyHeader": []}, {"apiKeyQuery": []}],
            "paths": paths}


@app.get("/api/openapi.json")
def api_openapi():
    return _private(jsonify(_openapi()), 0)


@app.get("/api/docs")
def api_docs():
    return Response(API_DOCS_HTML, mimetype="text/html", headers={"Cache-Control": "no-cache"})
