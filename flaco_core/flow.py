"""Ordenador «para que fluya» (2.5, tanda 3b). Es codigo nuestro: NO usa IA, no necesita clave y anda siempre que los temas esten analizados.

Idea: cada par (A -> B) tiene un COSTO de transicion entre 0 (se pega perfecto) y 1 (salto brusco), mezcla de:
  energia : como termina A (e_out) contra como arranca B (e_in), en dB relativos al propio tema
  nivel   : diferencia de Movimiento e Intensidad (no pasar de lo tranquilo a lo muy movido de golpe)
  tempo   : BPM parecido (se acepta mitad / doble), con una tolerancia chica
  tono    : distancia en el circulo de quintas (mismo tono o tonos vecinos suenan bien; la mezcla mayor/menor relativa tambien)
  pausa   : silencio al final de A (tail) + silencio al principio de B (lead); una pausa larga corta el clima
Los datos que faltan (tema sin analizar, sin tono, sin tempo) cuentan como NEUTROS: ni premian ni castigan mucho.
Para armar el orden: vecino mas cercano desde el primer tema + mejoras por mover tramos de 1 a 3 temas (or-opt) hasta que se acabe el tiempo.
`sequence()` es la unica puerta: la usan la ruta de las playlists y, mas adelante (3c), las listas que arme Gemini.
Un modulo solo importa hacia arriba: este se carga despues de audio_feat. Sin dependencias nuevas.
"""
from __future__ import annotations

import math
import shutil
import subprocess
import threading
import time

from flask import jsonify, request

from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user
from .audio_feat import get_scores, np
from .config import FFMPEG, MUSIC_DIR
from .playlists import _pl_get, _pl_tracks

MAX_N = 400                 # temas maximos por pedido (el costo es de n^2)
MIN_N = 3
MIN_SCORED = 0.6            # fraccion minima de temas analizados para que el orden tenga sentido
BUDGET_S = 1.2              # tiempo maximo de mejora
NEUTRAL = 0.4               # costo de lo que no se sabe
W = {"energy": 0.34, "level": 0.20, "tempo": 0.14, "key": 0.20, "gap": 0.12}
GOOD, OK = 0.25, 0.45       # cota de costo para «fluye» / «pasable» (arriba de OK es un salto brusco)


def _num(v):
    return v if isinstance(v, (int, float)) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else None


def _fifths(key, mode):
    """Posicion en el circulo de quintas (0-11) de un tono; el menor se cuenta como su mayor relativo (La menor ~ Do mayor)."""
    k = key if mode else (key + 3) % 12
    return (k * 7) % 12


def parts(a, b):
    """Costos 0..1 por componente de A -> B (None = sin datos) y el costo total."""
    if a is None or b is None:
        return {}, NEUTRAL
    c = {}
    eo, ei = _num(a.get("e_out")), _num(b.get("e_in"))
    c["energy"] = None if eo is None or ei is None else min(1.0, abs(max(-12.0, min(12.0, eo)) - max(-12.0, min(12.0, ei))) / 6.0)
    dm = [abs(a[k] - b[k]) for k in ("move", "inten") if _num(a.get(k)) is not None and _num(b.get(k)) is not None]
    c["level"] = None if not dm else min(1.0, (sum(dm) / len(dm)) / 45.0)
    ba, bb = _num(a.get("bpm")), _num(b.get("bpm"))
    if ba and bb and ba > 0 and bb > 0:
        d = min(abs(math.log2(bb / (ba * f))) for f in (1.0, 2.0, 0.5))
        c["tempo"] = min(1.0, max(0.0, d - 0.04) / 0.30)       # hasta ~3% es lo mismo; ~25% de diferencia ya es el maximo
    else:
        c["tempo"] = None
    if _num(a.get("key")) is not None and _num(b.get("key")) is not None:
        d = abs(_fifths(int(a["key"]), int(a.get("mode") or 0)) - _fifths(int(b["key"]), int(b.get("mode") or 0)))
        d = min(d, 12 - d)
        c["key"] = (0.0, 0.08, 0.45, 0.8, 0.95, 1.0, 1.0)[d]
        if d == 0 and bool(a.get("mode")) != bool(b.get("mode")):
            c["key"] = 0.1                                      # mayor <-> menor relativo: casi tan bueno como el mismo tono
    else:
        c["key"] = None
    ta, lb = _num(a.get("tail")), _num(b.get("lead"))
    c["gap"] = None if ta is None or lb is None else min(1.0, max(0.0, ta + lb - 1.5) / 6.0)
    tot = sum(W[k] * (NEUTRAL if v is None else v) for k, v in c.items()) if c else NEUTRAL
    for k in W:
        if k not in c:
            tot += W[k] * NEUTRAL
    return c, tot


