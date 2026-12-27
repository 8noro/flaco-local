"""Formatos fisicos de salida de un album (3.6): 2xLP, gatefold, 7", 10", doble CD, digipak...

El formato por defecto sigue siendo el LP de siempre (sin fila). Los CD y el «solo digital» conservan sus marcas
de siempre (`cdonly` / `digonly` en cust_done), asi que todo lo que ya las leia (clientes, pendientes, visor) sigue igual:
este modulo solo agrega QUE tipo de caja / vinilo es y las piezas extra que ese formato necesita.

    GET  /api/center3|center4|gate|cdart2/<id>        piezas nuevas (imagenes)
    POST /api/admin/album/<id>/format  {fmt, color}   cambia el formato (y el color del vinilo)
    POST|DELETE /api/admin/album/<id>/center3|center4|gate|cdart2
"""
from __future__ import annotations

import re
import time

from flask import jsonify, send_file  # noqa: F401

from .db import db
from .flask_app import app
from .accounts import _err, _json, current_user
from .images import _send_img

# clave -> (titulo, familia). La familia decide que marca de siempre se usa: vinilo (ninguna), cd (cdonly) o dig (digonly)
FORMATS = {
    "lp": ("LP de 12″", "vinyl"),
    "lp2": ("2×LP (funda simple)", "vinyl"),
    "lp2g": ("2×LP gatefold (tapa que se abre)", "vinyl"),
    **{f"lp{n}": (f"{n}×LP (caja, una funda)", "vinyl") for n in range(3, 11)},
    "s10": ("EP de 10″", "vinyl"),
    "s7": ("Single de 7″", "vinyl"),
    "cd": ("CD (jewel case)", "cd"),
    "cd2": ("Doble CD (jewel case doble)", "cd"),
    "dgp": ("CD en digipak", "cd"),
    "dgp2": ("Doble CD en digipak", "cd"),
    "dig": ("Solo digital", "dig"),
}
VINYL = tuple(k for k, v in FORMATS.items() if v[1] == "vinyl")
CDS = tuple(k for k, v in FORMATS.items() if v[1] == "cd")
# piezas extra que pide cada formato (las que no estan aca no se piden): clave de pieza -> kind de imagen
EXTRA_REQUIRED = {
    "lp2": ("center3", "center4"),
    "lp2g": ("center3", "center4"),
    **{f"lp{n}": ("center3", "center4") for n in range(3, 11)},  # los centros del disco 3 en adelante son opcionales
    "cd2": ("cdart2",),
    "dgp2": ("cdart2",),
}
PIECES = {"center3": ("alm3", "Centro del disco 2 (lado C)", "square", 1000), "center4": ("alm4", "Centro del disco 2 (lado D)", "square", 1000),
          "gate": ("algt", "Interior del gatefold / digipak", "fit", 2000), "cdart2": ("alcd2", "Cara del CD 2", "square", 1000)}
# centros de los discos 3 a 10 (center5..center20): dos caras por disco
for _i in range(5, 21):
    PIECES[f"center{_i}"] = (f"alm{_i}", f"Centro del disco {(_i + 1) // 2} (lado {'ABCDEFGHIJKLMNOPQRST'[_i - 1]})", "square", 1000)
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

_SCHEMA_OK = {"v": False}
_FM = {"t": 0.0, "m": {}}


def _fschema(con):
    if _SCHEMA_OK["v"]:
        return
    con.execute("CREATE TABLE IF NOT EXISTS album_formats(album_id INTEGER PRIMARY KEY, fmt TEXT NOT NULL, color TEXT NOT NULL DEFAULT '')")
    con.commit()
    _SCHEMA_OK["v"] = True


def _fm_map():
    if time.time() - _FM["t"] < 5:
        return _FM["m"]
    con = db()
    try:
        _fschema(con)
        _FM["m"] = {r["album_id"]: (r["fmt"], r["color"] or "") for r in con.execute("SELECT album_id,fmt,color FROM album_formats")}
        _FM["t"] = time.time()
    finally:
        con.close()
    return _FM["m"]


def fmt_flush():
    _FM["t"] = 0.0


def fmt_of(alid):
    """Formato efectivo del album, siempre coherente con las marcas de siempre (cdonly / digonly)."""
    from .pendientes import cdonly_ids, digonly_ids  # import diferido: pendientes se carga antes pero evita ciclos
    if alid in digonly_ids():
        return "dig"
    row = _fm_map().get(alid)
    f = row[0] if row and row[0] in FORMATS else ""
    if alid in cdonly_ids():
        return f if f in CDS else "cd"
    return f if f in VINYL else "lp"


def fmt_key(alid, cd, dig):
    """Formato efectivo a partir de las marcas ya leidas (para pendientes, que trae todas las marcas de una vez)."""
    if dig:
        return "dig"
    row = _fm_map().get(alid)
    f = row[0] if row and row[0] in FORMATS else ""
    if cd:
        return f if f in CDS else "cd"
    return f if f in VINYL else "lp"


def vcolor_of(alid):
    row = _fm_map().get(alid)
    return (row[1] if row else "") or ""


def extra_fields(alid):
    """Piezas que ese formato pide ademas de las de siempre: [(clave, titulo, kind_de_imagen, markable)]"""
    return [(k, PIECES[k][1], PIECES[k][0], False) for k in EXTRA_REQUIRED.get(fmt_of(alid), ())]


def piece_versions(alid):
    from .images import img_v
    return {k: img_v(v[0], alid) for k, v in PIECES.items()}


@app.get("/api/center3/<int:alid>")
def api_center3(alid):
    return _send_img("alm3", alid)


