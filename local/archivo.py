"""Archivo FLACo!: compara tu biblioteca con el índice (un TXT) y baja lo que te falta.

No toca tus carpetas de música: las imágenes van a la carpeta de datos de la app, las
letras quedan como las "donadas" (tienen prioridad sobre .lrc e incrustada) y los datos
(biografía, fecha, descripción, formato…) van a la base de la app.
"""
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.parse

from . import config, net

USER = "archivo"          # "usuario" con el que quedan anotadas las letras bajadas
# etiqueta del índice -> (tipo de imagen de FLACo!, nombre corto)
PIECES = {
    "cover": ("alc", "portada"), "back cover": ("alb", "contraportada"),
    "label, side a": ("alm", "etiqueta A"), "label, side b": ("alm2", "etiqueta B"),
    "label, side c": ("alm3", "etiqueta C"), "label, side d": ("alm4", "etiqueta D"),
    "sleeve, side a": ("alf", "funda A"), "sleeve, side b": ("alf2", "funda B"),
    "cd": ("alcd", "CD"), "cd 2": ("alcd2", "CD 2"), "under the cd": ("alci", "lámina del CD"),
    "booklet inside": ("alcb", "interior del CD"), "gatefold": ("algt", "gatefold"),
    "photo": ("artist", "foto"), "banner": ("banner", "banner"),
}
PAGE = re.compile(r"^booklet page (\d{1,3})$")
SAFE_PATH = re.compile(r"^(?:img|lyrics)/[\w\-]+\.(?:jpg|jpeg|png|webp|gif|ttml|lrc|txt)$")

# campos de las líneas "info" que se usan: campo -> nombre en pantalla
ALBUM_INFO = {"date": "fecha", "descr": "descripción", "wiki": "Wikipedia", "rmk": "remaster", "section": "sección", "format": "formato"}
ARTIST_INFO = {"bio": "biografía", "wiki": "Wikipedia"}
DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")

JOB = {"running": False, "done": 0, "total": 0, "ok": 0, "errors": []}
_job_lock = threading.Lock()
_index = {"url": "", "at": 0.0, "data": None}


# ---------- índice ----------
def parse(text):
    out = {"artists": {}, "albums": {}, "lyrics": {}, "images": {}, "tracks": {}, "info": {}, "translations": {}}
    if not text.lstrip("\ufeff").startswith("# FLACo!"):
        raise ValueError("Esa dirección no devolvió el índice de un Archivo FLACo!")
    for line in text.lstrip("\ufeff").splitlines():
        if not line or line.startswith("#"):
            continue
        f = line.split("\t")
        if f[0] == "artist" and len(f) >= 3:
            out["artists"][f[1]] = f[2]
        elif f[0] == "album" and len(f) >= 5:
            out["albums"][f[1]] = {"artist": f[2], "year": f[3], "name": f[4]}
        elif f[0] == "lyric" and len(f) >= 7 and SAFE_PATH.match(f[6]):
            out["lyrics"].setdefault(f[2], []).append({"disc": _int(f[3]), "no": _int(f[4]), "title": f[5], "path": f[6]})
        elif f[0] == "image" and len(f) >= 5 and f[1] in ("artist", "album") and SAFE_PATH.match(f[4]):
            label = f[3].strip().lower()
            page = PAGE.match(label)
            kind = ("page", int(page[1])) if page and f[1] == "album" else (PIECES.get(label, (None,))[0], 0)
            # el índice trae cambiadas las etiquetas "Under the CD" y "Booklet inside": manda el nombre del archivo
            piece = re.match(rf"^img/(alcb|alci)_{re.escape(f[2])}\.", f[4])
            if piece and kind[0] in ("alcb", "alci"):
                kind = (piece[1], 0)
            if kind[0] and (f[1] == "artist") == (kind[0] in ("artist", "banner")):
                out["images"].setdefault((f[1], f[2]), {})[kind] = f[4]
        elif f[0] == "track" and len(f) >= 8:
            out["tracks"].setdefault(f[2], []).append({"id": f[1], "disc": _int(f[3]), "no": _int(f[4]),
                                                       "quality": f[6], "title": f[7]})
        elif f[0] == "info" and len(f) >= 5 and f[1] in ("artist", "album"):
            value = "\t".join(f[4:]).replace("\\n", "\n").strip()
            if value:
                out["info"].setdefault((f[1], f[2]), {})[f[3]] = value
        elif f[0] == "translation" and len(f) >= 4 and SAFE_PATH.match(f[3]):
            out["translations"].setdefault(f[1], []).append({"lang": f[2].lower(), "path": f[3]})
    return out