def _why(c, tot):
    """Motivo corto para mostrar en la vista previa."""
    out = []
    if c.get("key") is not None:
        out.append("mismo tono" if c["key"] <= 0.1 else ("tonos vecinos" if c["key"] <= 0.45 else ("cambio de tono" if c["key"] >= 0.8 else "")))
    if c.get("tempo") is not None:
        out.append("tempo parecido" if c["tempo"] <= 0.25 else ("salto de tempo" if c["tempo"] >= 0.7 else ""))
    if c.get("energy") is not None:
        out.append("energía pareja" if c["energy"] <= 0.3 else ("salto de energía" if c["energy"] >= 0.7 else ""))
    if c.get("gap") is not None and c["gap"] >= 0.5:
        out.append("pausa larga")
    if c.get("level") is not None and c["level"] >= 0.7:
        out.append("cambio de clima")
    return [x for x in out if x]


def _cost_matrix(items):
    n = len(items)
    return [[0.0 if i == j else parts(items[i], items[j])[1] for j in range(n)] for i in range(n)]


def _path_cost(C, p):
    return sum(C[p[i]][p[i + 1]] for i in range(len(p) - 1))


def _greedy(C, start):
    n = len(C)
    left = set(range(n))
    left.discard(start)
    p = [start]
    while left:
        cur = p[-1]
        nxt = min(left, key=lambda j: (C[cur][j], j))
        p.append(nxt)
        left.discard(nxt)
    return p


def _improve(C, p, fixed_first, deadline):
    """Or-opt: saca un tramo de 1 a 3 temas y lo mete donde mas baja el costo total. Se repite hasta que no mejora o se acaba el tiempo."""
    n = len(p)

    def e(a, b):
        return 0.0 if a is None or b is None else C[a][b]

    lo_i = 1 if fixed_first else 0
    improved = True
    while improved and time.monotonic() < deadline:
        improved = False
        for L in (1, 2, 3):
            i = lo_i
            while i + L <= n:
                if time.monotonic() > deadline:
                    return p
                seg = p[i:i + L]
                prev = p[i - 1] if i > 0 else None
                nxt = p[i + L] if i + L < n else None
                gain = e(prev, seg[0]) + e(seg[-1], nxt) - e(prev, nxt)
                q = p[:i] + p[i + L:]
                best, bk = -1e-9, None
                for k in range(lo_i, len(q) + 1):
                    if k == i:
                        continue
                    left = q[k - 1] if k > 0 else None
                    right = q[k] if k < len(q) else None
                    d = e(left, seg[0]) + e(seg[-1], right) - e(left, right) - gain
                    if d < best:
                        best, bk = d, k
                if bk is not None:
                    p = q[:bk] + seg + q[bk:]
                    improved = True
                i += 1
    return p


def sequence(rels, scores=None, keep_first=True, budget=BUDGET_S):
    """Ordena `rels` para que fluya. -> {"ok", "order": [rels], "idx": [indices originales], "before", "after", "links": [...], "scored", "n"}.
    Nunca lanza. before / after: fluidez 0..100 (100 = todas las transiciones se pegan). links[i] describe la transicion order[i] -> order[i+1]."""
    rels = list(dict.fromkeys(rels))
    n = len(rels)
    if n < MIN_N:
        return {"ok": False, "err": "Hacen falta al menos %d temas para ordenarlos" % MIN_N}
    if n > MAX_N:
        return {"ok": False, "err": "Son demasiados temas para ordenar de una vez (maximo %d)" % MAX_N}
    try:
        sc = get_scores(rels) if scores is None else scores
    except Exception:  # noqa: BLE001 - el ordenador nunca tumba al que lo llama
        sc = {}
    items = [sc.get(r) for r in rels]
    scored = sum(1 for x in items if x)
    if scored < max(MIN_N, math.ceil(n * MIN_SCORED)):
        return {"ok": False, "err": "Todavía no se analizó la música de esta lista (%d de %d temas). Probá de nuevo cuando termine el análisis." % (scored, n),
                "scored": scored, "n": n}
    C = _cost_matrix(items)
    deadline = time.monotonic() + budget
    if keep_first:
        starts = [0]
    else:
        starts = sorted(range(n), key=lambda j: sum(C[j]))[:6]      # los que mejor «salen» hacia el resto
    best = None
    for s in starts:
        p = _improve(C, _greedy(C, s), keep_first, deadline)
        c = _path_cost(C, p)
        if best is None or c < best[0]:
            best = (c, p)
    p = best[1]

    def fluid(path):
        return round(100.0 * (1.0 - _path_cost(C, path) / max(1, len(path) - 1)), 1)

    links = []
    for x, y in zip(p, p[1:]):
        c, tot = parts(items[x], items[y]) if items[x] and items[y] else ({}, NEUTRAL)
        links.append({"q": round(100 * (1 - tot)), "tag": "good" if tot < GOOD else ("ok" if tot < OK else "rough"),
                      "why": _why(c, tot) if c else ["sin análisis"]})
    return {"ok": True, "order": [rels[i] for i in p], "idx": p, "before": fluid(list(range(n))), "after": fluid(p), "links": links,
            "scored": scored, "n": n, "moved": sum(1 for a, b in enumerate(p) if a != b)}


