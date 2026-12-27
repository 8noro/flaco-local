"""Helpers HTTP (cabeceras de cache, URL base) y /healthz."""
from __future__ import annotations

import json

from flask import request

from .config import PUBLIC_URL
from .flask_app import app


def _nostore(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _private(resp, age=3600):
    resp.headers["Cache-Control"] = "private, max-age=%d" % age  # que Cloudflare no lo cachee en el borde
    return resp


_STATIC = {}


def static_page(html, mimetype="text/html"):
    """Pagina estatica grande (modern.html): ETag + gzip precomprimido una sola vez. Con If-None-Match devuelve 304 sin cuerpo."""
    import gzip
    import hashlib
    from flask import Response
    ent = _STATIC.get(id(html))
    if ent is None:
        raw = html.encode("utf-8")
        ent = _STATIC[id(html)] = (raw, gzip.compress(raw, 9), '"%s"' % hashlib.sha1(raw).hexdigest()[:20])
    raw, gz, etag = ent
    h = {"Cache-Control": "no-cache", "ETag": etag, "Vary": "Accept-Encoding"}
    if etag in (request.headers.get("If-None-Match") or ""):
        return Response(status=304, headers=h)
    if "gzip" in (request.headers.get("Accept-Encoding") or "").lower():
        h["Content-Encoding"] = "gzip"
        return Response(gz, mimetype=mimetype, headers=h)
    return Response(raw, mimetype=mimetype, headers=h)


def base_url():
    proto = request.headers.get("X-Forwarded-Proto") or request.scheme
    return "%s://%s" % (proto.split(",")[0].strip(), request.host)


def share_base():
    """Base absoluta para og:image / og:url. Detras de Cloudflare/tunel el servidor ve http aunque el visitante entre por https;
    WhatsApp se queja de imagen y URL en http. Orden: OS_PUBLIC_URL > cabecera CF-Visitor > base_url() (la de siempre)."""
    if PUBLIC_URL:
        return PUBLIC_URL
    b = base_url()
    if b.startswith("http://"):
        try:
            if (json.loads(request.headers.get("CF-Visitor") or "{}").get("scheme") or "") == "https":
                return "https://" + b[7:]
        except (ValueError, AttributeError):
            pass
    return b


@app.get("/healthz")
def healthz():
    return "ok"
