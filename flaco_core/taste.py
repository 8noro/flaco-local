"""Motor de gustos: aprende de cada usuario y arma "Para vos", mixes y radio.

Que mira (todo por cuenta, nada sale del servidor):
  - reproducciones (con cuanto del tema se escucho), me gusta, puntajes, temas en sus playlists,
  - SALTOS (temas que corto a los pocos segundos: cuentan en contra), "No me interesa" y artistas ocultos,
  - la hora del dia en que escucha a cada artista.
Como lo usa:
  - Perfil del usuario (afinidad por tema / artista / album / genero / decada, con olvido gradual), cacheado ~1 min.
  - Modelo global (cacheado ~10 min): que temas suenan juntos en las sesiones de escucha, me gusta y playlists de TODAS las cuentas
    (similitud tema-tema y artista-artista), vectores de gustos de cada cuenta y popularidad.
  - 9 fuentes de candidatos (seed, sound, artist, people, genre, explore, revive, fresh, pop). Cada cuenta tiene un "bandido" (Thompson sampling,
    tabla rec_arm): si lo que viene de una fuente se escucha, esa fuente pesa mas para ESA cuenta; si se salta, pesa menos.
  - Re-ranking con diversidad (tope por artista / album) y un poco de exploracion que baja a medida que la cuenta tiene historial.
  - Audio (2.5, audio_feat.py): la fuente `sound` busca temas que SUENAN parecido a lo que la cuenta quiere (huella sonora, sin necesitar que nadie
    los haya escuchado: sirve para temas nuevos y bibliotecas con poca gente), y la radio suma vecinos sonoros y ordena para que un tema lleve
    al siguiente por movimiento / intensidad. Si no hay numpy o todavia no se analizo nada, todo sigue como antes.
Trabaja siempre sobre la biblioteca PUBLICA (library.db): Admin Music no entra aca. Sin dependencias obligatorias (el audio usa numpy si esta).
"""
from __future__ import annotations

import math
import random
import re
import sqlite3
import threading
import time
from collections import defaultdict

from .config import DATA_DIR, log
from .queries import ALBUM_Q, TRACK_Q, album_json, track_json


# ---- parametros ---------------------------------------------------------------------------
HL_PLAY, HL_REC, HL_LIKE, HL_SKIP = 45 * 86400.0, 12 * 86400.0, 400 * 86400.0, 60 * 86400.0  # medias vidas
CAT_TTL, MODEL_TTL, PROF_TTL = 120.0, 600.0, 60.0
SESSION_GAP = 45 * 60  # mas de 45 min sin escuchar = sesion nueva
SRC = ("seed", "sound", "artist", "people", "genre", "explore", "revive", "fresh", "pop")
SRC_W = {"seed": 1.0, "sound": 0.85, "artist": 0.9, "people": 0.9, "genre": 0.5, "explore": 0.6, "revive": 0.7, "fresh": 0.5, "pop": 0.25}
SRC_LABEL = {"seed": "Parecidos a lo que escuchas", "sound": "Suenan parecido", "artist": "M\u00e1s de tus artistas", "people": "Gustos de otras cuentas",
             "genre": "Tus g\u00e9neros", "explore": "Artistas nuevos", "revive": "Joyas olvidadas", "fresh": "Reci\u00e9n agregado",
             "pop": "Lo m\u00e1s escuchado"}
_GSPLIT = re.compile(r"[;/,]")


def _pub():
    """Conexion a la biblioteca publica (sin las vistas de Admin Music que db() puede armar)."""
    c = sqlite3.connect(str(DATA_DIR / "library.db"), timeout=30)
    c.row_factory = sqlite3.Row
    return c


