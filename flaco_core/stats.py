"""Estadisticas del usuario y del panel admin."""
from __future__ import annotations

import time

from flask import jsonify, request

from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import current_user


# ---- estadisticas (usuario + panel admin) ------------------------------------
def _period(name):
    """(desde, hasta, etiqueta) segun ?p= : year (default), last (ano pasado), 30d, all."""
    now = time.time()
    y = time.localtime(now).tm_year
    if name == "all":
        return 0, now + 1, "Todo el tiempo"
    if name == "30d":
        return now - 30 * 86400, now + 1, "Ultimos 30 dias"
    if name == "last":
        return time.mktime((y - 1, 1, 1, 0, 0, 0, 0, 0, -1)), time.mktime((y, 1, 1, 0, 0, 0, 0, 0, -1)), str(y - 1)
    return time.mktime((y, 1, 1, 0, 0, 0, 0, 0, -1)), now + 1, str(y)


# tiempo escuchado: segundos reales si el cliente los mando; si no (plays viejos) se estima con la duracion de la pista
_LSEC = "COALESCE(p.sec, t.dur, 0)"
_PJ = "FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id"


def _stats(con, uid, t0, t1, lim=10):
    wh, args = "p.ts>=? AND p.ts<?", [t0, t1]
    if uid:
        wh += " AND p.user_id=?"
        args.append(uid)
    q = lambda sql, extra=(): con.execute(sql.replace("{PJ}", _PJ).replace("{W}", wh).replace("{L}", _LSEC), args + list(extra)).fetchall()
    tot = q("SELECT COUNT(*) AS n, COALESCE(SUM({L}),0) AS sec, COUNT(DISTINCT p.rel) AS tr, COUNT(DISTINCT a.artist_id) AS ar, "
            "COUNT(DISTINCT t.album_id) AS al, COUNT(DISTINCT p.user_id) AS us, MIN(p.ts) AS first {PJ} WHERE {W}")[0]
    out = {"plays": tot["n"], "sec": round(tot["sec"]), "tracks": tot["tr"], "artists": tot["ar"], "albums": tot["al"],
           "users": tot["us"], "first": tot["first"]}
    out["top_tracks"] = [dict(id=x["id"], title=x["title"], artist=x["artist"], album=x["album"], album_id=x["album_id"], n=x["n"], sec=round(x["sec"]))
                         for x in q("SELECT t.id, t.title, r.name AS artist, a.name AS album, a.id AS album_id, COUNT(*) AS n, SUM({L}) AS sec "
                                    "{PJ} WHERE {W} GROUP BY p.rel ORDER BY n DESC, sec DESC LIMIT %d" % lim)]
    out["top_artists"] = [dict(id=x["id"], name=x["name"], n=x["n"], sec=round(x["sec"]), tracks=x["tr"])
                          for x in q("SELECT r.id, r.name, COUNT(*) AS n, SUM({L}) AS sec, COUNT(DISTINCT p.rel) AS tr "
                                     "{PJ} WHERE {W} GROUP BY r.id ORDER BY n DESC, sec DESC LIMIT %d" % lim)]
    out["top_albums"] = [dict(id=x["id"], name=x["name"], artist=x["artist"], n=x["n"])
                         for x in q("SELECT a.id, a.name, r.name AS artist, COUNT(*) AS n {PJ} WHERE {W} GROUP BY a.id ORDER BY n DESC LIMIT %d" % min(lim, 5))]
    out["top_genres"] = [dict(name=x["g"], n=x["n"])
                         for x in q("SELECT TRIM(t.genre) AS g, COUNT(*) AS n {PJ} WHERE {W} AND t.genre IS NOT NULL AND TRIM(t.genre)<>'' "
                                    "GROUP BY LOWER(TRIM(t.genre)) ORDER BY n DESC LIMIT 6")]
    out["by_hour"] = [0] * 24
    for x in q("SELECT CAST(strftime('%H', p.ts, 'unixepoch', 'localtime') AS INTEGER) AS h, COUNT(*) AS n {PJ} WHERE {W} GROUP BY h"):
        out["by_hour"][x["h"]] = x["n"]
    out["by_wday"] = [0] * 7  # 0 = lunes
    for x in q("SELECT CAST(strftime('%w', p.ts, 'unixepoch', 'localtime') AS INTEGER) AS w, COUNT(*) AS n {PJ} WHERE {W} GROUP BY w"):
        out["by_wday"][(x["w"] + 6) % 7] = x["n"]
    days = q("SELECT strftime('%Y-%m-%d', p.ts, 'unixepoch', 'localtime') AS d, COUNT(*) AS n, SUM({L}) AS sec {PJ} WHERE {W} GROUP BY d ORDER BY d")
    out["days_active"] = len(days)
    best, run, prev = 0, 0, None
    for x in days:
        dd = time.mktime(time.strptime(x["d"], "%Y-%m-%d")) / 86400
        run = run + 1 if prev is not None and round(dd - prev) == 1 else 1
        prev = dd
        best = max(best, run)
    out["streak"] = best
    if days:
        b = max(days, key=lambda x: x["n"])
        out["best_day"] = {"d": b["d"], "n": b["n"], "sec": round(b["sec"] or 0)}
    out["by_month"] = [0] * 12
    for x in q("SELECT CAST(strftime('%m', p.ts, 'unixepoch', 'localtime') AS INTEGER) AS m, COUNT(*) AS n {PJ} WHERE {W} GROUP BY m"):
        out["by_month"][x["m"] - 1] = x["n"]
    return out


