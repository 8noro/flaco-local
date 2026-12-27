"""Analisis de audio (2.5): que tan «movido» e intenso es cada tema, y su huella sonora.

Que hace (todo en segundo plano, con prioridad minima, sin dependencias nuevas: ffmpeg + numpy):
  - Decodifica cada tema de la biblioteca PUBLICA (mono, 22,05 kHz; como mucho OS_ANALYZE_CAP_S segundos, del centro del tema) y mide:
      ritmo      -> BPM (autocorrelacion del flujo espectral, con correccion de octava), claridad del pulso, ataques por segundo
      intensidad -> volumen medio, rango dinamico (LRA), factor de cresta, brillo (centroide / rolloff), graves, flujo espectral
      armonia    -> tonalidad y modo aproximados (perfiles de Krumhansl sobre el cromagrama)
      forma      -> energia del inicio / medio / final y silencio al principio y al final (para ordenar playlists y transiciones)
      huella     -> un vector de ~33 numeros (timbre + ritmo + dinamica) para decir «suena parecido» sin que nadie lo haya escuchado
  - Con eso calcula dos puntajes de 0 a 100 POR BIBLIOTECA (percentiles de tu propia coleccion, con un prior absoluto para bibliotecas chicas):
      move  = movimiento (tempo, pulso, ataques, flujo)         -> «movido o no»
      inten = intensidad (volumen, brillo, poca dinamica)       -> «pesado o suave»
    Son dos ejes distintos: un tema de doom es intenso pero lento.
  - El admin puede marcar temas de referencia («movido» / «tranquilo»): con ellos se ajustan los pesos de `move` a su oido.
Se guarda en library.db (tabla audio_feat). Solo mira la biblioteca publica: Admin Music no entra aca (igual que taste.py).
Diagnostico: flaco.py analyze [archivo]   (con archivo: imprime sus medidas; sin archivo: hace una pasada completa en primer plano).
"""
from __future__ import annotations

import json
import math
import random
import shutil
import sqlite3
import subprocess
import threading
import time
from collections import deque

from flask import jsonify, request

from .config import ANALYZE_CAP_S, ANALYZE_ON, DATA_DIR, FFMPEG, JOBS_MAX, MUSIC_DIR, log
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json
from .transcode import _JOBS

VER = 2                      # 2: octava del tempo corregida (150 ya no sale 75). Sube este numero cuando cambie como se mide: todo se vuelve a analizar solo
SR, NFFT, HOP = 22050, 1024, 256
FPS = SR / HOP               # cuadros de analisis por segundo (~43)
NBANDS = 16                  # bandas tipo mel (40 Hz - 10 kHz) para flujo espectral y huella
BATCH = 40                   # temas por tanda antes de recalcular los puntajes

# columnas numericas de audio_feat (el mismo orden que assets/schema.sql; un test lo verifica)
FEATS = ("dur_a", "bpm", "pulse", "onset", "rms_db", "lra", "crest", "cent", "roll", "flat", "flux", "zcr", "bass", "bright",
         "key", "mode", "kconf", "e_in", "e_mid", "e_out", "lead", "tail")

MOVE_KEYS = ("bpm", "pulse", "onset", "flux")
MOVE_W0 = {"bpm": 0.30, "pulse": 0.25, "onset": 0.25, "flux": 0.20}
INTEN_KEYS = ("rms", "cent", "lra_inv", "crest_inv")
INTEN_W = {"rms": 0.35, "cent": 0.25, "lra_inv": 0.20, "crest_inv": 0.20}
TEMPO_C, TEMPO_S, TEMPO_P = 125.0, 0.4, 0.5   # prior perceptual de la octava del tempo: centro (BPM), ancho (octavas) y peso del soporte medido
PRIOR_N = 20.0               # «pseudo-temas» del prior absoluto: con bibliotecas chicas pesa mucho, con miles casi nada

_KEYS = ("Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si")
_KK_MAJ = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
_KK_MIN = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)

try:
    import numpy as np
except ImportError:  # el servidor sigue andando sin numpy: simplemente no analiza
    np = None


def _pub():
    """Conexion a la biblioteca publica (sin las vistas de Admin Music que db() puede armar)."""
    c = sqlite3.connect(str(DATA_DIR / "library.db"), timeout=30)
    c.row_factory = sqlite3.Row
    return c


# ---- medicion de una senal ---------------------------------------------------------------------------------
_CACHE = {}


def _fbank():
    """Banco de filtros triangulares tipo mel (NBANDS x bins) y mapa bin -> clase de altura (12 x bins)."""
    if "fb" in _CACHE:
        return _CACHE["fb"], _CACHE["cm"]
    nb = NFFT // 2 + 1
    f = np.fft.rfftfreq(NFFT, 1.0 / SR)

    def mel(h):
        return 2595.0 * np.log10(1.0 + h / 700.0)

    def imel(m):
        return 700.0 * (10 ** (m / 2595.0) - 1.0)
    pts = imel(np.linspace(mel(40.0), mel(10000.0), NBANDS + 2))
    fb = np.zeros((NBANDS, nb), dtype=np.float32)
    for i in range(NBANDS):
        lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
        up = (f - lo) / max(1e-9, c - lo)
        dn = (hi - f) / max(1e-9, hi - c)
        fb[i] = np.clip(np.minimum(up, dn), 0.0, None)
    cm = np.zeros((12, nb), dtype=np.float32)
    for k in range(1, nb):
        if 60.0 <= f[k] <= 2000.0:
            cm[int(round(12 * math.log2(f[k] / 440.0) + 69)) % 12, k] = 1.0
    _CACHE["fb"], _CACHE["cm"] = fb, cm
    return fb, cm


