"""Falta personalizar: que le falta a cada artista y album, y que se puede marcar como completado.

Lo ven y lo usan admins y personalizadores (rutas /api/admin/pending y /api/admin/done, ver CUST_RE en config.py).

Un dato esta COMPLETO cuando:
  - se cargo a mano (nombre / fecha / descripcion / Wikipedia / imagenes propias), o
  - alguien lo marco como completado («ya estaba bien»), solo para los datos que lo permiten.

Lo que viene de los tags del FLAC no es confiable, asi que no cuenta hasta que alguien lo revise.
NO se pueden marcar (hay que cargarlos de verdad): portada, contraportada y piezas del vinilo del album, foto y portada (banner) del
artista, y descripciones. La fecha solo se puede marcar si esta completa (AAAA-MM-DD).
Excepcion, por otro camino: si un album NO trae funda interior se marca «sin funda» (POST /api/admin/album/<id>/nosleeve, cuenta para los lados A y B;
el front pide confirmar) y el visor 3D la saca por completo. Subir una funda desde cero quita esa marca.
"""
from __future__ import annotations

import datetime as _dt
import re
import time

from flask import jsonify, request

from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user
from .images import img_v
from .shapes import shaped_ids
from .settings import is_admin_raw
from .config import CUST_USERS

# (clave, titulo, imagen_kind | None, se puede marcar)
# La galleta entera del vinilo ("disc") NO es requisito: se puede subir, pero no figura en Falta personalizar.
ALBUM_FIELDS = (
    ("name", "Nombre", None, True),
    ("date", "Fecha", None, True),
    ("descr", "Descripción", None, False),
    ("wiki", "Wikipedia", None, True),
    ("cover", "Portada", "alc", False),
    ("back", "Contraportada", "alb", False),
    ("center", "Centro del vinilo (lado A)", "alm", False),
    ("center2", "Centro del vinilo (lado B)", "alm2", False),
    ("sleeve", "Funda interior (lado A)", "alf", False),
    ("sleeve2", "Funda interior (lado B)", "alf2", False),
)
ARTIST_FIELDS = (
    ("photo", "Foto", "artist", False),
    ("banner", "Portada (banner)", "banner", False),
    ("bio", "Descripción", None, False),
)
CD_FIELD = ("cdart", "Cara del CD", "alcd", False)  # solo en albumes «solo CD» (el cuadernillo y la lamina de la bandeja son opcionales)
FIELDS = {"album": {f[0]: f for f in ALBUM_FIELDS + (CD_FIELD,)}, "artist": {f[0]: f for f in ARTIST_FIELDS}}
NO_MARK = {  # por que no se puede marcar
    "descr": "La descripción no se marca: hay que escribirla.",
    "cover": "La portada de los FLAC es de mala calidad: hay que subir una buena.",
    "back": "La contraportada no se marca: hay que subirla.",
    "photo": "La foto del artista no se marca: hay que subirla.",
    "banner": "La portada del artista no se marca: hay que subirla.",
    "bio": "La descripción no se marca: hay que escribirla.",
    "piece": "Las piezas del vinilo no se marcan: hay que subirlas.",
    "cdart": "La cara del CD no se marca: hay que subirla.",
}
SLEEVE_KEYS = ("sleeve", "sleeve2")
CDONLY = "cdonly"  # marca (en cust_done) de «este album solo salio en CD»: el visor 3D muestra un jewel case y no se piden piezas de vinilo
DIGONLY = "digonly"  # marca de «este album solo salio en digital»: no se piden piezas fisicas y el visor no muestra vinilo ni caja
NOWIKI = "nowiki"  # marca de «este album no tiene Wikipedia»: cuenta como completo y la pagina no muestra el boton de busqueda
VINYL_KEYS = ("center", "center2", "sleeve", "sleeve2")
NOSLEEVE = "nosleeve"  # marca (en cust_done) de «este album no tiene funda interior»: vale para el lado A y el B a la vez
NO_SLEEVE_HINT = "Si este álbum no trae funda interior, marcalo con clic derecho (te pide confirmar); si la trae, subila."
FULL_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
MARK_ALL_NAME = "???"  # artista de la musica misteriosa: no se personaliza

_SCHEMA_OK = {"v": False}


def _schema(con):
    if _SCHEMA_OK["v"]:
        return
    con.execute("CREATE TABLE IF NOT EXISTS cust_done(kind TEXT NOT NULL, id INTEGER NOT NULL, field TEXT NOT NULL, who TEXT, ts REAL, "
                "PRIMARY KEY(kind, id, field))")
    # trabajo en pareja: equipo (2 personas), reparto por artista, presencia / foco y bitacora de cambios
    con.execute("CREATE TABLE IF NOT EXISTS cust_team(id INTEGER PRIMARY KEY, a TEXT, b TEXT, ts REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS cust_split(artist_id INTEGER PRIMARY KEY, uid TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS cust_focus(uid TEXT PRIMARY KEY, seen REAL, kind TEXT, eid INTEGER, field TEXT, name TEXT, ts REAL)")
    con.execute("CREATE TABLE IF NOT EXISTS cust_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, uid TEXT, kind TEXT, eid INTEGER, what TEXT, name TEXT)")
    # nombres opcionales de los discos de un album multi-CD (vaciar el nombre = volver a «Disco N»)
    con.execute("CREATE TABLE IF NOT EXISTS album_discs(album_id INTEGER NOT NULL, disc INTEGER NOT NULL, name TEXT NOT NULL, PRIMARY KEY(album_id, disc))")
    con.commit()
    _SCHEMA_OK["v"] = True


