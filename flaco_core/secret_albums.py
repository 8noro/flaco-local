"""Albumes secretos (easter eggs): un album que NO EXISTE para una cuenta hasta que cumple lo que pidio el admin.

Como funciona
  - El admin marca un album como secreto y le pone condiciones (escuchar un tema N veces, buscar una frase, una racha, una hora...).
    Tablas: `secret_albums` (la regla), `secret_unlocks` (quien lo desbloqueo) y `secret_flags` (marcas como «busco la frase X»).
  - Esconder: cada conexion de un pedido de una cuenta que no lo desbloqueo recibe vistas TEMP de `albums`, `tracks` y `artists`
    sin los albumes secretos (el mismo truco que usa Admin Music en db.py). Asi TODAS las consultas existentes (inicio, busqueda, artistas,
    streaming, portadas, recomendaciones, perfiles, jams, old UI, API v1...) dejan de verlos sin tocar una sola. Los admins ven todo.
  - Las rutas de imagenes que sirven por id sin mirar la base (contraportada, galleta, funda...) se cierran aparte (`_sec_gate`).
  - Desbloquear: despues de cada pedido que escribe (reproducir, me gusta, puntuar, playlist, amigos...) y al abrir la app se evaluan las
    reglas de esa cuenta; la busqueda de una frase se evalua ANTES de responder, asi el album ya sale en esa misma busqueda.
  - Al desbloquear llega un aviso a la bandeja (con enlace al album) y el pedido que lo causo lleva la cabecera `X-Secret-Album`.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import unicodedata
from datetime import datetime

from flask import abort, g, has_request_context, jsonify, request

from . import db as dbmod
from .config import DATA_DIR, GON, log
from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user
from .inbox import notify
from .queries import GLIKE
from .settings import is_admin


def _raw():
    """Conexion a library.db SIN vistas (las reglas se evaluan sobre la biblioteca completa)."""
    c = sqlite3.connect(str(DATA_DIR / "library.db"), timeout=30)
    c.row_factory = sqlite3.Row
    return c


# ----------------------------------------------------------------------------
# Reglas guardadas (cache corta: el hook de db() las consulta en cada pedido)
# ----------------------------------------------------------------------------
_DEFS = {"ts": 0.0, "rows": []}
DEFS_TTL = 5.0


def _forget():
    _DEFS["ts"] = 0.0


_GAMES = {"ts": 0.0, "ids": ()}


def _games_ids(c):
    """Ids de los albumes de _juegos/ (musica de juegos, games.py). Cache corta, igual que las reglas."""
    now = time.time()
    if now - _GAMES["ts"] < DEFS_TTL:
        return _GAMES["ids"]
    try:
        ids = tuple(r[0] for r in c.execute("SELECT id FROM albums WHERE path LIKE ? ESCAPE '\\'", (GLIKE,)))
    except sqlite3.Error:
        log.warning("musica de juegos: no pude leer los albumes de _juegos", exc_info=True)
        ids = ()
    _GAMES.update(ts=now, ids=ids)
    return ids


def _load_conds(s):
    try:
        v = json.loads(s or "[]")
        return [c for c in v if isinstance(c, dict)] if isinstance(v, list) else []
    except ValueError:
        return []


def _defs(c=None):
    """Reglas ACTIVAS: [{id, aid, title, mode, conds, hint, hint_public, msg}]. `aid` es el album real (se resuelve por ruta si cambio de id)."""
    now = time.time()
    if now - _DEFS["ts"] < DEFS_TTL:
        return _DEFS["rows"]
    own = c is None
    try:
        if own:
            c = _raw()
        rows = [{"id": r["id"], "aid": r["aid"], "title": r["title"] or "", "mode": "any" if r["mode"] == "any" else "all",
                 "conds": _load_conds(r["conds"]), "hint": r["hint"] or "", "hint_public": bool(r["hint_public"]), "msg": r["msg"] or ""}
                for r in c.execute("SELECT s.*, COALESCE((SELECT a.id FROM albums a WHERE a.path=s.album_path AND s.album_path<>''), s.album_id) AS aid "
                                   "FROM secret_albums s WHERE s.enabled=1 ORDER BY s.id")]
        _DEFS.update(ts=now, rows=rows)
        return rows
    except sqlite3.Error:
        log.warning("albumes secretos: no pude leer las reglas", exc_info=True)
        _DEFS.update(ts=now, rows=[])
        return []
    finally:
        if own and c is not None:
            c.close()


def egg_ids():
    """Ids de los albumes que son secretos (para marcarlos en album_json a quien los ve)."""
    return {d["aid"] for d in _defs() if d["aid"]}


# ----------------------------------------------------------------------------
# Esconder: vistas TEMP por pedido
# ----------------------------------------------------------------------------
def _hide_calc(c):
    """(ids de albumes escondidos, ids de artistas escondidos) para ESTE pedido. Se calcula una vez y queda en `g`."""
    h = getattr(g, "_sec_hide", None)
    if h is not None:
        return h
    if getattr(g, "_sec_busy", False):  # estamos adentro: current_user() / is_admin() abren su propia conexion, esa va sin vistas
        return ((), ())
    g._sec_busy = True
    try:
        h = ((), ())
        defs = _defs(c)
        if defs or GON:
            u = current_user()
            if not (u is not None and is_admin(u)):
                idset = set()
                if defs:
                    un = {r[0] for r in c.execute("SELECT secret_id FROM secret_unlocks WHERE user_id=?", (u["id"],))} if u is not None else set()
                    idset |= {int(d["aid"]) for d in defs if d["aid"] and d["id"] not in un}
                if GON and not (u is not None and c.execute("SELECT 1 FROM games_unlock WHERE user_id=?", (u["id"],)).fetchone()):
                    idset |= set(int(i) for i in _games_ids(c))  # musica de juegos: no existe hasta que la cuenta hace el codigo Konami en Albumes
                ids = sorted(idset)
                art = ()
                if ids:
                    lst = ",".join(str(i) for i in ids)
                    # un artista solo se esconde si TODOS sus albumes estan escondidos
                    art = tuple(r[0] for r in c.execute(
                        "SELECT DISTINCT a1.artist_id FROM albums a1 WHERE a1.id IN (%s) AND NOT EXISTS "
                        "(SELECT 1 FROM albums a2 WHERE a2.artist_id=a1.artist_id AND a2.id NOT IN (%s))" % (lst, lst)))
                h = (tuple(ids), art)
        g._sec_hide = h
        return h
    finally:
        g._sec_busy = False


def _hide_hook(c):
    """Lo llama db() con cada conexion de un pedido (no con las de hilos ni Admin Music)."""
    try:
        ids, art = _hide_calc(c)
    except Exception:  # noqa: BLE001
        log.warning("albumes secretos: no pude calcular lo escondido de este pedido", exc_info=True)
        return
    if not ids:
        return
    lst = ",".join(str(int(i)) for i in ids)
    c.execute("CREATE TEMP VIEW albums AS SELECT * FROM main.albums WHERE id NOT IN (%s)" % lst)
    c.execute("CREATE TEMP VIEW tracks AS SELECT * FROM main.tracks WHERE album_id NOT IN (%s)" % lst)
    if art:
        c.execute("CREATE TEMP VIEW artists AS SELECT * FROM main.artists WHERE id NOT IN (%s)" % ",".join(str(int(i)) for i in art))


dbmod._HIDE_HOOK[0] = _hide_hook


def hidden_album_ids():
    """Albumes escondidos para el pedido actual (tupla; vacia fuera de un pedido). Sirve de clave en caches compartidos."""
    if not has_request_context():
        return ()
    h = getattr(g, "_sec_hide", None)
    if h is None:
        if not _defs() and not GON:
            return ()
        c = _raw()
        try:
            h = _hide_calc(c)
        finally:
            c.close()
    return h[0]


# Rutas que sirven imagenes / audio por id de album sin pasar por la base: se cierran aca
_ART_RE = re.compile(r"^/(?:api/(?:cover/album|backcover|disc|sleeve2?|center[2-4]?|gate|cdart2?|cdbook|cdinlay|bookpage|shape|album)|share/img/album|share/album|s/album)/(\d+)(?:/|$)")


@app.before_request
def _sec_gate():
    m = _ART_RE.match(request.path)
    if m and (_defs() or GON) and int(m.group(1)) in hidden_album_ids():
        abort(404)
    return None


# ----------------------------------------------------------------------------
# Condiciones
# ----------------------------------------------------------------------------
# (tipo, nombre, ayuda, campos). Campo: (clave, nombre, clase, opcional)
CATALOG = (
    ("plays_total", "Reproducciones en total", "La cuenta llegó a N reproducciones.", (("n", "Cantidad", "int", 0),)),
    ("plays_track", "Escuchar un tema N veces", "Reprodujo ese tema al menos N veces.", (("track", "Tema", "track", 0), ("n", "Veces", "int", 0))),
    ("plays_album", "Reproducciones de un álbum", "Sumó N reproducciones de temas de ese álbum.", (("album", "Álbum", "album", 0), ("n", "Reproducciones", "int", 0))),
    ("album_complete", "Escuchar un álbum entero", "Reprodujo todos los temas de ese álbum al menos una vez.", (("album", "Álbum", "album", 0),)),
    ("plays_artist", "Reproducciones de un artista", "Sumó N reproducciones de ese artista.", (("artist", "Artista", "artist", 0), ("n", "Reproducciones", "int", 0))),
    ("sequence", "Tocar temas en orden", "Sus últimas reproducciones fueron esos temas, uno detrás de otro y en ese orden.", (("tracks", "Temas, en orden", "tracks", 0),)),
    ("time_play", "Escuchar a cierta hora", "Reprodujo algo (o ese tema) dentro de esa franja. Hora del servidor.",
     (("from", "Desde (HH:MM)", "hm", 0), ("to", "Hasta (HH:MM)", "hm", 0), ("track", "Solo este tema (opcional)", "track", 1))),
    ("date_play", "Escuchar en una fecha", "Reprodujo algo un día del año (MM-DD, por ejemplo 12-25).", (("md", "Día (MM-DD)", "md", 0),)),
    ("streak", "Racha de días", "Su mejor racha llegó a N días seguidos.", (("n", "Días", "int", 0),)),
    ("like_track", "Dar me gusta a un tema", "Le dio me gusta a ese tema.", (("track", "Tema", "track", 0),)),
    ("likes_total", "Cantidad de me gusta", "Tiene al menos N me gusta.", (("n", "Cantidad", "int", 0),)),
    ("rate_track", "Puntuar un tema", "Puntuó ese tema con al menos esas estrellas.", (("track", "Tema", "track", 0), ("stars", "Estrellas mínimas (1 a 5)", "stars", 0))),
    ("playlist_track", "Meter un tema en una playlist", "Tiene ese tema en alguna de sus playlists.", (("track", "Tema", "track", 0),)),
    ("friends", "Amigos", "Tiene al menos N amigos.", (("n", "Cantidad", "int", 0),)),
    ("donations", "Donaciones aprobadas", "Tiene al menos N donaciones aprobadas.", (("n", "Cantidad", "int", 0),)),
    ("account_age", "Antigüedad de la cuenta", "La cuenta tiene al menos N días.", (("n", "Días", "int", 0),)),
    ("phrase", "Buscar una frase", "Escribió exactamente esa frase en el buscador (sin importar mayúsculas ni tildes).", (("text", "Frase", "text", 0),)),
    ("found_secret", "Encontrar un secreto", "Ya encontró ese secreto de «Rachas» (clave, por ejemplo k07 o s03).", (("key", "Clave del secreto", "skey", 0),)),
    ("badge", "Tener una insignia", "Ya ganó esa insignia de «Rachas» (clave, por ejemplo st7 o p100).", (("key", "Clave de la insignia", "bkey", 0),)),
    ("secret_album", "Tener otro álbum secreto", "Ya desbloqueó ese otro álbum secreto (para encadenar).", (("sid", "Álbum secreto", "sid", 0),)),
)
_CAT = {t: (n, h, f) for t, n, h, f in CATALOG}
_HM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _trk(c, tid):
    r = c.execute("SELECT t.id,t.rel,t.title,r.name AS artist FROM tracks t JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id "
                  "WHERE t.id=? AND t.missing=0", (tid,)).fetchone()
    if not r:
        raise ValueError("Un tema elegido ya no está en la biblioteca")
    return r


def _clean_cond(c, raw, self_id=None):
    """Valida una condicion del admin y la devuelve normalizada (con rel / etiquetas resueltas). Levanta ValueError con un mensaje claro."""
    if not isinstance(raw, dict):
        raise ValueError("Condición inválida")
    t = str(raw.get("type") or "")
    if t not in _CAT:
        raise ValueError("Tipo de condición desconocido: %s" % t)
    name, _h, fields = _CAT[t]
    out = {"type": t}
    for k, label, kind, opt in fields:
        v = raw.get(k)
        if v in (None, "", []):
            if opt:
                continue
            raise ValueError("«%s»: falta completar «%s»" % (name, label))
        if kind == "int":
            n = _int(v, 0)
            if not 1 <= n <= 1000000:
                raise ValueError("«%s»: %s tiene que ser un número entre 1 y 1.000.000" % (name, label))
            out[k] = n
        elif kind == "stars":
            try:
                s = float(v)
            except (TypeError, ValueError):
                s = 0
            if not 0.5 <= s <= 5:
                raise ValueError("«%s»: las estrellas van de 0,5 a 5" % name)
            out[k] = s
        elif kind == "text":
            s = " ".join(str(v).split())[:60]
            if len(_norm(s)) < 2:
                raise ValueError("La frase tiene que tener al menos 2 letras o números")
            out[k] = s
        elif kind == "track":
            r = _trk(c, _int(v, 0))
            out["tid"], out["rel"], out["label"] = r["id"], r["rel"], "%s — %s" % (r["title"], r["artist"])
        elif kind == "tracks":
            ids = [_int(x, 0) for x in v] if isinstance(v, list) else []
            if not 2 <= len(ids) <= 8:
                raise ValueError("«%s»: elegí entre 2 y 8 temas" % name)
            rs = [_trk(c, i) for i in ids]
            out["tids"], out["rels"], out["labels"] = ids, [r["rel"] for r in rs], ["%s — %s" % (r["title"], r["artist"]) for r in rs]
        elif kind == "album":
            r = c.execute("SELECT a.id,a.name,r.name AS artist FROM albums a JOIN artists r ON r.id=a.artist_id WHERE a.id=?", (_int(v, 0),)).fetchone()
            if not r:
                raise ValueError("Un álbum elegido ya no está en la biblioteca")
            out["album_id"], out["label"] = r["id"], "%s — %s" % (r["name"], r["artist"])
        elif kind == "artist":
            r = c.execute("SELECT id,name FROM artists WHERE id=?", (_int(v, 0),)).fetchone()
            if not r:
                raise ValueError("Un artista elegido ya no está en la biblioteca")
            out["artist_id"], out["label"] = r["id"], r["name"]
        elif kind == "hm":
            s = str(v).strip()
            if not _HM.match(s):
                raise ValueError("La hora tiene que ser HH:MM (por ejemplo 03:33)")
            out[k] = s
        elif kind == "md":
            s = str(v).strip()
            try:
                datetime.strptime("2000-" + s, "%Y-%m-%d")
            except ValueError:
                raise ValueError("El día tiene que ser MM-DD (por ejemplo 12-25)") from None
            out[k] = s
        elif kind == "skey":
            from .streaks import _SECRETS  # import diferido: streaks se carga antes pero asi no depende del orden
            if str(v) not in _SECRETS:
                raise ValueError("No existe un secreto con esa clave")
            out[k] = str(v)
        elif kind == "bkey":
            from .streaks import BADGES
            if str(v) not in {b[0] for b in BADGES}:
                raise ValueError("No existe una insignia con esa clave")
            out[k] = str(v)
        elif kind == "sid":
            sid = _int(v, 0)
            if sid == self_id:
                raise ValueError("Un álbum secreto no puede pedirse a sí mismo")
            if not c.execute("SELECT 1 FROM secret_albums WHERE id=?", (sid,)).fetchone():
                raise ValueError("Ese álbum secreto no existe")
            out[k] = sid
    return out


def describe(cd):
    """Texto en castellano de una condicion (para el panel)."""
    t = cd.get("type")
    n = cd.get("n")
    lb = cd.get("label") or ""
    if t == "plays_total":
        return "Llegar a %d reproducciones" % n
    if t == "plays_track":
        return "Escuchar «%s» %d vez/veces" % (lb, n)
    if t == "plays_album":
        return "Sumar %d reproducciones del álbum «%s»" % (n, lb)
    if t == "album_complete":
        return "Escuchar entero el álbum «%s»" % lb
    if t == "plays_artist":
        return "Sumar %d reproducciones de %s" % (n, lb)
    if t == "sequence":
        return "Tocar en orden: " + " → ".join(cd.get("labels") or [])
    if t == "time_play":
        return "Escuchar %sentre las %s y las %s" % (("«%s» " % lb) if lb else "algo ", cd.get("from"), cd.get("to"))
    if t == "date_play":
        return "Escuchar algo el %s (mes-día)" % cd.get("md")
    if t == "streak":
        return "Racha de %d días" % n
    if t == "like_track":
        return "Dar me gusta a «%s»" % lb
    if t == "likes_total":
        return "Tener %d me gusta" % n
    if t == "rate_track":
        return "Puntuar «%s» con %g★ o más" % (lb, cd.get("stars", 0))
    if t == "playlist_track":
        return "Tener «%s» en una playlist" % lb
    if t == "friends":
        return "Tener %d amigos" % n
    if t == "donations":
        return "Tener %d donaciones aprobadas" % n
    if t == "account_age":
        return "Cuenta con %d días de antigüedad" % n
    if t == "phrase":
        return "Buscar la frase «%s»" % cd.get("text")
    if t == "found_secret":
        return "Encontrar el secreto %s" % cd.get("key")
    if t == "badge":
        return "Ganar la insignia %s" % cd.get("key")
    if t == "secret_album":
        return "Tener desbloqueado el álbum secreto #%s" % cd.get("sid")
    return str(t)


def _check(c, uid, cd, flags, un):
    """-> (cumplida, tiene, necesita). `tiene` / `necesita` solo en las que se cuentan."""
    t = cd.get("type")
    one = lambda sql, *a: c.execute(sql, a).fetchone()[0] or 0  # noqa: E731
    if t == "plays_total":
        v = one("SELECT COUNT(*) FROM plays WHERE user_id=?", uid)
        return v >= cd["n"], v, cd["n"]
    if t == "plays_track":
        v = one("SELECT COUNT(*) FROM plays WHERE user_id=? AND rel=?", uid, cd.get("rel"))
        return v >= cd["n"], v, cd["n"]
    if t == "plays_album":
        v = one("SELECT COUNT(*) FROM plays p JOIN tracks t ON t.rel=p.rel WHERE p.user_id=? AND t.album_id=?", uid, cd.get("album_id"))
        return v >= cd["n"], v, cd["n"]
    if t == "plays_artist":
        v = one("SELECT COUNT(*) FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id WHERE p.user_id=? AND a.artist_id=?", uid, cd.get("artist_id"))
        return v >= cd["n"], v, cd["n"]
    if t == "album_complete":
        need = one("SELECT COUNT(*) FROM tracks WHERE album_id=? AND missing=0", cd.get("album_id"))
        have = one("SELECT COUNT(DISTINCT t.id) FROM plays p JOIN tracks t ON t.rel=p.rel WHERE p.user_id=? AND t.album_id=? AND t.missing=0", uid, cd.get("album_id"))
        return need > 0 and have >= need, have, need
    if t == "sequence":
        rels = cd.get("rels") or []
        last = [r[0] for r in c.execute("SELECT rel FROM plays WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, len(rels)))][::-1]
        return bool(rels) and last == rels, sum(1 for a, b in zip(last[::-1], rels[::-1]) if a == b), len(rels)
    if t == "time_play":
        hm = "strftime('%H:%M',ts,'unixepoch','localtime')"
        f, to = cd.get("from"), cd.get("to")
        w = ("%s BETWEEN ? AND ?" % hm) if f <= to else ("(%s>=? OR %s<=?)" % (hm, hm))
        a = [uid, f, to]
        if cd.get("rel"):
            w += " AND rel=?"
            a.append(cd["rel"])
        return bool(c.execute("SELECT 1 FROM plays WHERE user_id=? AND " + w + " LIMIT 1", a).fetchone()), None, None
    if t == "date_play":
        return bool(c.execute("SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',ts,'unixepoch','localtime')=? LIMIT 1", (uid, cd.get("md"))).fetchone()), None, None
    if t == "streak":
        from .streaks import _days, compute_streak, freezes, sync_days  # import diferido
        sync_days(c, uid)
        v = compute_streak(_days(c, uid), frozen=freezes(c, uid))["best"]
        return v >= cd["n"], v, cd["n"]
    if t == "like_track":
        return bool(c.execute("SELECT 1 FROM likes WHERE user_id=? AND rel=?", (uid, cd.get("rel"))).fetchone()), None, None
    if t == "likes_total":
        v = one("SELECT COUNT(*) FROM likes WHERE user_id=?", uid)
        return v >= cd["n"], v, cd["n"]
    if t == "rate_track":
        return bool(c.execute("SELECT 1 FROM ratings WHERE user_id=? AND rel=? AND stars>=?", (uid, cd.get("rel"), cd.get("stars", 0))).fetchone()), None, None
    if t == "playlist_track":
        return bool(c.execute("SELECT 1 FROM playlist_tracks pt JOIN playlists p ON p.id=pt.playlist_id WHERE p.user_id=? AND pt.rel=? LIMIT 1",
                              (uid, cd.get("rel"))).fetchone()), None, None
    if t == "friends":
        v = one("SELECT COUNT(*) FROM friends WHERE status='accepted' AND (a=? OR b=?)", uid, uid)
        return v >= cd["n"], v, cd["n"]
    if t == "donations":
        v = one("SELECT COUNT(*) FROM donations WHERE user_id=? AND status='approved'", uid)
        return v >= cd["n"], v, cd["n"]
    if t == "account_age":
        cr = one("SELECT created FROM users WHERE id=?", uid)
        v = int((time.time() - cr) / 86400) if cr else 0
        return v >= cd["n"], v, cd["n"]
    if t == "phrase":
        return ("ph:" + _norm(cd.get("text")) in flags), None, None
    if t == "found_secret":
        return bool(c.execute("SELECT 1 FROM secrets_found WHERE user_id=? AND key=?", (uid, cd.get("key"))).fetchone()), None, None
    if t == "badge":
        return bool(c.execute("SELECT 1 FROM badges WHERE user_id=? AND key=?", (uid, cd.get("key"))).fetchone()), None, None
    if t == "secret_album":
        return cd.get("sid") in un, None, None
    return False, None, None


def _satisfied(c, uid, d, flags, un):
    """Evalua una regla: (cumplida, [detalle por condicion])."""
    rows = []
    for cd in d["conds"]:
        try:
            ok, have, need = _check(c, uid, cd, flags, un)
        except (sqlite3.Error, KeyError, TypeError, ValueError):
            log.debug("albumes secretos: condicion %r fallo", cd, exc_info=True)
            ok, have, need = False, None, None
        rows.append({"desc": describe(cd), "ok": bool(ok), "have": have, "need": need})
    if not rows:
        return False, rows  # sin condiciones: solo se desbloquea a mano
    return (any(r["ok"] for r in rows) if d["mode"] == "any" else all(r["ok"] for r in rows)), rows


# ----------------------------------------------------------------------------
# Desbloquear
# ----------------------------------------------------------------------------
def _grant(c, uid, d, how):
    if c.execute("INSERT OR IGNORE INTO secret_unlocks(user_id,secret_id,ts,how) VALUES(?,?,?,?)", (uid, d["id"], time.time(), how)).rowcount <= 0:
        return False
    al = c.execute("SELECT a.name AS n, r.name AS ar FROM albums a JOIN artists r ON r.id=a.artist_id WHERE a.id=?", (d["aid"],)).fetchone()
    body = ("%s — %s." % (al["n"], al["ar"])) if al else "Hay un álbum nuevo en tu biblioteca."
    if d["msg"]:
        body += " " + d["msg"]
    notify(uid, "unlock", d["title"] or "¡Desbloqueaste un álbum secreto!", body, "#/album/%d" % d["aid"] if d["aid"] else "", con=c)
    return True


def check_user(uid):
    """Evalua las reglas de la cuenta y desbloquea las que cumple. Devuelve las reglas desbloqueadas ahora."""
    if not _defs():
        return []
    c = _raw()
    try:
        un = {r[0] for r in c.execute("SELECT secret_id FROM secret_unlocks WHERE user_id=?", (uid,))}
        todo = [d for d in _defs() if d["id"] not in un]
        if not todo:
            return []
        flags = {r[0] for r in c.execute("SELECT key FROM secret_flags WHERE user_id=?", (uid,))}
        new = []
        for _ in range(4):  # varias pasadas: un secreto puede pedir a otro (encadenados)
            moved = False
            for d in list(todo):
                if _satisfied(c, uid, d, flags, un)[0] and _grant(c, uid, d, "auto"):
                    new.append(d)
                    un.add(d["id"])
                    todo.remove(d)
                    moved = True
            if not moved:
                break
        c.commit()
    except sqlite3.Error:
        log.warning("albumes secretos: no pude evaluar a %s", uid, exc_info=True)
        return []
    finally:
        c.close()
    if new and has_request_context():
        g._sec_hide = None  # lo escondido cambio: que este mismo pedido lo vuelva a calcular
        g._sec_new = (getattr(g, "_sec_new", None) or []) + [d["aid"] for d in new]
    return new


_LAST = {}
EVERY_WRITE_S, EVERY_ME_S = 1.0, 60.0


def _due(uid, every):
    now = time.time()
    if now - _LAST.get(uid, 0) < every:
        return False
    if len(_LAST) > 5000:
        _LAST.clear()
    _LAST[uid] = now
    return True


@app.before_request
def _sec_search():
    """Una frase buscada se anota y se evalua ANTES de contestar la busqueda: asi el album ya aparece en esa misma busqueda."""
    if request.method != "GET" or request.path != "/api/search":
        return None
    ph = {_norm(cd.get("text")) for d in _defs() for cd in d["conds"] if cd.get("type") == "phrase"}
    q = _norm(request.args.get("q"))
    if not ph or q not in ph:
        return None
    u = current_user()
    if u is None:
        return None
    c = _raw()
    try:
        c.execute("INSERT OR IGNORE INTO secret_flags(user_id,key,ts) VALUES(?,?,?)", (u["id"], "ph:" + q, time.time()))
        c.commit()
    except sqlite3.Error:
        log.debug("albumes secretos: no pude anotar la frase", exc_info=True)
    finally:
        c.close()
    check_user(u["id"])
    return None


@app.after_request
def _sec_after(resp):
    """Despues de cada pedido que escribe (y al abrir la app) se evaluan las reglas de la cuenta."""
    try:
        p = request.path
        if resp.status_code < 400 and p.startswith("/api/") and not p.startswith("/api/admin") and _defs():
            write = request.method in ("POST", "PUT", "PATCH", "DELETE")
            if write or (request.method == "GET" and p == "/api/me"):
                u = current_user()
                if u is not None and _due(u["id"], EVERY_WRITE_S if write else EVERY_ME_S):
                    check_user(u["id"])
        new = getattr(g, "_sec_new", None) if has_request_context() else None
        if new:
            resp.headers["X-Secret-Album"] = ",".join(str(i) for i in dict.fromkeys(new))
    except Exception:  # noqa: BLE001
        log.debug("albumes secretos: fallo el hook de despues del pedido", exc_info=True)
    return resp


# ----------------------------------------------------------------------------
# API de la cuenta
# ----------------------------------------------------------------------------
@app.get("/api/me/secret-albums")
def api_me_secret_albums():
    """Lo que la cuenta ya desbloqueo, cuantos hay en total y las pistas marcadas como publicas. De los que faltan no se dice nada mas."""
    u = current_user()
    if u is None:
        return _err("Entra con tu cuenta", 401)
    c = _raw()
    try:
        defs = _defs(c)
        un = {r["secret_id"]: r for r in c.execute("SELECT secret_id,ts,how FROM secret_unlocks WHERE user_id=?", (u["id"],))}
        found, hints = [], []
        for d in defs:
            if d["id"] in un:
                al = c.execute("SELECT a.id,a.name,a.year,r.id AS rid,r.name AS artist FROM albums a JOIN artists r ON r.id=a.artist_id WHERE a.id=?", (d["aid"],)).fetchone()
                if al:
                    found.append({"id": d["id"], "album_id": al["id"], "name": al["name"], "year": al["year"], "artist": al["artist"], "artist_id": al["rid"],
                                  "ts": un[d["id"]]["ts"], "how": un[d["id"]]["how"]})
            elif d["hint_public"] and d["hint"]:
                hints.append({"id": d["id"], "hint": d["hint"]})
        found.sort(key=lambda x: x["ts"] or 0)
        return _nostore(jsonify({"found": found, "total": len(defs), "hints": hints}))
    finally:
        c.close()


# ----------------------------------------------------------------------------
# API de admin (las cubre _gate: solo admins con 2FA)
# ----------------------------------------------------------------------------
def _aid(c, r):
    """Id actual del album de una fila de secret_albums (se resuelve por ruta: el id cambia si el album se borra y se vuelve a escanear)."""
    return c.execute("SELECT COALESCE((SELECT a.id FROM albums a WHERE a.path=? AND ?<>''), ?)", (r["album_path"] or "", r["album_path"] or "", r["album_id"])).fetchone()[0]


def _item(c, r, un_n=None):
    al = c.execute("SELECT a.id,a.name,a.path,r.name AS artist FROM albums a JOIN artists r ON r.id=a.artist_id WHERE a.id=?", (_aid(c, r),)).fetchone()
    conds = _load_conds(r["conds"])
    return {"id": r["id"], "album_id": al["id"] if al else r["album_id"], "album": al["name"] if al else "(el álbum ya no está en la biblioteca)",
            "artist": al["artist"] if al else "", "missing": al is None, "title": r["title"] or "", "mode": "any" if r["mode"] == "any" else "all",
            "conds": conds, "desc": [describe(x) for x in conds], "hint": r["hint"] or "", "hint_public": bool(r["hint_public"]), "msg": r["msg"] or "",
            "enabled": bool(r["enabled"]), "created": r["created"], "updated": r["updated"], "author": r["author"] or "",
            "unlocked": un_n if un_n is not None else c.execute("SELECT COUNT(*) FROM secret_unlocks WHERE secret_id=?", (r["id"],)).fetchone()[0]}


def _types_json():
    from .streaks import BADGES, _SECRETS
    return {"types": [{"type": t, "name": n, "help": h, "fields": [{"k": k, "label": lb, "kind": kd, "opt": bool(o)} for k, lb, kd, o in f]} for t, n, h, f in CATALOG],
            "secrets": sorted(_SECRETS), "badges": [b[0] for b in BADGES]}


@app.get("/api/admin/secret-albums")
def api_sa_list():
    c = _raw()
    try:
        out = {"items": [_item(c, r) for r in c.execute("SELECT * FROM secret_albums ORDER BY id")]}
        out.update(_types_json())
        return _nostore(jsonify(out))
    finally:
        c.close()


@app.post("/api/admin/secret-albums")
def api_sa_save():
    """Crea o cambia (por album_id) un album secreto."""
    me, d = current_user(), _json()
    c = _raw()
    try:
        alid = _int(d.get("album_id"), 0)
        al = c.execute("SELECT id,path FROM albums WHERE id=?", (alid,)).fetchone()
        if not al:
            return _err("Elegí un álbum de la biblioteca", 400)
        if al["path"].endswith("#singles"):
            return _err("«Sueltas» no es un álbum de verdad: elegí otro", 400)
        cur = c.execute("SELECT * FROM secret_albums WHERE album_id=?", (alid,)).fetchone()
        raw = d.get("conds")
        if not isinstance(raw, list) or len(raw) > 20:
            return _err("Las condiciones tienen que ser una lista de hasta 20", 400)
        try:
            conds = [_clean_cond(c, x, cur["id"] if cur else None) for x in raw]
        except ValueError as e:
            return _err(str(e), 400)
        mode = "any" if d.get("mode") == "any" else "all"
        title, hint, msg = (" ".join(str(d.get(k) or "").split())[:n] for k, n in (("title", 120), ("hint", 240), ("msg", 240)))
        now = time.time()
        if cur:
            c.execute("UPDATE secret_albums SET album_path=?,title=?,mode=?,conds=?,hint=?,hint_public=?,msg=?,enabled=?,updated=? WHERE id=?",
                      (al["path"], title, mode, json.dumps(conds, ensure_ascii=False), hint, 1 if d.get("hint_public") else 0, msg,
                       0 if d.get("enabled") is False else 1, now, cur["id"]))
            sid = cur["id"]
        else:
            sid = c.execute("INSERT INTO secret_albums(album_id,album_path,title,mode,conds,hint,hint_public,msg,enabled,created,updated,author) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (alid, al["path"], title, mode, json.dumps(conds, ensure_ascii=False), hint, 1 if d.get("hint_public") else 0, msg,
                             0 if d.get("enabled") is False else 1, now, now, me["id"])).lastrowid
        c.commit()
        _forget()
        log.info("albumes secretos: %s %s el álbum %d como secreto", me["id"], "cambió" if cur else "marcó", alid)
        return jsonify({"ok": True, "item": _item(c, c.execute("SELECT * FROM secret_albums WHERE id=?", (sid,)).fetchone())})
    finally:
        c.close()


def _one(c, sid):
    r = c.execute("SELECT * FROM secret_albums WHERE id=?", (sid,)).fetchone()
    if not r:
        abort(404)
    return r


@app.post("/api/admin/secret-albums/<int:sid>/enabled")
def api_sa_enabled(sid):
    """Desactivar = el album deja de ser secreto y lo ve todo el mundo (las cuentas que lo habian desbloqueado lo conservan si se reactiva)."""
    on = 1 if _json().get("on") else 0
    c = _raw()
    try:
        _one(c, sid)
        c.execute("UPDATE secret_albums SET enabled=?, updated=? WHERE id=?", (on, time.time(), sid))
        c.commit()
        _forget()
        return jsonify({"ok": True, "enabled": bool(on)})
    finally:
        c.close()


@app.post("/api/admin/secret-albums/<int:sid>/delete")
def api_sa_delete(sid):
    """Borra la regla: el album pasa a ser un album normal para todos."""
    c = _raw()
    try:
        _one(c, sid)
        c.execute("DELETE FROM secret_unlocks WHERE secret_id=?", (sid,))
        c.execute("DELETE FROM secret_albums WHERE id=?", (sid,))
        c.commit()
        _forget()
        return jsonify({"ok": True})
    finally:
        c.close()


def _find_user(c, s):
    s = str(s or "").strip().lstrip("@")
    return c.execute("SELECT id,name FROM users WHERE id=? COLLATE NOCASE OR name=? COLLATE NOCASE", (s, s)).fetchone() if s else None


@app.get("/api/admin/secret-albums/<int:sid>/users")
def api_sa_users(sid):
    c = _raw()
    try:
        _one(c, sid)
        rows = c.execute("SELECT u.id,u.name,s.ts,s.how FROM secret_unlocks s JOIN users u ON u.id=s.user_id WHERE s.secret_id=? ORDER BY s.ts DESC", (sid,)).fetchall()
        return _nostore(jsonify([{"id": r["id"], "name": r["name"], "ts": r["ts"], "how": r["how"]} for r in rows]))
    finally:
        c.close()


@app.post("/api/admin/secret-albums/<int:sid>/grant")
def api_sa_grant(sid):
    me, d = current_user(), _json()
    c = _raw()
    try:
        r = _one(c, sid)
        u = _find_user(c, d.get("user"))
        if not u:
            return _err("No existe esa cuenta", 404)
        new = _grant(c, u["id"], {"id": r["id"], "aid": _aid(c, r), "title": r["title"] or "", "msg": r["msg"] or ""}, "admin:" + me["id"])
        c.commit()
        return jsonify({"ok": True, "new": new, "user": u["name"]})
    finally:
        c.close()


@app.post("/api/admin/secret-albums/<int:sid>/revoke")
def api_sa_revoke(sid):
    """Le saca el album a una cuenta (o a todas con all=true) para poder probar de nuevo."""
    d = _json()
    c = _raw()
    try:
        _one(c, sid)
        if d.get("all"):
            n = c.execute("DELETE FROM secret_unlocks WHERE secret_id=?", (sid,)).rowcount
        else:
            u = _find_user(c, d.get("user"))
            if not u:
                return _err("No existe esa cuenta", 404)
            n = c.execute("DELETE FROM secret_unlocks WHERE secret_id=? AND user_id=?", (sid, u["id"])).rowcount
            c.execute("DELETE FROM secret_flags WHERE user_id=? AND key LIKE 'ph:%'", (u["id"],))  # que la frase buscada de antes no lo vuelva a abrir al instante
        c.commit()
        return jsonify({"ok": True, "n": n})
    finally:
        c.close()


@app.get("/api/admin/secret-albums/<int:sid>/progress")
def api_sa_progress(sid):
    """Como va una cuenta con cada condicion (para probar la regla sin adivinar)."""
    c = _raw()
    try:
        r = _one(c, sid)
        u = _find_user(c, request.args.get("user"))
        if not u:
            return _err("No existe esa cuenta", 404)
        un = {x[0] for x in c.execute("SELECT secret_id FROM secret_unlocks WHERE user_id=?", (u["id"],))}
        flags = {x[0] for x in c.execute("SELECT key FROM secret_flags WHERE user_id=?", (u["id"],))}
        d = {"id": r["id"], "mode": "any" if r["mode"] == "any" else "all", "conds": _load_conds(r["conds"])}
        ok, rows = _satisfied(c, u["id"], d, flags, un)
        c.commit()
        return _nostore(jsonify({"user": u["name"], "unlocked": r["id"] in un, "would": ok, "mode": d["mode"], "conds": rows}))
    finally:
        c.close()