# ---- ruta: vista previa (NO guarda; guardar es el POST /api/playlist/<id>/order de siempre) ---------------------------------
@app.post("/api/playlist/<int:pid>/flow")
def api_playlist_flow(pid):
    u, d, con = current_user(), _json(), db()
    try:
        _pl_get(con, pid, u["id"], write=True)
        rows = [(r["id"], r["rel"]) for r in con.execute("SELECT id,rel FROM playlist_tracks WHERE playlist_id=? ORDER BY pos", (pid,))]
        tracks = {t["row"]: t for t in _pl_tracks(con, pid)}
    finally:
        con.close()
    rel_row = {}
    for rid, rel in rows:
        rel_row.setdefault(rel, rid)          # si un tema esta repetido en la lista, el orden usa su primera fila
    r = sequence([rel for _, rel in rows], keep_first=d.get("keep_first", True) is not False)
    if not r["ok"]:
        return _err(r["err"], 400)
    if len(rel_row) != len(rows):
        return _err("Esta lista tiene temas repetidos: sacá los repetidos y probá de nuevo", 400)
    order_rows = [rel_row[rel] for rel in r["order"]]
    return _nostore(jsonify({"ok": True, "rows": order_rows, "tracks": [tracks[x] for x in order_rows if x in tracks], "links": r["links"],
                             "before": r["before"], "after": r["after"], "scored": r["scored"], "n": r["n"], "moved": r["moved"]}))


# ---- crossfade «Inteligente»: como TERMINA cada tema y como ARRANCA el siguiente --------------------------------------------
# El modo inteligente ya no depende de los segundos del ajuste: mira los bordes de cada tema y decide solo.
#   cola    : silencio real al final del tema (muchos temas dejan segundos de nada); el fundido se cuenta desde el ultimo sonido, no desde el archivo
#   fade    : cuanto tarda el tema en apagarse hasta ese ultimo sonido (0 = termina de golpe, «al borde»; varios segundos = fade-out natural)
#   lead    : silencio al principio del siguiente (se salta)
#   rise    : cuanto tarda el siguiente en llegar a su volumen normal (0 = entra de golpe; varios segundos = intro suave)
# Se mide solo el final (ultimos TAIL_WIN s) y el principio (primeros HEAD_WIN s), con ffmpeg a 8 kHz mono: unos 100 ms por tema y se guarda en memoria.
# No depende del analisis completo de audio_feat (sirve tambien para temas largos o aun sin analizar). Sin numpy o ante cualquier error: sin datos = el cliente
# usa el crossfade clasico.
EDGE_WIN_TAIL, EDGE_WIN_HEAD, EDGE_SR, EDGE_HOP = 75.0, 20.0, 8000, 160     # hop = 20 ms
_EDGE = {}
_EDGE_LOCK = threading.Lock()