@app.get("/api/center4/<int:alid>")
def api_center4(alid):
    return _send_img("alm4", alid)


@app.get("/api/gate/<int:alid>")
def api_gate(alid):
    return _send_img("algt", alid)


@app.get("/api/cdart2/<int:alid>")
def api_cdart2(alid):
    return _send_img("alcd2", alid)


def _put(piece, alid):
    from .images import _read_image, img_v, save_image
    kind, _t, mode, px = PIECES[piece]
    con = db()
    ok = con.execute("SELECT 1 FROM albums WHERE id=?", (alid,)).fetchone()
    con.close()
    if not ok:
        return _err("Ese álbum no existe", 404)
    data, err = _read_image()
    if err:
        return err
    if not save_image(kind, alid, data, mode, px):
        return _err("No pude procesar esa imagen")
    return jsonify({"ok": True, "v": img_v(kind, alid)})


def _del(piece, alid):
    from .images import img_remove
    img_remove(PIECES[piece][0], alid)
    return jsonify({"ok": True})


@app.post("/api/admin/album/<int:alid>/center3")
def admin_album_center3(alid):
    return _put("center3", alid)


@app.delete("/api/admin/album/<int:alid>/center3")
def admin_album_center3_del(alid):
    return _del("center3", alid)


@app.post("/api/admin/album/<int:alid>/center4")
def admin_album_center4(alid):
    return _put("center4", alid)


@app.delete("/api/admin/album/<int:alid>/center4")
def admin_album_center4_del(alid):
    return _del("center4", alid)


@app.post("/api/admin/album/<int:alid>/gate")
def admin_album_gate(alid):
    return _put("gate", alid)


@app.delete("/api/admin/album/<int:alid>/gate")
def admin_album_gate_del(alid):
    return _del("gate", alid)


@app.post("/api/admin/album/<int:alid>/cdart2")
def admin_album_cdart2(alid):
    return _put("cdart2", alid)


@app.delete("/api/admin/album/<int:alid>/cdart2")
def admin_album_cdart2_del(alid):
    return _del("cdart2", alid)


def _center_routes(n):
    k = f"center{n}"
    app.add_url_rule(f"/api/{k}/<int:alid>", f"api_{k}", lambda alid: _send_img(f"alm{n}", alid))
    app.add_url_rule(f"/api/admin/album/<int:alid>/{k}", f"admin_album_{k}", lambda alid: _put(k, alid), methods=["POST"])
    app.add_url_rule(f"/api/admin/album/<int:alid>/{k}", f"admin_album_{k}_del", lambda alid: _del(k, alid), methods=["DELETE"])


for _n in range(5, 21):
    _center_routes(_n)


@app.post("/api/admin/album/<int:eid>/format")
def admin_album_format(eid):
    """Cambia el formato de salida: {fmt: 'lp'|'lp2'|'lp2g'|'lp3'..'lp10'|'s10'|'s7'|'cd'|'cd2'|'dgp'|'dgp2'|'dig', color?: '#rrggbb' | ''}.
    Mantiene las marcas de siempre: los CD ponen `cdonly`, el digital `digonly` y el vinilo no pone ninguna.
    Las piezas ya subidas no se borran: solo dejan de verse si el formato nuevo no las usa."""
    from .pendientes import CDONLY, DIGONLY, _CD, _DG, _inval, _schema, entity_state
    j = _json()
    fmt = str(j.get("fmt") or "").strip()
    if fmt not in FORMATS:
        return _err("Formato inválido", 400)
    color = j.get("color")
    if color is not None:
        color = str(color).strip()
        if color and not COLOR_RE.match(color):
            return _err("El color tiene que ser #rrggbb", 400)
    me = current_user()
    con = db()
    try:
        _schema(con)
        _fschema(con)
        if not con.execute("SELECT 1 FROM albums WHERE id=?", (eid,)).fetchone():
            return _err("No existe", 404)
        old = con.execute("SELECT color FROM album_formats WHERE album_id=?", (eid,)).fetchone()
        col = (color if color is not None else (old["color"] if old else "")) or ""
        fam = FORMATS[fmt][1]
        if fam != "vinyl":
            col = ""  # el color es del vinilo
        who, now = (me["id"] if me else None), time.time()
        con.execute("DELETE FROM cust_done WHERE kind='album' AND id=? AND field IN (?,?)", (eid, CDONLY, DIGONLY))
        if fam == "cd":
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, CDONLY, who, now))
        elif fam == "dig":
            con.execute("INSERT OR REPLACE INTO cust_done(kind,id,field,who,ts) VALUES('album',?,?,?,?)", (eid, DIGONLY, who, now))
        if fmt in ("lp", "dig") and not col:
            con.execute("DELETE FROM album_formats WHERE album_id=?", (eid,))
        else:
            con.execute("INSERT OR REPLACE INTO album_formats(album_id,fmt,color) VALUES(?,?,?)", (eid, fmt, col))
        con.commit()
    finally:
        con.close()
    _CD["t"] = 0.0
    _DG["t"] = 0.0
    fmt_flush()
    _inval()
    return jsonify({"ok": True, "fmt": fmt_of(eid), "vcolor": vcolor_of(eid), "cdonly": 1 if fmt in CDS else 0, "digonly": 1 if fmt == "dig" else 0,
                    "fields": entity_state("album", eid)})


@app.get("/api/formats")
def api_formats():
    """Lista de formatos con su titulo y familia (para el selector de los clientes)."""
    return jsonify({"formats": [{"id": k, "name": v[0], "family": v[1]} for k, v in FORMATS.items()]})