_NS = {"t": 0.0, "ids": frozenset()}


def nosleeve_ids():
    """Ids de albumes marcados «sin funda interior» (cache corto: lo pide album_json por cada album)."""
    if time.time() - _NS["t"] < 5:
        return _NS["ids"]
    con = db()
    try:
        _schema(con)
        _NS["ids"] = frozenset(r["id"] for r in con.execute("SELECT id FROM cust_done WHERE kind='album' AND field=?", (NOSLEEVE,)))
        _NS["t"] = time.time()
    finally:
        con.close()
    return _NS["ids"]


def _ns_flush():
    _NS["t"] = 0.0


_CD = {"t": 0.0, "ids": frozenset()}


def cdonly_ids():
    """Ids de albumes marcados «solo salio en CD» (mismo cache corto que nosleeve_ids)."""
    if time.time() - _CD["t"] < 5:
        return _CD["ids"]
    con = db()
    try:
        _schema(con)
        _CD["ids"] = frozenset(r["id"] for r in con.execute("SELECT id FROM cust_done WHERE kind='album' AND field=?", (CDONLY,)))
        _CD["t"] = time.time()
    finally:
        con.close()
    return _CD["ids"]


_NW = {"t": 0.0, "ids": frozenset()}


def nowiki_ids():
    """Ids de albumes marcados «no tiene Wikipedia» (mismo cache corto que cdonly_ids)."""
    if time.time() - _NW["t"] < 5:
        return _NW["ids"]
    con = db()
    try:
        _schema(con)
        _NW["ids"] = frozenset(r["id"] for r in con.execute("SELECT id FROM cust_done WHERE kind='album' AND field=?", (NOWIKI,)))
        _NW["t"] = time.time()
    finally:
        con.close()
    return _NW["ids"]


_DG = {"t": 0.0, "ids": frozenset()}


def digonly_ids():
    """Ids de albumes marcados «solo salio en digital» (mismo cache corto que cdonly_ids)."""
    if time.time() - _DG["t"] < 5:
        return _DG["ids"]
    con = db()
    try:
        _schema(con)
        _DG["ids"] = frozenset(r["id"] for r in con.execute("SELECT id FROM cust_done WHERE kind='album' AND field=?", (DIGONLY,)))
        _DG["t"] = time.time()
    finally:
        con.close()
    return _DG["ids"]


_DN = {"t": 0.0, "m": {}}


def disc_names(alid=None):
    """{album_id: {disc: nombre}} o los nombres de un album ({disc: nombre}). Cache corto: album_json lo pide por cada album de una lista."""
    if time.time() - _DN["t"] >= 5:
        con = db()
        try:
            _schema(con)
            m = {}
            for r in con.execute("SELECT album_id,disc,name FROM album_discs ORDER BY album_id,disc"):
                m.setdefault(r["album_id"], {})[str(r["disc"])] = r["name"]
            _DN["m"] = m
            _DN["t"] = time.time()
        finally:
            con.close()
    return _DN["m"] if alid is None else (_DN["m"].get(alid) or {})


def _dn_flush():
    _DN["t"] = 0.0


def clear_marks(kind, eid, fields):
    """Al editar un dato a mano se descarta la marca anterior (si despues se vacia, vuelve a pedir revision)."""
    con = db()
    try:
        _schema(con)
        con.executemany("DELETE FROM cust_done WHERE kind=? AND id=? AND field=?", [(kind, eid, f) for f in fields])
        con.commit()
    finally:
        con.close()
    if NOSLEEVE in fields:
        _ns_flush()
    if CDONLY in fields:
        _CD["t"] = 0.0
    if DIGONLY in fields:
        _DG["t"] = 0.0
    if NOWIKI in fields:
        _NW["t"] = 0.0


def full_date(s):
    m = FULL_DATE.match(str(s or "").strip())
    if not m:
        return False
    try:
        _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return False
    return True


def _marks(con):
    return {(r["kind"], r["id"], r["field"]): r for r in con.execute("SELECT kind,id,field,who,ts FROM cust_done")}


def _item(f, ok, why, mk, by=None, markable=None, block=None):
    return {"f": f[0], "label": f[1], "ok": bool(ok), "why": why, "marked": bool(mk), "by": by,
            "markable": bool(f[3]) if markable is None else markable, "block": block}


