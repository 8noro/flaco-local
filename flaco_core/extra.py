# -*- coding: utf-8 -*-
"""Contenido extra (_extra/<Artista>/...): demos, tomas, canciones sueltas en su soporte original (cassette, reel, CD...) y fotos del artista.

Funciona en FLACo! y en _FLACo! (se apaga con OS_EXTRA=0). El escaner (scanner.py) y los filtros de listados (queries.X_COND) usan config.XON.
Ver UG_EXTRAS.md."""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from flask import abort, jsonify, request, send_file

from .config import DATA_DIR, EXTRA, log
from .db import _mdir, db
from .queries import XLIKE, get_track, track_json
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user

def _ug_clean(s, n=80):
    s = re.sub(r"[\x00-\x1f\x7f/\\:*?\"<>|]+", " ", str(s or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s[:n].strip(" .")


# ---------------------------------------------------------------------------- contenido extra (_extra/<Artista>/...) y soportes
# Carpeta FISICA aparte: MUSIC_DIR/_extra/<Artista>/ . Adentro: subcarpetas = albumes / demos; audio suelto = canciones individuales (cada una con su
# soporte: cassette, reel, 8 pistas, CD ...); imagenes sueltas (o en una subcarpeta «fotos») = fotos del artista. El escaner las asocia al artista REAL
# (por carpeta o por nombre) y las deja fuera de la discografia, de Explorar, Inicio, la busqueda y las recomendaciones (queries.X_COND).
# Claves y nombres de los soportes: el MISMO orden y las mismas claves que UG_MEDIA de assets/ug_media.js (de lo mas viejo a lo mas nuevo).
UG_MEDIA = {"reel": "Reel to reel", "lp": "Vinilo LP", "vinyl45": "Simple de 45 rpm", "cassette": "Cassette", "8track": "Cartucho de 8 pistas",
            "cd": "CD", "minidisc": "MiniDisc", "mp3player": "Reproductor MP3", "usb": "Pendrive", "file": "Archivo digital"}
# alias → clave. Los soportes que se sacaron (cilindro, 78, acetato, alambre, pianola, flexi, radio, microcassette, VHS, LaserDisc, DAT, DCC, disquete)
# apuntan al mas parecido, asi un archivo con [dat] o un override viejo guardado en la base no se rompe.
UG_MEDIA_ALIAS = {"reeltoreel": "reel", "reel to reel": "reel", "cinta": "reel", "carrete": "reel", "wire": "reel", "alambre": "reel", "wirerecorder": "reel",
                  "tape": "cassette", "casete": "cassette", "k7": "cassette", "microcassette": "cassette", "micro": "cassette", "micro cassette": "cassette",
                  "dat": "cassette", "dcc": "cassette", "8-track": "8track", "8 track": "8track", "8pistas": "8track", "8 pistas": "8track", "stereo8": "8track",
                  "md": "minidisc", "mini disc": "minidisc", "vinilo": "lp", "vinyl": "lp", "33": "lp", "45": "vinyl45", "7": "vinyl45", "78": "lp", "pizarra": "lp",
                  "goma laca": "lp", "shellac": "lp", "shellac78": "lp", "acetate": "lp", "acetato": "lp", "lacquer": "lp", "flexi": "vinyl45", "flexidisc": "vinyl45",
                  "cylinder": "lp", "cilindro": "lp", "wax": "lp", "laserdisc": "cd", "laser disc": "cd", "ld": "cd", "vhs": "file", "video": "file",
                  "pianola": "file", "rollo": "file", "piano roll": "file", "radio": "file", "transistor": "file", "floppy": "usb", "disquete": "usb",
                  "diskette": "usb", "floppy disk": "usb", "pendrive": "usb", "pen drive": "usb", "ipod": "mp3player", "mp3": "mp3player", "mp3 player": "mp3player",
                  "digital": "file", "archivo": "file"}
_MED_TAG = re.compile(r"\s*\[([^\]\[]{1,24})\]\s*")
_X_IMG = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_X_PHOTO_DIRS = {"fotos", "foto", "photos", "photo", "imagenes", "imágenes", "images", "scans", "escaneos"}


def media_from_name(stem):
    """[cassette] / [reel to reel] / [8-track] ... en el nombre del archivo → (clave, titulo sin la marca). Si la marca no es un soporte, no se toca."""
    key, out = "", stem
    for m in _MED_TAG.finditer(stem):
        k = re.sub(r"\s+", " ", m.group(1).strip().lower())
        k = UG_MEDIA_ALIAS.get(k, k)
        if k in UG_MEDIA:
            key = k
            out = (stem[:m.start()] + " " + stem[m.end():]).strip()
            break
    return key, out.strip(" -_.") or stem


def _x_inside(p, root):
    try:
        p = Path(p)
        rp = p.parent.resolve() / p.name if p.is_symlink() else p.resolve()
        rr = Path(root).resolve()
        return rp == rr or rr in rp.parents
    except OSError:
        return False


def extra_dir(fname, name):
    """Carpeta _extra/<Artista> de un artista (por el nombre de su carpeta o por su nombre, sin distinguir mayusculas) o None."""
    root = _mdir() / EXTRA
    want = {str(fname or "").lower(), str(name or "").lower()} - {""}
    try:
        if not root.is_dir():
            return None
        for p in sorted(root.iterdir(), key=lambda x: x.name):
            if p.is_dir() and not p.name.startswith(".") and p.name.lower() in want and _x_inside(p, root):
                return p
    except OSError:
        pass
    return None


def extra_photos(d):
    """Fotos del artista: imagenes sueltas en _extra/<Artista>/ y en sus subcarpetas «fotos» / «photos» ... (ordenadas, tope 300)."""
    out = []
    if d is None:
        return out
    try:
        dirs = [d] + [p for p in sorted(d.iterdir(), key=lambda x: x.name.lower()) if p.is_dir() and p.name.lower() in _X_PHOTO_DIRS]
        for b in dirs:
            for p in sorted(b.iterdir(), key=lambda x: x.name.lower()):
                if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in _X_IMG and _x_inside(p, d):
                    out.append(p)
                    if len(out) >= 300:
                        return out
    except OSError:
        pass
    return out


def extra_counts(con, aid):
    """Cuantas cosas extra tiene un artista (para mostrar la pestaña). {} si no tiene nada."""
    ar = con.execute("SELECT fname,name FROM artists WHERE id=?", (aid,)).fetchone()
    if not ar:
        return {}
    rows = con.execute("SELECT a.path AS path, (SELECT COUNT(*) FROM tracks t WHERE t.album_id=a.id AND t.missing=0) AS n FROM albums a "
                       "WHERE a.artist_id=? AND a.path LIKE ? ESCAPE '\\'", (aid, XLIKE)).fetchall()
    songs = sum(r["n"] for r in rows if r["path"].endswith("#singles"))
    albums = sum(1 for r in rows if not r["path"].endswith("#singles"))
    xd = extra_dir(ar["fname"], ar["name"])
    photos = len(extra_photos(xd))
    from .extra_up import can_upload, more_counts  # import diferido: extra_up se carga despues
    c = dict({"albums": albums, "songs": songs, "photos": photos}, **more_counts(xd))
    can = can_upload()
    if not any(c.values()) and not can:
        return {}  # sin contenido extra la pestaña no sale... salvo para quien puede subirlo (admins y personalizadores): ahi se ofrece «Agregar»
    c["can"] = 1 if can else 0
    return c


def _media_rows(con, rels):
    out = {}
    for i in range(0, len(rels), 400):
        ch = rels[i:i + 400]
        for r in con.execute("SELECT * FROM ug_media WHERE rel IN (%s)" % ",".join("?" * len(ch)), ch):
            out[r["rel"]] = r
    return out


def extra_song_json(r, media=None):
    """track_json + soporte (override de un admin > [marca] en el nombre del archivo > «file»). El titulo sale sin la marca."""
    d = track_json(r)
    stem = Path(r["rel"]).stem
    tag, _ = media_from_name(stem)
    m = (media or {}).get(r["rel"])
    if d.get("title") and _MED_TAG.search(d["title"]):
        t2 = media_from_name(d["title"])[1]
        d["title"] = t2 or d["title"]
    mm = UG_MEDIA_ALIAS.get(m["medium"], m["medium"]) if m and m["medium"] else ""  # override viejo de un soporte que ya no existe → el mas parecido
    key = (mm if mm in UG_MEDIA else "") or tag or "file"
    d.update(xs=1, medium=key, mlabel=(m["label"] if m else "") or "", myear=(m["year"] if m else "") or "", mnote=(m["note"] if m else "") or "",
             mset=bool(mm in UG_MEDIA))
    return d


@app.get("/api/ug/extra/<int:aid>")
def ug_extra(aid):
    from .queries import ALBUM_Q, TRACK_QM, album_json
    con = db()
    try:
        ar = con.execute("SELECT id,name,fname FROM artists WHERE id=?", (aid,)).fetchone()
        if not ar:
            return _err("Ese artista ya no esta", 404)
        albums = [album_json(r) for r in con.execute(
            ALBUM_Q + " WHERE r.id=? AND a.path LIKE ? ESCAPE '\\' AND a.path NOT LIKE '%#singles' ORDER BY a.year, a.name", (aid, XLIKE))]
        rows = con.execute(TRACK_QM + " WHERE r.id=? AND a.path LIKE ? ESCAPE '\\' AND a.path LIKE '%#singles' AND t.missing=0 ORDER BY t.ord, t.id",
                           (aid, XLIKE)).fetchall()
        media = _media_rows(con, [r["rel"] for r in rows])
        songs = [extra_song_json(r, media) for r in rows]
    finally:
        con.close()
    ph = extra_photos(extra_dir(ar["fname"], ar["name"]))
    return _nostore(jsonify({"artist": {"id": ar["id"], "name": ar["name"]}, "albums": albums, "songs": songs,
                             "photos": [{"n": i, "name": p.stem} for i, p in enumerate(ph)]}))


@app.get("/api/ug/extra/<int:aid>/photo/<int:n>")
def ug_extra_photo(aid, n):
    con = db()
    try:
        ar = con.execute("SELECT fname,name FROM artists WHERE id=?", (aid,)).fetchone()
    finally:
        con.close()
    if not ar:
        abort(404)
    ph = extra_photos(extra_dir(ar["fname"], ar["name"]))
    if n < 0 or n >= len(ph):
        abort(404)
    p = ph[n]
    try:
        s = max(0, min(int(request.args.get("s", 0)), 1600))
    except ValueError:
        s = 0
    if s:  # miniatura chica en cache (la foto original puede pesar varios MB)
        try:
            from PIL import Image
            st = p.stat()
            key = hashlib.sha1(("%s|%d|%d|%d" % (p, st.st_mtime_ns, st.st_size, s)).encode()).hexdigest()[:20]
            cp = DATA_DIR / "cache" / "ugx" / (key + ".jpg")
            if not cp.is_file():
                cp.parent.mkdir(parents=True, exist_ok=True)
                im = Image.open(p)
                im.thumbnail((s, s))
                im.convert("RGB").save(cp, "JPEG", quality=84)
            r = send_file(str(cp), mimetype="image/jpeg", conditional=True, max_age=3600)
            return r
        except Exception as e:  # noqa
            log.warning("ug extra: no pude hacer la miniatura de %s: %s", p, e)
    return send_file(str(p), conditional=True, max_age=3600)


@app.post("/api/admin/ug/track/<int:tid>/medium")
def ug_track_medium(tid):
    """Solo admins: soporte de una cancion del contenido extra (cassette, reel, 8 pistas, CD ...) + etiqueta, año y nota para mostrar en la pieza."""
    u, d = current_user(), _json()
    tr = get_track(tid)
    if not tr:
        return _err("Esa cancion ya no esta", 404)
    med = str(d.get("medium") or "").strip().lower()
    if med and med not in UG_MEDIA:
        return _err("Soporte desconocido", 400)
    label, year, note = (_ug_clean(d.get("label"), 60), re.sub(r"[^\w\-/ ]", "", str(d.get("year") or ""))[:12].strip(),
                         str(d.get("note") or "").strip()[:240])
    con = db()
    try:
        if not (med or label or year or note):
            con.execute("DELETE FROM ug_media WHERE rel=?", (tr["rel"],))
        else:
            con.execute("INSERT INTO ug_media(rel,medium,label,year,note,user_id,ts) VALUES(?,?,?,?,?,?,?) ON CONFLICT(rel) DO UPDATE SET medium=excluded.medium,"
                        "label=excluded.label,year=excluded.year,note=excluded.note,user_id=excluded.user_id,ts=excluded.ts",
                        (tr["rel"], med, label, year, note, u["id"], time.time()))
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True, "medium": med})


# ---------------------------------------------------------------------------- aportes (albumes / artistas / misteriosa)
