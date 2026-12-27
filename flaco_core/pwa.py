"""PWA: manifest, service worker e iconos."""
from __future__ import annotations

import json
import math

from flask import Response, abort

from .config import BRAND
from .pages import SW_JS
from .flask_app import app


# ----------------------------------------------------------------------------
# PWA: manifest, service worker e iconos (para instalar como app en movil y escritorio)
# ----------------------------------------------------------------------------
_ICONS = {}


def make_icon(size, maskable=False):
    import struct
    import zlib
    key = (size, maskable)
    if key in _ICONS:
        return _ICONS[key]
    bg, ink, acc = (19, 16, 24), (11, 10, 14), (143, 139, 255)
    scale = 0.34 if maskable else 0.43  # el area segura de los iconos "maskable" es mas chica
    rows = []
    ss = 2  # supersampling 2x2 para suavizar bordes
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            r = g_ = b = 0
            for sy in range(ss):
                for sx in range(ss):
                    dx = ((x + (sx + 0.5) / ss) / size - 0.5)
                    dy = ((y + (sy + 0.5) / ss) / size - 0.5)
                    d = math.hypot(dx, dy) / scale * 0.5  # 0.5 = borde del disco
                    if d > 0.5:
                        c = bg
                    elif d < 0.016:
                        c = bg
                    elif d < 0.17:
                        c = acc
                    elif d < 0.2:
                        c = (30, 26, 38)
                    else:
                        c = ink if int(d * 70) % 2 == 0 else (27, 24, 34)
                    r += c[0]
                    g_ += c[1]
                    b += c[2]
            row += bytes((r // 4, g_ // 4, b // 4))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    _ICONS[key] = png
    return png


@app.get("/icon-<name>.png")
def pwa_icon(name):
    spec = {"192": (192, False), "512": (512, False), "maskable": (512, True)}.get(name)
    if not spec:
        abort(404)
    return Response(make_icon(*spec), mimetype="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/manifest.webmanifest")
def pwa_manifest():
    m = {"name": BRAND, "short_name": BRAND, "description": "Tu m\u00fasica, en la mejor calidad que aguante tu conexi\u00f3n",
         "start_url": "/", "scope": "/", "display": "standalone", "orientation": "any", "background_color": "#131018", "theme_color": "#131018",
         "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                   {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                   {"src": "/icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
         "shortcuts": [{"name": "Buscar", "url": "/#/search"}, {"name": "Biblioteca", "url": "/#/library"}]}
    return Response(json.dumps(m), mimetype="application/manifest+json", headers={"Cache-Control": "no-cache"})




@app.get("/sw.js")
def pwa_sw():
    return Response(SW_JS, mimetype="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})


# ----------------------------------------------------------------------------
# CLI / servicio
# ----------------------------------------------------------------------------