def _clip(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def pretty(g):
    return " ".join(w.capitalize() if len(w) > 2 else w for w in (g or "").split())


# ---- catalogo (en memoria) ------------------------------------------------------------------
class _T:
    __slots__ = ("id", "rel", "title", "album", "artist", "gen", "year", "dec", "dur", "added", "instr")


class Catalog:
    def __init__(self):
        self.ts = 0.0
        self.by_id, self.by_rel = {}, {}
        self.by_artist, self.by_album, self.by_gen = defaultdict(list), defaultdict(list), defaultdict(list)
        self.aname, self.agen = {}, {}


_CAT = {"c": None}
_CLOCK = threading.Lock()


def _genres(g):
    out = []
    for p in _GSPLIT.split(g or ""):
        p = p.strip().lower()
        if p and p not in out:
            out.append(p)
        if len(out) >= 3:
            break
    return tuple(out)


def _load_catalog():
    cat = Catalog()
    con = _pub()
    try:
        rows = con.execute("SELECT t.id,t.rel,t.title,t.album_id AS al,a.artist_id AS ar,t.genre,a.year,t.dur,a.added,t.instr,r.name AS arn "
                           "FROM tracks t JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id WHERE t.missing=0").fetchall()
    finally:
        con.close()
    gcount = defaultdict(lambda: defaultdict(int))
    for r in rows:
        t = _T()
        t.id, t.rel, t.title, t.album, t.artist = r["id"], r["rel"], r["title"] or "", r["al"], r["ar"]
        t.gen = _genres(r["genre"])
        m = re.match(r"\d{4}", r["year"] or "")
        t.year = int(m.group()) if m else 0
        t.dec = (t.year // 10) * 10 if t.year >= 1900 else 0
        t.dur, t.added, t.instr = float(r["dur"] or 0), float(r["added"] or 0), bool(r["instr"])
        cat.by_id[t.id], cat.by_rel[t.rel] = t, t.id
        cat.by_artist[t.artist].append(t.id)
        cat.by_album[t.album].append(t.id)
        cat.aname[t.artist] = r["arn"]
        for g in t.gen:
            cat.by_gen[g].append(t.id)
        if t.gen:
            gcount[t.artist][t.gen[0]] += 1
    for aid, gc in gcount.items():
        cat.agen[aid] = max(gc, key=gc.get)
    cat.ts = time.time()
    return cat


def get_catalog():
    c = _CAT["c"]
    if c is not None and time.time() - c.ts < CAT_TTL:
        return c
    with _CLOCK:
        c = _CAT["c"]
        if c is None or time.time() - c.ts >= CAT_TTL:
            try:
                c = _CAT["c"] = _load_catalog()
            except sqlite3.Error as e:
                log.warning("taste: no pude leer el catalogo (%s)", e)
                if c is None:
                    raise
    return c


# ---- modelo global (co-escucha de todas las cuentas) --------------------------------------------
class Model:
    def __init__(self):
        self.ts = 0.0
        self.nbr, self.nbr_d = {}, {}     # tid -> [(tid2, sim)] y tid -> {tid2: sim}
        self.anbr = {}                      # artista -> [(artista2, sim)]
        self.uvec, self.unorm = {}, {}      # cuenta -> {tid: peso}, norma
        self.pop = {}                       # tid -> 0..1
        self.toppop = []                    # tids por popularidad
        self.fp, self.built = None, 0.0     # huella de lo que lo armo y cuando (ver _fingerprint)


_DEC = (1.0, 0.75, 0.55, 0.4, 0.3)  # peso del par segun la distancia dentro de la sesion


def _q(sec, dur):
    """Calidad de una reproduccion segun cuanto del tema se escucho (sin dato: 0.75)."""
    if sec is None or not dur:
        return 0.75
    return _clip((sec / dur) / 0.8, 0.35, 1.0)


def _build_model(cat):
    now = time.time()
    con = _pub()
    try:
        plays = con.execute("SELECT user_id,rel,ts,sec FROM plays WHERE ts>? ORDER BY user_id,ts LIMIT 300000", (now - 365 * 86400,)).fetchall()
        likes = con.execute("SELECT user_id,rel,ts FROM likes ORDER BY user_id,ts LIMIT 200000").fetchall()
        pls = con.execute("SELECT p.user_id AS u, pt.playlist_id AS pid, pt.rel AS rel FROM playlist_tracks pt "
                          "JOIN playlists p ON p.id=pt.playlist_id ORDER BY pt.playlist_id, pt.pos LIMIT 200000").fetchall()
        views = {r["rel"]: r["n"] for r in con.execute("SELECT rel,n FROM views")}
    finally:
        con.close()
    co = defaultdict(float)

    def add(i, j, w):
        if i != j:
            co[(i, j) if i < j else (j, i)] += w

    uv = defaultdict(lambda: defaultdict(float))
    # sesiones de escucha: temas que suenan cerca uno del otro
    sess, last, cur_u, last_ts = [], None, None, 0.0

    def close_session():
        for k in range(len(sess)):
            for d in range(1, len(_DEC) + 1):
                if k - d < 0:
                    break
                a, b = sess[k], sess[k - d]
                add(a[0], b[0], _DEC[d - 1] * math.sqrt(a[1] * b[1]))
        del sess[:]

    for r in plays:
        tid = cat.by_rel.get(r["rel"])
        if tid is None:
            continue
        q = _q(r["sec"], cat.by_id[tid].dur)
        u = r["user_id"]
        if u != cur_u or r["ts"] - last_ts > SESSION_GAP:
            close_session()
            cur_u = u
        last_ts = r["ts"]
        uv[u][tid] += q * 0.5 ** ((now - r["ts"]) / (90 * 86400.0))
        if sess and sess[-1][0] == tid:
            continue
        sess.append((tid, q))
    close_session()
    # me gusta: los que se dieron seguidos van juntos; con pocos me gusta, todos con todos (poco peso)
    byu = defaultdict(list)
    for r in likes:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None:
            byu[r["user_id"]].append(tid)
            uv[r["user_id"]][tid] += 3.0
    for u, lst in byu.items():
        lst = lst[-1500:]
        for k in range(len(lst)):
            for d in range(1, 7):
                if k - d >= 0:
                    add(lst[k], lst[k - d], 0.9 / d)
        if len(lst) <= 120:
            for a in range(len(lst)):
                for b in range(a + 1, len(lst)):
                    add(lst[a], lst[b], 0.25)
    # playlists: lo que alguien junto a mano
    bypl = defaultdict(list)
    for r in pls:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None:
            bypl[r["pid"]].append(tid)
            uv[r["u"]][tid] += 1.2
    for lst in bypl.values():
        lst = lst[:200]
        for k in range(len(lst)):
            for d in range(1, 5):
                if k - d >= 0:
                    add(lst[k], lst[k - d], 0.8 / (1 + 0.25 * d))
        if len(lst) <= 60:
            for a in range(len(lst)):
                for b in range(a + 1, len(lst)):
                    add(lst[a], lst[b], 0.2)
    m = Model()
    # similitud tema-tema: coseno sobre la co-ocurrencia, con encogimiento para pares con poca evidencia
    deg = defaultdict(float)
    for (i, j), w in co.items():
        deg[i] += w
        deg[j] += w
    rows = defaultdict(list)
    for (i, j), w in co.items():
        s = w / math.sqrt(deg[i] * deg[j]) * (w / (w + 0.8))
        rows[i].append((j, s))
        rows[j].append((i, s))
    for i, lst in rows.items():
        lst.sort(key=lambda x: -x[1])
        del lst[50:]
        m.nbr[i] = lst
        m.nbr_d[i] = dict(lst)
    # similitud artista-artista (los que se escuchan en las mismas sesiones)
    aco, adeg = defaultdict(float), defaultdict(float)
    for (i, j), w in co.items():
        a, b = cat.by_id[i].artist, cat.by_id[j].artist
        if a != b:
            aco[(a, b) if a < b else (b, a)] += w
            adeg[a] += w
            adeg[b] += w
    arows = defaultdict(list)
    for (a, b), w in aco.items():
        s = w / math.sqrt(adeg[a] * adeg[b]) * (w / (w + 1.5))
        arows[a].append((b, s))
        arows[b].append((a, s))
    for a, lst in arows.items():
        lst.sort(key=lambda x: -x[1])
        m.anbr[a] = lst[:30]
    # vectores por cuenta y popularidad
    nu = defaultdict(int)
    for u, vec in uv.items():
        top = sorted(vec.items(), key=lambda x: -x[1])[:800]
        v = {t: min(4.0, w) for t, w in top}
        m.uvec[u] = v
        m.unorm[u] = math.sqrt(sum(w * w for w in v.values())) or 1.0
        for t, w in v.items():
            if w >= 0.5:
                nu[t] += 1
    raw = {}
    for tid, t in cat.by_id.items():
        raw[tid] = math.log1p(nu.get(tid, 0)) + 0.35 * math.log1p(views.get(t.rel, 0))
    mx = max(raw.values() or [1.0]) or 1.0
    m.pop = {t: v / mx for t, v in raw.items()}
    m.toppop = sorted(m.pop, key=m.pop.get, reverse=True)[:600]
    m.ts = time.time()
    return m


_MODEL = {"m": None, "busy": False}
_MLOCK = threading.Lock()
MODEL_MAX_AGE = 86400.0  # aunque no haya cambios, se rearma al menos una vez por dia (las reproducciones viejas van saliendo de la ventana)


def _fingerprint(cat):
    """Huella barata de lo que alimenta al modelo: si no cambio, rearmarlo daria exactamente lo mismo (ahorra CPU en bibliotecas grandes)."""
    con = _pub()
    try:
        a = con.execute("SELECT COUNT(*),COALESCE(MAX(ts),0) FROM plays WHERE ts>?", (time.time() - 365 * 86400,)).fetchone()
        return (a[0], a[1], con.execute("SELECT COUNT(*) FROM likes").fetchone()[0], con.execute("SELECT COUNT(*) FROM playlist_tracks").fetchone()[0],
                con.execute("SELECT COALESCE(SUM(n),0) FROM views").fetchone()[0], len(cat.by_id))
    finally:
        con.close()


def _make_model(prev=None):
    """Arma el modelo, o devuelve None si no cambio nada desde que se armo `prev`."""
    cat = get_catalog()
    try:
        fp = _fingerprint(cat)
    except sqlite3.Error:
        fp = None
    if prev is not None and fp is not None and getattr(prev, "fp", None) == fp and time.time() - getattr(prev, "built", 0.0) < MODEL_MAX_AGE:
        return None
    m = _build_model(cat)
    m.fp, m.built = fp, time.time()
    return m


def _rebuild():
    try:
        m0 = _MODEL["m"]
        m = _make_model(m0)
        if m is None:
            m0.ts = time.time()  # nada nuevo: el modelo sigue valiendo otros MODEL_TTL
        else:
            _MODEL["m"] = m
    except Exception as e:  # noqa: BLE001 - el motor nunca debe tumbar al servidor
        log.warning("taste: no pude armar el modelo (%s)", e)
    finally:
        _MODEL["busy"] = False


def get_model():
    m = _MODEL["m"]
    now = time.time()
    if m is not None and now - m.ts < MODEL_TTL:
        return m
    if m is not None:  # viejo pero usable: se sigue con el y se rearma de fondo
        with _MLOCK:
            go = not _MODEL["busy"]
            _MODEL["busy"] = True
        if go:
            threading.Thread(target=_rebuild, daemon=True).start()
        return m
    with _MLOCK:  # primera vez: se arma ahora (una sola vez)
        if _MODEL["m"] is None:
            _MODEL["m"] = _make_model()
    return _MODEL["m"]


def model_dirty():
    """Para que el proximo pedido rearme el modelo (tras un escaneo grande, por ejemplo)."""
    if _MODEL["m"] is not None:
        _MODEL["m"].ts = 0.0
        _MODEL["m"].fp = None  # fuerza el rearmado aunque la huella no lo note (el catalogo puede estar cacheado)


# ---- perfil de un usuario ----------------------------------------------------------------------
class Profile:
    pass


_PROF = {}
_PLOCK = threading.Lock()


def invalidate(uid):
    with _PLOCK:
        _PROF.pop(uid, None)


def _skip_w(sec):
    sec = sec or 0.0
    return 1.0 if sec < 4 else (0.85 if sec < 10 else (0.6 if sec < 20 else 0.4))


def _bucket(ts):
    return time.localtime(ts).tm_hour // 6  # 0 madrugada, 1 manana, 2 tarde, 3 noche


def _build_profile(uid, cat):
    now = time.time()
    con = _pub()
    try:
        plays = con.execute("SELECT rel,ts,sec FROM plays WHERE user_id=? AND ts>? ORDER BY ts DESC LIMIT 30000", (uid, now - 400 * 86400)).fetchall()
        likes = con.execute("SELECT rel,ts FROM likes WHERE user_id=?", (uid,)).fetchall()
        skips = con.execute("SELECT rel,ts,sec FROM rec_sig WHERE user_id=? AND kind='skip' AND ts>?", (uid, now - 240 * 86400)).fetchall()
        pl = con.execute("SELECT DISTINCT pt.rel FROM playlist_tracks pt JOIN playlists p ON p.id=pt.playlist_id WHERE p.user_id=?", (uid,)).fetchall()
        hides = con.execute("SELECT kind,key FROM rec_hide WHERE user_id=?", (uid,)).fetchall()
        try:
            stars = con.execute("SELECT rel,stars FROM ratings WHERE user_id=?", (uid,)).fetchall()
        except sqlite3.Error:
            stars = []
    finally:
        con.close()
    P = Profile()
    P.uid, P.ts = uid, now
    psum, rsum, lastp, pcnt = defaultdict(float), defaultdict(float), {}, defaultdict(int)
    hour, art_b, tid_b = [0] * 4, defaultdict(lambda: [0] * 4), defaultdict(lambda: [0.0] * 4)
    for r in plays:
        tid = cat.by_rel.get(r["rel"])
        if tid is None:
            continue
        t = cat.by_id[tid]
        age = now - r["ts"]
        q = _q(r["sec"], t.dur)
        psum[tid] += q * 0.5 ** (age / HL_PLAY)
        rsum[tid] += q * 0.5 ** (age / HL_REC)
        pcnt[tid] += 1
        if tid not in lastp or r["ts"] > lastp[tid]:
            lastp[tid] = r["ts"]
        if age < 180 * 86400:
            b = _bucket(r["ts"])
            hour[b] += 1
            art_b[t.artist][b] += 1
            tid_b[tid][b] += q  # para la energia por franja (se cruza con audio_feat mas tarde: ver _energy)
    aff = defaultdict(float)
    P.liked = set()
    for tid, x in psum.items():
        aff[tid] += 2.0 * (1 - math.exp(-x / 2.0))
    for r in likes:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None:
            P.liked.add(tid)
            aff[tid] += 1.2 + 1.8 * 0.5 ** ((now - (r["ts"] or now)) / HL_LIKE)
    for r in stars:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None and r["stars"]:
            aff[tid] += (float(r["stars"]) - 3.0) * 1.2
    for r in pl:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None:
            aff[tid] += 1.2
    sk, P.n_skips = defaultdict(float), 0
    for r in skips:
        tid = cat.by_rel.get(r["rel"])
        if tid is not None:
            sk[tid] += _skip_w(r["sec"]) * 0.5 ** ((now - r["ts"]) / HL_SKIP)
            P.n_skips += 1
    for tid, x in sk.items():
        aff[tid] -= min(3.0, x)
    P.hid_t, P.hid_a = set(), set()
    for r in hides:
        if r["kind"] == "track":
            tid = cat.by_rel.get(r["key"])
            if tid is not None:
                P.hid_t.add(tid)
                aff[tid] = -6.0
        elif r["kind"] == "artist":
            try:
                P.hid_a.add(int(r["key"]))
            except ValueError:
                pass
    P.aff, P.last, P.pcnt = dict(aff), lastp, dict(pcnt)
    P.n_events = len(plays) + len(likes) + P.n_skips
    # artistas / albumes / generos / decadas: "masa" positiva y negativa, con tanh (artistas) o relativo al mejor (generos)
    am, an, lm, ln = defaultdict(float), defaultdict(float), defaultdict(float), defaultdict(float)
    gm, gn, dm, dn = defaultdict(float), defaultdict(float), defaultdict(float), defaultdict(float)
    for tid, a in P.aff.items():
        t = cat.by_id.get(tid)
        if t is None:
            continue
        pos, neg = max(a, 0.0), max(-a, 0.0)
        am[t.artist] += pos
        an[t.artist] += neg
        lm[t.album] += pos
        ln[t.album] += neg
        for k, g in enumerate(t.gen):
            gm[g] += pos * (1.0 if k == 0 else 0.5)
            gn[g] += neg * (1.0 if k == 0 else 0.5)
        if t.dec:
            dm[t.dec] += pos
            dn[t.dec] += neg
    P.art_mass = dict(am)
    P.art = {a: math.tanh((am[a] - 1.3 * an.get(a, 0.0)) / 6.0) for a in set(am) | set(an)}
    P.alb = {a: math.tanh((lm[a] - 1.3 * ln.get(a, 0.0)) / 4.0) for a in set(lm) | set(ln)}

    def rel(m_, n_):
        mx = max(m_.values() or [0.0]) or 1.0
        return {k: _clip((m_.get(k, 0.0) - 0.8 * n_.get(k, 0.0)) / mx, -1.0, 1.0) for k in set(m_) | set(n_)}
    P.gen, P.dec = rel(gm, gn), rel(dm, dn)
    # anclas: lo que mas quiere (largo plazo) + lo que escucho estos dias (humor del momento)
    anchors = {}
    for tid, a in sorted(P.aff.items(), key=lambda x: -x[1])[:40]:
        if a >= 1.0:
            anchors[tid] = 0.55 * min(a, 4.0) / 4.0
    for tid, x in sorted(rsum.items(), key=lambda x: -x[1])[:15]:
        if P.aff.get(tid, 0) > 0:
            anchors[tid] = anchors.get(tid, 0.0) + 0.9 * min(x, 2.0) / 2.0
    P.anchors = anchors
    P.hour, P.art_b, P.tid_b = hour, dict(art_b), dict(tid_b)
    P.en_cache = None
    P.vec = {t: min(4.0, a) for t, a in P.aff.items() if a > 1.0}
    P.vnorm = math.sqrt(sum(w * w for w in P.vec.values())) or 1.0
    return P


def get_profile(uid, cat=None):
    with _PLOCK:
        p = _PROF.get(uid)
    if p is not None and time.time() - p.ts < PROF_TTL:
        return p
    p = _build_profile(uid, cat or get_catalog())
    with _PLOCK:
        _PROF[uid] = p
        if len(_PROF) > 400:  # tope: se tira lo mas viejo
            for k in sorted(_PROF, key=lambda k: _PROF[k].ts)[:100]:
                _PROF.pop(k, None)
    return p


def _lift(P, t, b):
    """Cuanto encaja el artista del tema con la franja horaria b para esta cuenta (0.75 a 1.35). Con pocas reproducciones se encoge hacia 1
    (si no, el azar de 20 plays parece un habito)."""
    c = P.art_b.get(t.artist)
    if not c or sum(c) < 6 or sum(P.hour) < 30:
        return 1.0
    base = (P.hour[b] + 1.0) / (sum(P.hour) + 4.0)
    mine = (c[b] + 10.0 * base) / (sum(c) + 10.0)
    return _clip(mine / base, 0.75, 1.35)


# ---- energia por franja horaria (audio: move / inten) ---------------------------------------------------------
EN_K = 14.0          # reproducciones "virtuales" del promedio de la cuenta que se mezclan con cada franja (encogimiento, como _lift)
EN_MIN = 30.0        # con menos reproducciones con audio analizado en total, no hay patron que valga
EN_BMIN = 6.0        # una franja con menos que esto (pesadas por calidad) no se toca: queda en el promedio de la cuenta
EN_W = (("move", 1.0), ("inten", 0.7))
EN_WORDS = {("move", -1): "m\u00e1s calmado", ("move", 1): "con m\u00e1s ritmo", ("inten", -1): "m\u00e1s suave", ("inten", 1): "m\u00e1s intenso"}


def _energy(P, cat, ix):
    """Energia tipica de lo que la cuenta escucha, por franja: {'g': (move, inten) promedio de la cuenta, 'sd': (..), 'd': [(dmove, dinten)] x 4, 'n': [n] x 4}
    o None si no alcanza (sin audio / pocas reproducciones analizadas). d = cuanto se aparta esa franja del promedio de la cuenta, ya encogido hacia 0
    cuando hay pocas reproducciones (si no, el azar de 20 plays parece un habito). Se cachea en el perfil mientras no cambie el indice."""
    if ix is None:
        return None
    hit = P.en_cache
    if hit is not None and hit[0] is ix:
        return hit[1]
    res = None
    cols = []
    for arr in (ix.move, ix.inten):
        sw, sx, sxx = [0.0] * 4, [0.0] * 4, [0.0] * 4
        for tid, ws in P.tid_b.items():
            t = cat.by_id.get(tid)
            r = ix.row.get(t.rel) if t is not None else None
            if r is None:
                continue
            x = float(arr[r])
            if x != x:  # nan
                continue
            for b in range(4):
                if ws[b] > 0:
                    sw[b] += ws[b]
                    sx[b] += ws[b] * x
                    sxx[b] += ws[b] * x * x
        cols.append((sw, sx, sxx))
    n = [cols[0][0][b] for b in range(4)]
    tot = sum(n)
    if tot >= EN_MIN:
        g, sd, d = [], [], []
        for sw, sx, sxx in cols:
            W = sum(sw)
            mu = sum(sx) / W if W > 0 else 50.0
            var = max(0.0, sum(sxx) / W - mu * mu) if W > 0 else 0.0
            g.append(mu)
            sd.append(_clip(math.sqrt(var), 15.0, 35.0))  # piso: una cuenta que escucha todo igual no vuelve loco al filtro
            d.append([(sx[b] / sw[b] - mu) * sw[b] / (sw[b] + EN_K) if sw[b] >= EN_BMIN else 0.0 for b in range(4)])
        res = {"g": tuple(g), "sd": tuple(sd), "d": [(d[0][b], d[1][b]) for b in range(4)], "n": n}
    P.en_cache = (ix, res)
    return res


def _elift(EN, ix, cat, t, b):
    """Cuanto encaja la energia del tema con lo que la cuenta suele escuchar en la franja b (0.75 a 1.3) y por que: (factor, 'move'|'inten'|None, +-1).
    Mide hacia que lado se aparta la franja del promedio de la cuenta (d) y premia / castiga al tema segun de que lado cae (x - promedio):
    un tema justo en el promedio de la cuenta no cambia nada, asi que no repite lo que ya hace el humor del momento (anclas) en _sound_source."""
    if EN is None:
        return 1.0, None, 0
    r = ix.row.get(t.rel)
    if r is None:
        return 1.0, None, 0
    tot, best, why = 0.0, 0.0, (None, 0)
    for k, (name, w) in enumerate(EN_W):
        x = float(ix.move[r] if k == 0 else ix.inten[r])
        if x != x:
            continue
        d = EN["d"][b][k]
        c = 0.6 * w * d * (x - EN["g"][k]) / (EN["sd"][k] ** 2)
        tot += c
        if c > best:
            best, why = c, (name, 1 if d > 0 else -1)
    f = _clip(math.exp(tot), 0.75, 1.3)
    return (f, why[0], why[1]) if f >= 1.12 and why[0] else (f, None, 0)


# ---- retroalimentacion: saltos, "no me interesa", bandido por fuente --------------------------------
def _arm_get(con, uid):
    return {r["src"]: (r["a"], r["b"]) for r in con.execute("SELECT src,a,b FROM rec_arm WHERE user_id=?", (uid,))}


def _arm_update(con, uid, src, good=0.0, bad=0.0):
    if src not in SRC:
        return
    now, a0 = time.time(), 1.5
    row = con.execute("SELECT a,b,ts FROM rec_arm WHERE user_id=? AND src=?", (uid, src)).fetchone()
    if row:
        f = 0.5 ** ((now - (row["ts"] or now)) / (60 * 86400.0))  # lo viejo se va olvidando
        a, b = a0 + (row["a"] - a0) * f, a0 + (row["b"] - a0) * f
    else:
        a = b = a0
    con.execute("INSERT OR REPLACE INTO rec_arm(user_id,src,a,b,ts) VALUES(?,?,?,?,?)", (uid, src, a + good, b + bad, now))


def log_impressions(con, uid, items):
    """items = [(rel, src)] de lo que se le mostro en 'Para vos': despues se mira si lo escucho o lo salto."""
    now = time.time()
    con.executemany("INSERT OR REPLACE INTO rec_log(user_id,rel,src,ts,done) VALUES(?,?,?,?,0)", [(uid, rel, s, now) for rel, s in items])
    if random.random() < 0.03:
        con.execute("DELETE FROM rec_log WHERE ts<?", (now - 5 * 86400,))
        con.execute("DELETE FROM rec_sig WHERE ts<?", (now - 400 * 86400,))


def on_play(uid, rel):
    """Una reproduccion contada: si venia de una recomendacion, esa fuente acierta."""
    con = _pub()
    try:
        r = con.execute("SELECT src FROM rec_log WHERE user_id=? AND rel=? AND done=0 AND ts>?", (uid, rel, time.time() - 86400)).fetchone()
        if r:
            _arm_update(con, uid, r["src"], good=1.0)
            con.execute("UPDATE rec_log SET done=1 WHERE user_id=? AND rel=?", (uid, rel))
        con.commit()
    finally:
        con.close()
    invalidate(uid)


def on_like(uid, rel, on):
    if not on:
        invalidate(uid)
        return
    con = _pub()
    try:
        r = con.execute("SELECT src,done FROM rec_log WHERE user_id=? AND rel=? AND done<2 AND ts>?", (uid, rel, time.time() - 3 * 86400)).fetchone()
        if r:
            _arm_update(con, uid, r["src"], good=1.5)
            con.execute("UPDATE rec_log SET done=2 WHERE user_id=? AND rel=?", (uid, rel))
        con.commit()
    finally:
        con.close()
    invalidate(uid)


def on_skip(uid, tid, sec):
    """Salto: el tema se dejo antes de contar como reproduccion. Devuelve True si se registro."""
    cat = get_catalog()
    t = cat.by_id.get(tid)
    if t is None:
        return False
    try:
        sec = float(sec)
    except (TypeError, ValueError):
        return False
    if sec < 1.0 or sec > 240 or (t.dur and sec >= 0.6 * t.dur):  # toque sin querer / no es un salto
        return False
    now = time.time()
    con = _pub()
    try:
        con.execute("INSERT INTO rec_sig(user_id,rel,ts,sec,kind) VALUES(?,?,?,?,'skip')", (uid, t.rel, now, sec))
        r = con.execute("SELECT src FROM rec_log WHERE user_id=? AND rel=? AND done=0 AND ts>?", (uid, t.rel, now - 86400)).fetchone()
        if r:
            _arm_update(con, uid, r["src"], bad=_skip_w(sec))
            con.execute("UPDATE rec_log SET done=1 WHERE user_id=? AND rel=?", (uid, t.rel))
        con.commit()
    finally:
        con.close()
    invalidate(uid)
    return True


def set_hidden(uid, kind, key, on):
    """kind 'track' (key = id del tema) o 'artist' (key = id del artista)."""
    cat = get_catalog()
    if kind == "track":
        t = cat.by_id.get(key)
        k = t.rel if t else None
    else:
        k = str(key) if key in cat.by_artist else None
    if k is None:
        return False
    con = _pub()
    try:
        if on:
            con.execute("INSERT OR REPLACE INTO rec_hide(user_id,kind,key,ts) VALUES(?,?,?,?)", (uid, kind, k, time.time()))
            if kind == "track":  # ocultar algo que le recomendamos = esa fuente fallo
                r = con.execute("SELECT src FROM rec_log WHERE user_id=? AND rel=? AND ts>?", (uid, k, time.time() - 3 * 86400)).fetchone()
                if r:
                    _arm_update(con, uid, r["src"], bad=2.0)
        else:
            con.execute("DELETE FROM rec_hide WHERE user_id=? AND kind=? AND key=?", (uid, kind, k))
        con.commit()
    finally:
        con.close()
    invalidate(uid)
    _MIX.pop(uid, None)
    return True


def reset_learning(uid):
    """Borra lo aprendido de los saltos, lo ocultado y lo que pesa cada fuente. El historial y los me gusta no se tocan."""
    con = _pub()
    try:
        for tb in ("rec_sig", "rec_log", "rec_arm", "rec_hide"):
            con.execute("DELETE FROM %s WHERE user_id=?" % tb, (uid,))
        con.commit()
    finally:
        con.close()
    invalidate(uid)
    _MIX.pop(uid, None)


def _rng(uid, salt=""):
    """Al azar pero estable ~4 horas: 'Para vos' no se baraja cada vez que se vuelve al inicio (cambia cuando aprende algo nuevo)."""
    return random.Random("%s|%s|%d" % (uid, salt, int(time.time() // (4 * 3600))))


def _arm_mult(con, uid, rng):
    arms = _arm_get(con, uid)
    return {s: 0.55 + 0.9 * rng.betavariate(*arms.get(s, (1.5, 1.5))) for s in SRC}


# ---- audio: huella sonora (audio_feat.py) ---------------------------------------------------------------
def _aix():
    """Indice de similitud sonora o None (sin numpy / sin analizar todavia). Import diferido: audio_feat se carga despues de este modulo."""
    try:
        from . import audio_feat
        return audio_feat.sound_index()
    except Exception:  # noqa: BLE001 - el motor tiene que andar igual sin audio
        return None


def _sound_source(P, cat, ix, shift=(0.0, 0.0)):
    """Temas que suenan parecido a lo que la cuenta quiere: {tid: (valor 0..1, motivo)}.
    (a) el 'sonido' de sus anclas (lo que mas quiere + lo de estos dias), con lo que saltea restando;
    (b) los vecinos sonoros de sus anclas mas fuertes (motivo: «Suena como X»).
    El valor se mide contra como se reparte la similitud en TODA la biblioteca (z-score), y se afina con el humor: si lo que escucha ahora
    es movido / intenso, lo calmado baja un poco (y al reves).
    shift = (dmove, dinten) de la franja horaria actual respecto del promedio de la cuenta (ver _energy): corre el centro de ese humor, asi la hora
    se suma UNA vez (rank_discover no le aplica el _elift a lo que viene de aca)."""
    import numpy as np
    rows = [(ix.row[cat.by_id[t].rel], w, t) for t, w in P.anchors.items() if t in cat.by_id and cat.by_id[t].rel in ix.row]
    if not rows:
        return {}
    q = np.zeros(ix.E.shape[1], dtype=np.float32)
    for r, w, _ in rows:
        q += w * ix.E[r]
    for t, a in sorted(((t, a) for t, a in P.aff.items() if a < -0.8), key=lambda x: x[1])[:30]:  # lo que salteo: se aleja de eso
        r = ix.row.get(cat.by_id[t].rel) if t in cat.by_id else None
        if r is not None:
            q -= 0.35 * min(-a, 3.0) / 3.0 * ix.E[r]
    nq = float(np.linalg.norm(q))
    if nq < 1e-6:
        return {}
    sc = ix.scaled(ix.E @ (q / nq), lo=70.0, hi=99.5)
    out = {}
    for j in np.argsort(-sc)[:250]:
        v = float(sc[j])
        if v < 0.05:
            break
        tid = cat.by_rel.get(ix.rels[j])
        if tid is not None and P.aff.get(tid, 0.0) <= 1.2:
            out[tid] = (v, "Suena a lo que escuchas")
    for r, w, a in sorted(rows, key=lambda x: -x[1])[:10]:  # vecinos de las anclas mas fuertes
        s2 = ix.scaled(ix.E @ ix.E[r], lo=90.0, hi=99.8)
        s2[r] = 0.0
        for j in np.argsort(-s2)[:12]:
            v = float(s2[j]) * min(1.0, 0.4 + 0.6 * w)
            if v < 0.05:
                break
            tid = cat.by_rel.get(ix.rels[j])
            if tid is not None and P.aff.get(tid, 0.0) <= 1.2 and v > out.get(tid, (0.0,))[0]:
                out[tid] = (v, "Suena como \u00ab%s\u00bb" % cat.by_id[a].title)
    # humor: movimiento / intensidad de lo que quiere (ponderado por las anclas) -> descuento suave para lo que esta lejos
    wsum = sum(w for r, w, _ in rows)
    adj = []
    for k, arr in enumerate((ix.move, ix.inten)):
        vals = np.array([arr[r] for r, _, _ in rows], dtype=np.float64)
        ws = np.array([w for _, w, _ in rows], dtype=np.float64)
        ok = ~np.isnan(vals)
        if ok.sum() < 3 or wsum <= 0:
            adj.append(None)
            continue
        mu = float((vals[ok] * ws[ok]).sum() / ws[ok].sum()) + shift[k]
        sd = max(15.0, float(np.sqrt(((vals[ok] - (mu - shift[k])) ** 2 * ws[ok]).sum() / ws[ok].sum())))
        adj.append((arr, mu, sd))
    if any(adj):
        for tid in list(out):
            r = ix.row.get(cat.by_id[tid].rel)
            f = 1.0
            for a in adj:
                if a is not None and r is not None and not np.isnan(a[0][r]):
                    f *= 0.8 + 0.2 * math.exp(-0.5 * ((float(a[0][r]) - a[1]) / a[2]) ** 2)
            v, why = out[tid]
            out[tid] = (v * f, why)
    return out


def _flow(ix, cat, a, b):
    """Que tan bien lleva el tema `a` al `b` (0.7 a 1): sin saltos bruscos de movimiento / intensidad. 1 si falta el dato."""
    ra, rb = ix.row.get(cat.by_id[a].rel), ix.row.get(cat.by_id[b].rel)
    if ra is None or rb is None:
        return 1.0
    d = 0.0
    for arr, k in ((ix.move, 1.0), (ix.inten, 0.5)):
        x, y = float(arr[ra]), float(arr[rb])
        if x == x and y == y:  # no es nan
            d += k * abs(x - y) / 100.0
    return 1.0 - 0.3 * min(1.0, d * 2.5)


# ---- fuentes de candidatos --------------------------------------------------------------------------------
def _squash(x, k):
    return x / (x + k) if x > 0 else 0.0


def _sources(P, G, cat, now, rng, uid, shift=(0.0, 0.0)):
    out = {}
    pop = G.pop
    top_art = sorted((a for a, v in P.art.items() if v > 0.25 and a in cat.by_artist and a not in P.hid_a), key=lambda a: -P.art[a])
    # seed: parecidos (por co-escucha) a lo que mas quiere y a lo que escucho estos dias
    raw, why = defaultdict(float), {}
    for tid, w in P.anchors.items():
        for j, s in G.nbr.get(tid, ())[:40]:
            v = w * s
            raw[j] += v
            if v > why.get(j, (0, 0))[0]:
                why[j] = (v, tid)
    out["seed"] = {j: (_squash(x, 0.6), "Parecida a \u00ab%s\u00bb" % cat.by_id[why[j][1]].title) for j, x in raw.items()
                   if j in cat.by_id and P.aff.get(j, 0.0) <= 1.2}
    # sound: lo que SUENA parecido a lo que quiere (huella de audio): llega a temas que nadie escucho todavia
    ix = _aix()
    out["sound"] = _sound_source(P, cat, ix, shift) if ix is not None else {}
    # artist: lo mejor de los artistas que ama y todavia no conoce / no quiere de memoria
    c = {}
    for aid in top_art[:14]:
        tids = sorted(cat.by_artist[aid], key=lambda t: -pop.get(t, 0))
        for rank, tid in enumerate(tids[:40]):
            if P.aff.get(tid, 0) > 1.2:
                continue
            prior = 0.55 + 0.45 * (1 - rank / max(1, len(tids)))
            c[tid] = (min(1.0, P.art[aid] * prior + 0.15 * max(0.0, P.alb.get(cat.by_id[tid].album, 0.0))), "M\u00e1s de %s" % cat.aname[aid])
    out["artist"] = c
    # people: cuentas con gustos parecidos (coseno sobre sus vectores)
    c, near = {}, []
    for u2, vec in G.uvec.items():
        if u2 == uid:
            continue
        a, b = (P.vec, vec) if len(P.vec) <= len(vec) else (vec, P.vec)
        dot = sum(w * b[t] for t, w in a.items() if t in b)
        if dot > 0:
            cos = dot / (P.vnorm * G.unorm[u2])
            if cos >= 0.03:
                near.append((cos, u2))
    near.sort(reverse=True)
    raw = defaultdict(float)
    for cos, u2 in near[:15]:
        for t, w in G.uvec[u2].items():
            if t not in P.vec and t in cat.by_id:
                raw[t] += cos * min(w, 3.0) / 3.0
    out["people"] = {t: (_squash(x, 0.35), "Le gusta a gente con gustos parecidos") for t, x in raw.items()}
    # genre: tu genero y tu epoca, en artistas que todavia no escuchaste mucho
    c = {}
    for g in [g for g, v in sorted(P.gen.items(), key=lambda x: -x[1]) if v > 0.2][:4]:
        ids = cat.by_gen.get(g, [])
        for tid in (rng.sample(ids, 800) if len(ids) > 800 else ids):
            t = cat.by_id[tid]
            if P.art.get(t.artist, 0) > 0.35 or P.art.get(t.artist, 0) < -0.2 or t.artist in P.hid_a:
                continue
            gs = max([P.gen.get(x, 0.0) for x in t.gen] + [0.0])
            s = (0.6 * gs + 0.4 * max(0.0, P.dec.get(t.dec, 0.0))) * (0.55 + 0.45 * pop.get(tid, 0))
            if s > c.get(tid, (0,))[0]:
                c[tid] = (s, "En tu onda: %s" % pretty(g))
    out["genre"] = c
    # explore: artistas que escuchan los fans de tus artistas y vos todavia no
    ra, wa = defaultdict(float), {}
    for aid in top_art[:12]:
        for b, s in G.anbr.get(aid, ()):
            if -0.2 < P.art.get(b, 0) < 0.15 and b not in P.hid_a and b in cat.by_artist:
                v = P.art[aid] * s
                ra[b] += v
                if v > wa.get(b, (0, 0))[0]:
                    wa[b] = (v, aid)
    c = {}
    for b in sorted(ra, key=ra.get, reverse=True)[:25]:
        if _squash(ra[b], 0.4) < 0.12:  # parecido de verdad, no una coincidencia suelta
            break
        for tid in sorted(cat.by_artist[b], key=lambda t: -pop.get(t, 0))[:3]:
            c[tid] = (_squash(ra[b], 0.4) * (0.6 + 0.4 * pop.get(tid, 0)), "Para descubrir: como %s" % cat.aname[wa[b][1]])
    if len(c) < 12:  # sin grafo todavia (poca gente): artistas sin tocar de tus generos
        for g in [g for g, v in sorted(P.gen.items(), key=lambda x: -x[1]) if v > 0.2][:3]:
            for tid in rng.sample(cat.by_gen.get(g, []), min(60, len(cat.by_gen.get(g, [])))):
                t = cat.by_id[tid]
                if P.art.get(t.artist) is None and t.artist not in P.hid_a and tid not in c:  # artista sin tocar
                    c[tid] = (0.3 * (0.5 + 0.5 * pop.get(tid, 0)), "Para descubrir: %s" % pretty(g))
    out["explore"] = c
    # revive: lo que quiso mucho y hace rato no suena
    c = {}
    for tid, a in P.aff.items():
        if a >= 1.5 and tid in cat.by_id:
            gap = (now - P.last[tid]) if tid in P.last else (60 * 86400.0 if tid in P.liked else 0.0)
            if gap > 40 * 86400:
                c[tid] = (min(1.0, a / 3.5) * min(1.0, gap / (150 * 86400.0)), "Hace tiempo que no suena")
    out["revive"] = c
    # fresh: lo que entro hace poco y encaja
    c = {}
    for tid, t in cat.by_id.items():
        if t.added and now - t.added < 30 * 86400 and P.aff.get(tid, 0) < 0.8 and t.artist not in P.hid_a:
            m = max(P.art.get(t.artist, 0.0), 0.5 * max([P.gen.get(x, 0.0) for x in t.gen] + [0.0]), 0.15)
            c[tid] = (m * 0.5 ** ((now - t.added) / 86400.0 / 12.0), "Nueva en la biblioteca")
    out["fresh"] = c
    # pop: relleno para cuentas nuevas
    out["pop"] = {tid: (pop.get(tid, 0.0), "Muy escuchada en FLACo!") for tid in G.toppop[:200] if P.aff.get(tid, 0) <= 0.3}
    return out


def _recent_factor(P, tid, now):
    last = P.last.get(tid)
    if last is None:
        return 1.0
    d = (now - last) / 86400.0
    return 0.05 if d < 1 else (0.25 if d < 3 else (0.55 if d < 7 else (0.8 if d < 14 else 1.0)))


def _pick(scored, cat, n, per_artist, per_album, caps=None):
    """Eleccion golosa con diversidad: cada repeticion de artista / album / fuente descuenta. caps = tope por fuente (ej. {'revive': 3})."""
    pool = sorted(scored, key=lambda x: -x[0])[:max(200, n * 8)]
    ac, bc, sc = defaultdict(int), defaultdict(int), defaultdict(int)
    out = []
    while pool and len(out) < n:
        best, bv = None, -1.0
        for i, (s, tid, src, why) in enumerate(pool[:150]):
            t = cat.by_id[tid]
            if ac[t.artist] >= per_artist or bc[t.album] >= per_album or (caps and sc[src] >= caps.get(src, 999)):
                continue
            v = s * (0.82 ** ac[t.artist]) * (0.9 ** bc[t.album]) * (1 - 0.05 * min(sc[src], 6))
            if v > bv:
                best, bv = i, v
        if best is None:
            break
        s, tid, src, why = pool.pop(best)
        t = cat.by_id[tid]
        ac[t.artist] += 1
        bc[t.album] += 1
        sc[src] += 1
        out.append((s, tid, src, why))
    return out


def _near(P, G, cat):
    """Que artistas 'suenan cerca' de los que la cuenta quiere (grafo de co-escucha), 0..1."""
    near = defaultdict(float)
    for aid, v in P.art.items():
        if v > 0.25 and aid in cat.by_artist:
            for b, s in G.anbr.get(aid, ()):
                near[b] += v * s
    return {b: _squash(x, 0.3) for b, x in near.items()}


def _fit(P, t, near):
    """Compatibilidad del tema con el perfil (0.3 a 1): frena que las fuentes 'de afuera' (otras cuentas, populares, novedades) metan generos ajenos.
    Pesa mas a medida que la cuenta tiene historial; una cuenta nueva no se filtra."""
    m = max(P.art.get(t.artist, 0.0), near.get(t.artist, 0.0), 0.9 * max([P.gen.get(g, 0.0) for g in t.gen] + [0.0]))
    f = 0.15 + 0.85 * _clip(m, 0.0, 1.0)
    w = min(1.0, P.n_events / 60.0)
    return 1 - w * (1 - f)


def rank_discover(uid, n=30, rng=None, con=None):
    """-> [(puntaje, tid, fuente, motivo)] de 'Para vos'."""
    cat, G, now = get_catalog(), get_model(), time.time()
    P = get_profile(uid, cat)
    rng = rng or _rng(uid, "d")
    own = con is None
    con = con or _pub()
    try:
        mult = _arm_mult(con, uid, rng)
    finally:
        if own:
            con.close()
    b = _bucket(now)
    ix = _aix()
    EN = _energy(P, cat, ix)
    srcs = _sources(P, G, cat, now, rng, uid, EN["d"][b] if EN else (0.0, 0.0))
    near = _near(P, G, cat)
    eps = _clip(0.15 + 0.5 / (1 + P.n_events / 40.0), 0.12, 0.6)  # cuentas nuevas exploran mas
    cand = defaultdict(dict)
    for s, d in srcs.items():
        for tid, (v, why) in d.items():
            if v > 0.01:
                cand[tid][s] = (v, why)
    scored = []
    for tid, parts in cand.items():
        t = cat.by_id.get(tid)
        if t is None or tid in P.hid_t or t.artist in P.hid_a:
            continue
        a, al = P.aff.get(tid, 0.0), P.art.get(t.artist, 0.0)
        if a < -0.8 or al < -0.3:  # rechazado: el tema (saltos) o el artista entero
            continue
        if tid in P.liked and "revive" not in parts:  # lo ya querido solo vuelve como "joya olvidada"
            continue
        fit = _fit(P, t, near)
        tot, bs, bv, why = 0.0, None, 0.0, ""
        ef, ek, esg = _elift(EN, ix, cat, t, b)  # la fuente `sound` ya trae la hora en su humor (shift): no se cuenta dos veces
        for s, (v, w) in parts.items():
            x = SRC_W[s] * mult[s] * v * (fit if s in ("people", "pop", "fresh") else 1.0) * (1.0 if s == "sound" else ef)
            tot += x
            if x > bv:
                bs, bv, why = s, x, w
        tot *= 1 + 0.12 * (sum(1 for v, _ in parts.values() if v >= 0.25) - 1)  # varias fuentes de acuerdo
        if "revive" not in parts:
            tot *= _recent_factor(P, tid, now)
        if al < 0 or a < -0.3:
            tot *= 0.4
        lf = _lift(P, t, b)
        tot *= lf
        if bs not in ("revive", "fresh"):
            if lf > 1.2:
                why += " \u00b7 va con esta hora"
            elif ek:
                why += " \u00b7 %s, como en tu %s" % (EN_WORDS[(ek, esg)], _BUCKET_NAME[b])
        tot *= _clip(1 + rng.gauss(0, eps * 0.35), 0.4, 1.8)
        scored.append((tot, tid, bs, why))
    caps = {"revive": max(2, n // 8)}
    if P.n_events >= 40:  # cuentas con historial: ninguna fuente 'de afuera' domina la lista (cuentas nuevas viven de ellas)
        caps.update(sound=max(4, n // 3), people=max(4, n // 3), explore=max(4, n // 4), fresh=max(3, n // 6), pop=max(3, n // 6), genre=max(4, n // 3))
    picked = _pick(scored, cat, n, 2, 2, caps=caps)
    rv = [x for x in picked if x[2] == "revive"]
    out = [x for x in picked if x[2] != "revive"]
    for k, x in enumerate(rv):  # joyas olvidadas: repartidas, no todas juntas
        out.insert(min(len(out), 3 + k * 6), x)
    return out[:n]


# ---- radio / mixes ----------------------------------------------------------------------------------------
def _seed_weights(P, G, cat, kind, keys, last):
    sw = {}
    if kind == "track":
        for k in keys:
            if k in cat.by_id:
                sw[k] = 1.0
    elif kind == "album":
        for k in keys:
            for tid in cat.by_album.get(k, ())[:30]:
                sw[tid] = 0.7
    elif kind in ("artist", "artists"):
        for aid in keys:
            tids = sorted(cat.by_artist.get(aid, ()), key=lambda t: -(P.aff.get(t, 0.0) + 2.0 * G.pop.get(t, 0.0)))[:8]
            for tid in tids:
                sw[tid] = 0.8
    else:  # taste
        for tid, w in sorted(P.anchors.items(), key=lambda x: -x[1])[:14]:
            sw[tid] = 0.4 + w
    for k, tid in enumerate(reversed(list(last)[-3:])):  # lo ultimo que sono arrastra la radio hacia donde va
        if tid in cat.by_id:
            sw[tid] = max(sw.get(tid, 0.0), 1.0 - 0.2 * k)
    return sw


def radio(uid, kind="taste", keys=(), n=25, exclude=(), last=(), rng=None, familiar=0.0):
    """Lista de temas que siguen un hilo: sigue a las semillas (co-escucha, artistas vecinos), pasa por el gusto de la cuenta y se ordena
    para que un tema lleve al siguiente. familiar (0-1) deja entrar mas de lo que ya quiere (mixes)."""
    cat, G, now = get_catalog(), get_model(), time.time()
    P = get_profile(uid, cat)
    rng = rng or random.Random()
    sw = _seed_weights(P, G, cat, kind, keys, last)
    cand = defaultdict(float)
    for s, w in sw.items():
        for j, sim in G.nbr.get(s, ())[:40]:
            cand[j] += w * sim
            for j2, sim2 in G.nbr.get(j, ())[:12]:
                cand[j2] += 0.5 * w * sim * sim2
    ix = _aix()
    if ix is not None:  # vecinos sonoros de las semillas: sirven aunque el tema no tenga historial de co-escucha (temas nuevos, poca gente)
        import numpy as np
        for sd_, w in sw.items():
            r = ix.row.get(cat.by_id[sd_].rel) if sd_ in cat.by_id else None
            if r is None:
                continue
            s2 = ix.scaled(ix.E @ ix.E[r], lo=90.0, hi=99.8)
            s2[r] = 0.0
            for j in np.argsort(-s2)[:25]:
                v = float(s2[j])
                if v < 0.05:
                    break
                tid = cat.by_rel.get(ix.rels[j])
                if tid is not None:
                    cand[tid] += 0.5 * w * v
    seed_art = {cat.by_id[s].artist for s in sw}
    for aid in seed_art:
        w = max(sw[s] for s in sw if cat.by_id[s].artist == aid)
        for tid in cat.by_artist[aid]:
            cand[tid] += 0.25 * w * (0.4 + G.pop.get(tid, 0.0))
        for b, s in G.anbr.get(aid, ())[:8]:
            for tid in sorted(cat.by_artist.get(b, ()), key=lambda t: -G.pop.get(t, 0.0))[:4]:
                cand[tid] += 1.5 * 0.35 * w * s
    if len(cand) < n * 4:  # biblioteca / historial chico: se completa por genero y epoca
        for s in list(sw)[:6]:
            t = cat.by_id[s]
            for g in t.gen[:2]:
                ids = cat.by_gen.get(g, [])
                for tid in (rng.sample(ids, 60) if len(ids) > 60 else ids):
                    cand[tid] += 0.05 * (0.5 + G.pop.get(tid, 0.0)) * (1.3 if cat.by_id[tid].dec == t.dec else 1.0)
    if not cand:
        return []
    mx = max(cand.values()) or 1.0
    ex = set(exclude) | (set(keys) if kind == "track" else set())
    scored = {}
    for tid, v in cand.items():
        t = cat.by_id.get(tid)
        if t is None or tid in ex or tid in P.hid_t or t.artist in P.hid_a or P.aff.get(tid, 0) < -0.5:
            continue
        x = v / mx
        x *= _clip(1 + 0.35 * P.art.get(t.artist, 0.0) + 0.2 * max([P.gen.get(g, 0.0) for g in t.gen] + [0.0]), 0.5, 1.6)
        a = P.aff.get(tid, 0.0)
        if familiar:
            x *= 1 + 2 * familiar * min(max(a, 0.0), 3.0) / 3.0
        elif tid in P.liked:
            x *= 0.55
        elif a > 1.5:
            x *= 0.8
        x *= _recent_factor(P, tid, now) ** (0.7 if familiar else 0.5)  # lo recien escuchado baja, sin desaparecer
        scored[tid] = x
    pool = sorted(scored.items(), key=lambda x: -x[1])[:max(80, n * 5)]
    per_artist = max(4, n // 3) if kind in ("artist", "artists") else max(2, n // 5)
    out, ac, recent = [], defaultdict(int), []
    prev = list(last)[-1] if last else (list(keys)[0] if kind == "track" and keys else None)
    while pool and len(out) < n:
        best, bv = None, -1.0
        for i, (tid, x) in enumerate(pool):
            t = cat.by_id[tid]
            if ac[t.artist] >= per_artist:
                continue
            v = 0.6 * x + 0.4 * min(1.0, G.nbr_d.get(prev, {}).get(tid, 0.0) * 4) if prev else x
            if t.artist in recent[-3:]:
                v *= 0.5
            if prev is not None and ix is not None and prev in cat.by_id:
                v *= _flow(ix, cat, prev, tid)
            v *= _clip(1 + rng.gauss(0, 0.06), 0.8, 1.2)
            if v > bv:
                best, bv = i, v
        if best is None:
            break
        tid, x = pool.pop(best)
        t = cat.by_id[tid]
        out.append(tid)
        ac[t.artist] += 1
        recent.append(t.artist)
        prev = tid
    return out


_MIX = {}  # uid -> (ts, mixes): los mixes se arman una vez cada ~15 min por cuenta
_BUCKET_NAME = ("madrugada", "ma\u00f1ana", "tarde", "noche")


def mixes(uid):
    cat, G, now = get_catalog(), get_model(), time.time()
    hit = _MIX.get(uid)
    P = get_profile(uid, cat)
    if hit and now - hit[0] < 900 and hit[2] == P.n_events and hit[3] == _bucket(now):  # al cambiar de franja, «Tu ma\u00f1ana» deja de ser «Tu noche» sin esperar
        return hit[1]
    rng = _rng(uid, "m")
    out = []
    if P.n_events >= 8:
        top = sorted((a for a, v in P.art.items() if v > 0.25 and a in cat.by_artist and a not in P.hid_a), key=lambda a: -P.art_mass.get(a, 0.0))[:30]
        used, clusters = set(), []
        for aid in top:
            if aid in used:
                continue
            mem = [aid]
            used.add(aid)
            for b in top:
                if b in used or len(mem) >= 5:
                    continue
                if dict(G.anbr.get(aid, ())).get(b, 0.0) >= 0.12 or (cat.agen.get(aid) and cat.agen.get(aid) == cat.agen.get(b)):
                    mem.append(b)
                    used.add(b)
            clusters.append(mem)
            if len(clusters) >= 4:
                break
        names = set()
        for mem in clusters:
            gm = defaultdict(float)  # genero dominante del grupo (ponderado por cuanto escucha a cada artista)
            for a in mem:
                gm[cat.agen.get(a, "")] += P.art_mass.get(a, 0.0)
            gen = max(gm, key=gm.get)
            tids = radio(uid, "artists", mem, n=25, rng=rng, familiar=0.6)
            if len(tids) < 8:
                continue
            # el titulo y el subtitulo salen de los artistas que de verdad suenan en la lista (antes se nombraba a los 2 primeros del grupo,
            # aunque la lista terminara llena de otros): primero los que mas temas tienen, y a igual cantidad el que mas se escucha
            cnt = defaultdict(int)
            for t in tids:
                cnt[cat.by_id[t].artist] += 1
            order = sorted(cnt, key=lambda a: (-cnt[a], -P.art_mass.get(a, 0.0)))
            if gen and gm[gen] >= 0.7 * sum(gm.values()) and len(mem) > 1:
                title = "Mix de %s" % pretty(gen)
            else:
                title = "Mix %s" % " + ".join(cat.aname[a] for a in order[:2])
            while title in names:
                title += " +"
            names.add(title)
            nm = [cat.aname[a] for a in order]
            out.append({"id": "c%d" % len(out), "title": title, "sub": ", ".join(nm[:3]) + (" y m\u00e1s" if len(nm) > 3 else ""), "tids": tids, "kind": "mix"})
    ds = rank_discover(uid, n=25, rng=_rng(uid, "disc"))
    ds = [x for x in ds if x[2] in ("explore", "people", "fresh", "genre", "seed", "sound", "pop") and P.art.get(cat.by_id[x[1]].artist, 0.0) < 0.5]
    if len(ds) >= 8:
        out.append({"id": "disc", "title": "Descubrimiento", "sub": "Artistas y temas que todav\u00eda no escuchaste", "tids": [x[1] for x in ds], "kind": "disc"})
    old = [x for x in rank_discover(uid, n=30, rng=_rng(uid, "rev")) if x[2] == "revive"]
    if len(old) >= 6:
        out.append({"id": "rev", "title": "Joyas olvidadas", "sub": "Los que quer\u00e9s y hace rato no suenan", "tids": [x[1] for x in old], "kind": "rev"})
    if sum(P.hour) >= 60:
        b = _bucket(now)
        ix = _aix()
        EN = _energy(P, cat, ix)
        fits = []  # (puntaje, tid): afinidad x encaje del artista con la hora x encaje de la energia con la hora
        for tid, a in P.aff.items():
            t = cat.by_id.get(tid)
            if a < 1.0 or t is None or tid in P.hid_t:
                continue
            lf, ef = _lift(P, t, b), _elift(EN, ix, cat, t, b)[0]
            if (lf >= 1.1 or ef >= 1.1) and ef >= 0.9:  # va con la hora por artista o por energia, y no choca con lo que suele escuchar a esa hora
                fits.append((a * lf * ef, tid))
        fits = [tid for _, tid in sorted(fits, reverse=True)[:60]]
        rng.shuffle(fits)
        if len(fits) >= 10:
            sub = "Lo que sueles escuchar a esta hora"
            if EN is not None:  # si a esta hora su energia se aparta de verdad del resto del dia, se dice
                dm, di = EN["d"][b]
                if abs(dm) >= 4.0 or abs(di) >= 4.0:
                    k, sg = ("move", 1 if dm > 0 else -1) if abs(dm) / EN["sd"][0] >= abs(di) / EN["sd"][1] else ("inten", 1 if di > 0 else -1)
                    sub += " \u00b7 %s que el resto del d\u00eda" % EN_WORDS[(k, sg)]
            out.append({"id": "now", "title": "Tu %s" % _BUCKET_NAME[b], "sub": sub, "tids": fits[:25], "kind": "now"})
    _MIX[uid] = (now, out, P.n_events, _bucket(now))
    return out


# ---- armado de respuestas ----------------------------------------------------------------------------------
def tracks_json(tids, extra=None):
    """Filas -> JSON con el mismo formato de siempre, en el orden pedido. extra = {tid: {campo: valor}}."""
    if not tids:
        return []
    con = _pub()
    try:
        by = {}
        for i in range(0, len(tids), 400):
            ch = tids[i:i + 400]
            for r in con.execute(TRACK_Q + " WHERE t.id IN (%s)" % ",".join("?" * len(ch)), ch):
                by[r["id"]] = r
    finally:
        con.close()
    out = []
    for tid in tids:
        r = by.get(tid)
        if r is not None:
            j = track_json(r)
            if extra and tid in extra:
                j.update(extra[tid])
            out.append(j)
    return out


def recommend(uid, n_tracks=30, n_albums=12):
    cat = get_catalog()
    con = _pub()
    try:
        P = get_profile(uid, cat)
        wide = rank_discover(uid, n=n_tracks * 3, con=con)  # una sola pasada: los temas son los primeros, los albumes salen de todo
        picked = wide[:n_tracks]
        if picked:
            log_impressions(con, uid, [(cat.by_id[tid].rel, src) for _, tid, src, _ in picked])
            con.commit()
        best = {}
        for s, tid, _, _ in wide:
            best.setdefault(cat.by_id[tid].album, s)
        heard = {a for a, v in P.alb.items() if v > 0.1}  # primero los albumes que todavia no conoce
        ids = [a for a in best if a not in heard][:n_albums]
        if len(ids) < min(6, n_albums):
            ids += [a for a in best if a in heard and a not in ids][:n_albums - len(ids)]
        albums = []
        if ids:
            rows = {r["id"]: r for r in con.execute(ALBUM_Q + " WHERE a.id IN (%s)" % ",".join("?" * len(ids)), ids)}
            albums = [album_json(rows[i]) for i in ids if i in rows]
    finally:
        con.close()
    extra = {tid: {"why": why, "rs": src} for _, tid, src, why in picked}
    return {"tracks": tracks_json([tid for _, tid, _, _ in picked], extra), "albums": albums,
            "learn": {"events": P.n_events, "level": _level(P.n_events)}}


def _level(n):
    return 0 if n < 10 else (1 if n < 60 else (2 if n < 250 else 3))  # recien llegado / aprendiendo / te conoce / afinado


def profile_summary(uid):
    cat, now = get_catalog(), time.time()
    P = get_profile(uid, cat)
    con = _pub()
    try:
        arms = _arm_get(con, uid)
        hid = [{"id": int(r["key"]), "name": cat.aname.get(int(r["key"]), "?")} for r in con.execute("SELECT key FROM rec_hide WHERE user_id=? AND kind='artist'", (uid,))
               if str(r["key"]).isdigit()]
        nht = con.execute("SELECT COUNT(*) FROM rec_hide WHERE user_id=? AND kind='track'", (uid,)).fetchone()[0]
    finally:
        con.close()
    arts = [{"id": a, "name": cat.aname[a], "v": round(P.art[a], 2)} for a in sorted(P.art, key=lambda a: -P.art_mass.get(a, 0.0))
            if a in cat.aname and P.art[a] > 0.2][:8]
    gens = [{"name": pretty(g), "v": round(v, 2)} for g, v in sorted(P.gen.items(), key=lambda x: -x[1]) if v > 0.15][:6]
    decs = [{"name": "%ds" % d, "v": round(v, 2)} for d, v in sorted(P.dec.items(), key=lambda x: -x[1]) if v > 0.2][:4]
    tot = sum(P.hour) or 1
    EN = _energy(P, cat, _aix())
    energy = None if EN is None else {"avg": [round(x) for x in EN["g"]], "bucket": [{"move": round(EN["g"][0] + dm), "inten": round(EN["g"][1] + di), "n": round(EN["n"][b])}
                                                                                    for b, (dm, di) in enumerate(EN["d"])]}
    srcs = [{"src": s, "label": SRC_LABEL[s], "p": round(arms[s][0] / (arms[s][0] + arms[s][1]), 2) if s in arms else None} for s in SRC if s != "pop"]
    return {"events": P.n_events, "level": _level(P.n_events), "skips": P.n_skips, "likes": len(P.liked),
            "artists": arts, "genres": gens, "decades": decs, "hours": [round(h / tot, 2) for h in P.hour], "energy": energy,
            "sources": srcs, "hidden_artists": hid, "hidden_tracks": nht}
