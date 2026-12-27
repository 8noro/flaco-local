"""Pagina principal y API de la biblioteca (/api/home, artistas, albumes, busqueda, letras...)."""
from __future__ import annotations

import math
import threading
import time

from flask import Response, abort, jsonify, request, send_file

from .config import CACHE_GB, EXTRA, GAMES, GON, LOSSLESS, XON, VERSION
from .pages import MODERN_HTML
from .db import _adm_active, _mdir, db
from .meta import get_lyrics
from .scanner import SCAN, scan_library
from .settings import is_admin
from .queries import ALBUM_Q, GAMES_ART_COND, GLIKE, TRACK_ORDER, TRACK_Q, TRACK_QM, X_AND, X_COND, album_json, get_track, track_json
from .covers import cover_path
from .transcode import _JOBS
from .flask_app import app
from .web import _nostore, _private


@app.get("/")
def index():
    return Response(MODERN_HTML, mimetype="text/html", headers={"Cache-Control": "no-cache"})


@app.get("/api/geo")
def api_geo():
    """Pais del visitante segun Cloudflare (CF-IPCountry); la web lo usa para elegir el idioma."""
    cc = (request.headers.get("CF-IPCountry") or "").strip().upper()
    r = jsonify({"cc": cc if len(cc) == 2 and cc.isalpha() else ""})
    r.headers["Cache-Control"] = "private, no-store"
    return r


# ---- API biblioteca -----------------------------------------------------------
def _counts(con):
    return {"artists": con.execute("SELECT COUNT(*) FROM artists").fetchone()[0],
            "albums": con.execute("SELECT COUNT(*) FROM albums a WHERE " + X_COND).fetchone()[0],
            "tracks": con.execute("SELECT COUNT(*) FROM tracks t JOIN albums a ON a.id=t.album_id WHERE t.missing=0" + X_AND).fetchone()[0]}


@app.get("/api/status")
def api_status():
    from .accounts import current_user  # import diferido: accounts se carga despues
    con = db()
    c = _counts(con)
    con.close()
    return _nostore(jsonify({"version": VERSION, "music_dir": str(_mdir()) if is_admin(current_user()) else "", "scan": SCAN, "counts": c,
                             "jobs": len(_JOBS), "cache_gb": CACHE_GB}))


@app.post("/api/rescan")
def api_rescan():
    from .accounts import _err, current_user  # import diferido: accounts se carga despues
    if not is_admin(current_user()):
        return _err("Solo un administrador puede reescanear la biblioteca", 403)
    threading.Thread(target=scan_library, daemon=True).start()
    return jsonify({"ok": True})


# «Albumes al azar» de la home: antes ORDER BY RANDOM() sobre ALBUM_Q, que calcula 3 subselects por cada album de la biblioteca antes de ordenar.
# Ahora se sortean 18 ids (barato) y solo para esos se arma la fila. Los ids se recuerdan unos minutos (por biblioteca: la de Admin Music es otra).
RANDOM_HOME_S = 300
_HOME_RND = {}


def _random_album_rows(con, n=18):
    from .secret_albums import hidden_album_ids  # import diferido: secret_albums se carga despues
    key = (_adm_active(), hidden_album_ids())  # cada combinacion de albumes secretos escondidos tiene su propio sorteo
    now = time.time()
    hit = _HOME_RND.get(key)
    ids = hit[1] if hit and now - hit[0] < RANDOM_HOME_S else None
    if ids is None:
        ids = [r[0] for r in con.execute("SELECT a.id FROM albums a WHERE " + X_COND + " ORDER BY RANDOM() LIMIT ?", (n,))]
        _HOME_RND[key] = (now, ids)
    if not ids:
        return []
    rows = {r["id"]: r for r in con.execute(ALBUM_Q + " WHERE a.id IN (%s)" % ",".join("?" * len(ids)), ids)}
    return [rows[i] for i in ids if i in rows]


@app.get("/api/home")
def api_home():
    from .accounts import current_user  # import diferido: accounts se carga despues
    con = db()
    out = {"stats": _counts(con), "music_dir": str(_mdir()) if is_admin(current_user()) else "", "scan": SCAN, "version": VERSION,
           "recent": [album_json(r) for r in con.execute(ALBUM_Q + " WHERE " + X_COND + " ORDER BY a.added DESC LIMIT 18")],
           "random": [album_json(r) for r in _random_album_rows(con)]}
    con.close()
    return _nostore(jsonify(out))


