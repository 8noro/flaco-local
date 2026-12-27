"""API local, la misma de FLACo! Desktop (ver API.md): otras apps de tu PC leen qué suena y lo controlan.

Los pedidos al reproductor viajan por un puente: la página pregunta (long-poll) y contesta.
"""
import hashlib
import http.cookiejar
import json
import math
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import DEV_VERSION, VERSION, config

MAX_BODY = 16 * 1024


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


class Bridge:
    def __init__(self):
        self.cv = threading.Condition()
        self.pending, self.waiting, self.page, self.seen, self.n = [], {}, "", 0.0, 0

    def next(self, page, new, wait=25):
        """La página pide trabajo. Manda la última que se cargó."""
        end = time.monotonic() + wait
        with self.cv:
            if new or not self.page:
                self.page = page
                self.cv.notify_all()
            while self.page == page:
                self.seen = time.monotonic()
                if self.pending:
                    return self.pending.pop(0)
                left = end - time.monotonic()
                if left <= 0:
                    break
                self.cv.wait(left)
        return {}

    def reply(self, cid, result):
        with self.cv:
            slot = self.waiting.get(cid)
        if slot:
            slot[1] = result
            slot[0].set()

    def call(self, op, args=None, timeout=8):
        with self.cv:
            if not self.page or time.monotonic() - self.seen > 40:
                raise ApiError("El reproductor no está cargado", 503)
            self.n += 1
            cmd = {"id": self.n, "op": op, "args": args or {}}
            slot = self.waiting[self.n] = [threading.Event(), None]
            self.pending.append(cmd)
            self.cv.notify_all()
        ok = slot[0].wait(timeout)
        with self.cv:
            self.waiting.pop(cmd["id"], None)
            if cmd in self.pending:           # no contestó: que no se ejecute más tarde
                self.pending.remove(cmd)
        if not ok:
            raise ApiError("El reproductor no contestó", 504)
        return slot[1] if isinstance(slot[1], dict) else {}


def _num(v):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _bool(v):
    if v is None or v == "":
        return None
    return v in (True, "true", "1", 1, "on")


def _id(v):
    n = _num(v)
    return int(n) if n is not None and 0 < n < 2 ** 31 else 0


def _ids(a):
    v = a["ids"] if "ids" in a else a.get("id")
    v = v if isinstance(v, list) else re.split(r"\D+", "" if v is None else str(v))
    out = [i for i in map(_id, v[:200]) if i]
    if not out:
        raise ApiError("Falta id (o ids)")
    return out


def clean(op, a):
    """Argumentos ya saneados para la página, o ApiError."""
    if op in ("play", "pause", "toggle", "next", "prev"):
        return {}
    if op in ("seek", "volume"):
        keys = ("position", "delta", "percent") if op == "seek" else ("volume", "delta")
        out = {k: _num(a.get(k)) for k in keys}
        if op == "volume":
            out["mute"] = _bool(a.get("mute"))
        if all(v is None for v in out.values()):
            raise ApiError("Falta position, delta o percent" if op == "seek" else "Falta volume (0 a 1), delta o mute")
        return out
    if op in ("shuffle", "like"):
        return {"on": _bool(a.get("on"))}
    if op == "repeat":
        modes = {"off": 0, "none": 0, "no": 0, "all": 1, "queue": 1, "one": 2, "track": 2, "0": 0, "1": 1, "2": 2}
        m = a.get("mode")
        if m is not None and str(m).lower() not in modes:
            raise ApiError("mode: off, all o one")
        return {"mode": None if m is None else modes[str(m).lower()]}
    if op in ("play-track", "queue-add"):
        ids = _ids(a)
        start = max(0, min(int(_num(a.get("start")) or 0), len(ids) - 1))
        return {"ids": ids, "start": start, "next": bool(_bool(a.get("next")))}
    if op in ("play-album", "play-playlist"):
        if not _id(a.get("id")):
            raise ApiError("Falta id")
        return {"id": _id(a.get("id")), "shuffle": bool(_bool(a.get("shuffle")))}
    raise ApiError("Operación desconocida: " + op[:40], 404)


def _write_secret(path, text):
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):      # el cliente cortó
        pass


class _Server6(_Server):
    address_family = socket.AF_INET6