def _int(v):
    return int(v) if str(v).isdigit() else 0


def index(fresh=False):
    url = config.load()["archive_url"]
    if not url:
        raise ValueError("Falta la dirección del archivo")
    if fresh or _index["url"] != url or time.time() - _index["at"] > 600:
        _index.update(url=url, at=time.time(), data=parse(net.get(url, timeout=30).decode("utf-8", "replace")))
    return _index["data"]


# ---------- comparar ----------
def _key(s):
    s = unicodedata.normalize("NFKD", s or "").casefold().replace("&", "and")
    return "".join(c for c in s if c.isalnum())


def _artist_key(s):
    return _key(re.sub(r"^\s*(the|el|la|los|las)\s+", "", s or "", flags=re.I))


def _name_keys(name):
    """(clave exacta, clave sin ningún paréntesis)."""
    from flaco_core.util import strip_remaster
    full = re.sub(r"\s*[\(\[](?:19|20)\d{2}[\)\]]\s*$", "", strip_remaster(name or "")[0])
    loose = re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", full)
    return _key(full), _key(loose) or _key(full)


def _library():
    from flaco_core.db import db
    con = db()
    try:
        artists = {r["id"]: dict(r) for r in con.execute("SELECT id,name,bio,wiki FROM artists")}
        albums = [dict(r) for r in con.execute("SELECT id,artist_id,name,year,cover,date,date_set,descr,wiki,rmk,section FROM albums")]
        tracks = {}
        for r in con.execute("SELECT album_id,rel,title,no,disc,missing,lyr FROM tracks ORDER BY ord"):
            if not r["missing"]:
                tracks.setdefault(r["album_id"], []).append(dict(r))
        have_lyr = {}       # track_rel -> formatos de letra ya aprobados
        for r in con.execute("SELECT track_rel,fmt FROM lyrics_don WHERE status='approved'"):
            have_lyr.setdefault(r[0], set()).add(r[1])
        have_tr = {(r[0], r[1]) for r in con.execute("SELECT track_rel,lang FROM lyrics_tr WHERE status='approved'")}
    finally:
        con.close()
    return artists, albums, tracks, have_lyr, have_tr


def _match(ix, artists, albums):
    """{id de álbum local: (id en el archivo, "same" | "edition")}."""
    remote = {}
    for rid, a in ix["albums"].items():
        remote.setdefault(_artist_key(ix["artists"].get(a["artist"], "")), []).append((rid, a, _name_keys(a["name"])))
    out = {}
    for al in albums:
        full, loose = _name_keys(al["name"])
        best = None
        for rid, a, (rfull, rloose) in remote.get(_artist_key(artists.get(al["artist_id"], "")), []):
            if loose != rloose:
                continue
            same_year = not al["year"] or not a["year"] or str(al["year"]) == a["year"]
            score = (full == rfull and same_year, full == rfull, same_year)
            if best is None or score > best[0]:
                best = (score, rid)
        if best:
            out[al["id"]] = (best[1], "same" if best[0][0] else "edition")
    return out


def _lyric_for(lyric, tracks):
    full, loose = _name_keys(lyric["title"])
    for pos in (0, 1):
        hits = [t for t in tracks if _name_keys(t["title"])[pos] == (full, loose)[pos]]
        if hits:
            return max(hits, key=lambda t: (t["no"] == lyric["no"], (t["disc"] or 1) == lyric["disc"]))
    return None


def _has_cover(al, tracks):
    from flaco_core.db import _mdir
    from flaco_core.meta import embedded_art
    if al["cover"] and (_mdir() / al["cover"]).is_file():
        return True
    return bool(tracks) and embedded_art(_mdir() / tracks[0]["rel"]) is not None


