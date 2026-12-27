"""Fotos de perfil, artista y banner."""
from __future__ import annotations

import hashlib
import os
import secrets
import subprocess
import time
from pathlib import Path

from flask import Response, abort, jsonify, request, send_file

from .config import DATA_DIR, FFMPEG, log
from .db import db
from .flask_app import app
from .web import _private
from .accounts import _err, current_user, rl_add, rl_over


# ----------------------------------------------------------------------------
# Tanda 2A: fotos (perfil / artista / banner), views, puntajes, comentarios y feedback
# ----------------------------------------------------------------------------
IMG_MAX_MB = 5
_IMG = {"ts": 0.0, "m": {}}


def img_dir() -> Path:
    return DATA_DIR / "img"


def _img_name(kind, key, ext="jpg"):
    if kind in ("user", "ub"):  # el id de usuario puede traer caracteres raros: se guarda su hash
        key = hashlib.sha1(str(key).encode()).hexdigest()[:16]
    return "%s_%s.%s" % (kind, key, ext)


def img_map():
    # nombre de archivo -> mtime (sirve de version para romper la cache del navegador); se refresca cada 10 s o al escribir
    now = time.time()
    if now - _IMG["ts"] < 10:
        return _IMG["m"]
    m = {}
    try:
        for e in os.scandir(img_dir()):
            if e.name.endswith((".jpg", ".gif")):
                m[e.name] = int(e.stat().st_mtime)
    except OSError:
        pass
    _IMG.update(ts=now, m=m)
    return m


def img_v(kind, key):
    m = img_map()
    return max(m.get(_img_name(kind, key), 0), m.get(_img_name(kind, key, "gif"), 0))


def img_remove(kind, key):
    for ext in ("jpg", "gif"):
        try:
            (img_dir() / _img_name(kind, key, ext)).unlink()
        except OSError:
            pass
    _IMG["ts"] = 0.0


def _img_ok(b):
    return (b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" or b[:6] in (b"GIF87a", b"GIF89a")
            or (b[:4] == b"RIFF" and b[8:12] == b"WEBP"))


def save_image(kind, key, data, mode, px=512):
    # recorta (cuadrado centrado o banner 3:1), redimensiona y guarda como JPG; devuelve True si salio bien
    img_dir().mkdir(parents=True, exist_ok=True)
    if kind == "user" and data[:6] in (b"GIF87a", b"GIF89a") and _save_gif(kind, key, data, min(px, 256)):
        return True  # GIF animado: se conserva animado (otro archivo .gif)
    out = img_dir() / _img_name(kind, key)
    tag = secrets.token_hex(4)
    src, tmp = img_dir() / (".in_" + tag), img_dir() / (".out_%s.jpg" % tag)
    if mode == "square":
        vf = "crop='min(iw,ih)':'min(iw,ih)',scale=%d:%d" % (px, px)
    elif mode == "fit":  # sin recortar: conserva la proporcion original (solo achica si pasa de px de ancho)
        vf = "scale='min(%d,iw)':-2" % px
    else:
        vf = "scale=1500:500:force_original_aspect_ratio=increase,crop=1500:500"
    try:
        src.write_bytes(data)
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", vf,
                            "-frames:v", "1", "-q:v", "3", str(tmp)], capture_output=True, timeout=40)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 500:
            log.warning("imagen %s: ffmpeg fallo: %s", out.name, (r.stderr or b"")[-300:].decode("utf-8", "replace"))
            return False
        os.replace(tmp, out)
        try:
            (img_dir() / _img_name(kind, key, "gif")).unlink()
        except OSError:
            pass
        _IMG["ts"] = 0.0
        return True
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("imagen %s: %s", out.name, e)
        return False
    finally:
        for p in (src, tmp):
            try:
                p.unlink()
            except OSError:
                pass


def _save_gif(kind, key, data, px):
    tag = secrets.token_hex(4)
    src, tmp = img_dir() / (".in_" + tag), img_dir() / (".out_%s.gif" % tag)
    vf = ("crop='min(iw,ih)':'min(iw,ih)',fps=15,scale=%d:%d:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer" % (px, px))
    try:
        src.write_bytes(data)
        r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", vf, "-loop", "0", str(tmp)],
                           capture_output=True, timeout=60)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 200 or tmp.stat().st_size > 6 << 20:
            return False  # si falla o queda enorme, se usa el JPG de siempre
        os.replace(tmp, img_dir() / _img_name(kind, key, "gif"))
        try:
            (img_dir() / _img_name(kind, key)).unlink()
        except OSError:
            pass
        _IMG["ts"] = 0.0
        return True
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("gif %s: %s", key, e)
        return False
    finally:
        for p in (src, tmp):
            try:
                p.unlink()
            except OSError:
                pass


def _read_image():
    ct = (request.content_type or "").lower()
    if not ct.startswith("image/"):
        return None, _err("Sube una imagen (JPG, PNG, WebP o GIF)")
    data = request.stream.read((IMG_MAX_MB << 20) + 1)
    if len(data) > IMG_MAX_MB << 20:
        return None, _err("La imagen supera los %d MB" % IMG_MAX_MB, 413)
    if not _img_ok(data):
        return None, _err("Ese archivo no parece una imagen válida (JPG, PNG, WebP o GIF)")
    return data, None


def _send_img(kind, key):
    g = img_dir() / _img_name(kind, key, "gif")
    if g.is_file():
        return _private(send_file(str(g), mimetype="image/gif", conditional=True), 600)
    p = img_dir() / _img_name(kind, key)
    if not p.is_file():
        return Response("", 404, headers={"Cache-Control": "private, max-age=120"})
    return _private(send_file(str(p), mimetype="image/jpeg", conditional=True), 600)


@app.post("/api/me/avatar")
def api_me_avatar():
    u = current_user()
    if rl_over("img:" + u["id"], 12, 600):
        return _err("Demasiados cambios seguidos, espera unos minutos", 429)
    rl_add("img:" + u["id"])
    data, err = _read_image()
    if err:
        return err
    if not save_image("user", u["id"], data, "square", 512):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "av": img_v("user", u["id"])})


@app.delete("/api/me/avatar")
def api_me_avatar_del():
    img_remove("user", current_user()["id"])
    return jsonify({"ok": True})


@app.get("/api/avatar/<path:uid>")
def api_avatar(uid):
    return _send_img("user", uid.lower())


@app.get("/api/banner/<int:aid>")
def api_banner(aid):
    return _send_img("banner", aid)


@app.post("/api/admin/artist/<int:aid>/image/<kind>")
def admin_artist_image(aid, kind):
    if kind not in ("artist", "banner"):
        abort(404)
    con = db()
    ok = con.execute("SELECT 1 FROM artists WHERE id=?", (aid,)).fetchone()
    con.close()
    if not ok:
        return _err("Ese artista no existe", 404)
    data, err = _read_image()
    if err:
        return err
    if not save_image(kind, aid, data, "square" if kind == "artist" else "banner", 640):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "v": img_v(kind, aid)})


@app.delete("/api/admin/artist/<int:aid>/image/<kind>")
def admin_artist_image_del(aid, kind):
    if kind not in ("artist", "banner"):
        abort(404)
    img_remove(kind, aid)
    return jsonify({"ok": True})