def _smooth(v, w):
    w = max(1, int(w))
    return np.convolve(v, np.ones(w) / w, mode="same")


_GROUPS = ((0, 4), (4, 10), (10, NBANDS))  # graves (bombo) / medios / agudos (hi-hats): el pulso se mide por separado y se combina


def _acf(o):
    """Autocorrelacion normalizada (sin el sesgo hacia los lags cortos) de un flujo espectral."""
    n = len(o)
    o = o - _smooth(o, FPS * 2)           # saca la deriva lenta (cambios de volumen)
    o = o - o.mean()
    e = float(np.dot(o, o))
    f = np.fft.rfft(o, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n] / (e + 1e-12)
    ac = ac * n / (n - np.arange(n))
    return np.convolve(ac, (0.25, 0.5, 0.25), mode="same"), e


def _tempo(og):
    """(bpm, pulso) a partir del flujo espectral por grupo de bandas `og` (cuadros x grupos). Autocorrelacion de cada grupo, combinadas
    segun cuanto se mueve cada uno (un hi-hat parejo no tapa al bombo), con prior log-normal alrededor de 120 y refuerzo de multiplos
    (un tema a 60 con golpes cada segundo no se confunde con uno a 120). Se afina con el multiplo mas grande que siga marcado."""
    n = og.shape[0]
    if n < FPS * 8:
        return None, 0.0
    acs, ws = [], []
    for g in range(og.shape[1]):
        v = og[:, g]
        if float(v.std()) < 1e-6:
            continue
        ac, e = _acf(v)
        acs.append(ac)
        ws.append(float(v.std()))
    if not acs:
        return None, 0.0
    ws = np.asarray(ws) / sum(ws)
    ac = sum(w * a for w, a in zip(ws, acs))
    lo, hi = int(FPS * 60.0 / 220.0), min(int(FPS * 60.0 / 40.0), n // 2 - 1)
    lags = np.arange(lo, hi + 1)
    bpm = 60.0 * FPS / lags
    prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 1.0) ** 2)
    enh = ac[lags].copy()
    for mlt, wt in ((2, 0.5), (4, 0.25)):
        ok = lags * mlt < n
        enh[ok] += wt * ac[lags[ok] * mlt]
    l0 = int(lags[int(np.argmax(enh * prior))])
    a, b = max(1, l0 - 1), min(n - 2, l0 + 1)
    l0 = a + int(np.argmax(ac[a:b + 1]))      # el pico real alrededor de l0
    peak0 = float(ac[l0])
    if peak0 <= 0.0:
        return None, 0.0
    # Octava: en el rock el patron se repite cada 2 tiempos (bombo-caja), asi que la autocorrelacion es mas alta en el lag doble y el
    # refuerzo de multiplos arrastra al tempo lento (150 -> 75). Se comparan l0 x2 / x1 / x1/2 / x1/4 por cuanto soporte tienen en la
    # autocorrelacion (relativo al mejor) y por el prior perceptual; gana el de mejor producto.
    cands = []
    for f in (2.0, 1.0, 0.5, 0.25):
        l = int(round(l0 * f))
        if l < lo or l > hi:
            continue
        w = max(1, int(round(l * 0.03)))
        sp = float(ac[max(1, l - w):l + w + 1].max())
        if sp >= 0.05:
            cands.append((l, sp))
    if cands:
        smax = max(sp for _, sp in cands)
        bsc = -1.0
        for l, sp in cands:
            sc = (sp / smax) ** TEMPO_P * math.exp(-0.5 * (math.log2(60.0 * FPS / l / TEMPO_C) / TEMPO_S) ** 2)
            if sc > bsc:
                l0, bsc = l, sc
        a, b = max(1, l0 - 1), min(n - 2, l0 + 1)
        l0 = a + int(np.argmax(ac[a:b + 1]))
    period = float(l0)
    for m in (8, 4, 2):                       # multiplos: el pulso se mide en mas compases = mas resolucion
        c = int(round(l0 * m))
        w = max(2, int(0.5 * m) + 1)
        a, b = c - w, c + w
        if b >= n - 1:
            continue
        j = a + int(np.argmax(ac[a:b + 1]))
        if ac[j] >= 0.6 * float(ac[l0]) and ac[j] > 0.05 and 1 <= j < n - 1:
            y0, y1, y2 = ac[j - 1], ac[j], ac[j + 1]
            den = y0 - 2 * y1 + y2
            d = 0.5 * (y0 - y2) / den if abs(den) > 1e-12 else 0.0
            period = (j + max(-1.0, min(1.0, d))) / m
            break
    return 60.0 * FPS / period, float(max(0.0, min(1.0, peak0)))