def album_state(r, marks, shaped):
    """r: fila con id,name,nset,date,date_set,descr,wiki. Devuelve la lista de datos con su estado."""
    out = []
    dig = ("album", r["id"], DIGONLY) in marks
    cd = ("album", r["id"], CDONLY) in marks and not dig
    if dig:  # solo digital: no hay contraportada ni piezas fisicas; portada, nombre, fecha, descripcion y Wikipedia si
        fields = tuple(x for x in ALBUM_FIELDS if x[0] in ("name", "date", "descr", "wiki", "cover"))
    elif cd:  # solo CD: sin piezas de vinilo; se pide la cara del CD (cuadernillo y lamina son opcionales)
        fields = tuple(x for x in ALBUM_FIELDS if x[0] not in VINYL_KEYS) + (CD_FIELD,)
    else:
        fields = ALBUM_FIELDS
    from .formatos import EXTRA_REQUIRED, PIECES, fmt_key  # import diferido: formatos se carga despues
    for k in EXTRA_REQUIRED.get(fmt_key(r["id"], cd, dig), ()):  # piezas extra del formato (2.º disco, 2.º CD)
        fields = fields + ((k, PIECES[k][1], PIECES[k][0], False),)
    for f in fields:
        k, mk = f[0], marks.get(("album", r["id"], f[0]))
        by = mk["who"] if mk else None
        if k == "name":
            ok, why = (bool(r["nset"]) or bool(mk)), "Viene de los tags o de la carpeta: revisalo"
            out.append(_item(f, ok, None if ok else why, mk and not r["nset"], by))
        elif k == "date":
            d = (r["date"] or "").strip()
            full = full_date(d)
            if not d:
                out.append(_item(f, False, "No tiene fecha", False, markable=False, block="Primero cargá la fecha completa."))
            elif not full:
                out.append(_item(f, False, "Solo tiene %s: falta el día completo" % ("año" if len(d) == 4 else "año y mes"), False,
                                 markable=False, block="Para marcarla tiene que estar completa (año, mes y día)."))
            else:
                ok = bool(r["date_set"]) or bool(mk)
                out.append(_item(f, ok, None if ok else "Viene de los tags: revisala", mk and not r["date_set"], by))
        elif k == "descr":
            ok = bool((r["descr"] or "").strip())
            out.append(_item(f, ok, None if ok else "No tiene descripción", False, markable=False, block=NO_MARK[k]))
        elif k == "wiki":
            has = bool((r["wiki"] or "").strip())
            nwm = marks.get(("album", r["id"], NOWIKI))
            nw = bool(nwm) and not has
            ok = has or bool(mk) or nw
            it = _item(f, ok, None if ok else "Sin enlace de Wikipedia: cargalo, o marcá (clic derecho) que este álbum no tiene", (mk and not has) or nw,
                       nwm["who"] if nw else by)
            it["nowiki"] = nw
            it["can_nowiki"] = not has
            out.append(it)
        elif k in ("cover", "back"):
            ok = img_v(f[2], r["id"]) > 0 or r["id"] in shaped
            out.append(_item(f, ok, None if ok else ("Es la portada embebida del FLAC: subí una buena" if k == "cover" else "Es la automática (lista de temas): subí la real"),
                             False, markable=False, block=NO_MARK[k]))
        elif k in SLEEVE_KEYS:  # funda interior: o se sube, o se marca (aparte, con confirmacion) que el album no la tiene
            ns = marks.get(("album", r["id"], NOSLEEVE))
            has = img_v(f[2], r["id"]) > 0
            it = _item(f, has or bool(ns), None if (has or ns) else "Se ve la automática: subí la funda, o marcá que no tiene",
                       bool(ns) and not has, ns["who"] if ns and not has else None, markable=False, block=NO_SLEEVE_HINT)
            it["nosleeve"] = bool(ns) and not has
            it["can_nosleeve"] = not has
            out.append(it)
        else:  # piezas del vinilo (o la cara del CD)
            ok = img_v(f[2], r["id"]) > 0
            out.append(_item(f, ok, None if ok else "Se ve la automática: subí la pieza", False, markable=False,
                             block=NO_MARK["cdart" if k == "cdart" else "piece"]))
    return out


def artist_state(r, marks):
    out = []
    for f in ARTIST_FIELDS:
        if f[0] == "bio":
            ok = bool((r["bio"] or "").strip())
            out.append(_item(f, ok, None if ok else "No tiene descripción", False, markable=False, block=NO_MARK["bio"]))
        else:
            ok = img_v(f[2], r["id"]) > 0
            out.append(_item(f, ok, None if ok else ("Se usa la portada de un álbum: subí una foto" if f[0] == "photo" else "No tiene portada"),
                             False, markable=False, block=NO_MARK[f[0]]))
    return out