@app.get("/api/about")
def api_about():
    """Datos de la pagina "Acerca de": que parte de la biblioteca es FLAC, sin perdida, hi-res, y totales."""
    con = db()
    c = _counts(con)
    rows = con.execute("SELECT codec, COUNT(*) AS n, COALESCE(SUM(dur),0) AS dur, COALESCE(SUM(size),0) AS sz "
                       "FROM tracks WHERE missing=0 GROUP BY codec ORDER BY n DESC").fetchall()
    marks = ",".join("?" * len(LOSSLESS))
    hires = con.execute("SELECT COUNT(*) FROM tracks WHERE codec IN (%s) AND (bits>16 OR sr>48000)" % marks, list(LOSSLESS)).fetchone()[0]
    con.close()
    total = sum(r["n"] for r in rows)
    flac = sum(r["n"] for r in rows if r["codec"] == "FLAC")
    lossless = sum(r["n"] for r in rows if r["codec"] in LOSSLESS)
    pct = lambda n: (100.0 if n >= total else math.floor(1000.0 * n / total) / 10.0) if total else 0.0  # trunca: 2463/2464 es 99,9 %, no 100,0
    return _nostore(jsonify({
        "version": VERSION, "tracks": total, "albums": c["albums"], "artists": c["artists"],
        "flac": flac, "other_lossless": lossless - flac, "lossy": total - lossless, "hires": hires,
        "flac_pct": pct(flac), "lossless_pct": pct(lossless),
        "hours": round(sum(r["dur"] for r in rows) / 3600.0, 1), "gb": round(sum(r["sz"] for r in rows) / 1e9, 1),
        "codecs": [{"codec": r["codec"] or "?", "n": r["n"]} for r in rows[:8]]}))


@app.get("/api/artists")
def api_artists():
    from .accounts import _int  # import diferido: accounts se carga despues
    from .images import img_v  # import diferido: images se carga despues
    con = db()
    # Un solo GROUP BY por tabla y LEFT JOIN, en vez de 2 subselects correlacionados por cada artista.
    rows = con.execute(
        "SELECT r.id,r.name,COALESCE(al.n,0) AS albums,COALESCE(tk.n,0) AS tracks FROM artists r "
        "LEFT JOIN (SELECT a.artist_id AS artist_id, COUNT(*) AS n FROM albums a WHERE " + X_COND + " GROUP BY a.artist_id) al ON al.artist_id=r.id "
        "LEFT JOIN (SELECT a.artist_id AS artist_id, COUNT(*) AS n FROM tracks t JOIN albums a ON a.id=t.album_id WHERE t.missing=0" + X_AND + " GROUP BY a.artist_id) tk "
        "ON tk.artist_id=r.id" + GAMES_ART_COND + " ORDER BY r.sort" + (" LIMIT %d OFFSET %d" % (max(1, min(_int(request.args.get("limit")), 5000)), max(0, _int(request.args.get("offset"))))
                                            if request.args.get("limit") else "")).fetchall()
    total = con.execute("SELECT COUNT(*) FROM artists").fetchone()[0]
    con.close()
    resp = _nostore(jsonify([dict(r, img=img_v("artist", r["id"])) for r in rows]))
    resp.headers["X-Total-Count"] = str(total)
    return resp


@app.get("/api/albums")
def api_albums():
    from .accounts import _int  # import diferido: accounts se carga despues
    sort = {"recent": "a.added DESC", "year": "a.year DESC, a.name", "name": "a.name COLLATE NOCASE"}.get(request.args.get("sort"), "r.sort, a.year, a.name")
    lim = max(1, min(_int(request.args.get("limit"), 800), 5000))
    off = max(0, _int(request.args.get("offset")))
    con = db()
    rows = con.execute(ALBUM_Q + " WHERE " + X_COND + " ORDER BY " + sort + " LIMIT ? OFFSET ?", (lim, off)).fetchall()
    total = con.execute("SELECT COUNT(*) FROM albums a WHERE " + X_COND).fetchone()[0]
    con.close()
    resp = _nostore(jsonify([album_json(r) for r in rows]))
    resp.headers["X-Total-Count"] = str(total)
    return resp


@app.get("/api/artist/<int:aid>")
def api_artist(aid):
    from .images import img_v  # import diferido: images se carga despues
    con = db()
    ar = con.execute("SELECT id,name,bio,wiki FROM artists WHERE id=?", (aid,)).fetchone()
    if not ar:
        abort(404)
    def discography(and_, *args):
        al = [album_json(r) for r in con.execute(ALBUM_Q + " WHERE r.id=?" + and_ + " ORDER BY a.year, a.name", (aid,) + args)]
        tr = [track_json(r) for r in con.execute(
            TRACK_QM + " WHERE r.id=?" + and_ + " ORDER BY a.year, a.name, t.disc, CASE WHEN t.no>0 THEN t.no ELSE 9999 END, t.ord", (aid,) + args)]
        return al, tr
    albums, tracks = discography(X_AND)
    if GON and not albums:  # compositor que SOLO tiene juegos: esos albumes son su discografia (a quien no abrio la seccion las vistas ya le dan 404)
        albums, tracks = discography(" AND a.path LIKE ? ESCAPE '\\'", GLIKE)
    out = {"artist": dict(ar, img=img_v("artist", aid), banner=img_v("banner", aid)), "albums": albums, "tracks": tracks}
    if XON:  # ¿tiene contenido extra? (la pestaña «Contenido extra» del artista)
        from .extra import extra_counts  # import diferido: extra se carga despues
        out["extra"] = extra_counts(con, aid)
    con.close()
    return _nostore(jsonify(out))