def _onsets(o):
    """Cantidad de ataques (picos del flujo espectral) en `o`."""
    if len(o) < 8:
        return 0
    w = max(3, int(0.5 * FPS))
    thr = np.maximum(_smooth(o, w) + 0.8 * float(o.std()), 0.6)  # piso absoluto: un colchon tonal casi sin cambios no tiene ataques
    mid = o[1:-1]
    cand = np.nonzero((mid > o[:-2]) & (mid >= o[2:]) & (mid > thr[1:-1]))[0] + 1
    gap = max(3, int(0.07 * FPS))
    last, cnt = -10 * gap, 0
    for i in cand:
        if i - last >= gap:
            cnt += 1
            last = i
        elif o[i] > o[last]:
            last = i
    return cnt


def _key(chroma):
    c = np.asarray(chroma, dtype=np.float64)
    if c.sum() <= 0:
        return None, None, 0.0
    best = (-2.0, 0, 1)
    for mode, prof in ((1, _KK_MAJ), (0, _KK_MIN)):
        p = np.asarray(prof)
        for k in range(12):
            r = float(np.corrcoef(c, np.roll(p, k))[0, 1])
            if r > best[0]:
                best = (r, k, mode)
    return best[1], best[2], max(0.0, best[0])


def analyze_signal(x, whole=True):
    """x: senal mono float32 a SR Hz -> dict con las medidas (FEATS) y la huella `emb`. `whole`: x es el tema entero (no un recorte)."""
    if np is None:
        raise RuntimeError("numpy no esta instalado")
    x = np.asarray(x, dtype=np.float32)
    if x.size < SR * 4:
        raise ValueError("audio demasiado corto para analizar")
    fb, cm = _fbank()
    freqs = np.fft.rfftfreq(NFFT, 1.0 / SR).astype(np.float32)
    k_lo, k_hi = int(100 / (SR / NFFT)), int(8000 / (SR / NFFT))
    k_bass, k_bright = int(150 / (SR / NFFT)), int(4000 / (SR / NFFT))
    win = np.hanning(NFFT).astype(np.float32)
    nf = 1 + (x.size - NFFT) // HOP
    bands, cent, roll, flat, bass, bright, tot = [], [], [], [], [], [], []
    chroma = np.zeros(12)
    for a in range(0, nf, 1500):
        b = min(nf, a + 1500)
        idx = np.arange(a, b)[:, None] * HOP + np.arange(NFFT)[None, :]
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1))
        pw = mag * mag
        t = pw.sum(1) + 1e-12
        cs = np.cumsum(pw, 1)
        tot.append(t)
        cent.append((pw * freqs).sum(1) / t)
        roll.append(freqs[(cs >= 0.85 * cs[:, -1:]).argmax(1)])
        seg = pw[:, k_lo:k_hi] + 1e-12
        flat.append(np.exp(np.log(seg).mean(1)) / seg.mean(1))
        bass.append(pw[:, :k_bass].sum(1) / t)
        bright.append(pw[:, k_bright:].sum(1) / t)
        bands.append(pw @ fb.T)
        chroma += (mag @ cm.T).sum(0)
    tot, cent, roll, flat = (np.concatenate(v) for v in (tot, cent, roll, flat))
    bass, bright = np.concatenate(bass), np.concatenate(bright)
    ldb = 10.0 * np.log10(np.concatenate(bands) + 1e-10)
    ldb = np.maximum(ldb, ldb.max() - 80.0)
    tdb = 10.0 * np.log10(tot)
    live = tdb > tdb.max() - 50.0           # cuadros que no son silencio
    if live.sum() < 8:
        live[:] = True
    # ritmo
    pd = np.maximum(np.diff(ldb, axis=0), 0.0)
    o = pd.mean(1)
    flux = float(o.mean())
    bpm, pulse = _tempo(np.stack([pd[:, a:b].mean(1) for a, b in _GROUPS], 1))
    pulse *= min(1.0, flux / 0.5)      # un pulso «periodico» en una senal casi sin cambios es ruido numerico, no ritmo
    if pulse < 0.05:
        bpm = None
    dur_a = x.size / SR
    onset = _onsets(o - _smooth(o, FPS * 2) + 0.0) / dur_a
    # nivel y dinamica (dominio del tiempo)
    nb = x.size // HOP
    bp = (x[:nb * HOP].astype(np.float64).reshape(nb, HOP) ** 2).mean(1)
    rms_db = float(10 * np.log10(bp.mean() + 1e-12))
    w = int(3 * FPS)
    lra = 0.0
    if nb >= w + FPS:
        c = np.concatenate([[0.0], np.cumsum(bp)])
        st = ((c[w:] - c[:-w]) / w)[::int(FPS)]
        sdb = 10 * np.log10(st + 1e-12)
        g = sdb[sdb > rms_db - 20.0]
        if g.size >= 3:
            lra = float(np.percentile(g, 95) - np.percentile(g, 10))
    crest = float(20 * np.log10(float(np.abs(x).max()) + 1e-9) - rms_db)
    zcr = float(np.count_nonzero(np.diff(np.signbit(x))) / x.size)
    key, mode, kconf = _key(chroma)
    r = {"dur_a": dur_a, "bpm": bpm, "pulse": pulse, "onset": onset, "rms_db": rms_db, "lra": lra, "crest": crest,
         "cent": float(cent[live].mean()), "roll": float(roll[live].mean()), "flat": float(flat[live].mean()), "flux": flux,
         "zcr": zcr, "bass": float(bass[live].mean()), "bright": float(bright[live].mean()),
         "key": key, "mode": mode, "kconf": kconf, "e_in": None, "e_mid": None, "e_out": None, "lead": None, "tail": None}
    if whole and nb >= 30:
        t3 = nb // 3
        pdb = 10 * np.log10(bp + 1e-12)
        for k, sl in (("e_in", slice(0, t3)), ("e_mid", slice(t3, 2 * t3)), ("e_out", slice(2 * t3, nb))):
            r[k] = float(10 * np.log10(bp[sl].mean() + 1e-12) - rms_db)
        on = np.nonzero(pdb > -55.0)[0]
        r["lead"] = float(on[0] * HOP / SR) if on.size else None
        r["tail"] = float((nb - 1 - on[-1]) * HOP / SR) if on.size else None
    bm = ldb[live].mean(0)
    bs = ldb[live].std(0)
    emb = [float(v) for v in (bm - bm.mean())] + [float(bs[i:i + 4].mean()) for i in range(0, NBANDS, 4)]
    emb += [math.log10(max(r["cent"], 1.0)), math.log10(max(r["roll"], 1.0)), r["flat"], flux, zcr, r["bass"], r["bright"],
            math.log2(bpm / 120.0) if bpm else 0.0, pulse, onset, rms_db, lra, crest]
    r["emb"] = [round(v, 3) for v in emb]
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if k != "emb"} | {"emb": r["emb"]}


