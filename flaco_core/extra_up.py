# -*- coding: utf-8 -*-
"""Subir contenido extra DESDE LA WEB (4.0). Lo usan admins y personalizadores (is_cust). Funciona en FLACo! y _FLACo! (se apaga con OS_EXTRA=0).

Todo vive en la misma carpeta fisica de siempre, MUSIC_DIR/_extra/<Artista>/ (ver extra.py); lo que se sube desde la web cae en:
  <Artista>/<cancion>.flac          canciones sueltas (cada una con su soporte: cassette, reel, CD ...)
  <Artista>/<Album o demo>/         albumes y demos (audio + cover.jpg)
  <Artista>/fotos/                  fotos
  <Artista>/videos/                 videos (videoclips, en vivo, entrevistas ...). Lo que el navegador no reproduce se convierte a MP4 con ffmpeg
  <Artista>/dvds/<Titulo>/          menus de DVD: dvd.json + fondo (imagen o video) + musica del menu (menu_audio.bin) + los titulos (videos)
  <Artista>/docs/                   documentos PDF (revistas, programas, escaneos)
  <Artista>/.up/ y .conv/           temporales (el escaner ignora todo lo que empieza con «.»)
La subida es por partes (cuerpo crudo, ~16 MB cada una: el tunel de Cloudflare corta pedidos de mas de ~100 MB). Quien sube queda anotado en la tabla
x_items: un personalizador solo puede quitar o renombrar lo que subio el mismo; los admins, todo. Ver FLACO_LOG.md (4.0).
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from flask import abort, jsonify, request, send_file

from .config import AUDIO_EXT, EXTRA, FFMPEG, FFPROBE, _env, log
from .db import _mdir, db
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user, rl_add, rl_over
from .settings import is_admin, is_cust
from .extra import UG_MEDIA, XLIKE, _ug_clean, extra_dir, extra_photos

IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
WEB_VIDEO = {".mp4", ".m4v", ".webm"}  # los demas se convierten a MP4
VIDEO_EXT = WEB_VIDEO | {".mkv", ".avi", ".mov", ".mpg", ".mpeg", ".ts", ".m2ts", ".wmv", ".flv", ".3gp", ".ogv", ".vob"}
KINDS = ("song", "album", "photo", "video", "doc", "dvd")
VCATS = {"clip": "Videoclip", "live": "En vivo", "interview": "Entrevista", "doc": "Documental", "bts": "Detrás de escena", "tv": "Programa de TV", "other": "Otro"}
CHUNK_MAX = 24 << 20
FILE_MAX = int(_env("OS_XUP_MAX_MB", "4096")) << 20  # por archivo
_SUB = {"video": "videos", "doc": "docs", "dvd": "dvds"}


# ---------------------------------------------------------------------------- utilidades
def _tbl(con):
    con.execute("CREATE TABLE IF NOT EXISTS x_items(rel TEXT PRIMARY KEY, kind TEXT, title TEXT, cat TEXT, user_id TEXT, ts REAL)")


def _reg(con, rel, kind, uid, title="", cat=""):
    _tbl(con)
    con.execute("INSERT OR IGNORE INTO x_items(rel,kind,title,cat,user_id,ts) VALUES(?,?,?,?,?,?)", (rel, kind, title, cat, uid, time.time()))


def _who():
    u = current_user()
    if u is None:
        return None, _err("Entrá con tu cuenta", 401)
    if not is_cust(u):
        return None, _err("Solo para administradores y personalizadores", 403)
    return u, None


def can_upload():
    try:
        u = current_user()
        return bool(u and is_cust(u))
    except Exception:  # noqa
        return False


def _fname(n):
    n = os.path.basename(str(n or "").replace("\\", "/")).strip()
    stem, ext = os.path.splitext(n)
    stem = _ug_clean(stem, 120)
    return (stem + ext.lower()) if stem and ext and len(ext) <= 8 else ""


def _unique(p):
    if not p.exists():
        return p
    for i in range(2, 200):
        q = p.with_name("%s (%d)%s" % (p.stem, i, p.suffix))
        if not q.exists():
            return q
    return p.with_name("%s (%d)%s" % (p.stem, int(time.time()), p.suffix))


def _artist(aid):
    con = db()
    try:
        return con.execute("SELECT id,name,fname FROM artists WHERE id=?", (aid,)).fetchone()
    finally:
        con.close()


def _xdir(ar, create=False):
    d = extra_dir(ar["fname"], ar["name"])
    if d is None and create:
        root = _mdir() / EXTRA
        root.mkdir(parents=True, exist_ok=True)
        d = root / (_ug_clean(ar["fname"] or ar["name"], 120) or "artista")
        d.mkdir(exist_ok=True)
    return d


def _rel(p):
    return Path(p).relative_to(_mdir()).as_posix()


def _inside(p, root):
    try:
        p = Path(p)
        rp = p.parent.resolve() / p.name if p.is_symlink() else p.resolve()
        rr = Path(root).resolve()
        return rp == rr or rr in rp.parents
    except OSError:
        return False


def _hidden(p, root):
    try:
        return any(x.startswith(".") for x in Path(p).relative_to(root).parts)
    except ValueError:
        return True


def _check(kind, role, ext, group, name=""):
    if kind not in KINDS:
        return "Tipo de contenido desconocido"
    if kind == "song" and ext not in AUDIO_EXT:
        return "Para canciones sueltas hace falta audio (FLAC, MP3, M4A, OGG, WAV…)"
    if kind == "album":
        if not group:
            return "Falta el nombre del álbum"
        if ext not in AUDIO_EXT | IMG_EXT | {".lrc"}:
            return "En un álbum van audios, la portada (imagen) y letras .lrc"
    if kind == "photo" and ext not in IMG_EXT:
        return "Las fotos tienen que ser JPG, PNG, WebP o GIF"
    if kind == "video" and ext not in VIDEO_EXT:
        return "Ese formato de video no lo conozco (MP4, WebM, MKV, AVI, MOV, MPG, VOB…)"
    if kind == "doc" and ext != ".pdf":
        return "Los documentos tienen que ser PDF"
    if kind == "dvd":
        if not group:
            return "Falta el título del DVD"
        if role == "bg" and ext not in IMG_EXT | VIDEO_EXT:
            return "El fondo del menú es una imagen o un video"
        if role == "audio" and ext not in AUDIO_EXT:
            return "La música del menú tiene que ser audio"
        if role == "src" and not (ext == ".iso" or (ext in (".ifo", ".vob") and re.fullmatch(r"(video_ts|vts_\d\d_\d)", Path(name).stem.lower()))):
            return "Para importar un DVD hacen falta VIDEO_TS.IFO, VTS_xx_0.IFO y los .VOB (o un .iso)"
        if role not in ("bg", "audio", "title", "src"):
            return "Rol desconocido"
        if role == "title" and ext not in VIDEO_EXT:
            return "Los títulos del DVD son videos"
    return ""


# ---------------------------------------------------------------------------- menus de DVD (dvd.json)
_DVD_LOCK = threading.RLock()


def _dvd_load(folder):
    try:
        j = json.loads((folder / "dvd.json").read_text("utf-8"))
        if isinstance(j, dict):
            j.setdefault("items", [])
            return j
    except (OSError, ValueError):
        pass
    return {"title": folder.name, "year": "", "note": "", "bg": "", "audio": "", "audio_mime": "", "items": []}


def _dvd_save(folder, j):
    tmp = folder / ".dvd.json.tmp"
    tmp.write_text(json.dumps(j, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, folder / "dvd.json")


# ---------------------------------------------------------------------------- conversion a MP4 (ffmpeg, de a uno)
_CONV = {}  # ruta final (str) -> {state: queued|running|error, pct, msg}
_CONV_SEM = threading.Semaphore(1)


def _duration(path):
    try:
        return float(subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                                    capture_output=True, text=True, timeout=60).stdout.strip())
    except Exception:  # noqa
        return 0.0


def _convert_start(src, parent, on_done=None):
    """Mueve el original a parent/.conv/ y lo convierte a parent/<nombre>.mp4 en un hilo. Devuelve la ruta final (aun sin existir)."""
    cdir = parent / ".conv"
    cdir.mkdir(exist_ok=True)
    keep = _unique(cdir / src.name)
    os.replace(src, keep)
    final = _unique(parent / (src.stem + ".mp4"))
    key = str(final)
    _CONV[key] = {"state": "queued", "pct": 0, "msg": "En cola"}

    def run():
        with _CONV_SEM:
            st = _CONV[key]
            st.update(state="running", msg="Convirtiendo a MP4")
            tmp = cdir / (final.name + ".tmp.mp4")
            try:
                dur = _duration(keep)
                cmd = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(keep), "-map", "0:v:0", "-map", "0:a:0?",
                       "-vf", "yadif=mode=0:parity=-1:deint=1,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                       "-crf", "22", "-preset", "veryfast", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(tmp)]
                if shutil.which("nice"):
                    cmd = ["nice", "-n", "10"] + cmd
                p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                err = []
                threading.Thread(target=lambda: err.extend(p.stderr.readlines()[-6:]), daemon=True).start()
                for ln in p.stdout:
                    if ln.startswith(("out_time_us=", "out_time_ms=")):
                        try:
                            us = int(ln.split("=")[1])
                        except ValueError:
                            continue
                        if dur > 0 and us > 0:
                            st["pct"] = round(min(99.0, us / 1e6 / dur * 100), 1)
                p.wait()
                if p.returncode != 0 or not tmp.is_file():
                    raise RuntimeError("".join(err).strip()[-240:] or "ffmpeg falló")
                os.replace(tmp, final)
                keep.unlink(missing_ok=True)
                if on_done:
                    on_done(final)
                _CONV.pop(key, None)
                log.info("Contenido extra: %s convertido a MP4", final.name)
            except Exception as e:  # noqa
                tmp.unlink(missing_ok=True)
                st.update(state="error", msg=str(e)[:240])
                log.warning("Contenido extra: no pude convertir %s: %s", keep.name, e)

    threading.Thread(target=run, daemon=True).start()
    return final


def _conv_of(path):
    c = _CONV.get(str(path))
    return {"state": c["state"], "pct": c["pct"], "msg": c["msg"]} if c else None


# ---------------------------------------------------------------------------- subida por partes
def _dest(d, kind, role, group, name):
    if kind == "song":
        return d / name
    if kind == "album":
        base = d / group
        return base / (("cover" + Path(name).suffix.lower()) if role == "cover" and Path(name).suffix.lower() in IMG_EXT else name)
    if kind == "photo":
        return d / "fotos" / name
    if kind == "dvd":
        base = d / "dvds" / group
        if role == "src":
            return base / ".src" / name
        if role == "bg":
            return base / ("menu_bg" + Path(name).suffix.lower())
        if role == "audio":
            return base / "menu_audio.bin"
        return base / name
    return d / _SUB[kind] / name


def _scan_soon(wait=0):
    from . import scanner

    def run():
        for _ in range(240):
            if not scanner.SCAN.get("running"):
                break
            time.sleep(0.5)
        scanner.scan_library()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    if wait:
        t.join(wait)


@app.post("/api/xup/<int:aid>/chunk")
def xup_chunk(aid):
    """Cuerpo crudo: ?kind=&name=&off=<bytes ya subidos>[&group=][&role=][&medium=][&cat=]&done=1 en la ultima parte."""
    u, bad = _who()
    if bad:
        return bad
    a = request.args
    kind, role, group, name = a.get("kind", ""), a.get("role", ""), _ug_clean(a.get("group", ""), 100), _fname(a.get("name"))
    if not name:
        return _err("Nombre de archivo no válido")
    ext = Path(name).suffix.lower()
    e = _check(kind, role, ext, group, name)
    if e:
        return _err(e)
    if rl_over("xup:" + u["id"], 4000, 3600):
        return _err("Demasiadas partes seguidas, esperá un rato", 429)
    rl_add("xup:" + u["id"])
    try:
        off = max(0, int(a.get("off") or 0))
    except ValueError:
        off = 0
    data = request.get_data(cache=False)
    if not data or len(data) > CHUNK_MAX:
        return _err("Parte vacía o demasiado grande (máx. %d MB)" % (CHUNK_MAX >> 20))
    ar = _artist(aid)
    if not ar:
        return _err("Ese artista ya no está", 404)
    d = _xdir(ar, True)
    stage = d / ".up"
    stage.mkdir(exist_ok=True)
    key = hashlib.sha1(("%s|%s|%s|%s|%s" % (u["id"], kind, role, group, name)).encode()).hexdigest()[:24]
    part = stage / (key + ".part")
    have = part.stat().st_size if part.exists() else 0
    if off == 0:
        have = 0
        for old in stage.glob("*.part"):  # partes abandonadas de hace mas de un dia
            try:
                if time.time() - old.stat().st_mtime > 86400:
                    old.unlink()
            except OSError:
                pass
    if off != have:
        return _err("La subida se desfasó (el servidor tiene %d bytes): reintentá desde el principio" % have, 409)
    if have + len(data) > FILE_MAX:
        return _err("El archivo supera el máximo (%d MB)" % (FILE_MAX >> 20), 413)
    with open(part, "r+b" if have else "wb") as f:
        f.seek(have)
        f.write(data)
    size = have + len(data)
    if a.get("done") != "1":
        return jsonify({"ok": True, "size": size})
    dest = _dest(d, kind, role, group, name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if kind == "dvd" and role == "bg":
        for old in dest.parent.glob("menu_bg.*"):
            old.unlink(missing_ok=True)
    elif kind == "album" and role == "cover":
        for old in dest.parent.glob("cover.*"):
            old.unlink(missing_ok=True)
    elif not (kind == "dvd" and role in ("audio", "src")):
        dest = _unique(dest)
    if not _inside(dest, d):
        part.unlink(missing_ok=True)
        return _err("Ruta no válida")
    os.replace(part, dest)
    res = _after(ar, d, dest, kind, role, group, u, a)
    log.info("Contenido extra: %s (%s) subido a %s por %s (%d bytes)", name, kind, ar["name"], u["name"], size)
    return jsonify(dict(res, ok=True, size=size))


def _after(ar, d, dest, kind, role, group, u, a):
    """Lo que hay que hacer cuando termino un archivo: anotarlo, poner el soporte o convertir el video."""
    out = {}
    con = db()
    try:
        if kind == "song":
            _reg(con, _rel(dest), "song", u["id"])
            med = str(a.get("medium") or "").strip().lower()
            if med in UG_MEDIA:
                con.execute("INSERT INTO ug_media(rel,medium,label,year,note,user_id,ts) VALUES(?,?,?,?,?,?,?) ON CONFLICT(rel) DO UPDATE SET medium=excluded.medium,"
                            "user_id=excluded.user_id,ts=excluded.ts", (_rel(dest), med, "", "", "", u["id"], time.time()))
            out["scan"] = 1
        elif kind == "album":
            _reg(con, _rel(dest.parent), "album", u["id"])
            out["scan"] = 1 if dest.suffix.lower() in AUDIO_EXT else 0
        elif kind == "photo":
            _reg(con, _rel(dest), "photo", u["id"])
        elif kind == "doc":
            _reg(con, _rel(dest), "doc", u["id"], dest.stem)
        elif kind == "video":
            cat = str(a.get("cat") or "other")
            cat = cat if cat in VCATS else "other"
            if dest.suffix.lower() in WEB_VIDEO:
                _reg(con, _rel(dest), "video", u["id"], dest.stem, cat)
            else:
                final = _convert_start(dest, dest.parent)
                _reg(con, _rel(final), "video", u["id"], final.stem, cat)
                out["converting"] = 1
        elif kind == "dvd":
            folder = dest.parent.parent if role == "src" else dest.parent
            _reg(con, _rel(folder), "dvd", u["id"], group)
            if role == "src":
                con.commit()
                return out
            with _DVD_LOCK:
                j = _dvd_load(folder)
                if not j.get("title") or j["title"] == folder.name:
                    j["title"] = group
                if role == "bg":
                    if dest.suffix.lower() in VIDEO_EXT and dest.suffix.lower() not in WEB_VIDEO:
                        j["bg"] = ""
                        _convert_start(dest, folder, lambda final, fo=folder: _dvd_set(fo, "bg", final.name))
                        out["converting"] = 1
                    else:
                        j["bg"] = dest.name
                elif role == "audio":
                    j["audio"], j["audio_mime"] = dest.name, mimetypes.guess_type(str(a.get("name") or ""))[0] or "audio/mpeg"
                else:
                    kindi = "main" if (a.get("tkind") == "main") else "extra"
                    if dest.suffix.lower() in WEB_VIDEO:
                        j["items"].append({"f": dest.name, "title": _ug_clean(dest.stem, 100), "kind": kindi})
                    else:
                        title = _ug_clean(dest.stem, 100)
                        final = _convert_start(dest, folder, lambda fin, fo=folder, t=title, k=kindi: _dvd_add(fo, fin.name, t, k))
                        out["converting"] = 1
                _dvd_save(folder, j)
        con.commit()
    finally:
        con.close()
    return out


def _dvd_set(folder, key, val):
    with _DVD_LOCK:
        j = _dvd_load(folder)
        j[key] = val
        _dvd_save(folder, j)


def _dvd_add(folder, f, title, kind):
    with _DVD_LOCK:
        j = _dvd_load(folder)
        j["items"].append({"f": f, "title": title, "kind": kind})
        _dvd_save(folder, j)


@app.post("/api/xup/<int:aid>/commit")
def xup_commit(aid):
    """Termino un lote con audio: reescanea y espera (hasta 60 s) a que el escaner lo deje en la biblioteca."""
    u, bad = _who()
    if bad:
        return bad
    _scan_soon(60)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------- importar un DVD ripeado (VIDEO_TS / .iso), ver dvd_import.py
_IMP = {}  # carpeta del DVD -> {state: queued|running|error, stage, pct}


def _imp_state(folder):
    st = _IMP.get(str(folder))
    if st:
        return dict(st)
    if (folder / ".src").is_dir():
        try:
            if time.time() - max((f.stat().st_mtime for f in (folder / ".src").iterdir()), default=0) < 900:  # se esta subiendo todavia
                return {"state": "running", "stage": "Subiendo los archivos del disco…", "pct": 0}
        except OSError:
            pass
        # quedo el material sin importar (se reinicio el servidor o fallo)
        return {"state": "error", "stage": "La importación quedó a medias. Quitá este DVD y volvé a subirlo.", "pct": 0}
    return None


def _import_start(folder):
    key = str(folder)
    st = _IMP[key] = {"state": "queued", "stage": "En cola", "pct": 0}

    def run():
        from .dvd_import import DVDError, import_dvd

        with _CONV_SEM:
            st.update(state="running", stage="Preparando")
            try:
                def prog(stage, pct):
                    st.update(stage=stage, pct=round(pct * 100, 1))

                r = import_dvd(folder / ".src", folder, FFMPEG, FFPROBE, prog)
                with _DVD_LOCK:
                    j = _dvd_load(folder)
                    j["items"] = r["items"] + [i for i in j["items"] if i.get("f") not in {x["f"] for x in r["items"]}]
                    j["menus"] = r["menus"]
                    if r.get("bg") and not j.get("bg"):
                        j["bg"] = r["bg"]
                    _dvd_save(folder, j)
                shutil.rmtree(folder / ".src", ignore_errors=True)
                _IMP.pop(str(folder), None)
                log.info("Contenido extra: DVD «%s» importado (%d títulos%s)", folder.name, len(r["items"]), ", con menús originales" if r["menus"] else "")
            except DVDError as e:
                st.update(state="error", stage=str(e)[:300])
                log.warning("Contenido extra: no pude importar el DVD %s: %s", folder.name, e)
            except Exception as e:  # noqa
                st.update(state="error", stage="Error inesperado al importar: %s" % str(e)[:200])
                log.exception("Contenido extra: importación de %s", folder.name)

    threading.Thread(target=run, daemon=True).start()


@app.post("/api/xup/<int:aid>/dvdimport")
def xup_dvdimport(aid):
    u, bad = _who()
    if bad:
        return bad
    ar = _artist(aid)
    d = _xdir(ar) if ar else None
    group = _ug_clean(_json().get("group", ""), 100)
    if d is None or not group:
        return _err("Falta el título del DVD")
    folder = d / "dvds" / group
    if not (folder / ".src").is_dir() or not any((folder / ".src").iterdir()):
        return _err("No hay archivos de DVD subidos para importar")
    if str(folder) in _IMP and _IMP[str(folder)]["state"] != "error":
        return _err("Ese DVD ya se está importando")
    con = db()
    try:
        _tbl(con)
        r = con.execute("SELECT user_id FROM x_items WHERE rel=?", (_rel(folder),)).fetchone()
    finally:
        con.close()
    if r is not None and not _can_edit(u, r):
        return _err("Ese DVD lo subió otra cuenta", 403)
    _import_start(folder)
    return jsonify({"ok": True})


# ---------------------------------------------------------------------------- listado (videos, dvds, documentos, fotos con nombre, gestion)
def _owner_map(con, rels):
    _tbl(con)
    out = {}
    for i in range(0, len(rels), 400):
        ch = rels[i:i + 400]
        for r in con.execute("SELECT rel,user_id,title,cat FROM x_items WHERE rel IN (%s)" % ",".join("?" * len(ch)), ch):
            out[r["rel"]] = r
    return out


def _files(folder, exts):
    try:
        if folder.is_dir():
            return sorted((p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in exts), key=lambda p: p.name.lower())
    except OSError:
        pass
    return []


def _pending(folder):
    return sorted(k for k in _CONV if Path(k).parent == folder)


def more_counts(d):
    if d is None:
        return {"videos": 0, "dvds": 0, "docs": 0}
    dv = 0
    try:
        dv = sum(1 for p in (d / "dvds").iterdir() if p.is_dir() and not p.name.startswith(".")) if (d / "dvds").is_dir() else 0
    except OSError:
        pass
    return {"videos": len(_files(d / "videos", VIDEO_EXT)) + len(_pending(d / "videos")), "dvds": dv, "docs": len(_files(d / "docs", {".pdf"}))}


def _can_edit(u, own_row):
    return bool(u and (is_admin(u) or (own_row is not None and own_row["user_id"] == u["id"])))


@app.get("/api/ug/extra/<int:aid>/more")
def xup_more(aid):
    ar = _artist(aid)
    if not ar:
        return _err("Ese artista ya no está", 404)
    u = current_user()
    can = bool(u and is_cust(u))
    d = _xdir(ar)
    out = {"can": can, "cats": VCATS, "media": {k: v for k, v in UG_MEDIA.items()}, "videos": [], "dvds": [], "docs": [], "photos": [], "songs": [], "albums": []}
    con = db()
    try:
        if d is not None:
            vids, docs = _files(d / "videos", VIDEO_EXT), _files(d / "docs", {".pdf"})
            dvds = []
            try:
                if (d / "dvds").is_dir():
                    dvds = sorted((p for p in (d / "dvds").iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda p: p.name.lower())
            except OSError:
                pass
            ph = extra_photos(d)
            rels = [_rel(p) for p in vids + docs + dvds + ph]
            rows = con.execute("SELECT t.id,t.title,t.rel FROM tracks t JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id WHERE r.id=? AND a.path LIKE ? ESCAPE '\\' "
                               "AND a.path LIKE '%#singles' AND t.missing=0 ORDER BY t.ord,t.id", (aid, XLIKE)).fetchall()
            als = con.execute("SELECT a.id,a.name,a.path FROM albums a WHERE a.artist_id=? AND a.path LIKE ? ESCAPE '\\' AND a.path NOT LIKE '%#singles' ORDER BY a.year,a.name",
                              (aid, XLIKE)).fetchall()
            rels += [r["rel"] for r in rows] + [r["path"] for r in als]
            own = _owner_map(con, rels)

            def o(rel):
                return bool(can and _can_edit(u, own.get(rel)))

            for p in vids:
                r = own.get(_rel(p))
                out["videos"].append({"f": p.name, "title": (r["title"] if r and r["title"] else p.stem), "cat": (r["cat"] if r and r["cat"] else "other"),
                                      "size": p.stat().st_size, "own": o(_rel(p)), "conv": None})
            for k in _pending(d / "videos"):
                c, r = _conv_of(k), own.get(_rel(k))
                out["videos"].append({"f": Path(k).name, "title": (r["title"] if r and r["title"] else Path(k).stem), "cat": (r["cat"] if r and r["cat"] else "other"),
                                      "size": 0, "own": o(_rel(k)), "conv": c})
            for p in docs:
                r = own.get(_rel(p))
                out["docs"].append({"f": p.name, "title": (r["title"] if r and r["title"] else p.stem), "size": p.stat().st_size, "own": o(_rel(p))})
            for p in dvds:
                j = _dvd_load(p)
                its = [{"f": i.get("f", ""), "title": i.get("title") or Path(i.get("f", "")).stem, "kind": "main" if i.get("kind") == "main" else "extra", "conv": None, "ch": i.get("ch") or []}
                       for i in j["items"] if (p / str(i.get("f", ""))).is_file()]
                its += [{"f": Path(k).name, "title": Path(k).stem, "kind": "extra", "conv": _conv_of(k)} for k in _pending(p)]
                bg = j.get("bg") or ""
                out["dvds"].append({"slug": p.name, "title": j.get("title") or p.name, "year": j.get("year") or "", "note": j.get("note") or "",
                                    "bg": bg if bg and (p / bg).is_file() else "", "bgv": Path(bg).suffix.lower() in VIDEO_EXT,
                                    "audio": bool(j.get("audio") and (p / j["audio"]).is_file()), "items": its, "own": o(_rel(p)), "menus": j.get("menus") or None, "ext": bool(j.get("path")), "imp": _imp_state(p)})
            for i, p in enumerate(ph):
                out["photos"].append({"n": i, "f": p.name, "own": o(_rel(p))})
            for r in rows:
                out["songs"].append({"id": r["id"], "title": r["title"], "own": o(r["rel"])})
            for r in als:
                out["albums"].append({"id": r["id"], "name": r["name"], "own": o(r["path"])})
    finally:
        con.close()
    return _nostore(jsonify(out))


@app.get("/api/ug/extra/<int:aid>/file/<kind>/<path:rest>")
def xup_file(aid, kind, rest):
    sub = {"video": "videos", "doc": "docs", "dvd": "dvds"}.get(kind)
    ar = _artist(aid)
    if not sub or not ar:
        abort(404)
    d = _xdir(ar)
    if d is None:
        abort(404)
    p = d / sub / rest
    if not p.is_file() or not _inside(p, d / sub) or _hidden(p, d / sub):
        abort(404)
    mime = mimetypes.guess_type(p.name)[0]
    if p.name == "menu_audio.bin":
        mime = _dvd_load(p.parent).get("audio_mime") or "audio/mpeg"
    return send_file(str(p), mimetype=mime or "application/octet-stream", conditional=True, max_age=300)


# ---------------------------------------------------------------------------- editar y quitar
@app.post("/api/xup/<int:aid>/meta")
def xup_meta(aid):
    u, bad = _who()
    if bad:
        return bad
    j = _json()
    ar = _artist(aid)
    d = _xdir(ar) if ar else None
    if d is None:
        return _err("Ese artista no tiene contenido extra", 404)
    kind = j.get("kind")
    con = db()
    try:
        _tbl(con)
        if kind in ("video", "doc"):
            p = d / _SUB[kind] / os.path.basename(str(j.get("f") or ""))
            if not p.is_file():
                return _err("Ese archivo ya no está", 404)
            r = con.execute("SELECT user_id FROM x_items WHERE rel=?", (_rel(p),)).fetchone()
            if not _can_edit(u, r):
                return _err("Solo podés cambiar lo que subiste vos", 403)
            title = _ug_clean(j.get("title"), 120) or p.stem
            cat = str(j.get("cat") or "other")
            cat = cat if cat in VCATS else "other"
            con.execute("INSERT INTO x_items(rel,kind,title,cat,user_id,ts) VALUES(?,?,?,?,?,?) ON CONFLICT(rel) DO UPDATE SET title=excluded.title,cat=excluded.cat",
                        (_rel(p), kind, title, cat, u["id"], time.time()))
        elif kind == "dvd":
            folder = d / "dvds" / os.path.basename(str(j.get("slug") or ""))
            if not folder.is_dir():
                return _err("Ese DVD ya no está", 404)
            r = con.execute("SELECT user_id FROM x_items WHERE rel=?", (_rel(folder),)).fetchone()
            if not _can_edit(u, r):
                return _err("Solo podés cambiar lo que subiste vos", 403)
            with _DVD_LOCK:
                m = _dvd_load(folder)
                if "title" in j:
                    m["title"] = _ug_clean(j.get("title"), 100) or m["title"]
                if "year" in j:
                    m["year"] = re.sub(r"[^\w\-/ ]", "", str(j.get("year") or ""))[:12].strip()
                if "note" in j:
                    m["note"] = str(j.get("note") or "").strip()[:300]
                if isinstance(j.get("items"), list):
                    have = {i["f"]: i for i in m["items"]}
                    new = []
                    for i in j["items"][:200]:
                        f = os.path.basename(str((i or {}).get("f") or ""))
                        if f in have and f not in [x["f"] for x in new]:
                            new.append(dict(have[f], title=_ug_clean(i.get("title"), 100) or have[f]["title"], kind="main" if i.get("kind") == "main" else "extra"))
                    m["items"] = new + [i for i in m["items"] if i["f"] not in [x["f"] for x in new]]
                _dvd_save(folder, m)
        else:
            return _err("Tipo desconocido")
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True})


@app.post("/api/xup/<int:aid>/delete")
def xup_delete(aid):
    u, bad = _who()
    if bad:
        return bad
    j = _json()
    ar = _artist(aid)
    d = _xdir(ar) if ar else None
    if d is None:
        return _err("Ese artista no tiene contenido extra", 404)
    kind = j.get("kind")
    con = db()
    scan = False
    try:
        _tbl(con)
        if kind in ("video", "dvditem"):  # una conversion que fallo no existe en disco: «quitarla» solo la saca de la lista
            kf = (d / "videos" if kind == "video" else d / "dvds" / os.path.basename(str(j.get("slug") or ""))) / os.path.basename(str(j.get("f") or ""))
            c = _CONV.get(str(kf))
            if c:
                if c["state"] != "error":
                    return _err("Se está convirtiendo: esperá a que termine")
                _CONV.pop(str(kf), None)
                return jsonify({"ok": True})
        if kind in ("video", "doc", "photo"):
            base = d / "fotos" if kind == "photo" else d / _SUB[kind]
            p = base / os.path.basename(str(j.get("f") or ""))
            if kind == "photo" and not p.is_file():  # fotos sueltas en la raiz o en otra carpeta de fotos: se buscan por nombre
                p = next((x for x in extra_photos(d) if x.name == os.path.basename(str(j.get("f") or ""))), p)
            target = p
        elif kind == "dvd":
            target = d / "dvds" / os.path.basename(str(j.get("slug") or ""))
            if str(target) in _IMP and _IMP[str(target)]["state"] != "error":
                return _err("Se está importando: esperá a que termine")
            _IMP.pop(str(target), None)
        elif kind == "dvditem":
            folder = d / "dvds" / os.path.basename(str(j.get("slug") or ""))
            target = folder / os.path.basename(str(j.get("f") or ""))
        elif kind == "song":
            t = con.execute("SELECT rel FROM tracks WHERE id=?", (int(j.get("id") or 0),)).fetchone()
            target = _mdir() / t["rel"] if t else None
            if target is not None and target.parent.resolve() != d.resolve():
                target = None
            scan = True
        elif kind == "album":
            a = con.execute("SELECT path FROM albums WHERE id=?", (int(j.get("id") or 0),)).fetchone()
            target = (_mdir() / a["path"]) if a and not a["path"].endswith("#singles") else None
            scan = True
        else:
            return _err("Tipo desconocido")
        if target is None or not (target.exists()) or not _inside(target, d) or target.resolve() == d.resolve() or _hidden(target, d):
            return _err("Eso ya no está", 404)
        rel = _rel(target)
        r = con.execute("SELECT user_id FROM x_items WHERE rel=?", (rel,)).fetchone()
        if kind == "dvditem":
            r = con.execute("SELECT user_id FROM x_items WHERE rel=?", (_rel(target.parent),)).fetchone()
        if not _can_edit(u, r):
            return _err("Solo podés quitar lo que subiste vos", 403)
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        else:
            target.unlink(missing_ok=True)
        if kind == "dvditem":
            with _DVD_LOCK:
                m = _dvd_load(target.parent)
                m["items"] = [i for i in m["items"] if i.get("f") != target.name]
                _dvd_save(target.parent, m)
        con.execute("DELETE FROM x_items WHERE rel=? OR rel LIKE ?", (rel, rel.replace("%", "") + "/%"))
        if kind == "song":
            con.execute("DELETE FROM ug_media WHERE rel=?", (rel,))
        con.commit()
    finally:
        con.close()
    log.info("Contenido extra: %s quitado de %s por %s", kind, ar["name"], u["name"])
    if scan:
        _scan_soon(40)
    return jsonify({"ok": True})