def _local_image(kind, key):
    from flaco_core.images import img_dir, _img_name
    return (img_dir() / _img_name(kind[0], key)).is_file()


def _clean_info(field, value):
    """El valor del índice listo para guardar, o None si no sirve."""
    from flaco_core.formatos import FORMATS
    from flaco_core.util import _wiki_clean
    if field == "date":
        return value if DATE.match(value) else None
    if field == "wiki":
        return _wiki_clean(value)[0]
    if field == "format":
        return value if value in FORMATS else None
    if field in ("section", "rmk"):
        return value[:40] if "<" not in value and ">" not in value else None
    return value[:5000]


def _info_items(info, fields, row, replace):
    """Datos del archivo que faltan (o, con replace, que son distintos)."""
    from flaco_core import formatos, pendientes
    items = []
    for field, label in fields.items():
        value = _clean_info(field, info.get(field, "")) if info.get(field) else None
        if not value:
            continue
        if field == "format":
            alid = row["id"]
            chosen = alid in formatos._fm_map() or alid in pendientes.cdonly_ids() or alid in pendientes.digonly_ids()
            need = formatos.fmt_of(alid) != value and (replace or not chosen)
        elif field == "date":       # la de los tags no es confiable: solo se respeta la puesta a mano
            need = (row["date"] or "") != value and (replace or not row["date_set"])
        else:
            need = (row[field] or "") != value and (replace or not row[field])
        if need:
            items.append({"type": "info", "field": field, "value": value, "key": row["id"], "path": field, "label": label})
    return items


def _not_here(remote, tracks):
    """Temas que el archivo tiene de un álbum y en tu copia no están."""
    mine = {k for t in tracks for k in _name_keys(t["title"])}
    return [t["title"] for t in remote if t["quality"] != "MISSING" and not mine.intersection(_name_keys(t["title"]))]


def _wanted(ix, replace):
    """Todo lo que coincide: (álbumes, artistas). Cada uno con su lista de cosas para bajar."""
    from flaco_core.booklet import booklet_versions
    artists, albums, tracks, have_lyr, have_tr = _library()
    matches = _match(ix, {i: a["name"] for i, a in artists.items()}, albums)
    out_al, out_ar = [], []
    for al in albums:
        if al["id"] not in matches:
            continue
        rid, how = matches[al["id"]]
        remote, items, total = ix["albums"][rid], [], 0
        has_book = bool(booklet_versions(al["id"]))
        for kind, path in sorted(ix["images"].get(("album", rid), {}).items()):
            total += 1
            if kind[0] == "page":
                if replace or not has_book:
                    items.append({"type": "page", "n": kind[1], "path": path, "label": "cuadernillo"})
                continue
            have = _local_image(kind, al["id"]) or (kind[0] == "alc" and _has_cover(al, tracks.get(al["id"], [])))
            if replace or not have:
                label = next(v[1] for v in PIECES.values() if v[0] == kind[0])
                items.append({"type": "img", "kind": kind[0], "key": al["id"], "path": path, "label": label})
        seen = set()
        for ly in ix["lyrics"].get(rid, []):
            t = _lyric_for(ly, tracks.get(al["id"], []))
            if not t or t["rel"] in seen:
                continue
            seen.add(t["rel"])
            total += 1
            have = have_lyr.get(t["rel"], set())
            if ly["path"].endswith(".txt"):     # sin tiempos: solo si el tema no tiene ninguna letra
                need = not have and not t["lyr"]
            else:
                need = "ttml" not in have
            if replace or need:
                items.append({"type": "lyric", "track": t, "path": ly["path"], "label": "letra"})
        for rt in ix["tracks"].get(rid, []):
            for tr in ix["translations"].get(rt["id"], []):
                t = _lyric_for(rt, tracks.get(al["id"], []))
                if not t:
                    continue
                total += 1
                if replace or (t["rel"], tr["lang"]) not in have_tr:
                    items.append({"type": "translation", "track": t, "lang": tr["lang"], "path": tr["path"], "label": "traducción"})
        info = ix["info"].get(("album", rid), {})
        total += sum(1 for f in ALBUM_INFO if info.get(f))
        items += _info_items(info, ALBUM_INFO, al, replace)
        out_al.append({"id": al["id"], "name": al["name"], "year": al["year"], "artist": artists.get(al["artist_id"], {}).get("name", ""),
                       "match": how, "remote": remote["name"], "remoteYear": remote["year"], "total": total, "items": items,
                       "notHereTracks": _not_here(ix["tracks"].get(rid, []), tracks.get(al["id"], []))})
    by_key, info_key = {}, {}
    for rid, name in ix["artists"].items():
        by_key.setdefault(_artist_key(name), {}).update(ix["images"].get(("artist", rid), {}))
        info_key.setdefault(_artist_key(name), {}).update(ix["info"].get(("artist", rid), {}))
    for aid, row in artists.items():
        name = row["name"]
        items = _info_items(info_key.get(_artist_key(name), {}), ARTIST_INFO, row, replace)
        for kind, path in sorted(by_key.get(_artist_key(name), {}).items()):
            if replace or not _local_image(kind, aid):
                label = next(v[1] for v in PIECES.values() if v[0] == kind[0])
                items.append({"type": "img", "kind": kind[0], "key": aid, "path": path, "label": label})
        if items:
            out_ar.append({"id": aid, "name": name, "items": items})
    return out_al, out_ar, len(albums), len({m[0] for m in matches.values()})