def _entities(con):
    """Todos los artistas y albumes personalizables, con su estado, ordenados por artista (el artista primero)."""
    marks = _marks(con)
    shaped = set(shaped_ids())
    arts = {r["id"]: r for r in con.execute("SELECT id,name,sort,bio FROM artists WHERE name<>? ORDER BY sort, name", (MARK_ALL_NAME,))}
    als = con.execute("SELECT id,artist_id,name,year,date,date_set,nset,descr,wiki,kind FROM albums WHERE path NOT LIKE '%#singles' ORDER BY COALESCE(NULLIF(year,''), substr(date,1,4), ''), COALESCE(date,''), name").fetchall()
    by_ar = {}
    for a in als:
        if a["artist_id"] in arts:
            by_ar.setdefault(a["artist_id"], []).append(a)
    out = []
    for aid, ar in arts.items():
        if not by_ar.get(aid):
            continue
        out.append({"kind": "artist", "id": aid, "name": ar["name"], "artist": ar["name"], "artist_id": aid, "fields": artist_state(ar, marks)})
        for a in by_ar[aid]:
            out.append({"kind": "album", "id": a["id"], "name": a["name"], "artist": ar["name"], "artist_id": aid,
                        "year": a["year"] or "", "cdonly": 1 if ("album", a["id"], CDONLY) in marks else 0,
                        "digonly": 1 if ("album", a["id"], DIGONLY) in marks else 0,
                        "fmt": __import__("flaco_core.formatos", fromlist=["fmt_key"]).fmt_key(a["id"], ("album", a["id"], CDONLY) in marks, ("album", a["id"], DIGONLY) in marks), "fields": album_state(a, marks, shaped)})
    return out


def _todo(e):
    return [f for f in e["fields"] if not f["ok"]]


@app.get("/api/admin/pending")
def admin_pending():
    kind = request.args.get("kind", "all")
    field = request.args.get("field", "")
    who = request.args.get("who", "")  # "" = todo, "me" = lo mio, "other" = lo de la otra persona, "none" = sin repartir
    q = (request.args.get("q") or "").strip().lower()
    show_done = request.args.get("done") == "1"
    off = max(0, _int(request.args.get("offset"), 0))
    lim = max(1, min(100, _int(request.args.get("limit"), 30)))
    me = current_user()
    con = db()
    try:
        _schema(con)
        ents = _entities_c(con)
        tm = _team(con)
        owners = _ensure_owners(con, ents, tm) if tm else {}
    finally:
        con.close()
    myid = me["id"] if me else None
    partner = None
    if tm and myid in tm:
        partner = tm[1] if tm[0] == myid else tm[0]

    def own(e):
        return owners.get(e["artist_id"]) if tm else None
    if tm and who:
        want = {"me": lambda o: o == myid, "other": lambda o: o is not None and o != myid and o == partner,
                "none": lambda o: o is None}.get(who)
        if want:
            ents = [e for e in ents if want(own(e))]
    by_field = {"artist": {}, "album": {}}
    n_todo = {"artist": 0, "album": 0}
    n_all = {"artist": 0, "album": 0}
    for e in ents:
        n_all[e["kind"]] += 1
        td = _todo(e)
        if td:
            n_todo[e["kind"]] += 1
        for f in td:
            by_field[e["kind"]][f["f"]] = by_field[e["kind"]].get(f["f"], 0) + 1
    sel = []
    for e in ents:
        if kind in ("artist", "album") and e["kind"] != kind:
            continue
        if q and q not in e["name"].lower() and q not in e["artist"].lower():
            continue
        td = _todo(e)
        if field:
            if not any(f["f"] == field and (show_done or not f["ok"]) for f in e["fields"]):
                continue
            if not show_done and not any(f["f"] == field for f in td):
                continue
        elif not td and not show_done:
            continue
        sel.append(e)
    total = len(sel)
    page = []
    for e in sel[off:off + lim]:
        e = dict(e)
        e["n_todo"] = len(_todo(e))
        e["owner"] = own(e)
        page.append(e)
    labels = {"album": {f[0]: f[1] for f in ALBUM_FIELDS + (CD_FIELD,)}, "artist": {f[0]: f[1] for f in ARTIST_FIELDS}}
    return _nostore(jsonify({"items": page, "total": total, "offset": off, "limit": lim,
                             "summary": {"todo": n_todo, "all": n_all, "by_field": by_field}, "labels": labels}))


def entity_state(kind, eid):
    con = db()
    try:
        _schema(con)
        marks = _marks(con)
        if kind == "album":
            r = con.execute("SELECT id,name,date,date_set,nset,descr,wiki FROM albums WHERE id=?", (eid,)).fetchone()
            return album_state(r, marks, set(shaped_ids())) if r else None
        r = con.execute("SELECT id,name,bio FROM artists WHERE id=?", (eid,)).fetchone()
        return artist_state(r, marks) if r else None
    finally:
        con.close()


@app.post("/api/admin/album/<int:eid>/nosleeve")
def admin_album_nosleeve(eid):
    """Marca (on=true) o desmarca (on=false) que el album NO tiene funda interior (ni lado A ni B). El visor 3D la saca por completo."""
    j = _json()
    on = j.get("on") in (True, 1, "1", "true")
    me = current_user()
    con = db()
    try:
        _schema(con)
        if not con.execute("SELECT 1 FROM albums WHERE id=?", (eid,)).fetchone():
            return _err("No existe", 404)
        if on:
            if img_v("alf", eid) > 0 or img_v("alf2", eid) > 0:
                return _err("Este álbum tiene una funda interior subida: quitala primero si de verdad no tiene.", 400)
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, NOSLEEVE, me["id"] if me else None, time.time()))
        else:
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, NOSLEEVE))
        con.commit()
    finally:
        con.close()
    _ns_flush()
    return jsonify({"ok": True, "nosleeve": 1 if on else 0, "fields": entity_state("album", eid)})