def decode(path, dur=0.0):
    """Mono a SR Hz, float32. Para temas largos solo el centro (OS_ANALYZE_CAP_S). Con `nice` para no pelear con el servidor."""
    cmd = [FFMPEG, "-v", "error", "-nostdin"]
    if dur and dur > ANALYZE_CAP_S:
        cmd += ["-ss", "%.1f" % ((dur - ANALYZE_CAP_S) / 2.0)]
    cmd += ["-t", str(ANALYZE_CAP_S), "-protocol_whitelist", "file,pipe", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    nice = shutil.which("nice")
    if nice:
        cmd = [nice, "-n", "19"] + cmd
    r = subprocess.run(cmd, capture_output=True, timeout=300)
    buf = r.stdout[: len(r.stdout) // 4 * 4]
    if not buf:
        lines = [x.strip() for x in r.stderr.decode(errors="replace").splitlines() if x.strip()]
        raise RuntimeError(lines[-1][:160] if lines else "ffmpeg no devolvio audio")
    return np.frombuffer(buf, dtype="<f4")


def analyze_file(path, dur=0.0):
    return analyze_signal(decode(path, dur), whole=not (dur and dur > ANALYZE_CAP_S))


# ---- puntajes: move / inten -----------------------------------------------------------------------------------
def _clip01(v):
    return np.clip(v, 0.0, 1.0)


def _blend(v, absv):
    """Percentil dentro de la biblioteca mezclado con un prior absoluto (pesa PRIOR_N temas). v con nan -> neutro 0.5."""
    ok = ~np.isnan(v)
    n = int(ok.sum())
    out = np.full(v.shape, 0.5)
    if n == 0:
        return out
    sv = np.sort(v[ok])
    rank = (np.searchsorted(sv, v[ok], "left") + np.searchsorted(sv, v[ok], "right")) / 2.0 / n
    out[ok] = (n * rank + PRIOR_N * absv[ok]) / (n + PRIOR_N)
    return out


def _parts(rows):
    """rows -> (matriz de percentiles para move (n x 4), idem para inten (n x 4)). nan = sin dato."""
    def col(k):
        return np.array([np.nan if r[k] is None else float(r[k]) for r in rows], dtype=float)
    bpm, pulse, onset, flux = col("bpm"), col("pulse"), col("onset"), col("flux")
    rms, cent, lra, crest = col("rms_db"), col("cent"), col("lra"), col("crest")
    conf = _clip01(np.nan_to_num(pulse, nan=0.0) / 0.3)
    pb = _blend(bpm, _clip01((bpm - 60.0) / 90.0))
    pb = 0.5 + (pb - 0.5) * conf            # un BPM dudoso casi no mueve el puntaje
    mv = np.stack([pb, _blend(pulse, _clip01(pulse / 0.6)), _blend(onset, _clip01(onset / 6.0)), _blend(flux, _clip01(flux / 2.5))], 1)
    iv = np.stack([_blend(rms, _clip01((rms + 30.0) / 24.0)), _blend(cent, _clip01((cent - 800.0) / 2700.0)),
                   1.0 - _blend(lra, _clip01(lra / 14.0)), 1.0 - _blend(crest, _clip01((crest - 8.0) / 12.0))], 1)
    return mv, iv


def move_weights(con=None):
    own = con is None
    con = con or _pub()
    try:
        r = con.execute("SELECT v FROM settings WHERE k='audio_move_w'").fetchone()
    finally:
        if own:
            con.close()
    try:
        w = json.loads(r[0]) if r else None
        if w and all(k in w for k in MOVE_KEYS):
            return {k: float(w[k]) for k in MOVE_KEYS}
    except (ValueError, TypeError):
        pass
    return dict(MOVE_W0)


def label(move):
    if move is None:
        return None
    return "Tranquilo" if move < 30 else ("Suave" if move < 50 else ("Movido" if move < 70 else "Muy movido"))


def fit_weights(con, mv=None, rels=None):
    """Ajusta los pesos de `move` con las referencias del admin: cada feature pesa segun cuanto separa a los «movido» de los «tranquilo»,
    mezclado con los pesos de fabrica (con pocas referencias casi no cambia nada). -> dict con pesos, aciertos o None si faltan ejemplos."""
    refs = {r["rel"]: r["label"] for r in con.execute(
        "SELECT r.rel,r.label FROM audio_ref r JOIN audio_feat f ON f.rel=r.rel WHERE f.ver=? AND f.err IS NULL", (VER,))}
    pos, neg = [k for k, v in refs.items() if v == 1], [k for k, v in refs.items() if v == 0]
    if len(pos) < 3 or len(neg) < 3:
        info = {"w": dict(MOVE_W0), "n": len(refs), "pos": len(pos), "neg": len(neg), "acc": None, "fitted": False}
        con.execute("DELETE FROM settings WHERE k='audio_move_w'")
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('audio_fit',?)", (json.dumps(info),))
        return info
    if mv is None:
        rows = con.execute("SELECT * FROM audio_feat WHERE ver=? AND err IS NULL", (VER,)).fetchall()
        rels, (mv, _) = [r["rel"] for r in rows], _parts(rows)
    ix = {r: i for i, r in enumerate(rels)}
    P = np.array([mv[ix[r]] for r in pos]), np.array([mv[ix[r]] for r in neg])
    d = np.maximum(0.0, P[0].mean(0) - P[1].mean(0))
    w0 = np.array([MOVE_W0[k] for k in MOVE_KEYS])
    if d.sum() > 1e-6:
        a = len(refs) / (len(refs) + 20.0)
        w = (1 - a) * w0 + a * d / d.sum()
    else:
        w = w0
    w = w / w.sum()
    sp, sn = P[0] @ w, P[1] @ w
    acc = float(np.mean(sp[:, None] > sn[None, :]))
    wd = {k: round(float(v), 4) for k, v in zip(MOVE_KEYS, w)}
    info = {"w": wd, "n": len(refs), "pos": len(pos), "neg": len(neg), "acc": round(acc, 3), "fitted": True}
    con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('audio_move_w',?)", (json.dumps(wd),))
    con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('audio_fit',?)", (json.dumps(info),))
    return info


def rescore():
    """Recalcula move / inten de toda la biblioteca analizada (barato: unos milisegundos por cada mil temas)."""
    if np is None:
        return None
    con = _pub()
    try:
        rows = con.execute("SELECT * FROM audio_feat WHERE ver=? AND err IS NULL", (VER,)).fetchall()
        if not rows:
            return None
        mv, iv = _parts(rows)
        fit = fit_weights(con, mv, [r["rel"] for r in rows])
        w = np.array([fit["w"][k] for k in MOVE_KEYS])
        wi = np.array([INTEN_W[k] for k in INTEN_KEYS])
        move, inten = 100.0 * (mv @ w), 100.0 * (iv @ wi)
        con.executemany("UPDATE audio_feat SET move=?,inten=? WHERE rel=?",
                        [(round(float(a), 1), round(float(b), 1), r["rel"]) for a, b, r in zip(move, inten, rows)])
        con.commit()
        sound_dirty()
        return fit
    finally:
        con.close()


# ---- segundo plano ---------------------------------------------------------------------------------------------
STATE = {"running": False, "cur": "", "last_err": "", "t0": 0.0, "done_t": deque(maxlen=400), "stop": False}
_LOCK = threading.Lock()

_PENDING = ("FROM tracks t LEFT JOIN audio_feat f ON f.rel=t.rel WHERE t.missing=0 "
            "AND (f.rel IS NULL OR f.ver<>? OR f.mtime IS NOT t.mtime)")


def _paused(con):
    r = con.execute("SELECT v FROM settings WHERE k='audio_pause'").fetchone()
    return bool(r and r[0] == "1")


def _store(con, rel, mtime, size, feats, err=None):
    cols = ["rel", "ver", "mtime", "size", "ts", "err", "emb"] + list(FEATS)
    vals = [rel, VER, mtime, size, time.time(), err, json.dumps(feats["emb"]) if feats else None] + [(feats or {}).get(k) for k in FEATS]
    con.execute("INSERT OR REPLACE INTO audio_feat(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))), vals)


def work_batch(limit=BATCH, force=False):
    """Analiza hasta `limit` temas pendientes. -> cuantos hizo. force=True ignora la pausa y que haya transcodes (modo CLI)."""
    con = _pub()
    try:
        if not force and _paused(con):
            return 0
        todo = con.execute("SELECT t.rel,t.dur,t.mtime,t.size " + _PENDING + " ORDER BY t.id LIMIT ?", (VER, limit)).fetchall()
    finally:
        con.close()
    n = 0
    for t in todo:
        if STATE["stop"]:
            break
        while not force and len(_JOBS) >= JOBS_MAX and not STATE["stop"]:  # el servidor esta ocupado con lo que piden los usuarios
            time.sleep(3)
        p = MUSIC_DIR / t["rel"]
        STATE["cur"] = t["rel"]
        try:
            if not p.is_file():
                raise FileNotFoundError("el archivo ya no esta")
            feats, err = analyze_file(p, t["dur"] or 0.0), None
        except Exception as e:  # noqa: BLE001 - un tema roto no frena a los demas
            feats, err = None, ("%s: %s" % (type(e).__name__, e))[:200]
            STATE["last_err"] = "%s - %s" % (t["rel"], err)
            log.info("audio_feat: %s -> %s", t["rel"], err)
        con = _pub()
        try:
            _store(con, t["rel"], t["mtime"], t["size"], feats, err)
            con.commit()
        finally:
            con.close()
        STATE["done_t"].append(time.time())
        n += 1
    STATE["cur"] = ""
    return n


def _cleanup():
    con = _pub()
    try:
        con.execute("DELETE FROM audio_feat WHERE rel NOT IN (SELECT rel FROM tracks)")
        con.execute("DELETE FROM audio_ref WHERE rel NOT IN (SELECT rel FROM tracks)")
        con.commit()
    finally:
        con.close()


def analyze_loop():
    """Hilo del servidor: analiza lo que falta (temas nuevos o cambiados), de a tandas, y duerme cuando no queda nada."""
    if np is None:
        log.warning("audio_feat: numpy no esta instalado: no se analiza el audio (pip install numpy)")
        return
    time.sleep(45)  # que termine el primer escaneo
    while True:
        n = 0
        try:
            STATE["running"] = True
            _cleanup()
            n = work_batch()
            if n:
                rescore()
        except Exception:  # noqa: BLE001 - el analisis nunca debe tumbar al servidor
            log.exception("audio_feat fallo")
        finally:
            STATE["running"] = False
        time.sleep(2 if n else 300)


def run_all(say=print):
    """Pasada completa en primer plano (flaco.py analyze)."""
    t0, tot = time.time(), 0
    while True:
        n = work_batch(force=True)
        if not n:
            break
        tot += n
        say("  %d temas analizados (%.1f s por tema)" % (tot, (time.time() - t0) / tot))
        rescore()
    fit = rescore()
    return tot, fit


# ---- API de admin (la protege el hook de /api/admin) -------------------------------------------------------------
def _counts(con):
    tot = con.execute("SELECT COUNT(*) FROM tracks WHERE missing=0").fetchone()[0]
    done = con.execute("SELECT COUNT(*) FROM tracks t JOIN audio_feat f ON f.rel=t.rel WHERE t.missing=0 AND f.ver=? AND f.err IS NULL "
                       "AND f.mtime IS t.mtime", (VER,)).fetchone()[0]
    bad = con.execute("SELECT COUNT(*) FROM tracks t JOIN audio_feat f ON f.rel=t.rel WHERE t.missing=0 AND f.ver=? AND f.err IS NOT NULL "
                      "AND f.mtime IS t.mtime", (VER,)).fetchone()[0]
    return tot, done, bad


def _hist(con, col):
    h = [0] * 10
    for r in con.execute("SELECT CAST(%s/10 AS INTEGER) b, COUNT(*) n FROM audio_feat WHERE ver=? AND err IS NULL AND %s IS NOT NULL GROUP BY b" % (col, col), (VER,)):
        h[max(0, min(9, r["b"]))] += r["n"]
    return h


@app.get("/api/admin/audio/status")
def api_audio_status():
    con = _pub()
    try:
        tot, done, bad = _counts(con)
        now = time.time()
        recent = [t for t in STATE["done_t"] if now - t < 600]
        rate = (len(recent) / max(60.0, now - recent[0]) * 60.0) if len(recent) >= 2 else 0.0
        pend = max(0, tot - done - bad)
        fr = con.execute("SELECT v FROM settings WHERE k='audio_fit'").fetchone()
        try:
            fit = json.loads(fr[0]) if fr else None
        except ValueError:
            fit = None
        fit = fit or {"w": dict(MOVE_W0), "n": 0, "pos": 0, "neg": 0, "acc": None, "fitted": False}
        out = {"on": bool(ANALYZE_ON and np is not None), "numpy": np is not None, "paused": _paused(con), "ver": VER, "total": tot, "done": done,
               "failed": bad, "pending": pend, "cur": STATE["cur"], "last_err": STATE["last_err"], "rate": round(rate, 1),
               "eta_s": int(pend / rate * 60) if rate > 0 else None, "move_hist": _hist(con, "move"), "inten_hist": _hist(con, "inten"),
               "ref": fit, "weights": move_weights(con), "busy": len(_JOBS) >= JOBS_MAX}
    finally:
        con.close()
    return _nostore(jsonify(out))


@app.post("/api/admin/audio/pause")
def api_audio_pause():
    on = _json().get("on", True) not in (False, 0, "0", "false")
    con = _pub()
    try:
        con.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('audio_pause',?)", ("1" if on else "0",))
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True, "paused": on})


@app.post("/api/admin/audio/retry")
def api_audio_retry():
    con = _pub()
    try:
        n = con.execute("DELETE FROM audio_feat WHERE err IS NOT NULL").rowcount
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True, "n": n})


