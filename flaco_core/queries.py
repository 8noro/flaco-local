"""Consultas y serializacion JSON de temas, albumes y artistas."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .config import EXTRA, GAMES, GON, LOSSLESS, NATIVE_EXT, UG, XANY, XON
from .db import db
from .settings import don_info, upg_all_on, upg_rels, upg_top_rels


# ----------------------------------------------------------------------------
# Consultas / JSON
# ----------------------------------------------------------------------------
TRACK_Q = ("SELECT t.*, a.name AS album, a.year AS year, a.kind AS kind, a.id AS album_id, "
           "r.id AS artist_id, r.name AS artist, (SELECT n FROM views v WHERE v.rel=t.rel) AS views "
           "FROM (SELECT * FROM tracks WHERE missing=0) t JOIN albums a ON a.id=t.album_id "  # los faltantes NO suenan: TRACK_Q no los incluye
           "JOIN artists r ON r.id=a.artist_id")
def _links_load(raw):
    try:
        v = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return [{"name": str(x.get("name") or ""), "url": str(x.get("url") or "")} for x in v if isinstance(x, dict) and x.get("name") and x.get("url")] if isinstance(v, list) else []


TRACK_QM = TRACK_Q.replace("(SELECT * FROM tracks WHERE missing=0) t", "tracks t")  # con los faltantes (vista de album / artista, donaciones)
ALBUM_Q = ("SELECT a.id,a.name,a.year,a.date,a.kind,a.added,a.descr,a.wiki,a.rmk,a.links,a.section,r.id AS artist_id,r.name AS artist,"
           "(SELECT COUNT(*) FROM tracks t WHERE t.album_id=a.id AND t.missing=0) AS n,"
           "(SELECT COALESCE(SUM(dur),0) FROM tracks t WHERE t.album_id=a.id AND t.missing=0) AS dur,"
           "(SELECT COUNT(*) FROM tracks t WHERE t.album_id=a.id AND t.missing=1) AS miss "
           "FROM albums a JOIN artists r ON r.id=a.artist_id")
# _FLACo!: el «Contenido extra» (carpeta _extra/<Artista>/...) NO sale en discografia, Explorar, Inicio, busqueda ni recomendaciones: solo en la pestana del artista.
# X_COND va dentro de un WHERE (alias `a` = albums); X_AND se suma a un WHERE que ya existe. Son cadenas vacias / siempre verdaderas con OS_EXTRA=0.
XLIKE = EXTRA.replace("'", "''").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
GLIKE = GAMES.replace("'", "''").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"  # _juegos/%: la musica de juegos (games.py) tampoco sale en listados generales
_XP = ([("a.path NOT LIKE '%s' ESCAPE '\\'" % XLIKE)] if XON else []) + ([("a.path NOT LIKE '%s' ESCAPE '\\'" % GLIKE)] if GON else [])
X_COND = ("(" + " AND ".join(_XP) + ")") if _XP else "1"
X_AND = (" AND " + X_COND) if _XP else ""
# artistas que SOLO tienen musica de juegos (un compositor): no salen en Explorar > Artistas
GAMES_ART_COND = (" WHERE (NOT EXISTS (SELECT 1 FROM albums g WHERE g.artist_id=r.id AND g.path LIKE '%s' ESCAPE '\\') "
                  "OR EXISTS (SELECT 1 FROM albums o WHERE o.artist_id=r.id AND o.path NOT LIKE '%s' ESCAPE '\\'))" % (GLIKE, GLIKE)) if GON else ""
TRACK_ORDER = " ORDER BY t.disc, CASE WHEN t.no>0 THEN t.no ELSE 9999 END, t.ord"


def get_track(tid):
    con = db()
    r = con.execute(TRACK_Q + " WHERE t.id=?", (tid,)).fetchone()
    con.close()
    return r


def get_track_lite(tid):
    """Fila de `tracks` sin los joins ni los subselects de vistas / puntajes de TRACK_Q: alcanza para servir audio (rel, mtime, size, codec...)
    y se pide por cada trozo Range, asi que conviene que sea barata."""
    con = db()
    r = con.execute("SELECT * FROM tracks WHERE id=? AND missing=0", (tid,)).fetchone()
    con.close()
    return r


def get_track_any(tid):
    """Como get_track pero tambien devuelve los temas faltantes (para donar)."""
    con = db()
    r = con.execute(TRACK_QM + " WHERE t.id=?", (tid,)).fetchone()
    con.close()
    return r


def src_ext(tr):
    e = Path(tr["rel"]).suffix.lower()
    # un .m4a solo es nativo si es AAC: Chrome/Edge no decodifican ALAC
    return e[1:] if e in NATIVE_EXT and (e != ".m4a" or tr["codec"] in ("AAC", "M4A")) else "flac"


def source_info(tr):
    codec, sr, bits, ch, kb = tr["codec"], tr["sr"] or 0, tr["bits"] or 0, tr["ch"] or 0, tr["kbps"] or 0
    srk = ("%g kHz" % (sr / 1000.0)) if sr else "? kHz"
    parts = [codec, srk]
    if bits:
        parts.append("%d-bit" % bits)
    if ch:
        parts.append({1: "mono", 2: "est\u00e9reo"}.get(ch, "%dch" % ch))
    if kb:
        parts.append("\u2248%d kbps" % kb)
    std = codec == "FLAC" and sr == 44100 and bits == 16
    note = None
    if not std:
        if codec in LOSSLESS and (sr > 44100 or bits > 16):
            note = "Hi-Res: %s %s / %d-bit (no es el est\u00e1ndar FLAC 44.1 kHz / 16-bit)" % (codec, srk, bits)
        elif codec in LOSSLESS:
            note = "Sin p\u00e9rdida, pero no es FLAC 44.1 kHz / 16-bit: %s %s%s" % (codec, srk, " / %d-bit" % bits if bits else "")
        else:
            note = "Este archivo ya viene comprimido con p\u00e9rdida (%s): Source no puede sonar mejor que eso" % codec
    tier = "std" if std else ("hires" if codec in LOSSLESS and (sr > 44100 or bits > 16) else ("lossless" if codec in LOSSLESS else "lossy"))
    return {"detail": " \u00b7 ".join(parts), "std": std, "note": note, "tier": tier,
            "short": "%s %s%s" % (codec, ("%g" % (sr / 1000.0)) if sr else "?", "/%d" % bits if bits else (" %dk" % kb if kb else ""))}


def _k(r, k):
    return r[k] if k in r.keys() else None


_TTMLC = {"ts": 0.0, "s": set()}


def ttml_rels():
    """Temas cuya letra vigente (la donada aprobada mas reciente) es un TTML: llevan el icono de 'sparks' (cache corta)."""
    now = time.time()
    if now - _TTMLC["ts"] > 15:
        try:
            con = db()
            seen, out = set(), set()
            for r in con.execute("SELECT track_rel, fmt FROM lyrics_don WHERE status='approved' ORDER BY reviewed DESC, id DESC"):
                if r["track_rel"] not in seen:
                    seen.add(r["track_rel"])
                    if r["fmt"] == "ttml":
                        out.add(r["track_rel"])
            con.close()
            _TTMLC.update(ts=now, s=out)
        except sqlite3.Error:
            pass
    return _TTMLC["s"]


def track_json(r):
    if _k(r, "missing"):  # tema faltante: no hay archivo, solo el hueco en el album
        return {"id": r["id"], "title": r["title"], "no": r["no"], "disc": r["disc"], "dur": round(r["dur"] or 0, 2), "codec": "MISSING", "sr": 0, "bits": 0,
                "ch": 0, "kbps": 0, "lyr": False, "instr": False, "ttml": False, "album_id": r["album_id"], "album": r["album"], "year": r["year"],
                "kind": r["kind"], "artist_id": r["artist_id"], "artist": r["artist"], "src": "Falta el archivo", "src_short": "FALTA", "std": False,
                "tier": "missing", "note": None, "don": None, "rmk": _k(r, "rmk") or "", "views": 0, "r_avg": 0, "r_n": 0, "missing": True}
    si = source_info(r)
    return {"id": r["id"], "title": r["title"], "no": r["no"], "disc": r["disc"], "dur": round(r["dur"] or 0, 2),
            "codec": r["codec"], "sr": r["sr"], "bits": r["bits"], "ch": r["ch"], "kbps": r["kbps"], "lyr": bool(r["lyr"]) and not _k(r, "instr"), "instr": bool(_k(r, "instr")), "ttml": r["rel"] in ttml_rels(),
            "album_id": r["album_id"], "album": r["album"], "year": r["year"], "kind": r["kind"],
            "artist_id": r["artist_id"], "artist": r["artist"], "src": si["detail"], "src_short": si["short"],
            "std": si["std"], "tier": si["tier"], "note": si["note"], "don": don_info(r["rel"]),
            "rmk": _k(r, "rmk") or "", "views": _k(r, "views") or 0, "r_avg": round(_k(r, "r_avg") or 0, 2), "r_n": _k(r, "r_n") or 0, "missing": False,
            "upg": r["codec"] == "FLAC" and r["rel"] in upg_rels(),  # FLAC falso: se puede donar uno mejor
            "top": r["codec"] == "FLAC" and r["rel"] in upg_top_rels(),  # hi-res verdadero segun la auditoria: no hay version mejor
            "imp": r["codec"] == "FLAC" and r["rel"] not in upg_top_rels() and upg_all_on()}  # FLAC bueno: se puede intentar donar una version hi-res verdadera


def _ug_mark(alid):
    """_FLACo!: categoria rara del album (demo / sin publicar / lost media ...). Vacio si no tiene."""
    from .ug import album_mark  # import diferido: ug se carga despues
    return album_mark(alid)


def album_json(r):
    from .images import img_v  # import diferido: images se carga despues
    from .shapes import shape_meta
    from .pendientes import cdonly_ids, digonly_ids, disc_names, nosleeve_ids, nowiki_ids  # import diferido: pendientes se carga despues
    from .secret_albums import egg_ids  # import diferido: secret_albums se carga despues
    from .formatos import fmt_of, piece_versions, vcolor_of  # import diferido: formatos se carga despues
    from .booklet import booklet_versions  # import diferido: booklet se carga despues
    sm = shape_meta(r["id"])  # las tapas con forma llevan version propia: sin esto el navegador sigue mostrando la portada cuadrada vieja
    return {"shape": sm, "id": r["id"], "name": r["name"], "year": r["year"], "date": r["date"] or "", "kind": r["kind"], "mark": (_ug_mark(r["id"]) if UG else ""), "artist": r["artist"],
            "artist_id": r["artist_id"], "n": r["n"], "dur": round(r["dur"] or 0), "img": ((sm.get("v", 1) * 1000 + img_v("alc", r["id"]) % 1000) if sm and img_v("alc", r["id"]) else sm.get("v", 1)) if sm else img_v("alc", r["id"]), "back": img_v("alb", r["id"]), "disc": img_v("ald", r["id"]), "center": img_v("alm", r["id"]), "center2": img_v("alm2", r["id"]), "sleeve": img_v("alf", r["id"]), "sleeve2": img_v("alf2", r["id"]), "nosleeve": 1 if r["id"] in nosleeve_ids() and not img_v("alf", r["id"]) and not img_v("alf2", r["id"]) else 0,
            "egg": 1 if r["id"] in egg_ids() else 0,  # album secreto (solo lo ve quien lo desbloqueo, o un admin)
            "cdonly": 1 if r["id"] in cdonly_ids() else 0, "digonly": 1 if r["id"] in digonly_ids() else 0,
            "section": _k(r, "section") or "",  # seccion propia en la pagina del artista (vacio = discografia normal)
            "nowiki": 1 if r["id"] in nowiki_ids() else 0,  # «este album no tiene Wikipedia»: no se muestra el boton de busqueda
            "links": _links_load(_k(r, "links")),  # enlaces personalizados con nombre propio (Bandcamp, tienda...)
            "discnames": disc_names(r["id"]),  # nombres opcionales de los discos («Lado A», «Bonus»...)
            "fmt": fmt_of(r["id"]), "vcolor": vcolor_of(r["id"]), **piece_versions(r["id"]),  # formato fisico (lp, lp2, lp2g, s7, s10, cd, cd2, dgp, dgp2, dig), color del vinilo y piezas extra
            "cdart": img_v("alcd", r["id"]), "cdbook": img_v("alcb", r["id"]), "cdinlay": img_v("alci", r["id"]), "bk": booklet_versions(r["id"]),  # paginas del cuadernillo (opcional): version de cada una, en orden; vacio = sin cuadernillo
            "descr": _k(r, "descr") or "", "wiki": _k(r, "wiki") or "", "rmk": _k(r, "rmk") or "", "miss": _k(r, "miss") or 0}
