"""Logs del servidor (admin -> Logs): buffer en memoria + archivo rotativo opcional."""
from __future__ import annotations

import logging
import logging.handlers
import re
import threading
import time
import traceback
from collections import deque

from flask import g, request

from .config import DATA_DIR, _env, log
from .settings import settings_all
from .flask_app import app


# ----------------------------------------------------------------------------
# Logs del servidor (admin -> Logs): buffer en memoria + archivo rotativo opcional
# Niveles: 1 errores | 2 + avisos | 3 + eventos y escrituras | 4 + todos los GET | 5 + debug y ruido
# ----------------------------------------------------------------------------
LOG_LINES = max(500, min(50000, int(_env("OS_LOG_LINES", "5000"))))  # entradas que se guardan en memoria
LOG_NAMES = {1: "ERR", 2: "WARN", 3: "INFO", 4: "REQ", 5: "DBG"}
LOGBUF = deque(maxlen=LOG_LINES)
_LOGLOCK = threading.Lock()
_LOGSEQ = [0]
_LOGCFG = {"level": min(5, max(1, int(_env("OS_LOG_LEVEL", "4")))), "disk": _env("OS_LOG_DISK", "0").strip().lower() in ("1", "true", "yes", "on")}
_DISKLOG = logging.getLogger("flaco.disklog")
_DISKLOG.propagate = False
_DISKLOG.setLevel(logging.INFO)
_DISKH = [None]
LOG_FILE = lambda: DATA_DIR / "logs" / "flaco.log"  # noqa: E731
_LOG_SECRET_Q = re.compile(r"(?i)\b(key|api_key|apikey|token|password|pass|pw|auth|secret|invite|code|sid)=([^&]*)")
_LOG_NOISY_PRE = ("/api/cover", "/api/backcover", "/api/disc", "/api/center", "/api/sleeve", "/api/cdart", "/api/gate", "/api/cdbook", "/api/cdinlay", "/api/bookpage", "/api/shape", "/_fc/", "/icon-", "/healthz", "/api/time", "/sw.js", "/manifest", "/api/me", "/api/st/")
_LOG_SLOW_SKIP = ("/s/", "/api/stream", "/api/admin/donation", "/wiimc")


def _log_ts(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)) + (".%03d" % int((t % 1) * 1000))


def _log_text(e):
    """Una entrada como linea de texto (copiar, descargar y archivo)."""
    h = "%s %-4s " % (_log_ts(e["t"]), LOG_NAMES.get(e["l"], "?"))
    if e["k"] == "req":
        t = h + e["m"]
        if e.get("u") is not None:
            t += " user=%s ip=%s" % (e.get("u") or "-", e.get("ip") or "?")
        if e.get("ua"):
            t += ' ua="%s"' % e["ua"]
        if e.get("x"):
            t += " | " + e["x"]
        return t
    t = h + e["m"].replace("\n", "\n    ")
    if e.get("src"):
        t += "  [%s]" % e["src"]
    return t


def _log_add(lvl, kind, msg, **f):
    if lvl > _LOGCFG["level"]:
        return
    with _LOGLOCK:
        _LOGSEQ[0] += 1
        e = {"id": _LOGSEQ[0], "t": round(time.time(), 3), "l": lvl, "k": kind, "m": msg}
        e.update({k: v for k, v in f.items() if v is not None})
        LOGBUF.append(e)
    if _DISKH[0] is not None:
        try:
            _DISKLOG.info(_log_text(e))
        except Exception:  # noqa
            pass


class _BufHandler(logging.Handler):
    """Mete todo lo que sale por `logging` (los log.info/warning/error de siempre, Flask, waitress...) en el buffer."""

    def emit(self, r):
        try:
            if r.name.startswith("flaco.disklog"):
                return
            lv = r.levelno
            if lv >= logging.ERROR:
                l = 1
            elif lv >= logging.WARNING:
                l = 2
            elif lv >= logging.INFO:
                if r.name == "werkzeug":
                    return  # el server de desarrollo repite cada pedido: ya los registramos nosotros
                l = 3
            else:
                if not r.name.startswith(("flaco", "__main__")):
                    return  # debug de librerias externas: puro ruido
                l = 5
            msg = r.getMessage()
            if r.exc_info:
                msg += "\n" + "".join(traceback.format_exception(*r.exc_info)).rstrip()
            _log_add(l, "log", msg[:8000], src=r.name)
        except Exception:  # noqa
            pass