@app.post("/api/admin/album/<int:eid>/nowiki")
def admin_album_nowiki(eid):
    """Marca (on=true) o desmarca (on=false) que el album NO tiene Wikipedia. Cuenta como dato completo y la pagina no ofrece la busqueda."""
    on = _json().get("on") in (True, 1, "1", "true")
    me = current_user()
    con = db()
    try:
        _schema(con)
        r = con.execute("SELECT wiki FROM albums WHERE id=?", (eid,)).fetchone()
        if not r:
            return _err("No existe", 404)
        if on:
            if (r["wiki"] or "").strip():
                return _err("Este álbum ya tiene un enlace de Wikipedia: primero vacialo")
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, NOWIKI, me["id"] if me else None, time.time()))
        else:
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, NOWIKI))
        con.commit()
    finally:
        con.close()
    _NW["t"] = 0.0
    _inval()
    return jsonify({"ok": True, "nowiki": 1 if on else 0, "fields": entity_state("album", eid)})


@app.post("/api/admin/album/<int:eid>/cdonly")
def admin_album_cdonly(eid):
    """Marca (on=true) o desmarca (on=false) que el album SOLO salio en CD. Las piezas de vinilo que hubiera no se borran, solo dejan de verse."""
    on = _json().get("on") in (True, 1, "1", "true")
    me = current_user()
    con = db()
    try:
        _schema(con)
        if not con.execute("SELECT 1 FROM albums WHERE id=?", (eid,)).fetchone():
            return _err("No existe", 404)
        if on:
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, CDONLY, me["id"] if me else None, time.time()))
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, DIGONLY))  # solo CD y solo digital no van juntos
        else:
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, CDONLY))
        con.commit()
    finally:
        con.close()
    _CD["t"] = 0.0
    _DG["t"] = 0.0
    _inval()
    return jsonify({"ok": True, "cdonly": 1 if on else 0, "digonly": 0 if on else (1 if eid in digonly_ids() else 0),
                    "fields": entity_state("album", eid)})


@app.post("/api/admin/album/<int:eid>/digonly")
def admin_album_digonly(eid):
    """Marca (on=true) o desmarca (on=false) que el album SOLO salio en digital. No borra piezas subidas; deja de pedirlas y muestra solo la portada."""
    on = _json().get("on") in (True, 1, "1", "true")
    me = current_user()
    con = db()
    try:
        _schema(con)
        if not con.execute("SELECT 1 FROM albums WHERE id=?", (eid,)).fetchone():
            return _err("No existe", 404)
        if on:
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, DIGONLY, me["id"] if me else None, time.time()))
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, CDONLY))  # solo digital y solo CD no van juntos
        else:
            con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field=?", (eid, DIGONLY))
        con.commit()
    finally:
        con.close()
    _DG["t"] = 0.0
    _CD["t"] = 0.0
    _inval()
    return jsonify({"ok": True, "digonly": 1 if on else 0, "cdonly": 0 if on else (1 if eid in cdonly_ids() else 0),
                    "fields": entity_state("album", eid)})


@app.post("/api/admin/album/<int:eid>/discnames")
def admin_album_discnames(eid):
    """Nombres opcionales de los discos del album: {names: {"1": "Lado A", "2": "Bonus"}}. Vacio o ausente = «Disco N»."""
    names = _json().get("names")
    if not isinstance(names, dict):
        return _err("Faltan los nombres", 400)
    clean = {}
    for k, v in names.items():
        try:
            disc = int(k)
        except (TypeError, ValueError):
            return _err("Número de disco inválido", 400)
        if disc < 1 or disc > 99:
            return _err("Número de disco inválido", 400)
        s = str(v or "").strip()[:80]
        if "<" in s or ">" in s:
            return _err("El nombre no puede tener < ni >", 400)
        if s:
            clean[disc] = s
    con = db()
    try:
        _schema(con)
        if not con.execute("SELECT 1 FROM albums WHERE id=?", (eid,)).fetchone():
            return _err("No existe", 404)
        con.execute("DELETE FROM album_discs WHERE album_id=?", (eid,))
        con.executemany("INSERT INTO album_discs(album_id,disc,name) VALUES(?,?,?)", [(eid, d, n) for d, n in sorted(clean.items())])
        con.commit()
    finally:
        con.close()
    _dn_flush()
    _inval()
    return jsonify({"ok": True, "discnames": {str(d): n for d, n in sorted(clean.items())}})