def _summary(items):
    count = {}
    for i in items:
        count[i["label"]] = count.get(i["label"], 0) + 1
    plural = {"letra": "letras", "traducción": "traducciones"}
    return ", ".join(f"{n} {plural[k] if n > 1 else k}" if k in plural else (f"{k} ({n} págs.)" if k == "cuadernillo" else k)
                     for k, n in count.items())


def compare(replace=False, fresh=True):
    ix = index(fresh)
    albums, artists, total, found = _wanted(ix, replace)
    rows = [{**{k: v for k, v in a.items() if k != "items"}, "missing": len(a["items"]), "summary": _summary(a["items"])}
            for a in albums]
    rows.sort(key=lambda r: (not r["missing"], r["artist"].casefold(), str(r["year"])))
    return {"albums": rows, "artistItems": sum(len(a["items"]) for a in artists), "library": total,
            "archive": len(ix["albums"]), "notHere": len(ix["albums"]) - found}


# ---------- bajar ----------
def _download(path):
    base = config.load()["archive_url"]
    return net.get(urllib.parse.urljoin(base, "/" + path), timeout=40)


def _write(dest, data):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".dl_{secrets.token_hex(4)}")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def _save_image(kind, key, data):
    from flaco_core import images
    if not images._img_ok(data):
        raise ValueError("no es una imagen")
    if data[:3] == b"\xff\xd8\xff":     # ya viene procesada: se guarda tal cual, sin recomprimir
        _write(images.img_dir() / images._img_name(kind, key), data)
        try:
            (images.img_dir() / images._img_name(kind, key, "gif")).unlink()
        except OSError:
            pass
        images._IMG["ts"] = 0.0
    elif not images.save_image(kind, key, data, "fit", 2000):
        raise ValueError("no pude convertir la imagen")


def _save_lyric(track, path, data, artist, album, lang=None):
    """Letra (lang=None) o traducción de un tema, anotada como del Archivo."""
    from flaco_core.db import db
    from flaco_core.meta import _lyr_dir, lyrics_from_bytes
    fmt = path.rsplit(".", 1)[1]
    if lang and fmt == "txt":
        raise ValueError("una traducción sin tiempos no se puede mostrar")
    if not lyrics_from_bytes(data, fmt)["lines"]:
        raise ValueError("letra vacía")
    table, prefix = ("lyrics_tr", "tr_") if lang else ("lyrics_don", "")
    cols = ["user_id", "user_name", "track_rel", "title", "artist", "album", "fmt", "filename", "size", "status", "created", "reviewed"]
    vals = [USER, "Archivo FLACo!", track["rel"], track["title"], artist, album, fmt, path, len(data), "approved", time.time(), time.time()]
    where, args = "track_rel=? AND user_id=?", [track["rel"], USER]
    if lang:
        cols.append("lang")
        vals.append(lang)
        where += " AND lang=?"
        args.append(lang)
    con = db()
    try:
        old = [(r[0], r[1]) for r in con.execute(f"SELECT id,fmt FROM {table} WHERE {where}", args)]
        cur = con.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
        _write(_lyr_dir() / f"{prefix}{cur.lastrowid}.{fmt}", data)
        for lid, ext in old:
            con.execute(f"DELETE FROM {table} WHERE id=?", (lid,))
            (_lyr_dir() / f"{prefix}{lid}.{ext}").unlink(missing_ok=True)
        if not lang:
            con.execute("UPDATE tracks SET lyr=1 WHERE rel=?", (track["rel"],))
        con.commit()
    finally:
        con.close()