class Api:
    def __init__(self):
        self.bridge = Bridge()
        self.servers, self.port, self.error = [], 0, ""
        self.window = None          # lo pone la ventana: window(accion) -> visible
        self.visible = lambda: False
        self._app_url = self._opener = None
        self._lock = threading.RLock()
        self._cache = (0.0, None)
        self._fails, self._locked = [], 0.0
        config.ensure_dirs()
        self.token_file = config.CONFIG_DIR / "api-token"
        self.info_file = config.CONFIG_DIR / "api.json"
        try:
            self.token = self.token_file.read_text("utf-8").strip()
        except OSError:
            self.token = ""
        if not re.fullmatch(r"[\w-]{32,}", self.token):
            self.regenerate()

    def regenerate(self):
        self.token = secrets.token_urlsafe(32)
        _write_secret(self.token_file, self.token + "\n")
        self._info()
        return self.token

    def _info(self):
        if not self.servers:
            self.info_file.unlink(missing_ok=True)
            return
        _write_secret(self.info_file, json.dumps({"url": f"http://127.0.0.1:{self.port}", "port": self.port,
                      "token": self.token, "version": VERSION, "dev_version": DEV_VERSION, "pid": os.getpid()}, indent=2) + "\n")

    def status(self):
        on = bool(self.servers)
        return {"listening": on, "port": self.port, "url": f"http://127.0.0.1:{self.port}" if on else "",
                "error": self.error, "infoFile": str(self.info_file)}

    def start(self, app_url=None):
        with self._lock:
            self._app_url = app_url or self._app_url
            self.stop()
            c = config.load()["api"]
            self.error = ""
            if c["enabled"]:
                self.port = int(c["port"])
                handler = type("H", (_Handler,), {"api": self})
                for cls, host in ((_Server, "127.0.0.1"), (_Server6, "::1")):
                    try:
                        s = cls((host, self.port), handler)
                    except (OSError, OverflowError) as e:
                        if host == "127.0.0.1":
                            self.error = f"No pude usar el puerto {self.port} ({getattr(e, 'strerror', None) or e})"
                            break
                        continue
                    threading.Thread(target=s.serve_forever, daemon=True).start()
                    self.servers.append(s)
            self._info()

    def stop(self):
        with self._lock:
            old, self.servers = self.servers, []
            for s in old:
                s.shutdown()
                s.server_close()
            self._info()

    # ---- lo que se lee ----
    def state(self):
        at, st = self._cache
        if st and time.monotonic() - at < 0.4:
            return st
        try:
            r = self.bridge.call("state", timeout=4)
        except ApiError:
            r = {}
        st = {"ready": True, **r} if r.get("ready") else {"ready": False, "playing": False, "id": 0}
        album = st.get("album_id") or 0
        st.update(server="local", server_url="", offline=False, online=True,
                  cover=f"http://127.0.0.1:{self.port}/v1/cover/{album if album > 0 else 'cd'}" if album > 0 or album == -1 else "",
                  at=int(time.time() * 1000), window={"visible": self.visible()}, app={"version": VERSION, "dev_version": DEV_VERSION})
        self._cache = (time.monotonic(), st)
        return st

    def run(self, op, args):
        out = self.bridge.call(op, clean(op, args), timeout=15 if op.startswith("play-") else 8)
        self._cache = (0.0, None)
        if out.get("error"):
            raise ApiError(out["error"], 409)
        return out

    def app_get(self, path):
        """Un pedido a la propia app (búsqueda y tapas), con su sesión."""
        base = self._app_url.split("/?")[0]
        try:
            if not self._opener:
                op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                 urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
                op.open(self._app_url, timeout=8).close()
                self._opener = op
            with self._opener.open(base + path, timeout=8) as r:
                return r.read(), r.headers.get_content_type()
        except urllib.error.HTTPError as e:
            raise ApiError("No existe" if e.code == 404 else f"La app contestó {e.code}", e.code if e.code == 404 else 502)
        except OSError:
            raise ApiError("La app no contestó", 502)

    def search(self, q):
        j = json.loads(self.app_get("/api/search?q=" + urllib.parse.quote(q))[0])
        pick = lambda key, n, fields: [{f: x.get(f) for f in fields.split()} for x in (j.get(key) or [])[:n]]
        return {"artists": pick("artists", 8, "id name"), "albums": pick("albums", 24, "id name artist artist_id year"),
                "tracks": pick("tracks", 40, "id title artist album album_id dur")}