@app.get("/api/admin/pending/<kind>/<int:eid>")
def admin_pending_one(kind, eid):
    """Estado de un solo artista / album (la pagina del album lo usa para el clic derecho)."""
    if kind not in FIELDS:
        return _err("Tipo inválido", 400)
    st = entity_state(kind, eid)
    if st is None:
        return _err("No existe", 404)
    return _nostore(jsonify({"kind": kind, "id": eid, "fields": st}))


@app.post("/api/admin/done")
def admin_done():
    """Marca (on=true) o desmarca (on=false) un dato como completado."""
    j = _json()
    kind, field = str(j.get("kind") or ""), str(j.get("field") or "")
    eid = _int(j.get("id"), 0)
    on = j.get("on") in (True, 1, "1", "true")
    if kind not in FIELDS or field not in FIELDS[kind]:
        return _err("Dato inválido", 400)
    spec = FIELDS[kind][field]
    if on and not spec[3]:
        return _err(NO_MARK.get(field) or (NO_MARK["piece"] if field in ("disc", "center", "center2", "sleeve", "sleeve2") else "Ese dato no se puede marcar."), 400)
    me = current_user()
    con = db()
    try:
        _schema(con)
        ok = con.execute("SELECT 1 FROM %s WHERE id=?" % ("albums" if kind == "album" else "artists"), (eid,)).fetchone()
        if not ok:
            return _err("No existe", 404)
        if on and kind == "album" and field == "date":
            d = (con.execute("SELECT date FROM albums WHERE id=?", (eid,)).fetchone()["date"] or "").strip()
            if not full_date(d):
                return _err("La fecha tiene que estar completa (año, mes y día) para marcarla. Si solo tiene año o año y mes, cargala.", 400)
        if on:
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES(?,?,?,?,?)", (kind, eid, field, me["id"] if me else None, time.time()))
        else:
            con.execute("DELETE FROM cust_done WHERE kind=? AND id=? AND field=?", (kind, eid, field))
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True, "fields": entity_state(kind, eid)})


# ======================= trabajo en pareja: dividir 50/50 y verse en vivo =======================
# Dos personas (admins o personalizadores) se reparten Falta personalizar. El reparto es por ARTISTA (el artista y todos sus albumes van a la
# misma persona), equilibrado por cantidad de datos que faltan, y queda guardado (no cambia mientras se completa). Todo lo que se va
# completando se ve en vivo: la pantalla consulta /api/admin/pending/split cada pocos segundos (avance, quien esta en que, bitacora).
# Limites: un solo equipo a la vez; la presencia es por «ultima consulta» (si cierra la pestaña desaparece a los ~20 s).
FOCUS_TTL = 45      # s que dura «esta editando X» sin renovarse
ONLINE_TTL = 20     # s desde la ultima consulta para figurar «en linea»
LOG_KEEP = 300
_EC = {"t": 0.0, "v": None}  # cache corto de _entities (la lista se calcula entera en cada pedido y la consulta en vivo la pide seguido)


def _entities_c(con):
    if _EC["v"] is not None and time.time() - _EC["t"] < 2:
        return _EC["v"]
    _EC["v"] = _entities(con)
    _EC["t"] = time.time()
    return _EC["v"]


def _inval():
    _EC["t"] = 0.0
    _EC["v"] = None


def _team(con):
    r = con.execute("SELECT a,b FROM cust_team WHERE id=1").fetchone()
    return (r["a"], r["b"]) if r and r["a"] and r["b"] else None


def _uname(con, uid):
    r = con.execute("SELECT name FROM users WHERE id=?", (uid,)).fetchone()
    return ((r["name"] if r else "") or uid or "").strip() or uid


def _ensure_owners(con, ents, tm, reset=False):
    """{artist_id: uid}. Reparte (greedy, el grupo mas pesado a quien lleva menos) los artistas con algo por hacer que aun no tienen dueño."""
    if reset:
        con.execute("DELETE FROM cust_split")
    cur = {r["artist_id"]: r["uid"] for r in con.execute("SELECT artist_id,uid FROM cust_split")}
    weight, total = {}, {}
    for e in ents:
        aid = e["artist_id"]
        weight[aid] = weight.get(aid, 0) + len(_todo(e))
        total[aid] = total.get(aid, 0) + len(e["fields"])
    stale = [a for a, u in cur.items() if u not in tm]
    for a in stale:
        del cur[a]
        con.execute("DELETE FROM cust_split WHERE artist_id=?", (a,))
    load = {tm[0]: 0, tm[1]: 0}
    for a, u in cur.items():
        load[u] += weight.get(a, 0)
    new = sorted((a for a in weight if a not in cur and weight[a] > 0), key=lambda a: (-weight[a], a))
    for a in new:
        u = tm[0] if load[tm[0]] <= load[tm[1]] else tm[1]
        cur[a] = u
        load[u] += weight[a]
        con.execute("INSERT OR REPLACE INTO cust_split(artist_id,uid) VALUES(?,?)", (a, u))
    if new or stale or reset:
        con.commit()
    return cur


def _can_cust(r):
    try:
        return bool(is_admin_raw(r) or r["id"] in CUST_USERS or r["is_cust"])
    except (KeyError, IndexError):
        return False