def _save_info(table, key, field, value):
    from flaco_core.db import db
    if field == "format":
        return _apply_format(key, value)
    sets, vals = [f"{field}=?"], [value]        # field sale de ALBUM_INFO / ARTIST_INFO
    if field == "date":     # como si fuera manual: el escaneo no la pisa, y el año acompaña
        sets += ["date_set=1", "year=?"]
        vals.append(value[:4])
    con = db()
    try:
        con.execute(f"UPDATE {table} SET {','.join(sets)} WHERE id=?", vals + [key])
        con.commit()
    finally:
        con.close()


def _apply_format(alid, fmt):
    from flaco_core import formatos, pendientes
    from flaco_core.db import db
    family = formatos.FORMATS[fmt][1]
    con = db()
    try:
        pendientes._schema(con)
        formatos._fschema(con)
        con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field IN (?,?)", (alid, pendientes.CDONLY, pendientes.DIGONLY))
        mark = {"cd": pendientes.CDONLY, "dig": pendientes.DIGONLY}.get(family)
        if mark:
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (alid, mark, None, time.time()))
        con.execute("INSERT OR REPLACE INTO album_formats(album_id,fmt,color) VALUES(?,?,'')", (alid, fmt))
        con.commit()
    finally:
        con.close()
    pendientes._CD["t"] = 0.0
    pendientes._inval()
    formatos.fmt_flush()


def _set_format(alid, kinds):
    """Cuando el índice no dice el formato: si el álbum está como LP por defecto y lo bajado es de CD (o de un doble LP), ponerle ese formato."""
    from flaco_core import formatos
    if formatos.fmt_of(alid) != "lp" or alid in formatos._fm_map():
        return
    cd = kinds & {"alcd", "alcd2", "alci", "alcb", "page"}
    vinyl = kinds & {"alm", "alm2", "alm3", "alm4", "alf", "alf2"}
    if any(_local_image((k,), alid) for k in ("alm", "alm2", "alf", "alf2", "ald")) and not vinyl:
        return
    if cd and not vinyl:
        fmt = "cd2" if "alcd2" in kinds else "cd"
    elif kinds & {"alm3", "alm4"}:
        fmt = "lp2g" if "algt" in kinds else "lp2"
    else:
        return
    _apply_format(alid, fmt)


def _run(albums, artists):
    from flaco_core import booklet, pendientes
    try:
        for group, is_album in [(a, True) for a in albums] + [(a, False) for a in artists]:
            got = set()
            pages = []
            for it in group["items"]:
                try:
                    if it["type"] == "info":
                        _save_info("albums" if is_album else "artists", it["key"], it["field"], it["value"])
                        JOB["ok"] += 1
                        JOB["done"] += 1
                        continue
                    data = _download(it["path"])
                    if it["type"] == "translation":
                        _save_lyric(it["track"], it["path"], data, group["artist"], group["name"], it["lang"])
                    elif it["type"] == "lyric":
                        _save_lyric(it["track"], it["path"], data, group["artist"], group["name"])
                    elif it["type"] == "page":
                        pages.append((it["n"], data))
                    else:
                        _save_image(it["kind"], it["key"], data)
                        got.add(it["kind"])
                    JOB["ok"] += 1
                except Exception as e:      # una que falle no corta el resto
                    print(f"archivo: {it['path']}: {e}")
                    JOB["errors"].append(f"{group['name']}: {it['label']}: {e}")
                JOB["done"] += 1
            if pages:       # el cuadernillo se guarda corrido (1, 2, 3...) aunque falte alguna página
                old = len(booklet.booklet_versions(group["id"]))
                for n, (_, data) in enumerate(sorted(pages), 1):
                    _save_image("albp", booklet._key(group["id"], n), data)
                for n in range(len(pages) + 1, old + 1):
                    booklet._path(group["id"], n).unlink(missing_ok=True)
                booklet._drop_thumbs(group["id"])
                booklet._flush()
                got.add("page")
            if is_album and got:
                _set_format(group["id"], got)
        pendientes._inval()
    except Exception as e:
        import traceback
        traceback.print_exc()
        JOB["errors"].append(str(e))
    finally:
        JOB["running"] = False


