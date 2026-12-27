"""Portadas: miniaturas en cache (Pillow si esta instalado, si no ffmpeg)."""
from __future__ import annotations

import os
import subprocess
import threading
import time

from .config import FFMPEG, log
from .db import _adm_active, _mdir, cache_dir, db
from .meta import embedded_art

try:  # Pillow baja una miniatura en milisegundos y sin lanzar un proceso; si no esta, se usa ffmpeg como siempre
    from PIL import Image
except Exception:  # noqa
    Image = None


# ----------------------------------------------------------------------------
# Portadas (miniaturas en cache)
# ----------------------------------------------------------------------------
COVER_SIZES = (0, 128, 320, 640, 1000)

# Una pantalla con 40 albumes en cache frio pide 40 miniaturas a la vez: se limita cuantas se generan en paralelo y, si varios piden la misma,
# solo una la genera (las demas esperan y la encuentran hecha).
_THUMB_SEM = threading.BoundedSemaphore(max(1, min(4, (os.cpu_count() or 2))))
_BUILD = {}
_BUILD_L = threading.Lock()

# Cada pedido hacia hasta 3 consultas SQL antes de mirar si la miniatura ya estaba en cache. Ahora esos datos se recuerdan unos segundos.
# La clave incluye si el pedido es de Admin Music: sus ids viven en otra base y no tienen que verse desde la biblioteca publica.
_INFO = {}
_INFO_TTL = 45


def _cover_info(kind, cid):
    """-> (id_de_album, cover, added, rel_del_primer_tema) o None. Cache corta por (biblioteca, tipo, id)."""
    from .secret_albums import hidden_album_ids  # import diferido: secret_albums se carga despues
    key = (_adm_active(), kind, cid, hidden_album_ids())  # la portada de un artista sale de su primer album VISIBLE: depende de lo que este escondido
    now = time.time()
    hit = _INFO.get(key)
    if hit and now - hit[0] < _INFO_TTL:
        return hit[1]
    con = db()
    try:
        if kind == "artist":
            r = con.execute("SELECT id FROM albums WHERE artist_id=? ORDER BY (cover IS NULL), year, name LIMIT 1", (cid,)).fetchone()
            if not r:
                return None
            cid = r["id"]
        al = con.execute("SELECT cover, added FROM albums WHERE id=?", (cid,)).fetchone()
        tr = con.execute("SELECT rel FROM tracks WHERE album_id=? AND missing=0 ORDER BY ord LIMIT 1", (cid,)).fetchone()
    finally:
        con.close()
    if not al:
        return None
    info = (cid, al["cover"], int(al["added"] or 0), tr["rel"] if tr else None)
    if len(_INFO) > 4000:
        _INFO.clear()
    _INFO[key] = (now, info)
    return info


def _thumb_pil(src, dst, size):
    """Misma miniatura que el filtro de ffmpeg (scale='min(size,iw)':-2): ancho = min(size, ancho original), alto proporcional y par."""
    with Image.open(src) as im:
        ow, oh = im.size
        nw = min(size, ow)
        nh = max(2, int(round(oh * nw / ow / 2.0)) * 2)
        try:
            im.draft("RGB", (nw, nh))  # JPEG: decodifica ya reducido (1/2, 1/4, 1/8)
        except Exception:  # noqa
            pass
        im = im.convert("RGB")
        if im.size != (nw, nh):
            try:
                rs = Image.Resampling.BICUBIC
            except AttributeError:  # Pillow viejo
                rs = Image.BICUBIC
            im = im.resize((nw, nh), rs, reducing_gap=2.0)
        im.save(dst, "JPEG", quality=85)


def _thumb_ffmpeg(src, dst, size):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf",
           "scale='min(%d,iw)':-2" % size, "-frames:v", "1", "-q:v", "3", "-f", "mjpeg", str(dst)]
    r = subprocess.run(cmd, capture_output=True, timeout=60)
    if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        raise RuntimeError((r.stderr or b"")[-300:].decode("utf-8", "replace") or "ffmpeg fallo")