class _Handler(BaseHTTPRequestHandler):
    api = None
    timeout = 30
    server_version = "FLACoLocal"

    def log_message(self, *a):
        pass

    def send(self, status, body, kind="application/json; charset=utf-8", extra=None):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        for k, v in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", **self.cors, **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        self.cors = {}
        try:
            self.route()
        except ApiError as e:
            self.send(e.status, {"ok": False, "error": str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as e:
            print("api:", repr(e))
            self.send(500, {"ok": False, "error": "Error"})

    do_GET = do_POST = do_OPTIONS = handle_any

    def route(self):
        api = self.api
        if not re.fullmatch(rf"(127\.0\.0\.1|localhost|\[::1\])(:{api.port})?", self.headers.get("Host", ""), re.I):
            raise ApiError("Host no permitido", 403)
        origin = self.headers.get("Origin")
        if origin:
            if origin not in config.load()["api"]["origins"]:
                raise ApiError("Origen no permitido (agregalo a api.origins en config.json si es tuyo)", 403)
            self.cors = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
            if self.command == "OPTIONS":
                return self.send(204, b"", extra={"Access-Control-Allow-Headers": "authorization, content-type, x-flaco-token",
                                                  "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Max-Age": "600"})
        url = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(url.query))
        now = time.monotonic()
        auth = self.headers.get("Authorization", "")
        token = q.pop("token", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
        elif self.headers.get("X-Flaco-Token"):
            token = self.headers["X-Flaco-Token"].strip()
        digest = lambda s: hashlib.sha256(s.encode("utf-8", "replace")).digest()
        if not token or not secrets.compare_digest(digest(token), digest(api.token)):
            # El bloqueo es solo para quien prueba tokens inválidos: un cliente con token válido
            # (el numpad, el widget, un script) sigue funcionando aunque otro esté fallando.
            if now < api._locked:
                raise ApiError("Demasiados intentos con token inválido; esperá un minuto", 429)
            api._fails = [t for t in api._fails if now - t < 60] + [now]
            if len(api._fails) >= 10:
                api._locked, api._fails = now + 60, []
                raise ApiError("Demasiados intentos con token inválido; esperá un minuto", 429)
            return self.send(401, {"ok": False, "error": "Falta el token o no es válido (Authorization: Bearer <token>)"},
                             extra={"WWW-Authenticate": "Bearer"})
        path = url.path.rstrip("/") or "/"
        reply = lambda d: self.send(200, {"ok": True, **d})
        if self.command == "GET":
            if path in ("/", "/v1", "/v1/ping"):
                return reply({"app": "flaco-local", "version": VERSION, "dev_version": DEV_VERSION, "api": 1})
            if path == "/v1/status":
                return reply(api.state())
            if path == "/v1/queue":
                return reply(api.bridge.call("queue"))
            if path == "/v1/search":
                text = q.get("q", "").strip()[:120]
                if not text:
                    raise ApiError("Falta q")
                return reply(api.search(text))
            cover = re.fullmatch(r"/v1/cover/(cd|\d{1,10})", path)
            if cover:
                data, kind = api.app_get(f"/api/cover/album/{-1 if cover[1] == 'cd' else cover[1]}?s=640")
                return self.send(200, data, kind)
            if path == "/v1/events":
                return self.events()
            raise ApiError("No existe", 404)
        if self.command != "POST":
            raise ApiError("Método no permitido", 405)
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError("Content-Length inválido")
        if not 0 <= size <= MAX_BODY:
            raise ApiError("Cuerpo demasiado grande", 413)
        raw = self.rfile.read(size).strip()
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            raise ApiError("El cuerpo tiene que ser JSON")
        args = {**q, **(body if isinstance(body, dict) else {})}
        if not path.startswith("/v1/"):
            raise ApiError("No existe", 404)
        op = path[4:]
        if op == "window":
            action = str(args.get("action") or "toggle")
            if action not in ("show", "hide", "toggle"):
                raise ApiError("action: show, hide o toggle")
            if not api.window:
                raise ApiError("No hay ventana propia", 409)
            return reply({"visible": api.window(action)})
        if op == "server":
            raise ApiError("FLACo! Local no tiene servidores para cambiar", 409)
        return reply(api.run(op, args))

    def events(self):
        """Server-Sent Events: el estado al conectarse y cada vez que cambia."""
        api = self.api
        self.send_response(200)
        for k, v in {"Content-Type": "text/event-stream", "Cache-Control": "no-store", **self.cors}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b"retry: 3000\n\n")
        server, token, last, beat = self.server, api.token, None, 0
        while server in api.servers and token == api.token:
            st = api.state()
            sig = [st.get(k) for k in ("ready", "id", "playing", "shuffle", "repeat", "liked", "idx")] + [round((st.get("vol") or 0) * 100)]
            beat += 1
            if sig != last or beat % 10 == 0:
                name = "status" if sig != last else "sync"
                data = json.dumps({"ok": True, **st}, ensure_ascii=False, separators=(",", ":"))
                self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())
                last = sig
            elif beat % 5 == 0:
                self.wfile.write(b": ping\n\n")
            self.wfile.flush()
            time.sleep(1)