@app.get("/api/stats")
def api_stats():
    u, con = current_user(), db()
    t0, t1, label = _period(request.args.get("p"))
    out = _stats(con, u["id"], t0, t1)
    out["label"], out["p"] = label, request.args.get("p") or "year"
    # artistas nuevos: su primera escucha historica cae dentro del periodo
    out["new_artists"] = con.execute(
        "SELECT COUNT(*) FROM (SELECT a.artist_id AS ar, MIN(p.ts) AS f FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id "
        "WHERE p.user_id=? GROUP BY a.artist_id) WHERE f>=? AND f<?", (u["id"], t0, t1)).fetchone()[0]
    out["likes"] = con.execute("SELECT COUNT(*) FROM likes WHERE user_id=? AND ts>=? AND ts<?", (u["id"], t0, t1)).fetchone()[0]

    # lo que la cuenta suma de escuchas sin tiempo real (para avisar que el total es estimado)
    out["est"] = con.execute("SELECT COUNT(*) FROM plays WHERE user_id=? AND ts>=? AND ts<? AND sec IS NULL", (u["id"], t0, t1)).fetchone()[0]
    con.close()
    return _nostore(jsonify(out))


@app.get("/api/admin/stats")
def admin_stats():
    con = db()
    t0, t1, label = _period(request.args.get("p") or "30d")
    out = _stats(con, None, t0, t1, 15)
    out["label"], out["p"] = label, request.args.get("p") or "30d"
    out["top_users"] = [dict(id=x["id"], name=x["name"], n=x["n"], sec=round(x["sec"])) for x in con.execute(
        "SELECT u.id, u.name, COUNT(*) AS n, SUM(%s) AS sec FROM plays p JOIN tracks t ON t.rel=p.rel JOIN users u ON u.id=p.user_id "
        "WHERE p.ts>=? AND p.ts<? GROUP BY u.id ORDER BY n DESC LIMIT 15" % _LSEC, (t0, t1))]
    out["lib"] = {k: con.execute(sql).fetchone()[0] for k, sql in (
        ("users", "SELECT COUNT(*) FROM users"), ("tracks", "SELECT COUNT(*) FROM tracks WHERE missing=0"), ("hours", "SELECT COALESCE(SUM(dur),0)/3600.0 FROM tracks WHERE missing=0"),
        ("likes", "SELECT COUNT(*) FROM likes"),
        ("playlists", "SELECT COUNT(*) FROM playlists"), ("plays_all", "SELECT COUNT(*) FROM plays"))}
    out["codecs"] = [dict(name=(x["c"] or "?").lower(), n=x["n"]) for x in con.execute("SELECT codec AS c, COUNT(*) AS n FROM tracks WHERE missing=0 GROUP BY LOWER(codec) ORDER BY n DESC LIMIT 8")]
    out["active"] = {k: con.execute("SELECT COUNT(DISTINCT user_id) FROM plays WHERE ts>?", (time.time() - v * 86400,)).fetchone()[0] for k, v in (("d1", 1), ("d7", 7), ("d30", 30))}
    out["never"] = con.execute("SELECT COUNT(*) FROM tracks t WHERE t.missing=0 AND NOT EXISTS (SELECT 1 FROM plays p WHERE p.rel=t.rel)").fetchone()[0]
    # curva diaria de los ultimos 30 dias (para el grafico del panel)
    since = time.time() - 29 * 86400
    byd = {x["d"]: x["n"] for x in con.execute("SELECT strftime('%Y-%m-%d', ts, 'unixepoch', 'localtime') AS d, COUNT(*) AS n FROM plays WHERE ts>=? GROUP BY d", (since,))}
    out["daily"] = [{"d": time.strftime("%Y-%m-%d", time.localtime(since + i * 86400)), "n": 0} for i in range(30)]
    for x in out["daily"]:
        x["n"] = byd.get(x["d"], 0)
    con.close()
    return _nostore(jsonify(out))