def _make_thumb(src, out, size):
    """Escribe la miniatura en un .part y la mueve a su lugar (nadie ve un JPG a medias). True si salio."""
    tmp = out.with_name(out.name + ".part")
    try:
        with _THUMB_SEM:
            done = False
            if Image is not None:
                try:
                    _thumb_pil(src, tmp, size)
                    done = True
                except Exception:  # noqa  (formato raro, imagen enorme...): que lo intente ffmpeg
                    log.debug("portada: Pillow no pudo con %s", src, exc_info=True)
            if not done:
                _thumb_ffmpeg(src, tmp, size)
        os.replace(tmp, out)
        return True
    except Exception:  # noqa
        log.debug("portada: no pude generar la miniatura de %s", src, exc_info=True)
        return False
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _shape_cover(cid, size):
    """Portada de un album con tapa troquelada (ver shapes.py): el PNG con transparencia, a la medida pedida."""
    from .shapes import SHAPES, shape_file
    src = shape_file(cid, "front")
    if src is None:
        return None
    if not size:
        return src
    out = cache_dir() / "covers" / ("shape_%d_%d_%d.png" % (cid, size, SHAPES[cid].get("v", 1)))
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.png")
    try:
        with _THUMB_SEM:
            if Image is not None:
                with Image.open(src) as im:
                    im = im.convert("RGBA")
                    if size < im.size[0]:
                        im = im.resize((size, size), Image.LANCZOS)
                    im.save(tmp, "PNG")
            else:
                r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", "scale='min(%d,iw)':-2" % size,
                                    "-frames:v", "1", str(tmp)], capture_output=True, timeout=60)
                if r.returncode != 0:
                    raise RuntimeError("ffmpeg fallo")
        os.replace(tmp, out)
        return out
    except Exception:  # noqa
        log.debug("portada con forma: no pude generar %s", out, exc_info=True)
        return src
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def flat_shape_cover(cid, size):
    """Portada con forma aplanada sobre un color liso (promedio de lo que se ve, oscurecido): para los mosaicos, donde la transparencia dejaba ver el fondo."""
    sp = _shape_cover(cid, size)
    if sp is None or Image is None:
        return sp
    out = cache_dir() / "covers" / ("flat_%d_%d_%d.jpg" % (cid, size, __import__("flaco_core.shapes", fromlist=["SHAPES"]).SHAPES[cid].get("v", 1)))
    if out.exists():
        return out
    try:
        with Image.open(sp) as im:
            im = im.convert("RGBA")
            small = im.resize((16, 16), Image.BILINEAR)
            px = [p for p in small.getdata() if p[3] > 128]
            n = len(px) or 1
            col = tuple(int(sum(p[i] for p in px) / n * 0.55) for i in range(3)) if px else (21, 21, 26)
            bg = Image.new("RGBA", im.size, col + (255,))
            bg.alpha_composite(im)
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.stem + ".part.jpg")
            bg.convert("RGB").save(tmp, "JPEG", quality=88)
            os.replace(tmp, out)
        return out
    except Exception:  # noqa
        log.debug("portada plana: no pude generar %s", out, exc_info=True)
        return sp


def cover_path(kind, cid, size):
    from .images import _img_name, img_dir  # import diferido: images se carga despues
    size = min(COVER_SIZES, key=lambda s: abs(s - size)) if size else 0
    if kind == "album":
        sp = _shape_cover(cid, size)  # tapa con forma propia: se ve con su forma en todos lados (gana sobre una portada cuadrada subida a mano, igual que en el visor 3D)
        if sp is not None:
            return sp
        cp = img_dir() / _img_name("alc", cid)  # portada personalizada (admin o personalizador)
        if cp.is_file():
            return cp
    if kind == "artist":  # foto personalizada del artista (la sube un admin): tiene prioridad sobre la portada de un disco
        cp = img_dir() / _img_name("artist", cid)
        if cp.is_file():
            return cp
    info = _cover_info(kind, cid)
    if info is None:
        return None
    cid, cover, added, rel = info
    out = cache_dir() / "covers" / ("%d_%d_%d.jpg" % (cid, size, added))
    if out.exists():
        return out
    key = str(out)
    with _BUILD_L:
        lk = _BUILD.setdefault(key, threading.Lock())
    try:
        with lk:
            if out.exists():  # otro pedido la acaba de generar
                return out
            out.parent.mkdir(parents=True, exist_ok=True)
            src, tmp_src = None, None
            if cover and (_mdir() / cover).is_file():
                src = _mdir() / cover
            elif rel:
                data = embedded_art(_mdir() / rel)
                if data:
                    tmp_src = out.with_suffix(".src.part")
                    tmp_src.write_bytes(data)
                    src = tmp_src
            if src is None:
                return None
            try:
                if size == 0:
                    if tmp_src:
                        os.replace(tmp_src, out)
                        tmp_src = None
                        return out
                    return src
                if _make_thumb(src, out, size):
                    return out
                return src
            finally:
                if tmp_src and tmp_src.exists():
                    try:
                        tmp_src.unlink()
                    except OSError:
                        pass
    finally:
        with _BUILD_L:
            _BUILD.pop(key, None)