@app.get("/api/album/<int:alid>")
def api_album(alid):
    con = db()
    al = con.execute(ALBUM_Q + " WHERE a.id=?", (alid,)).fetchone()
    if not al:
        abort(404)
    tracks = [track_json(r) for r in con.execute(TRACK_QM + " WHERE a.id=?" + TRACK_ORDER, (alid,))]
    out = {"album": album_json(al), "tracks": tracks}
    if XON:  # «Sueltas» del contenido extra no es un album de verdad: el cliente lo manda a la pestaña del artista
        pr = con.execute("SELECT path FROM albums WHERE id=?", (alid,)).fetchone()
        if pr and pr["path"].endswith("#singles") and pr["path"].startswith(EXTRA + "/"):
            out["xs"] = 1
    if GON:
        from .accounts import current_user  # import diferido: accounts se carga despues
        from .games import _show
        from .settings import is_cust
        u = current_user()
        pg = con.execute("SELECT path,ingames FROM albums WHERE id=?", (alid,)).fetchone()
        if is_cust(u) and _show(u, con) and not pg["path"].startswith(GAMES + "/") and not pg["path"].endswith("#singles"):
            out["album"]["ingames"] = 1 if pg["ingames"] == "1" else 0  # sin la clave no hay boton
    con.close()
    return _nostore(jsonify(out))


@app.get("/api/track/<int:tid>")
def api_track(tid):
    r = get_track(tid)
    if not r:
        abort(404)
    return _nostore(jsonify(track_json(r)))


@app.get("/api/search")
def api_search():
    from .images import img_v  # import diferido: images se carga despues
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"artists": [], "albums": [], "tracks": []})
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    con = db()
    out = {"artists": [dict(r) for r in con.execute(
               "SELECT id,name FROM artists WHERE name LIKE ? ESCAPE '\\' ORDER BY sort LIMIT 8", (like,))],
           "albums": [album_json(r) for r in con.execute(
               ALBUM_Q + " WHERE a.name LIKE ? ESCAPE '\\'" + X_AND + " ORDER BY a.name LIMIT 24", (like,))],
           "tracks": [track_json(r) for r in con.execute(
               TRACK_Q + " WHERE t.title LIKE ? ESCAPE '\\'" + X_AND + " ORDER BY t.title LIMIT 40", (like,))]}
    con.close()
    for a in out["artists"]:
        a["img"] = img_v("artist", a["id"])
    return _nostore(jsonify(out))


@app.get("/api/lyrics/<int:tid>")
def api_lyrics(tid):
    tr = get_track(tid)
    if not tr:
        abort(404)
    if tr["instr"]:  # marcado «Sin letra»: no hay letra aunque haya un .lrc / tag / donacion vieja
        return _nostore(jsonify({"synced": False, "lines": [], "instr": True}))
    lyr = get_lyrics(tr) or {"synced": False, "lines": []}
    if lyr["lines"] and not tr["lyr"]:  # el flag del escaneo estaba desactualizado: corregirlo
        con = db()
        con.execute("UPDATE %s SET lyr=1 WHERE id=?" % ("adm.tracks" if _adm_active() else "main.tracks"), (tid,))  # tracks puede ser una vista TEMP (Admin Music / albumes secretos): no se escribe a traves de ella
        con.commit()
        con.close()
    return _nostore(jsonify(lyr))


@app.get("/api/cover/<kind>/<int:cid>")
def api_cover(kind, cid):
    if kind not in ("album", "artist"):
        abort(404)
    try:
        size = int(request.args.get("s", 320))
    except ValueError:
        size = 320
    p = None
    if kind == "album" and request.args.get("flat") == "1":  # mosaicos: la tapa con forma sobre un color liso (la transparencia dejaba ver el fondo)
        from .covers import COVER_SIZES, flat_shape_cover
        p = flat_shape_cover(cid, min((s for s in COVER_SIZES if s), key=lambda s: abs(s - size)))
    p = p or cover_path(kind, cid, size)
    if not p:
        abort(404)
    return _private(send_file(str(p), conditional=True), 86400)