_BUFH = _BufHandler()


def _log_install():
    """Se llama una vez desde main(), despues de logging.basicConfig."""
    root = logging.getLogger()
    if _BUFH not in root.handlers:
        root.addHandler(_BUFH)
    for h in root.handlers:
        if h is not _BUFH:
            h.setLevel(logging.INFO)  # la consola/journal sigue en INFO; el debug solo va al buffer
    logging.getLogger("flaco").setLevel(logging.DEBUG)


def _log_disk(on):
    """Prende o apaga el archivo rotativo (5 MB x 4). Devuelve None si salio bien, o el texto del error."""
    if on and _DISKH[0] is None:
        try:
            f = LOG_FILE()
            f.parent.mkdir(parents=True, exist_ok=True)
            h = logging.handlers.RotatingFileHandler(str(f), maxBytes=5 << 20, backupCount=4, encoding="utf-8")
            h.setFormatter(logging.Formatter("%(message)s"))
            _DISKLOG.addHandler(h)
            _DISKH[0] = h
        except OSError as e:
            return str(e)
    elif not on and _DISKH[0] is not None:
        _DISKLOG.removeHandler(_DISKH[0])
        try:
            _DISKH[0].close()
        except Exception:  # noqa
            pass
        _DISKH[0] = None
    _LOGCFG["disk"] = _DISKH[0] is not None
    return None


def _log_cfg_load():
    """Lee lo que el admin dejo guardado (nivel de captura y archivo) y lo aplica. Se llama una vez al arrancar."""
    st = settings_all()
    if st.get("log_level", "").isdigit():
        _LOGCFG["level"] = min(5, max(1, int(st["log_level"])))
    want = st["log_disk"] == "1" if "log_disk" in st else _LOGCFG["disk"]
    err = _log_disk(want)
    if err:
        log.warning("No pude abrir el archivo de logs (%s)", err)


@app.before_request
def _log_t0():
    g._t0 = time.perf_counter()


def _log_size(n):
    return "%dB" % n if n < 1024 else ("%.1fKB" % (n / 1024) if n < 1 << 20 else "%.1fMB" % (n / (1 << 20)))


@app.after_request
def _log_request(resp):
    from .accounts import client_ip, current_user  # import diferido: accounts se carga despues
    try:
        p = request.path
        if p.startswith("/api/admin/log"):
            return resp  # el propio visor (se consulta cada 2 s) no se registra
        st, me = resp.status_code, request.method
        ms = int((time.perf_counter() - getattr(g, "_t0", time.perf_counter())) * 1000)
        rng = request.headers.get("Range", "")
        if st >= 500:
            lvl = 1
        elif st >= 400 or (ms >= 3000 and not p.startswith(_LOG_SLOW_SKIP)):
            lvl = 2
        elif me not in ("GET", "HEAD", "OPTIONS"):
            lvl = 3
        elif me == "OPTIONS" or p.startswith(_LOG_NOISY_PRE) or (rng and not rng.replace(" ", "").startswith("bytes=0-")):
            lvl = 5
        else:
            lvl = 4
        if lvl > _LOGCFG["level"]:
            return resp
        u = getattr(g, "_user", None) if hasattr(g, "_user") else current_user()
        q = _LOG_SECRET_Q.sub(r"\1=***", request.query_string.decode("utf-8", "replace"))[:300]
        full = p[:300] + ("?" + q if q else "")
        n = resp.content_length
        msg = "%s %s %d %dms%s%s" % (me, full, st, ms, (" " + _log_size(n)) if n else "", " LENTO" if (ms >= 3000 and st < 400 and lvl == 2) else "")
        x = []
        if rng:
            x.append("range=" + rng[:60])
        if request.headers.get("Referer"):
            x.append("ref=" + request.headers["Referer"][:160])
        if resp.mimetype:
            x.append("tipo=" + resp.mimetype)
        if request.content_length:
            x.append("in=" + _log_size(request.content_length))
        if getattr(g, "_kid", None):
            x.append("via=api-key")
        _log_add(lvl, "req", msg, me=me, p=full, s=st, ms=ms, u=(u["id"] if u else ""), ip=client_ip(),
                 ua=(request.headers.get("User-Agent") or "")[:200], x=" · ".join(x))
    except Exception:  # noqa
        pass  # un fallo del registro nunca debe romper un pedido
    return resp