def _log(con, uid, kind, eid, what, name):
    con.execute("INSERT INTO cust_log(ts,uid,kind,eid,what,name) VALUES(?,?,?,?,?,?)", (time.time(), uid, kind, eid, what, name))
    con.execute("DELETE FROM cust_log WHERE id <= (SELECT MAX(id) FROM cust_log) - ?", (LOG_KEEP,))


_PIECE_LBL = {"cover": "Portada", "back": "Contraportada", "disc": "Galleta", "center": "Centro (lado A)", "center2": "Centro (lado B)",
              "sleeve": "Funda (lado A)", "sleeve2": "Funda (lado B)", "nosleeve": "«Sin funda»",
              "nowiki": "«Sin Wikipedia»", "cdonly": "Formato de salida: CD", "digonly": "Formato de salida: digital", "discnames": "Nombres de los discos",
              "cdart": "Cara del CD", "cdbook": "Interior del cuadernillo", "cdinlay": "Lámina bajo el CD",
              "format": "Formato de salida", "center3": "Centro del disco 2 (lado C)", "center4": "Centro del disco 2 (lado D)", "gate": "Interior del gatefold / digipak", "cdart2": "Cara del CD 2",
              "bookpage": "Página del cuadernillo", "booklet": "Cuadernillo del CD"}
_PIECE_LBL.update({f"center{i}": f"Centro del disco {(i + 1) // 2} (lado {'ABCDEFGHIJKLMNOPQRST'[i - 1]})" for i in range(5, 21)})
_META_LBL = {"name": "Nombre", "date": "Fecha", "descr": "Descripción", "wiki": "Wikipedia", "links": "Enlaces", "section": "Sección", "bio": "Descripción"}
_WRITE_RE = re.compile(r"^/api/admin/(artist|album)/(\d+)(?:/(image/(?:artist|banner)|cover|back|disc|center2?|sleeve2?|nosleeve|nowiki|cdonly|digonly|discnames|format|center(?:[3-9]|1\d|20)|gate|cdart2?|cdbook|cdinlay|(?:bookpage|booklet)(?:/\d+|/move)?))?$")


@app.after_request
def _cust_after(resp):
    """Bitacora: cada cambio hecho a mano en un artista / album (desde cualquier pantalla) queda anotado con quien lo hizo."""
    try:
        if request.method not in ("POST", "DELETE", "PUT") or resp.status_code >= 400 or not request.path.startswith("/api/admin/"):
            return resp
        m = _WRITE_RE.match(request.path)
        if not m and request.path != "/api/admin/done":
            return resp
        me = current_user()
        if not me:
            return resp
        j = request.get_json(silent=True) or {} if request.is_json else {}
        if m:
            kind, eid, piece = m.group(1), int(m.group(2)), m.group(3)
            if piece:
                p = {"image/artist": "Foto", "image/banner": "Banner"}.get(piece) or _PIECE_LBL.get(piece.split("/")[0], piece)
                if piece in ("discnames", "format", "booklet/move"):
                    what = "cambió " + p
                else:
                    what = ("quitó " if (request.method == "DELETE" or (piece in ("nosleeve", "nowiki", "cdonly", "digonly") and not j.get("on"))) else "puso " if piece in ("nosleeve", "nowiki", "cdonly", "digonly") else "subió ") + p
            else:
                ks = [_META_LBL[k] for k in j if k in _META_LBL]
                what = "cambió " + (", ".join(dict.fromkeys(ks)) if ks else "datos")
        else:
            kind, eid = str(j.get("kind") or ""), _int(j.get("id"), 0)
            if kind not in FIELDS:
                return resp
            lbl = (FIELDS[kind].get(str(j.get("field") or "")) or ("", str(j.get("field") or "")))[1]
            what = ("marcó " if j.get("on") in (True, 1, "1", "true") else "quitó la marca de ") + lbl
        con = db()
        try:
            _schema(con)
            r = con.execute("SELECT name FROM %s WHERE id=?" % ("albums" if kind == "album" else "artists"), (eid,)).fetchone()
            _log(con, me["id"], kind, eid, what, (r["name"] if r else "") or "")
            con.execute("UPDATE cust_focus SET kind=NULL, eid=NULL, field=NULL, name=NULL, ts=NULL WHERE uid=?", (me["id"],))
            con.commit()
        finally:
            con.close()
        _inval()
    except Exception:
        pass  # la bitacora nunca tiene que romper un guardado
    return resp


def _ago(ts):
    return max(0, int(time.time() - (ts or 0)))