@app.post("/api/admin/audio/reanalyze")
def api_audio_reanalyze():
    """Marca todo como viejo: se vuelve a analizar de a poco (mientras tanto siguen valiendo los puntajes de antes)."""
    con = _pub()
    try:
        n = con.execute("UPDATE audio_feat SET ver=0").rowcount
        con.commit()
    finally:
        con.close()
    return jsonify({"ok": True, "n": n})


_JOIN = ("FROM audio_feat f JOIN tracks t ON t.rel=f.rel JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id "
         "WHERE f.ver=? AND f.err IS NULL AND f.move IS NOT NULL")


def _row(r, ref=None):
    return {"id": r["id"], "title": r["title"], "album": r["album"], "artist": r["artist"], "move": r["move"], "inten": r["inten"],
            "label": label(r["move"]), "bpm": round(r["bpm"]) if r["bpm"] else None, "ref": ref}


@app.get("/api/admin/audio/extremes")
def api_audio_extremes():
    n = max(3, min(_int(request.args.get("n"), 8), 30))
    con = _pub()
    try:
        out = {}
        for k in ("move", "inten"):
            for nm, od in (("top", "DESC"), ("low", "ASC")):
                q = "SELECT t.id,t.title,a.name album,r.name artist,f.move,f.inten,f.bpm " + _JOIN + " ORDER BY f.%s %s LIMIT ?" % (k, od)
                out["%s_%s" % (k, nm)] = [_row(r) for r in con.execute(q, (VER, n))]
    finally:
        con.close()
    return _nostore(jsonify(out))


