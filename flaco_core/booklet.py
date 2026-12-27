"""Cuadernillo del CD (3.8): paginas OPCIONALES, tantas como tenga el disco.

El «interior del cuadernillo» de siempre (`cdbook`) sigue siendo una sola imagen que se ve dentro de la tapa del jewel case.
Esto es aparte y opcional: el album puede tener las paginas del cuadernillo, en orden (la tapa primero, la contratapa al final),
y el visor las muestra como un librito que se hojea. Sin paginas, todo sigue igual que antes.

    GET    /api/bookpage/<id>/<n>[?w=240]                   pagina n (1, 2, 3...) a tamano completo o en miniatura (w)
    POST   /api/admin/album/<id>/bookpage[?n=k]             sin n agrega al final; con n reemplaza esa pagina (cuerpo = imagen)
    DELETE /api/admin/album/<id>/bookpage/<n>               quita la pagina n (las siguientes suben un lugar)
    POST   /api/admin/album/<id>/booklet/move {from, to}    cambia una pagina de lugar
    DELETE /api/admin/album/<id>/booklet                    quita todo el cuadernillo

El album trae `bk`: lista con la version (para romper la cache) de cada pagina, en orden. Vacia = sin cuadernillo.
Las paginas se guardan como las demas imagenes (kind `albp`, clave `<album>_<n>`), sin base de datos.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import threading
import time

from flask import Response, jsonify, request, send_file

from .config import FFMPEG, log
from .db import db
from .flask_app import app
from .accounts import _err, _json
from .images import _IMG, _img_name, _read_image, _send_img, img_dir, img_map, save_image
from .web import _private

KIND = "albp"
BK_MAX = 120  # paginas por cuadernillo (un cuadernillo real rara vez pasa de 40)
BK_PX = 1600  # ancho maximo guardado de cada pagina
_LOCK = threading.Lock()
_NAME = re.compile(r"^albp_(\d+)_(\d+)\.jpg$")
_IDX = {"m": None, "idx": {}}
_TICK = [0]


def _stamp(alid, ks):
    """La version de una pagina es la fecha de su archivo (en segundos). Si se mueven o reemplazan varias en el mismo segundo, dos paginas
    podrian quedar con la misma version y el navegador (que guarda la imagen 10 min) mostraria la vieja: a cada archivo tocado se le pone
    una fecha propia, siempre mayor que la anterior."""
    for k in ks:
        p = _path(alid, k)
        if p.is_file():
            _TICK[0] = max(_TICK[0] + 1, int(time.time()))
            try:
                os.utime(p, (_TICK[0], _TICK[0]))
            except OSError:
                pass


def _key(alid, n):
    return "%d_%d" % (alid, n)


def _path(alid, n):
    return img_dir() / _img_name(KIND, _key(alid, n))


def _index():
    """{album: {n: version}} armado a partir del mapa de imagenes (que ya se refresca solo cada 10 s o al escribir)."""
    m = img_map()
    if _IDX["m"] is not m:
        idx = {}
        for name, v in m.items():
            r = _NAME.match(name)
            if r:
                idx.setdefault(int(r.group(1)), {})[int(r.group(2))] = v
        _IDX.update(m=m, idx=idx)
    return _IDX["idx"]


def booklet_versions(alid):
    """Version de cada pagina, en orden. Un hueco (archivo borrado a mano) queda en 0 y el visor lo muestra en blanco."""
    pages = _index().get(alid)
    if not pages:
        return []
    return [pages.get(i, 0) for i in range(1, max(pages) + 1)]


def _drop_thumbs(alid, n=None):
    d = img_dir() / "bkthumb"
    try:
        for p in d.glob("albp_%d_%s_*.jpg" % (alid, n if n else "*")):
            try:
                p.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _flush():
    _IMG["ts"] = 0.0


def _exists(alid):
    con = db()
    try:
        return bool(con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone())
    finally:
        con.close()


def _out(alid, extra=None):
    _flush()
    r = {"ok": True, "pages": booklet_versions(alid)}
    if extra:
        r.update(extra)
    return jsonify(r)


def _thumb(alid, n, w):
    """Miniatura en cache (la vista de todas las paginas no tiene que bajar 40 imagenes grandes). None si no se pudo."""
    src = _path(alid, n)
    w = max(120, min(800, (w + 39) // 80 * 80))
    d = img_dir() / "bkthumb"
    out = d / ("albp_%d_%d_%d_%d.jpg" % (alid, n, int(src.stat().st_mtime), w))
    if out.is_file():
        return out
    tmp = d / (".t_%s.jpg" % secrets.token_hex(4))
    try:
        d.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", "scale='min(%d,iw)':-2" % w,
                            "-frames:v", "1", "-q:v", "5", str(tmp)], capture_output=True, timeout=30)
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 200:
            log.warning("miniatura de cuadernillo %s: ffmpeg fallo: %s", out.name, (r.stderr or b"")[-200:].decode("utf-8", "replace"))
            return None
        os.replace(tmp, out)
        return out
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("miniatura de cuadernillo %s: %s", out.name, e)
        return None
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


@app.get("/api/bookpage/<int:alid>/<int:n>")
def api_bookpage(alid, n):
    w = request.args.get("w", type=int)
    if w and _path(alid, n).is_file():
        t = _thumb(alid, n, w)
        if t:
            return _private(send_file(str(t), mimetype="image/jpeg", conditional=True), 600)
    return _send_img(KIND, _key(alid, n))


@app.post("/api/admin/album/<int:alid>/bookpage")
def admin_album_bookpage(alid):
    """Agrega una pagina al final, o con ?n=k reemplaza la pagina k (el cuerpo es la imagen)."""
    n = request.args.get("n", type=int)
    if not _exists(alid):
        return _err("Ese álbum no existe", 404)
    data, err = _read_image()
    if err:
        return err
    with _LOCK:
        cur = len(booklet_versions(alid))
        if n is None:
            n = cur + 1
            if n > BK_MAX:
                return _err("El cuadernillo admite hasta %d páginas" % BK_MAX)
        elif n < 1 or n > cur:
            return _err("Esa página no existe", 400)
        if not save_image(KIND, _key(alid, n), data, "fit", BK_PX):
            return _err("No pude procesar esa imagen")
        _drop_thumbs(alid, n)
        _stamp(alid, [n])
        return _out(alid, {"n": n})


@app.delete("/api/admin/album/<int:alid>/bookpage/<int:n>")
def admin_album_bookpage_del(alid, n):
    with _LOCK:
        top = len(booklet_versions(alid))
        if n < 1 or n > top:
            return _err("Esa página no existe", 404)
        try:
            _path(alid, n).unlink()
        except OSError:
            pass
        for k in range(n + 1, top + 1):  # las siguientes suben un lugar
            try:
                os.replace(_path(alid, k), _path(alid, k - 1))
            except OSError:
                pass
        for k in range(n, top + 1):
            _drop_thumbs(alid, k)
        _stamp(alid, range(n, top))
        return _out(alid)


@app.post("/api/admin/album/<int:alid>/booklet/move")
def admin_album_booklet_move(alid):
    """{from, to}: lleva la pagina `from` al lugar `to` (las demas se acomodan)."""
    j = _json()
    try:
        a, b = int(j.get("from")), int(j.get("to"))
    except (TypeError, ValueError):
        return _err("Faltan from y to", 400)
    with _LOCK:
        top = len(booklet_versions(alid))
        if not (1 <= a <= top and 1 <= b <= top):
            return _err("Esa página no existe", 400)
        if a != b:
            order = list(range(1, top + 1))
            order.insert(b - 1, order.pop(a - 1))
            tag, tmp = secrets.token_hex(4), {}
            try:
                for new, old in enumerate(order, 1):  # dos pasos para no pisar ninguna
                    if _path(alid, old).is_file():
                        t = img_dir() / (".mv_%s_%d.tmp" % (tag, new))
                        os.replace(_path(alid, old), t)
                        tmp[new] = t
                for new, t in tmp.items():
                    os.replace(t, _path(alid, new))
            except OSError as e:
                log.warning("cuadernillo %s: no pude reordenar: %s", alid, e)
                for new, t in tmp.items():  # lo que quedo a medias vuelve a su lugar de pagina para no perderlo
                    if t.is_file() and not _path(alid, new).is_file():
                        try:
                            os.replace(t, _path(alid, new))
                        except OSError:
                            pass
                return _err("No pude cambiar el orden", 500)
            for k in range(1, top + 1):
                _drop_thumbs(alid, k)
            _stamp(alid, range(min(a, b), max(a, b) + 1))
        return _out(alid)


@app.delete("/api/admin/album/<int:alid>/booklet")
def admin_album_booklet_del(alid):
    with _LOCK:
        for k in range(1, len(booklet_versions(alid)) + 1):
            try:
                _path(alid, k).unlink()
            except OSError:
                pass
        _drop_thumbs(alid)
        return _out(alid)