@app.get("/api/admin/pending/split")
def admin_split_state():
    """Estado en vivo del trabajo en pareja (se consulta cada pocos segundos). Registra que esta persona esta mirando (presencia)."""
    me = current_user()
    now = time.time()
    con = db()
    try:
        _schema(con)
        con.execute("INSERT INTO cust_focus(uid,seen) VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET seen=excluded.seen", (me["id"], now))
        con.commit()
        tm = _team(con)
        out = {"me": me["id"], "team": None, "member": False, "stats": {}, "people": {}, "log": [], "rev": 0}
        out["rev"] = (con.execute("SELECT MAX(id) AS m FROM cust_log").fetchone()["m"] or 0)
        if request.args.get("users") == "1":
            out["users"] = [{"id": r["id"], "name": (r["name"] or r["id"])} for r in
                            con.execute("SELECT id,name,is_admin,is_cust FROM users ORDER BY COALESCE(NULLIF(name,''),id)") if r["id"] != me["id"] and _can_cust(r)]
        if not tm:
            return _nostore(jsonify(out))
        ents = _entities_c(con)
        owners = _ensure_owners(con, ents, tm)
        st = {u: {"todo": 0, "total": 0, "items": 0} for u in tm}
        for e in ents:
            u = owners.get(e["artist_id"])
            if u in st:
                td = len(_todo(e))
                st[u]["todo"] += td
                st[u]["total"] += len(e["fields"])
                st[u]["items"] += 1 if td else 0
        out["team"] = {"a": tm[0], "b": tm[1]}
        out["member"] = me["id"] in tm
        out["stats"] = st
        for u in tm:
            f = con.execute("SELECT seen,kind,eid,field,name,ts FROM cust_focus WHERE uid=?", (u,)).fetchone()
            on = bool(f and f["seen"] and now - f["seen"] <= ONLINE_TTL)
            fo = None
            if f and f["kind"] and f["ts"] and now - f["ts"] <= FOCUS_TTL:
                fo = {"kind": f["kind"], "id": f["eid"], "field": f["field"], "name": f["name"]}
            out["people"][u] = {"name": _uname(con, u), "online": on, "focus": fo if on else None}
        rows = con.execute("SELECT id,ts,uid,kind,eid,what,name FROM cust_log ORDER BY id DESC LIMIT 15").fetchall()
        out["log"] = [{"id": r["id"], "uid": r["uid"], "who": _uname(con, r["uid"]), "what": r["what"], "kind": r["kind"], "eid": r["eid"],
                       "name": r["name"], "ago": _ago(r["ts"])} for r in rows]
        return _nostore(jsonify(out))
    finally:
        con.close()


@app.post("/api/admin/pending/split")
def admin_split_make():
    """Arma el equipo con otra persona y reparte (o, sin `with`, vuelve a repartir el equipo actual)."""
    j = _json()
    me = current_user()
    other = str(j.get("with") or "").strip()
    con = db()
    try:
        _schema(con)
        tm = _team(con)
        if not other:
            if not tm or me["id"] not in tm:
                return _err("Elegí con quién dividir el trabajo", 400)
            other = tm[1] if tm[0] == me["id"] else tm[0]
        r = con.execute("SELECT id,name,is_admin,is_cust FROM users WHERE id=?", (other,)).fetchone()
        if not r or other == me["id"] or not _can_cust(r):
            return _err("Esa persona no puede personalizar (tiene que ser admin o personalizadora)", 400)
        con.execute("INSERT OR REPLACE INTO cust_team(id,a,b,ts) VALUES(1,?,?,?)", (me["id"], other, time.time()))
        con.commit()
        _inval()
        ents = _entities_c(con)
        _ensure_owners(con, ents, (me["id"], other), reset=True)
        _log(con, me["id"], "", 0, "repartió el trabajo con " + (r["name"] or r["id"]), "")
        con.commit()
    finally:
        con.close()
    _inval()
    return jsonify({"ok": True})


@app.delete("/api/admin/pending/split")
def admin_split_end():
    me = current_user()
    con = db()
    try:
        _schema(con)
        con.execute("DELETE FROM cust_team")
        con.execute("DELETE FROM cust_split")
        _log(con, me["id"], "", 0, "terminó la división del trabajo", "")
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True})


@app.post("/api/admin/pending/focus")
def admin_focus():
    """«Estoy en este artista / album»: la otra persona lo ve y evita pisarse. Dura FOCUS_TTL s o hasta que se guarda algo."""
    j = _json()
    me = current_user()
    con = db()
    try:
        _schema(con)
        kind, eid = str(j.get("kind") or ""), _int(j.get("id"), 0)
        if j.get("clear") or kind not in FIELDS:
            con.execute("UPDATE cust_focus SET kind=NULL, eid=NULL, field=NULL, name=NULL, ts=NULL WHERE uid=?", (me["id"],))
        else:
            r = con.execute("SELECT name FROM %s WHERE id=?" % ("albums" if kind == "album" else "artists"), (eid,)).fetchone()
            if not r:
                return _err("No existe", 404)
            fld = str(j.get("field") or "")[:20]
            con.execute("INSERT INTO cust_focus(uid,seen,kind,eid,field,name,ts) VALUES(?,?,?,?,?,?,?) ON CONFLICT(uid) DO UPDATE SET "
                        "seen=excluded.seen, kind=excluded.kind, eid=excluded.eid, field=excluded.field, name=excluded.name, ts=excluded.ts",
                        (me["id"], time.time(), kind, eid, fld, r["name"], time.time()))
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True})