@app.get("/api/admin/audio/sample")
def api_audio_sample():
    """Temas para calibrar: repartidos de menos a mas movido y sin etiquetar todavia."""
    n = max(4, min(_int(request.args.get("n"), 12), 30))
    con = _pub()
    try:
        rows = con.execute("SELECT t.id,t.title,a.name album,r.name artist,f.move,f.inten,f.bpm,f.rel " + _JOIN +
                           " AND f.rel NOT IN (SELECT rel FROM audio_ref) ORDER BY f.move", (VER,)).fetchall()
        refs = con.execute("SELECT t.id,t.title,a.name album,r.name artist,f.move,f.inten,f.bpm,x.label ref FROM audio_ref x "
                           "JOIN audio_feat f ON f.rel=x.rel JOIN tracks t ON t.rel=f.rel JOIN albums a ON a.id=t.album_id "
                           "JOIN artists r ON r.id=a.artist_id WHERE f.ver=? AND f.err IS NULL ORDER BY x.ts DESC LIMIT 40", (VER,)).fetchall()
    finally:
        con.close()
    pick = []
    if rows:
        k = min(n, len(rows))
        step = len(rows) / float(k)
        for i in range(k):  # un tema al azar de cada tramo (los tramos no se pisan: no se repiten)
            lo = int(i * step)
            pick.append(rows[random.randrange(lo, max(lo + 1, int((i + 1) * step)))])
    return _nostore(jsonify({"items": [_row(r) for r in pick], "refs": [_row(r, r["ref"]) for r in refs]}))