def _edge_pcm(path, head):
    cmd = [FFMPEG, "-v", "error", "-nostdin"]
    if not head:
        cmd += ["-sseof", "-%d" % EDGE_WIN_TAIL]
    cmd += ["-t", str(EDGE_WIN_HEAD if head else EDGE_WIN_TAIL + 5), "-protocol_whitelist", "file,pipe", "-i", str(path), "-vn", "-ac", "1",
            "-ar", str(EDGE_SR), "-f", "f32le", "-"]
    nice = shutil.which("nice")
    if nice:
        cmd = [nice, "-n", "19"] + cmd
    r = subprocess.run(cmd, capture_output=True, timeout=60)
    buf = r.stdout[: len(r.stdout) // 4 * 4]
    return np.frombuffer(buf, dtype="<f4") if buf else None


def _env_db(x):
    """Envolvente en dB (ventanas de 20 ms, suavizada 100 ms) y nivel del cuerpo (percentil 90 de lo que suena)."""
    n = x.size // EDGE_HOP
    if n < 20:
        return None, None
    pw = (x[:n * EDGE_HOP].astype(np.float64).reshape(n, EDGE_HOP) ** 2).mean(1)
    k = 5
    sm = np.convolve(pw, np.ones(k) / k, mode="same")
    db = 10.0 * np.log10(sm + 1e-12)
    live = db[db > -60.0]
    if live.size < 10:
        return None, None
    return db, float(np.percentile(live, 90))


def edge_calc(tail_x, head_x):
    """-> {tail, fade, lead, rise} en segundos (None donde no hay datos). Funcion pura sobre muestras: se prueba sola."""
    hop_s = EDGE_HOP / EDGE_SR
    out = {"tail": None, "fade": None, "lead": None, "rise": None}
    if tail_x is not None:
        db, body = _env_db(tail_x)
        if db is not None:
            thr = max(-50.0, body - 35.0)
            on = np.nonzero(db > thr)[0]
            if on.size:
                e = int(on[-1])
                loud = np.nonzero(db[:e + 1] > body - 10.0)[0]
                k = int(loud[-1]) if loud.size else e
                out["tail"] = round((db.size - 1 - e) * hop_s, 2)
                out["fade"] = round((e - k) * hop_s, 2)
    if head_x is not None:
        db, body = _env_db(head_x)
        if db is not None:
            thr = max(-50.0, body - 35.0)
            on = np.nonzero(db > thr)[0]
            if on.size:
                s0 = int(on[0])
                loud = np.nonzero(db[s0:] > body - 10.0)[0]
                out["lead"] = round(s0 * hop_s, 2)
                out["rise"] = round((int(loud[0]) if loud.size else 0) * hop_s, 2)
    return out


def edge_info(rel):
    """Bordes de un tema de la biblioteca (con cache en memoria por archivo y fecha). None si no se puede medir."""
    if np is None:
        return None
    p = MUSIC_DIR / rel
    try:
        st = p.stat()
    except OSError:
        return None
    key = (rel, st.st_mtime, st.st_size)
    with _EDGE_LOCK:
        if key in _EDGE:
            return _EDGE[key]
    try:
        r = edge_calc(_edge_pcm(p, False), _edge_pcm(p, True))
    except Exception:  # noqa: BLE001 - medir bordes nunca debe romper la reproduccion
        return None
    with _EDGE_LOCK:
        if len(_EDGE) > 600:
            _EDGE.clear()
        _EDGE[key] = r
    return r


# ---- «Morph» (mezcla de DJ): rejilla de pulsos de cada tema --------------------------------------------------------------
# Para igualar el tempo y encajar los golpes de dos temas hace falta saber DONDE caen los pulsos, no solo cuantos BPM tienen.
# Se mide solo el final (ultimos BEAT_WIN_TAIL s) del tema que sale y el principio (primeros BEAT_WIN_HEAD s) del que entra, con ffmpeg a 8 kHz mono.
#   bpm   : tempo local, afinado (peine de pulsos sobre el flujo espectral; si el analisis completo ya dio un BPM se busca cerca de ese)
#   conf  : 0..1, cuanto se nota una rejilla firme (musica electronica / bateria fija ~1; rubato, vivo o ambiental ~0). Con conf baja el cliente no iguala tempo
#   ref   : un tiempo de compas (el «uno» mas probable). En el tema que sale son segundos ANTES DEL FINAL del archivo; en el que entra, segundos DESDE EL INICIO
#   dconf : 0..1, que tan claro es cual de los 4 pulsos es el «uno» (si es bajo, el alineado es por pulso y no por compas)
# El sesgo fijo de la medicion (la STFT mira un cuadro de 64 ms) es el mismo en los dos temas: lo que se alinea es la diferencia entre ellos.
BEAT_WIN_TAIL, BEAT_WIN_HEAD, BEAT_SR = 64.0, 48.0, 8000
BEAT_N, BEAT_H = 512, 128                      # cuadro de 64 ms, salto de 16 ms
_BEAT = {}


def _beat_pcm(path, head):
    cmd = [FFMPEG, "-v", "error", "-nostdin"]
    if not head:
        cmd += ["-sseof", "-%d" % BEAT_WIN_TAIL]
    cmd += ["-t", str(BEAT_WIN_HEAD if head else BEAT_WIN_TAIL + 5), "-protocol_whitelist", "file,pipe", "-i", str(path), "-vn", "-ac", "1",
            "-ar", str(BEAT_SR), "-f", "f32le", "-"]
    nice = shutil.which("nice")
    if nice:
        cmd = [nice, "-n", "19"] + cmd
    r = subprocess.run(cmd, capture_output=True, timeout=90)
    buf = r.stdout[: len(r.stdout) // 4 * 4]
    return np.frombuffer(buf, dtype="<f4") if buf else None


def _beat_env(x):
    """-> (env, low): ataques por cuadro (flujo espectral positivo en log, 3 bandas pesadas) y solo los graves. None si no hay audio suficiente."""
    n_, h_ = BEAT_N, BEAT_H
    if x is None or x.size < n_ + h_ * 400:                    # menos de ~7 s: no hay rejilla que medir
        return None, None
    n = 1 + (x.size - n_) // h_
    fr = x[np.arange(n_)[None, :] + h_ * np.arange(n)[:, None]].astype(np.float32) * np.hanning(n_).astype(np.float32)
    lm = np.log1p(8.0 * np.abs(np.fft.rfft(fr, axis=1)))
    fl = np.maximum(0.0, np.diff(lm, axis=0, prepend=lm[:1]))
    bands = {"lo": fl[:, 2:13].sum(1), "mid": fl[:, 13:96].sum(1), "hi": fl[:, 96:200].sum(1)}
    for k, v in bands.items():
        bands[k] = v / (v.mean() + 1e-6)
    k = np.ones(31) / 31.0

    def prep(v):
        v = v - np.convolve(v, k, mode="same")                   # sin la tendencia lenta (0,5 s)
        v = np.maximum(v, 0.0)
        v = np.convolve(v, np.array([0.25, 0.5, 0.25]), mode="same")
        return v / (v.mean() + 1e-9)

    mg = np.abs(np.fft.rfft(fr, axis=1))[:, 2:13].sum(1)          # energia lineal de graves por cuadro: el «uno» suele llevar el bombo mas fuerte
    return prep(bands["lo"] + 0.8 * bands["mid"] + 0.5 * bands["hi"]), mg / (mg.mean() + 1e-9)


def _comb(o, T, ph):
    """Media de la envolvente en ph + k*T (interpolada) para cada fase de `ph`. T y ph en cuadros."""
    K = int((o.size - 2 - ph.max()) / T)
    if K < 8:
        return None
    pos = ph[:, None] + T * np.arange(K)[None, :]
    i0 = pos.astype(np.int64)
    fr = pos - i0
    return (o[i0] * (1 - fr) + o[i0 + 1] * fr).mean(1)


def beat_calc(x, head, hint=None):
    """Funcion pura sobre muestras (8 kHz mono): -> {bpm, conf, dconf, ref} o None. Se prueba sola con audios sinteticos."""
    o, lo = _beat_env(x)
    if o is None:
        return None
    hop_s = BEAT_H / BEAT_SR
    if hint and 60 <= hint <= 200:
        cand = np.arange(hint * 0.94, hint * 1.06, 0.25)
        prior = np.ones(cand.size)
    else:
        cand = np.arange(72.0, 176.0, 0.25)
        prior = np.exp(-0.5 * (np.log2(cand / 122.0) / 0.7) ** 2)
    best = (-1.0, None, None)
    for b, w in zip(cand, prior):
        T = 60.0 / b / hop_s
        sc = _comb(o, T, np.arange(0.0, T, 0.5))
        if sc is None:
            continue
        j = int(sc.argmax())
        v = float(sc[j]) * float(w)
        if v > best[0]:
            best = (v, b, j * 0.5)
    if best[1] is None:
        return None
    b0 = best[1]
    best = (-1.0, b0, best[2])                                   # afinado: +-0,4 BPM a pasos de 0,02 y fase a 1/8 de cuadro
    for b in np.arange(b0 - 0.4, b0 + 0.401, 0.02):
        T = 60.0 / b / hop_s
        ph = np.arange(0.0, T, 0.125)
        sc = _comb(o, T, ph)
        if sc is None:
            continue
        j = int(sc.argmax())
        if float(sc[j]) > best[0]:
            best = (float(sc[j]), float(b), float(ph[j]))
    sc0, bpm, ph0 = best
    T = 60.0 / bpm / hop_s
    ratio = sc0 / (float(o.mean()) + 1e-9)
    off = _comb(o, T, np.array([ph0 + T / 2.0]))                  # a mitad de pulso no deberia haber ataques: sin esa diferencia no hay rejilla (ruido, pads, rubato)
    contrast = sc0 / (float(off[0]) + 1e-9) if off is not None else 1.0
    conf = max(0.0, min(1.0, (ratio - 1.3) / 1.7, (contrast - 1.2) / 1.6))
    K = int((o.size - 2 - ph0) / T)
    pos = ph0 + T * np.arange(K)
    i0 = np.minimum(pos.astype(np.int64) + 2, lo.size - 1)           # +2 cuadros: la energia del golpe se asienta un poco despues del ataque
    lv = lo[i0]
    g = np.array([lv[m::4].mean() for m in range(4)])
    m = int(g.argmax())
    dconf = float(max(0.0, min(1.0, (g[m] / (np.delete(g, m).mean() + 1e-9) - 1.0) * 3.0)))
    t_all = (pos + BEAT_N / 2.0 / BEAT_H) * hop_s                 # tiempo del centro del cuadro de cada pulso
    down = t_all[m::4]
    dur = x.size / BEAT_SR
    if head:
        ref = float(down[down >= 0.0][0]) if down.size else 0.0
    else:
        ref = float(dur - down[-1]) if down.size else 0.0
    return {"bpm": round(bpm, 3), "conf": round(conf, 3), "dconf": round(dconf, 3), "ref": round(ref, 3)}


def beat_info(rel, head, hint=None):
    """Rejilla de un tema de la biblioteca (cache en memoria por archivo y fecha). None si no se puede medir."""
    if np is None:
        return None
    p = MUSIC_DIR / rel
    try:
        st = p.stat()
    except OSError:
        return None
    key = (rel, st.st_mtime, st.st_size, bool(head), int(hint or 0))
    with _EDGE_LOCK:
        if key in _BEAT:
            return _BEAT[key]
    try:
        r = beat_calc(_beat_pcm(p, head), head, hint)
    except Exception:  # noqa: BLE001 - medir pulsos nunca debe romper la reproduccion
        return None
    with _EDGE_LOCK:
        if len(_BEAT) > 400:
            _BEAT.clear()
        _BEAT[key] = r
    return r


@app.get("/api/xf/pair")
def api_xf_pair():
    current_user()
    a, b = request.args.get("a", type=int), request.args.get("b", type=int)
    if not a or not b or a == b:
        return _nostore(jsonify({"ok": False}))
    con = db()
    try:
        rels = [r["rel"] for r in (con.execute("SELECT rel FROM tracks WHERE id=?", (i,)).fetchone() for i in (a, b)) if r]
    finally:
        con.close()
    if len(rels) != 2 or rels[0] == rels[1]:
        return _nostore(jsonify({"ok": False}))
    out = {"ok": False}
    A = B = None
    try:                                                    # costo de transicion (necesita el analisis completo de los dos)
        sc = get_scores(rels)
        A, B = sc.get(rels[0]), sc.get(rels[1])
        if A and B:
            c, tot = parts(A, B)
            out.update(ok=True, cost=round(tot, 3), parts={k: (None if v is None else round(v, 3)) for k, v in c.items()})
    except Exception:  # noqa: BLE001
        pass
    ea, eb = edge_info(rels[0]), edge_info(rels[1])        # bordes: no necesitan el analisis completo
    if ea and eb and ea.get("tail") is not None and eb.get("lead") is not None:
        out.update(edge=True, ea={"tail": ea["tail"], "fade": ea["fade"]}, eb={"lead": eb["lead"], "rise": eb["rise"]})
        out["ok"] = True
    if request.args.get("beats"):                           # Morph: rejilla de pulsos (solo si se pide; cuesta unos cientos de ms por tema, con cache)
        ha = _num((A or {}).get("bpm")) if A else None
        hb = _num((B or {}).get("bpm")) if B else None
        ba, bb = beat_info(rels[0], False, ha), beat_info(rels[1], True, hb)
        out["beats"] = bool(ba and bb)
        if ba and bb:
            out.update(ba=ba, bb=bb, ok=True)
    return _nostore(jsonify(out))