def start(ids=None, replace=False):
    """ids=None: todo lo que coincide con la misma edición, más fotos de artistas. Si no, esos álbumes."""
    with _job_lock:
        if JOB["running"]:
            return False
        JOB.update(running=True, done=0, total=0, ok=0, errors=[])
    try:
        albums, artists, _, _ = _wanted(index(), replace)
        if ids is None:
            albums = [a for a in albums if a["match"] == "same"]
        else:
            albums, artists = [a for a in albums if a["id"] in ids], []
        JOB["total"] = sum(len(g["items"]) for g in albums + artists)
    except Exception:
        JOB["running"] = False
        raise
    threading.Thread(target=_run, args=(albums, artists), daemon=True).start()
    return True


# ---------- letras para un CD de audio ----------
def archive_lyric(artist, album, title, no):
    """TTML del archivo para una pista que no está en la biblioteca, o None."""
    from flaco_core.meta import lyrics_from_bytes
    ix = index()
    a_key, al_key, t_key = _artist_key(artist), _name_keys(album)[1], _name_keys(title)[1]
    hits = [ly for rid, al in ix["albums"].items()
            if _name_keys(al["name"])[1] == al_key and _artist_key(ix["artists"].get(al["artist"], "")) == a_key
            for ly in ix["lyrics"].get(rid, []) if _name_keys(ly["title"])[1] == t_key]
    if not hits:
        return None
    path = max(hits, key=lambda ly: ly["no"] == no)["path"]
    out = lyrics_from_bytes(_download(path), path.rsplit(".", 1)[1])
    if not out["lines"]:
        return None
    out["credit"] = {"by": "Archivo FLACo!", "anon": False, "deleted": False}
    return out


def cd_lyrics(artist, album, title, no, dur):
    from flaco_core.meta import parse_lyrics
    from . import letras
    if album:
        try:
            found = archive_lyric(artist, album, title, no)
            if found:
                return found
        except Exception as e:      # archivo caído: seguimos con LRCLIB
            print(f"archivo: letra de CD: {e}")
    text = letras.get({"artist": artist, "title": title, "album": album, "dur": dur})
    return parse_lyrics(text) if text else {"synced": False, "lines": []}


def register(app):
    from flask import jsonify, request

    def fail(e):
        print(f"archivo: {e}")
        return jsonify({"error": str(e) if isinstance(e, ValueError) else f"No pude leer el archivo ({e})"}), 502

    @app.get("/_local/api/cd/lyrics")
    def cd_lyrics_route():
        a = request.args
        artist, title = a.get("artist", "").strip(), a.get("title", "").strip()
        if not artist or not title:
            return jsonify({"synced": False, "lines": []})
        return jsonify(cd_lyrics(artist, a.get("album", "").strip(), title, _int(a.get("no", "")),
                                 a.get("dur", default=0.0, type=float)))

    @app.get("/_local/api/archive/compare")
    def archive_compare():
        try:
            return jsonify(compare(request.args.get("replace") == "1", request.args.get("fresh") == "1"))
        except Exception as e:
            return fail(e)

    @app.post("/_local/api/archive/get")
    def archive_get():
        d = request.get_json(silent=True) or {}
        ids = d.get("albums")
        try:
            if not start(set(ids) if isinstance(ids, list) else None, bool(d.get("replace"))):
                return jsonify({"error": "Ya hay una descarga en curso"}), 409
        except Exception as e:
            return fail(e)
        return jsonify({"ok": True, **JOB})

    @app.get("/_local/api/archive/job")
    def archive_job():
        return jsonify({**JOB, "errors": JOB["errors"][-20:]})