@app.post("/api/admin/audio/ref")
def api_audio_ref():
    d = _json()
    tid, lb = _int(d.get("track_id")), d.get("label")
    con = _pub()
    try:
        t = con.execute("SELECT rel FROM tracks WHERE id=?", (tid,)).fetchone()
        if not t:
            return _err("No existe ese tema", 404)
        if lb is None:
            con.execute("DELETE FROM audio_ref WHERE rel=?", (t["rel"],))
        else:
            con.execute("INSERT OR REPLACE INTO audio_ref(rel,label,ts) VALUES(?,?,?)", (t["rel"], 1 if lb in (1, True, "1") else 0, time.time()))
        con.commit()
    finally:
        con.close()
    fit = rescore()
    return jsonify({"ok": True, "ref": fit})


@app.get("/api/admin/audio/track/<int:tid>")
def api_audio_track(tid):
    con = _pub()
    try:
        r = con.execute("SELECT f.*,t.title FROM audio_feat f JOIN tracks t ON t.rel=f.rel WHERE t.id=?", (tid,)).fetchone()
    finally:
        con.close()
    if not r:
        return _err("Ese tema todavia no se analizo", 404)
    j = {k: r[k] for k in r.keys() if k not in ("emb", "rel")}
    j["emb"] = json.loads(r["emb"]) if r["emb"] else None
    j["label"] = label(r["move"])
    if r["key"] is not None:
        j["tone"] = "%s %s" % (_KEYS[r["key"]], "mayor" if r["mode"] else "menor")
    return _nostore(jsonify(j))


# ---- lectura para el resto del motor (Tandas 2 y 3) --------------------------------------------------------------
def get_scores(rels=None):
    """{rel: {move, inten, bpm, key, mode}} de lo ya analizado (si rels es None, todo)."""
    con = _pub()
    try:
        q = "SELECT rel,move,inten,bpm,key,mode,e_in,e_mid,e_out,lead,tail FROM audio_feat WHERE ver=? AND err IS NULL AND move IS NOT NULL"
        rows = con.execute(q, (VER,)).fetchall()
    finally:
        con.close()
    want = set(rels) if rels is not None else None
    return {r["rel"]: {k: r[k] for k in r.keys() if k != "rel"} for r in rows if want is None or r["rel"] in want}


# ---- indice «suena parecido» para el motor de gustos (taste.py) ----------------------------------------------------
# La huella (emb, 33 numeros) se normaliza por biblioteca (z-score), se pondera por grupos y se deja de largo 1: el producto punto es el
# coseno. Con numpy, comparar un tema contra toda la biblioteca es una multiplicacion matriz x vector (milisegundos por cada mil temas).
EMB_N = 33
_EW = np.array([0.6] * 16 + [0.5] * 4 + [0.7] * 7 + [0.9] * 3 + [0.6] * 3, dtype=np.float32) if np is not None else None  # timbre, variacion, espectro, ritmo, dinamica
SOUND_MIN = 12               # con menos temas analizados el z-score no dice nada: no hay indice
SOUND_TTL = 600.0
_SIDX = {"ts": 0.0, "v": None}
_SLOCK = threading.Lock()


class SoundIndex:
    """rels[i] <-> fila i de E (n x 33, largo 1). move / inten / bpm: vectores (nan = sin dato)."""

    def __init__(self, rels, E, move, inten, bpm):
        self.rels, self.E, self.move, self.inten, self.bpm = rels, E, move, inten, bpm
        self.row = {r: i for i, r in enumerate(rels)}

    def sims(self, vec):
        """Coseno de `vec` (ya normalizado) contra toda la biblioteca."""
        return self.E @ vec

    def vec_of(self, rel):
        i = self.row.get(rel)
        return None if i is None else self.E[i]

    @staticmethod
    def scaled(sims, lo=70.0, hi=99.5):
        """Coseno -> 0..1 anclado en percentiles de ESE vector contra toda la biblioteca (lo = percentil que vale 0, hi = el que vale 1).
        No depende de como se reparta la biblioteca (pocos clusteres grandes o muchos chicos)."""
        a, b = np.percentile(sims, (lo, hi))
        return np.clip((sims - a) / max(float(b - a), 1e-6), 0.0, 1.0)


def sound_dirty():
    _SIDX["ts"] = 0.0


def _build_sound():
    con = _pub()
    try:
        rows = con.execute("SELECT rel,emb,move,inten,bpm FROM audio_feat WHERE ver=? AND err IS NULL AND emb IS NOT NULL AND move IS NOT NULL",
                           (VER,)).fetchall()
    finally:
        con.close()
    rels, vecs, mv, iv, bp = [], [], [], [], []
    for r in rows:
        try:
            e = json.loads(r["emb"])
        except (ValueError, TypeError):
            continue
        if not isinstance(e, list) or len(e) != EMB_N:
            continue
        rels.append(r["rel"])
        vecs.append(e)
        mv.append(np.nan if r["move"] is None else r["move"])
        iv.append(np.nan if r["inten"] is None else r["inten"])
        bp.append(np.nan if r["bpm"] is None else r["bpm"])
    if len(rels) < SOUND_MIN:
        return None
    X = np.asarray(vecs, dtype=np.float32)
    X = np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)
    sd = X.std(0)
    sd[sd < 1e-6] = 1.0
    Z = np.clip((X - X.mean(0)) / sd, -3.0, 3.0) * _EW
    nrm = np.linalg.norm(Z, axis=1, keepdims=True)
    nrm[nrm < 1e-6] = 1.0
    return SoundIndex(rels, (Z / nrm).astype(np.float32), np.asarray(mv, dtype=np.float32), np.asarray(iv, dtype=np.float32),
                      np.asarray(bp, dtype=np.float32))


def sound_index():
    """Indice de similitud sonora de lo ya analizado (cacheado ~10 min; se invalida solo cuando se recalculan los puntajes).
    None si no hay numpy o todavia hay muy pocos temas analizados: quien lo usa tiene que andar igual sin el."""
    if np is None:
        return None
    if _SIDX["v"] is not None and time.time() - _SIDX["ts"] < SOUND_TTL:
        return _SIDX["v"]
    with _SLOCK:
        if _SIDX["v"] is None or time.time() - _SIDX["ts"] >= SOUND_TTL:
            try:
                _SIDX["v"] = _build_sound()
            except Exception:  # noqa: BLE001 - el motor de gustos nunca debe caerse por el audio
                log.exception("audio_feat: no pude armar el indice sonoro")
                _SIDX["v"] = None
            _SIDX["ts"] = time.time()
    return _SIDX["v"]
