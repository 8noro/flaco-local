"""Auditoria de FLACs falsos (3.1): revisa los FLAC de la biblioteca publica y dice cuales parecen venir de un MP3 / AAC (o de un archivo de menor calidad).

Que hace (en segundo plano, con prioridad minima, sin dependencias nuevas: ffmpeg + numpy):
  - Por cada FLAC toma 3 ventanas de audio (al 20 %, 50 % y 80 % del tema; OS_FLAC_AUDIT_WIN_S segundos cada una; un tema corto, una sola) y mide en cada una
    el espectro medio. Un MP3 / AAC lleva un filtro pasa-bajos fijo (p. ej. ~16,7 kHz a 128 kbps): al convertirlo a FLAC el corte sigue ahi y es igual en todo
    el tema. Se usa el mismo detector que el de las donaciones (donations.spectrum_cutoff: corte mas brusco entre 12 kHz y Nyquist - 1,5 kHz).
  - Mira tambien la profundidad real: un «24-bit» cuyos 8 bits de abajo son siempre cero es un 16-bit con relleno.
  - Con todo eso da un veredicto (ok / dudoso / sospechoso) y la LISTA DE RAZONES, mas la evidencia cruda (corte y salto de cada ventana y un perfil del
    espectro) para que una persona (o una IA) pueda juzgar sin volver a medir.
  - El admin puede marcar cada tema como «falso» (pide un FLAC mejor a la comunidad) o «bueno» (falso positivo; se ignora el veredicto).
  - Arma un REPORTE completo (Markdown y JSON) que se reescribe solo en cada tanda: <data>/reports/flac_audit.md y .json (y en /api/admin/flacs/report.*).
Limites honestos: un MP3 de 320 kbps (corte ~20 kHz) casi no se distingue del filtro de un conversor, y hay discos viejos con corte natural a 16 kHz.
Por eso el veredicto «sospechoso» exige corte brusco Y repetido en todas las ventanas, y un corte alto (>= 19,5 kHz en 44,1 / 48 kHz) nunca pasa de «dudoso».
Se guarda en library.db (tablas flac_audit y flac_mark). Solo mira la biblioteca publica (Admin Music no entra).
Diagnostico: flaco.py audit-flacs [archivo]   (con archivo: imprime sus medidas; sin archivo: pasada completa en primer plano y escribe el reporte).
"""
from __future__ import annotations

import json
import math
import shutil
import statistics
import subprocess
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from flask import Response, abort, jsonify, request, send_file

from .config import DATA_DIR, FFMPEG, FLAC_AUDIT_ON, FLAC_AUDIT_VER, FLAC_AUDIT_WIN_S, JOBS_MAX, MUSIC_DIR, PTS_BASE, PTS_HIRES, PTS_UPGRADE, PTS_UPGRADE_HIRES, UG, VERSION, log
from .flask_app import app
from .web import _nostore
from .accounts import _err, _int, _json, current_user
from .transcode import _JOBS
from .settings import settings_all, set_setting, upg_all_on, upg_invalidate, upg_on
from .donations import spectrum_cutoff
from .audio_feat import _pub

try:
    import numpy as np
except ImportError:  # sin numpy el servidor anda igual: simplemente no audita
    np = None

VER = FLAC_AUDIT_VER
BATCH = 25                  # temas por tanda antes de reescribir el reporte
NFFT = 4096
MAX_FRAMES = 200            # cuadros por ventana (repartidos parejo)
SILENCE = 1e-4              # ventana con volumen eficaz menor a esto (-80 dBFS) no se analiza
PROF_HZ = (1000, 2000, 4000, 8000, 12000, 14000, 15000, 16000, 17000, 18000, 19000, 20000, 21000, 22000, 24000, 28000, 32000, 40000)
AMBIG_HZ = 19500            # corte a partir de aca (en 44,1 / 48 kHz) puede ser un MP3 de 320 kbps o el filtro de un conversor: nunca pasa de «dudoso»
RANK = {"ok": 0, "dudoso": 1, "sospechoso": 2}
LABEL = {"ok": "bien", "dudoso": "dudoso", "sospechoso": "sospechoso", "na": "no evaluable"}


# ---- medicion ---------------------------------------------------------------------------------------------------
def _ffmpeg_raw(path, start, secs, fmt, mono):
    cmd = [FFMPEG, "-v", "error", "-nostdin"]
    if start > 0:
        cmd += ["-ss", "%.2f" % start]
    cmd += ["-t", "%.2f" % secs, "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-vn"]
    if mono:
        cmd += ["-ac", "1"]
    cmd += ["-f", fmt, "-"]
    nice = shutil.which("nice")
    if nice:
        cmd = [nice, "-n", "19"] + cmd
    r = subprocess.run(cmd, capture_output=True, timeout=300)
    if not r.stdout:
        lines = [x.strip() for x in r.stderr.decode(errors="replace").splitlines() if x.strip()]
        raise RuntimeError(lines[-1][:160] if lines else "ffmpeg no devolvio audio")
    return r.stdout


def _windows(dur):
    """[(inicio, segundos)]: tres ventanas repartidas por el tema; si es corto, una sola."""
    L = float(FLAC_AUDIT_WIN_S)
    if dur and dur >= 3 * L + 15:
        return [(max(0.0, dur * f - L / 2.0), L) for f in (0.2, 0.5, 0.8)]
    return [(0.0, min(dur, 3 * L) if dur else 3 * L)]


def _power(x):
    """Espectro medio de potencia (rfft de NFFT, ventana de Hann) de una ventana mono, o None si es silencio / muy corta."""
    if x.size < NFFT * 16:
        return None
    if float(np.sqrt(np.mean(x.astype(np.float64) ** 2))) < SILENCE:
        return None
    hop = NFFT // 2
    nf = (x.size - NFFT) // hop
    sel = np.linspace(0, nf - 1, min(nf, MAX_FRAMES)).astype(int)
    fr = x[sel[:, None] * hop + np.arange(NFFT)[None, :]] * np.hanning(NFFT).astype(np.float32)
    return (np.abs(np.fft.rfft(fr, axis=1)) ** 2).mean(axis=0)


def _eff_bits(path, wins):
    """Bits que de verdad usa un archivo de mas de 16 bits: 32 menos los ceros de abajo comunes a todas las muestras (varias ventanas, todos los canales).
    None si no se pudo medir (todo en silencio, etc.)."""
    orr = 0
    for st, secs in wins:
        try:
            raw = _ffmpeg_raw(path, st, min(secs, 10.0), "s32le", False)
        except Exception:  # noqa: BLE001
            continue
        v = np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<i4")
        if v.size:
            orr |= int(np.bitwise_or.reduce(v)) & 0xFFFFFFFF
    if not orr:
        return None
    tz = (orr & -orr).bit_length() - 1
    return 32 - tz


def _hint(cut):
    """Que calidad de MP3 / AAC suele cortar a esa frecuencia. Es una PISTA (los codificadores cambian), no un dato.
    Cortes medidos con LAME 3.x sobre ruido rosa: 96k 15,4 / 128k 16,7 / 160k 17,4 / 192k 18,9 / V2 18,8 / 256k 19,6 / 320k 20,2 kHz."""
    if cut < 14500:
        return "muy bajo (MP3 de < 96 kbps, o una fuente muy vieja)"
    if cut < 16000:
        return "compatible con MP3 / AAC de ~96 kbps"
    if cut < 17100:
        return "compatible con MP3 / AAC de ~128 kbps (el corte típico es ≈ 16–17 kHz)"
    if cut < 18100:
        return "compatible con ~160 kbps"
    if cut < 19200:
        return "compatible con ~192 kbps o VBR V2"
    if cut < 19900:
        return "compatible con ~256 kbps (casi indistinguible del filtro de un conversor)"
    if cut < 20700:
        return "compatible con ~320 kbps o VBR V0 (casi indistinguible del filtro de un conversor)"
    return ""


def _khz(hz, d=1):
    return ("%.*f" % (d, hz / 1000.0)).replace(".", ",")


def audit_signal(wins_pw, sr, bits, eff_bits):
    """Veredicto a partir de los espectros de las ventanas. wins_pw: lista de potencias medias (ya sin las ventanas en silencio)."""
    out = {"verdict": "na", "kind": "", "cutoff_hz": None, "drop_db": None, "spread_hz": 0, "nwin": len(wins_pw), "nsig": 0, "nyq": int(sr / 2) if sr else None,
           "sr": sr, "bits": bits, "eff_bits": eff_bits, "hint": "", "reasons": [], "wins": [], "prof": {}}
    if not wins_pw:
        out["reasons"].append("No hay audio analizable (silencio o tema demasiado corto)")
        return out
    ws = []
    for pw in wins_pw:
        res = spectrum_cutoff(10 * np.log10(pw + 1e-20), sr)
        if res is None:
            out["reasons"].append("Frecuencia de muestreo muy baja para este análisis (%s Hz)" % sr)
            return out
        ws.append(res)
    out["wins"] = [[w["cutoff_hz"], w["drop_db"]] for w in ws]
    drops = [w["drop_db"] for w in ws]
    sig = [w for w in ws if w["drop_db"] >= 15]
    pick = sig or [max(ws, key=lambda w: w["drop_db"])]
    cut = int(statistics.median(w["cutoff_hz"] for w in pick))
    dm = float(statistics.median(drops))
    spread = (max(w["cutoff_hz"] for w in sig) - min(w["cutoff_hz"] for w in sig)) if len(sig) > 1 else 0
    consistent = len(sig) == len(ws) and spread <= 700
    out.update(cutoff_hz=cut, drop_db=round(dm, 1), spread_hz=int(spread), nsig=len(sig))
    lvl, why, kinds = "ok", [], []
    if dm >= 25 and consistent:
        lvl = "sospechoso"
    elif dm >= 40:
        lvl = "sospechoso"
    elif dm >= 15:
        lvl = "dudoso"
    elif sig and max(drops) >= 25:
        lvl = "dudoso"
    if lvl != "ok":
        kinds.append("lossy")
        nw = len(ws)
        if len(sig) == nw:
            why.append("Corte brusco en %s kHz (salto de %.0f dB)%s" % (_khz(cut), dm, (", igual en las %d partes analizadas" % nw) if nw > 1 else ""))
        else:
            why.append("Corte brusco en %s kHz (salto de %.0f dB) solo en %d de %d partes analizadas: puede ser el material" % (_khz(cut), max(drops), len(sig), nw))
        if len(sig) > 1 and spread > 700:
            why.append("El corte cambia de lugar entre las partes (%s kHz de diferencia): más típico de música natural que de un filtro fijo" % _khz(spread))
        if sr <= 48000 and cut >= AMBIG_HZ:
            if lvl == "sospechoso":
                lvl = "dudoso"
            why.append("El corte es alto (≥ %s kHz): puede ser un MP3 de 320 kbps o el filtro de un conversor; no concluyente" % _khz(AMBIG_HZ))
        # el resampler por defecto de ffmpeg (swr) baja despacio: el punto mas empinado cae hasta ~4 kHz por encima del Nyquist de origen (medido con 44,1/48 -> 88,2/96 kHz)
        if sr >= 88200 and any(-1300 <= cut - ny <= 4300 for ny in (22050, 24000)):
            kinds = ["upsample"]
            src = "44,1" if cut <= 23000 else ("48" if cut >= 26500 else "44,1 o 48")  # entre medio no se puede distinguir (la bajada del resampler es lenta)
            why.append("Hi-res sin contenido por encima de %s kHz: parece un archivo de %s kHz reescalado a %s kHz" % (_khz(cut), src, _khz(sr, 1)))
        else:
            h = _hint(cut)
            out["hint"] = h
    if bits and bits > 16 and eff_bits is not None and eff_bits <= 16:
        kinds.append("bitdepth")
        why.append("Dice %d bits pero solo usa %d: los de abajo son siempre cero (16 bits con relleno)" % (bits, eff_bits))
        lvl = "sospechoso"
    out.update(verdict=lvl, kind=",".join(kinds), reasons=why)
    # perfil: nivel (dB) del espectro medio de todas las ventanas respecto a 1-4 kHz, en algunas frecuencias fijas
    pw = np.mean(np.stack(wins_pw), axis=0)
    db = 10 * np.log10(pw + 1e-20)
    hz = sr / 2.0 / (len(db) - 1)
    ref = float(np.mean(db[max(1, int(1000 / hz)):int(4000 / hz)]))
    prof = {}
    for f in PROF_HZ:
        k = int(f / hz)
        if f < sr / 2.0 - 3 * hz and k + 8 < len(db):
            prof[str(f)] = int(round(float(np.mean(db[k - 8:k + 9])) - ref))
    out["prof"] = prof
    return out


# ---- nivel de calidad REAL (3.5) ---------------------------------------------------------------------------------
TIER_NAME = {0: "con pérdida o falso", 1: "sin pérdida (calidad CD)", 2: "hi-res verdadero"}


def tier_of(a, lossless=True, mark=None):
    """Nivel de calidad medido, no declarado: 0 = con perdida o FLAC falso, 1 = sin perdida de calidad CD, 2 = hi-res verdadero.
    `a` es el dict de audit_signal (None si no se pudo medir); `lossless` = el codec es sin perdida; `mark` = marca del admin ('fake' / 'ok' / None).
    Hi-res verdadero exige el veredicto «ok» Y pruebas: mas de 16 bits que de verdad se usan (los de abajo no son ceros de relleno) o mas de 48 kHz con
    contenido real por encima (no un 44,1 kHz reescalado). Un «24 bit / 96 kHz» sin esas pruebas vale lo que un CD."""
    if not lossless or mark == "fake":
        return 0
    a = a or {}
    v, bits, eff, sr = a.get("verdict"), a.get("bits") or 0, a.get("eff_bits"), a.get("sr") or 0
    if mark == "ok":
        return 2 if (bits > 16 or sr > 48000) else 1
    if v == "sospechoso":
        return 0
    if v == "ok" and (sr > 48000 or bits > 16) and (bits <= 16 or (eff or 0) > 16):
        return 2
    return 1


def audit_file(path, dur=0.0, sr=0, bits=0):
    """Mide un archivo. dur / sr / bits vienen del escaneo (si faltan se leen con ffprobe). Devuelve el dict de audit_signal. Puede lanzar excepciones."""
    if np is None:
        raise RuntimeError("falta numpy")
    if not sr or not dur or not bits:
        from .donations import ff_probe  # import diferido: donations se carga antes pero ff_probe solo hace falta aca
        pr = ff_probe(path) or {}
        sr, dur, bits = sr or pr.get("sr") or 0, dur or pr.get("dur") or 0, bits or pr.get("bits") or 0
    if not sr:
        raise RuntimeError("no pude leer la frecuencia de muestreo")
    wins = _windows(dur)
    pws = []
    for st, secs in wins:
        raw = _ffmpeg_raw(path, st, secs, "f32le", True)
        pw = _power(np.frombuffer(raw[: len(raw) // 4 * 4], dtype="<f4"))
        if pw is not None:
            pws.append(pw)
    eff = _eff_bits(path, wins) if bits and bits > 16 else None
    return audit_signal(pws, sr, bits, eff)


# ---- base de datos -----------------------------------------------------------------------------------------------
_COLS = ("verdict", "kind", "cutoff_hz", "drop_db", "spread_hz", "nwin", "nsig", "nyq", "sr", "bits", "eff_bits", "hint")


def _store(con, rel, mtime, size, a, err=None):
    a = a or {}
    vals = [rel, VER, mtime, size, time.time(), err] + [a.get(k) for k in _COLS] + [
        json.dumps(a.get("reasons") or [], ensure_ascii=False) if a else None, json.dumps(a.get("wins") or []) if a else None, json.dumps(a.get("prof") or {}) if a else None]
    con.execute("INSERT OR REPLACE INTO flac_audit(rel,ver,mtime,size,ts,err,%s,reasons,wins,prof) VALUES(?,?,?,?,?,?,%s?,?,?)" % (",".join(_COLS), "?," * len(_COLS)), vals)


STATE = {"running": False, "cur": "", "last_err": "", "done_t": deque(maxlen=400), "stop": False, "alive": False, "since": 0.0, "go": False, "waiting": False}
START_DELAY_S = 75          # espera inicial del hilo (que termine el primer escaneo); «Auditar ahora» la salta
KICK = threading.Event()   # despierta al hilo (despues de aprobar una mejora, de marcar, de pedir una pasada nueva)
_RWAIT = {"t": 0.0}
_PENDING = ("FROM tracks t LEFT JOIN flac_audit f ON f.rel=t.rel WHERE t.missing=0 AND t.codec='FLAC' "
            "AND (f.rel IS NULL OR f.ver<>? OR f.mtime IS NOT t.mtime)")


def kick():
    KICK.set()


def _paused(con):
    r = con.execute("SELECT v FROM settings WHERE k='flac_audit_pause'").fetchone()
    return bool(r and r[0] == "1")


def work_batch(limit=BATCH, force=False):
    """Audita hasta `limit` FLAC pendientes (nuevos, cambiados o de una version vieja del analisis). -> cuantos hizo. force=True ignora pausa y carga."""
    con = _pub()
    try:
        if not force and _paused(con):
            return 0
        todo = con.execute("SELECT t.rel,t.dur,t.sr,t.bits,t.mtime,t.size " + _PENDING + " ORDER BY t.album_id, t.disc, t.no, t.id LIMIT ?", (VER, limit)).fetchall()
    finally:
        con.close()
    n = 0
    for t in todo:
        if STATE["stop"]:
            break
        w0 = time.time()
        while not force and len(_JOBS) >= JOBS_MAX and not STATE["stop"] and time.time() - w0 < 60:  # el servidor esta ocupado con lo que piden los usuarios (tope: 60 s por tema, para no quedar esperando para siempre)
            STATE["waiting"] = True
            time.sleep(3)
        STATE["waiting"] = False
        p = MUSIC_DIR / t["rel"]
        STATE["cur"] = t["rel"]
        try:
            if not p.is_file():
                raise FileNotFoundError("el archivo ya no esta")
            a, err = audit_file(p, t["dur"] or 0.0, t["sr"] or 0, t["bits"] or 0), None
        except Exception as e:  # noqa: BLE001 - un tema roto no frena a los demas
            a, err = None, ("%s: %s" % (type(e).__name__, e))[:200]
            STATE["last_err"] = "%s - %s" % (t["rel"], err)
            log.info("flac_audit: %s -> %s", t["rel"], err)
        con = _pub()
        try:
            _store(con, t["rel"], t["mtime"], t["size"], a, err)
            con.commit()
        finally:
            con.close()
        STATE["done_t"].append(time.time())
        n += 1
    STATE["cur"] = ""
    if n:
        upg_invalidate()
    return n


def _cleanup():
    con = _pub()
    try:
        con.execute("DELETE FROM flac_audit WHERE rel NOT IN (SELECT rel FROM tracks)")
        con.execute("DELETE FROM flac_mark WHERE rel NOT IN (SELECT rel FROM tracks)")
        con.commit()
    finally:
        con.close()


def audit_loop():
    """Hilo del servidor: audita lo que falta, de a tandas, reescribe el reporte y duerme cuando no queda nada (se despierta con kick())."""
    if np is None:
        log.warning("flac_audit: numpy no esta instalado: no se auditan los FLAC (pip install numpy)")
        return
    STATE["alive"], STATE["since"] = True, time.time()
    log.info("flac_audit: hilo en marcha, empieza en %d s (o ya mismo con «Auditar ahora»)", START_DELAY_S)
    if KICK.wait(START_DELAY_S):  # que termine el primer escaneo y arranque el analisis de audio
        KICK.clear()
    STATE["go"] = True
    log.info("flac_audit: empieza a auditar")
    while True:
        n = 0
        try:
            STATE["running"] = True
            _cleanup()
            n = work_batch()
            if n or _report_stale():
                write_report_files()
        except Exception:  # noqa: BLE001 - la auditoria nunca debe tumbar al servidor
            log.exception("flac_audit fallo")
            STATE["last_err"] = "el hilo fallo (mira el log del servidor)"
        finally:
            STATE["running"] = False
        if n:
            time.sleep(1)
        else:
            KICK.wait(300)
            KICK.clear()


def ensure_thread():
    """Arranca el hilo si no esta vivo (por ejemplo si murio o si la auditoria se prendio despues). -> True si lo arranco."""
    if STATE["alive"] or np is None or not FLAC_AUDIT_ON:
        return False
    threading.Thread(target=audit_loop, daemon=True, name="flac_audit").start()
    return True


def run_all(say=print):
    """Pasada completa en primer plano (flaco.py audit-flacs)."""
    t0, tot = time.time(), 0
    while True:
        n = work_batch(force=True)
        if not n:
            break
        tot += n
        say("  %d FLAC auditados (%.1f s por tema)" % (tot, (time.time() - t0) / tot))
    _cleanup()
    return tot


# ---- reporte ------------------------------------------------------------------------------------------------------
_FROM = ("FROM flac_audit f JOIN tracks t ON t.rel=f.rel JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id LEFT JOIN flac_mark m ON m.rel=t.rel "
         "WHERE t.missing=0 AND t.codec='FLAC' AND f.ver=? AND f.mtime IS t.mtime")
_SEL = ("SELECT t.id AS tid,t.rel,t.title,t.no,t.disc,a.id AS album_id,a.name AS album,a.year AS year,r.name AS artist,f.err,f.verdict,f.kind,f.cutoff_hz,f.drop_db,"
        "f.spread_hz,f.nwin,f.nsig,f.nyq,f.sr,f.bits,f.eff_bits,f.hint,f.reasons,f.wins,f.prof,f.ts,m.mark,m.note AS mnote,m.author AS mby,m.ts AS mts ")


def eff_verdict(r):
    """Lo que vale para el usuario del panel: la marca del admin manda sobre el veredicto automatico."""
    if r["mark"] == "fake":
        return "falso"
    if r["mark"] == "ok":
        return "bueno"
    return r["verdict"] or "na"


def _row(r, full=False):
    d = {"id": r["tid"], "title": r["title"], "no": r["no"], "disc": r["disc"], "album_id": r["album_id"], "album": r["album"], "year": r["year"], "artist": r["artist"],
         "verdict": r["verdict"], "kind": r["kind"] or "", "cutoff_hz": r["cutoff_hz"], "drop_db": r["drop_db"], "spread_hz": r["spread_hz"], "nwin": r["nwin"],
         "nsig": r["nsig"], "sr": r["sr"], "bits": r["bits"], "eff_bits": r["eff_bits"], "hint": r["hint"] or "", "mark": r["mark"], "note": r["mnote"] or "",
         "err": r["err"], "eff": eff_verdict(r), "reasons": json.loads(r["reasons"] or "[]"), "wins": json.loads(r["wins"] or "[]")}
    if full:
        d["prof"] = json.loads(r["prof"] or "{}")
        d["rel"] = r["rel"]
        d["mark_by"], d["mark_ts"] = r["mby"], r["mts"]
    return d


def _counts(con):
    tot = con.execute("SELECT COUNT(*) FROM tracks WHERE missing=0 AND codec='FLAC'").fetchone()[0]
    c = {"total": tot, "ok": 0, "dudoso": 0, "sospechoso": 0, "na": 0, "failed": 0, "marked_fake": 0, "marked_ok": 0}
    for r in con.execute("SELECT f.verdict, f.err IS NOT NULL AS e, COUNT(*) AS n " + _FROM + " GROUP BY 1,2", (VER,)):
        if r["e"]:
            c["failed"] += r["n"]
        else:
            c[r["verdict"] or "na"] = c.get(r["verdict"] or "na", 0) + r["n"]
    for r in con.execute("SELECT m.mark, COUNT(*) AS n FROM flac_mark m JOIN tracks t ON t.rel=m.rel WHERE t.missing=0 AND t.codec='FLAC' GROUP BY 1"):
        c["marked_" + r["mark"]] = r["n"]
    c["done"] = c["ok"] + c["dudoso"] + c["sospechoso"] + c["na"]
    c["pending"] = max(0, tot - c["done"] - c["failed"])
    return c


def _album_stats(con):
    """Por album: cuantos FLAC hay, cuantos auditados y cuantos de cada veredicto (para saber si es un caso aislado o el album entero)."""
    out = {}
    for r in con.execute("SELECT a.id AS aid, COUNT(*) AS n, SUM(f.verdict='sospechoso') AS s, SUM(f.verdict='dudoso') AS d, SUM(f.verdict='ok') AS o " + _FROM + " GROUP BY a.id", (VER,)):
        out[r["aid"]] = {"audited": r["n"], "s": r["s"] or 0, "d": r["d"] or 0, "o": r["o"] or 0}
    for r in con.execute("SELECT album_id, COUNT(*) AS n FROM tracks WHERE missing=0 AND codec='FLAC' GROUP BY album_id"):
        out.setdefault(r["album_id"], {"audited": 0, "s": 0, "d": 0, "o": 0})["flacs"] = r["n"]
    return out


def album_note(st, tracks):
    """Frase sobre el conjunto del album: ¿todos con el mismo corte (probable transcode del disco entero) o un caso aislado?
    Los temas marcados solo por profundidad de bits (24 bits que usan 16) cuentan como sospechosos pero su «corte» no es evidencia: no entran en el rango de cortes."""
    fl = st.get("flacs") or st["audited"]
    flagged = [t for t in tracks if t["verdict"] in ("sospechoso", "dudoso")]
    if not flagged:
        return ""
    bad = [t for t in flagged if t["cutoff_hz"] and ("lossy" in (t["kind"] or "") or "upsample" in (t["kind"] or ""))]
    if not bad:
        return "%d de %d FLAC con relleno de bits (dicen 24 bits pero usan 16)" % (len(flagged), fl)
    cuts = [t["cutoff_hz"] for t in bad]
    spread = max(cuts) - min(cuts)
    same = "con el mismo corte (≈%s kHz)" % _khz(statistics.median(cuts)) if spread <= 700 else "con cortes distintos (%s–%s kHz)" % (_khz(min(cuts)), _khz(max(cuts)))
    if fl >= 3 and len(bad) >= 0.7 * fl and spread <= 700:
        return "%d de %d FLAC %s: el álbum entero parece transcodificado" % (len(bad), fl, same)
    if len(flagged) == 1 and fl >= 4:
        return "solo 1 de %d FLAC del álbum: caso aislado (¿un tema de otra fuente?)" % fl
    extra = (" (y %d más con relleno de bits)" % (len(flagged) - len(bad))) if len(flagged) > len(bad) else ""
    return "%d de %d FLAC %s%s" % (len(bad), fl, same, extra)


def build_report(con=None, with_ok=False):
    """Todo lo que hay que saber de la auditoria, en un dict (lo usan el reporte JSON, el Markdown y el panel)."""
    own = con is None
    con = _pub() if own else con
    try:
        c = _counts(con)
        ast = _album_stats(con)
        rows = con.execute(_SEL + _FROM + " AND (f.err IS NOT NULL OR f.verdict IN ('sospechoso','dudoso') OR m.mark IS NOT NULL"
                           + (" OR 1" if with_ok else "") + ") ORDER BY r.name COLLATE NOCASE, a.name COLLATE NOCASE, t.disc, t.no, t.id", (VER,)).fetchall()
        errs = con.execute("SELECT t.rel, f.err FROM flac_audit f JOIN tracks t ON t.rel=f.rel WHERE f.err IS NOT NULL AND f.ver=? AND f.mtime IS t.mtime AND t.missing=0 "
                           "ORDER BY t.rel", (VER,)).fetchall()
        # los que no tienen auditoria vigente pero si marca (o que se auditaron antes de que cambiara el archivo) no estan en rows: se listan aparte
        albums, order = {}, []
        for r in rows:
            if r["err"]:
                continue
            d = _row(r, full=True)
            if d["album_id"] not in albums:
                albums[d["album_id"]] = {"id": d["album_id"], "artist": d["artist"], "album": d["album"], "year": d["year"], "tracks": []}
                order.append(d["album_id"])
            albums[d["album_id"]]["tracks"].append(d)
        out_albums = []
        for aid in order:
            al = albums[aid]
            st = ast.get(aid, {"audited": 0, "s": 0, "d": 0, "o": 0})
            al.update(flacs=st.get("flacs", st["audited"]), audited=st["audited"], n_sospechoso=st["s"], n_dudoso=st["d"], n_ok=st["o"], note=album_note(st, al["tracks"]))
            out_albums.append(al)
        by_artist = defaultdict(lambda: {"sospechoso": 0, "dudoso": 0, "albums": set()})
        for al in out_albums:
            for t in al["tracks"]:
                if t["verdict"] in ("sospechoso", "dudoso"):
                    by_artist[al["artist"]][t["verdict"]] += 1
                    by_artist[al["artist"]]["albums"].add(al["album"])
        artists = sorted(({"artist": k, "sospechoso": v["sospechoso"], "dudoso": v["dudoso"], "albums": len(v["albums"])} for k, v in by_artist.items()),
                         key=lambda x: (-(x["sospechoso"] * 2 + x["dudoso"]), x["artist"].lower()))
        return {"generated": time.time(), "version": VERSION, "audit_ver": VER, "counts": c, "albums": out_albums, "artists": artists,
                "errors": [{"rel": e["rel"], "err": e["err"]} for e in errs],
                "rules": {"upgrade_pts": PTS_UPGRADE, "upgrade_hires_pts": PTS_UPGRADE_HIRES, "missing_pts": PTS_BASE, "missing_hires_pts": PTS_HIRES,
                          "upgrades_on": upg_on()}}
    finally:
        if own:
            con.close()


_GUIDE = """## Cómo leer este reporte

- **corte**: frecuencia donde el espectro cae de golpe. Un MP3 / AAC trae un filtro fijo (≈16–17 kHz a 128 kbps, ≈19 kHz a 192, ≈20 kHz a 320) y al convertirlo a FLAC el corte queda igual.
- **salto**: cuántos dB baja el nivel en ese corte (500 Hz de cada lado). Más de 25 dB y repetido en todas las partes del tema es la señal más fuerte; 15–25 dB es dudoso.
- **partes**: corte de cada una de las ventanas analizadas (20 %, 50 % y 80 % del tema). Si el corte es siempre el mismo, es un filtro; si cambia de lugar, es más bien el material.
- **perfil**: nivel del espectro (en dB, respecto a 1–4 kHz) en 14, 16, 18, 20 y 22 kHz. En un transcode, de ahí para arriba hay silencio digital (−70 dB o menos).
- **Falsos positivos conocidos**: discos viejos o masters con filtro natural a ~16 kHz (cintas, algunas digitalizaciones de los 80); filtros de conversor a 20–21 kHz; música electrónica con pasa-bajos a propósito. Por eso un corte alto (≥ 19,5 kHz) nunca pasa de «dudoso», y un álbum donde **todos** los temas cortan igual pesa más que un tema suelto.
- **Marca**: «falso» = un admin lo confirmó (se puede donar uno mejor); «bueno» = falso positivo confirmado (se ignora el veredicto)."""


def render_md(rep):
    c, ru = rep["counts"], rep["rules"]
    ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(rep["generated"]))
    L = ["# Reporte de FLACs falsos — FLACo! %s" % rep["version"], "",
         "_Generado el %s (análisis v%d). Se reescribe solo cada vez que se audita una tanda o cambia una marca._" % (ts, rep["audit_ver"]), "",
         "## Resumen", "",
         "| | |", "|---|---|",
         "| FLAC en la biblioteca | %d |" % c["total"],
         "| Auditados | %d (%d%%) |" % (c["done"], round(100.0 * c["done"] / c["total"]) if c["total"] else 0),
         "| Pendientes / con error de lectura | %d / %d |" % (c["pending"], c["failed"]),
         "| **Sospechosos** | **%d** |" % c["sospechoso"],
         "| Dudosos | %d |" % c["dudoso"],
         "| Bien | %d |" % c["ok"],
         "| No evaluables (silencio, muy cortos) | %d |" % c["na"],
         "| Marcados por un admin como falsos / como buenos | %d / %d |" % (c["marked_fake"], c["marked_ok"]),
         "| Donar una mejora | %s · vale %d pts (+%d si es hi-res) frente a %d pts por un tema nuevo |" % ("activado" if ru["upgrades_on"] else "apagado", ru["upgrade_pts"], ru["upgrade_hires_pts"], ru["missing_pts"]),
         ""]
    if c["pending"]:
        L += ["> ⚠ Faltan %d FLAC por auditar: las cifras de arriba son parciales." % c["pending"], ""]
    L += [_GUIDE, ""]
    if rep["artists"]:
        L += ["## Artistas con más casos", "", "| Artista | Sospechosos | Dudosos | Álbumes |", "|---|---|---|---|"]
        L += ["| %s | %d | %d | %d |" % (a["artist"].replace("|", "/"), a["sospechoso"], a["dudoso"], a["albums"]) for a in rep["artists"][:40]]
        L.append("")
    L += ["## Álbumes y temas", ""]
    if not rep["albums"]:
        L += ["_No hay temas sospechosos ni marcados._", ""]
    for al in rep["albums"]:
        head = "### %s — %s%s" % (al["artist"], al["album"], " (%s)" % al["year"] if al["year"] else "")
        L += [head, "", "_%d FLAC en el álbum · %d auditados · %d sospechosos · %d dudosos · %d bien_%s" % (
            al["flacs"], al["audited"], al["n_sospechoso"], al["n_dudoso"], al["n_ok"], ("  \n**" + al["note"] + "**") if al["note"] else ""), ""]
        for t in al["tracks"]:
            bits = []
            if t["cutoff_hz"] and t["drop_db"] is not None and t["drop_db"] < 15:
                bits.append("sin corte brusco (mayor salto %.0f dB, a %s kHz)" % (t["drop_db"], _khz(t["cutoff_hz"])))
            else:
                if t["cutoff_hz"]:
                    bits.append("corte %s kHz" % _khz(t["cutoff_hz"]))
                if t["drop_db"] is not None:
                    bits.append("salto %.0f dB" % t["drop_db"])
            if t["wins"]:
                bits.append("partes " + " / ".join(_khz(w[0]) for w in t["wins"]) + " kHz")
            pf = t.get("prof") or {}
            if pf:
                bits.append("perfil " + " ".join("%sk:%+d" % (int(k) // 1000, v) for k, v in pf.items() if int(k) in (14000, 16000, 18000, 20000, 22000)))
            bits.append("%s kHz / %s bit%s" % (_khz(t["sr"] or 0), t["bits"] or "?", (" (usa %d)" % t["eff_bits"]) if t["eff_bits"] and t["bits"] and t["eff_bits"] < t["bits"] else ""))
            if t["hint"]:
                bits.append("pista: " + t["hint"])
            mk = {"fake": "marcado FALSO por admin", "ok": "marcado BUENO por admin"}.get(t["mark"])
            lbl = LABEL.get(t["verdict"], t["verdict"] or "?")
            L.append("- `%s` **%s** — **%s**%s · %s" % (("%02d" % t["no"]) if t["no"] else "--", t["title"], lbl, (" (" + mk + (": " + t["note"] if t["note"] else "") + ")") if mk else "", " · ".join(bits)))
            for why in t["reasons"]:
                L.append("  - %s" % why)
        L.append("")
    if rep["errors"]:
        L += ["## No se pudieron leer", ""] + ["- `%s`: %s" % (e["rel"], e["err"]) for e in rep["errors"][:200]] + [""]
    return "\n".join(L)


_REP = {"sig": None}


def _sig(con):
    r = con.execute("SELECT COALESCE(MAX(ts),0), COUNT(*) FROM flac_audit").fetchone()
    m = con.execute("SELECT COALESCE(MAX(ts),0), COUNT(*) FROM flac_mark").fetchone()
    return (r[0], r[1], m[0], m[1], VER, bool(upg_on()))


def _report_stale():
    con = _pub()
    try:
        return _sig(con) != _REP["sig"]
    finally:
        con.close()


def report_dir():
    return DATA_DIR / "reports"


def write_report_files(force=False):
    """Reescribe flac_audit.md y .json (de forma atomica). Si no cambio nada desde la ultima vez, no hace nada. -> dict con las rutas o None."""
    if not force and time.time() - _RWAIT["t"] < 20:
        return None
    con = _pub()
    try:
        sig = _sig(con)
        if not force and sig == _REP["sig"]:
            return None
        rep = build_report(con)
    finally:
        con.close()
    d = report_dir()
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, body in (("flac_audit.md", render_md(rep)), ("flac_audit.json", json.dumps(rep, ensure_ascii=False, indent=1))):
        tmp = d / (name + ".part")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(d / name)
        out[name] = str(d / name)
    _REP["sig"] = sig
    _RWAIT["t"] = time.time()
    return out


# ---- API de admin (la protege el hook de /api/admin) ---------------------------------------------------------------
@app.get("/api/admin/flacs/status")
def api_flacs_status():
    con = _pub()
    try:
        c = _counts(con)
        now = time.time()
        recent = [t for t in STATE["done_t"] if now - t < 600]
        rate = (len(recent) / max(60.0, now - recent[0]) * 60.0) if len(recent) >= 2 else 0.0
        out = {"on": bool(FLAC_AUDIT_ON and np is not None), "numpy": np is not None, "env_on": bool(FLAC_AUDIT_ON), "paused": _paused(con), "ver": VER, "counts": c,
               "cur": STATE["cur"], "last_err": STATE["last_err"], "alive": STATE["alive"], "waiting": STATE["waiting"], "running": STATE["running"],
               "starts_in_s": (max(0, int(START_DELAY_S - (now - STATE["since"]))) if STATE["alive"] and not STATE["go"] else 0), "rate": round(rate, 1), "eta_s": int(c["pending"] / rate * 60) if rate > 0 else None,
               "busy": len(_JOBS) >= JOBS_MAX, "upg_on": upg_on(), "upg_all": upg_all_on(), "ug": bool(UG),
               "rules": {"upgrade": PTS_UPGRADE, "upgrade_hires": PTS_UPGRADE_HIRES, "missing": PTS_BASE, "missing_hires": PTS_HIRES}}
    finally:
        con.close()
    f = report_dir() / "flac_audit.md"
    out["report"] = {"path": str(f), "ts": f.stat().st_mtime if f.is_file() else None}
    return _nostore(jsonify(out))


@app.post("/api/admin/flacs/run")
def api_flacs_run():
    """«Auditar ahora»: salta la espera inicial, despierta al hilo (y lo arranca si no estaba vivo) y le quita la pausa."""
    set_setting("flac_audit_pause", "0")
    started = ensure_thread()
    kick()
    return jsonify({"ok": True, "started": started, "alive": STATE["alive"], "numpy": np is not None, "env_on": bool(FLAC_AUDIT_ON)})


@app.post("/api/admin/flacs/pause")
def api_flacs_pause():
    on = _json().get("on", True) not in (False, 0, "0", "false")
    set_setting("flac_audit_pause", "1" if on else "0")
    if not on:
        kick()
    return jsonify({"ok": True, "paused": on})


@app.post("/api/admin/flacs/retry")
def api_flacs_retry():
    con = _pub()
    try:
        n = con.execute("DELETE FROM flac_audit WHERE err IS NOT NULL").rowcount
        con.commit()
    finally:
        con.close()
    kick()
    return jsonify({"ok": True, "n": n})


@app.post("/api/admin/flacs/reaudit")
def api_flacs_reaudit():
    """Marca todo como viejo: se vuelve a auditar de a poco (mientras tanto siguen valiendo los veredictos de antes)."""
    con = _pub()
    try:
        n = con.execute("UPDATE flac_audit SET ver=0").rowcount
        con.commit()
    finally:
        con.close()
    upg_invalidate()
    kick()
    return jsonify({"ok": True, "n": n})


@app.post("/api/admin/flacs/settings")
def api_flacs_settings():
    d = _json()
    if "upg_on" in d:
        set_setting("upg_on", "1" if d["upg_on"] not in (False, 0, "0", "false") else "0")
        upg_invalidate()
        _REP["sig"] = None
    if "upg_all" in d:
        set_setting("upg_all", "1" if d["upg_all"] not in (False, 0, "0", "false") else "0")
        upg_invalidate()
    return jsonify({"ok": True, "upg_on": upg_on(), "upg_all": upg_all_on()})


_LEVELS = {"flag": "f.verdict IN ('sospechoso','dudoso') AND m.mark IS NULL", "bad": "f.verdict='sospechoso' AND m.mark IS NULL", "warn": "f.verdict='dudoso' AND m.mark IS NULL",
           "ok": "f.verdict='ok' AND m.mark IS NULL", "na": "f.verdict='na' AND m.mark IS NULL", "fake": "m.mark='fake'", "good": "m.mark='ok'", "marked": "m.mark IS NOT NULL",
           "all": "1"}


@app.get("/api/admin/flacs/list")
def api_flacs_list():
    lv = request.args.get("level") or "flag"
    q = (request.args.get("q") or "").strip()
    off, lim = max(0, _int(request.args.get("offset"), 0)), max(1, min(400, _int(request.args.get("limit"), 200)))
    con = _pub()
    try:
        if lv == "err":
            rows = con.execute("SELECT t.id AS tid,t.rel,t.title,t.no,t.disc,a.id AS album_id,a.name AS album,a.year AS year,r.name AS artist,f.err FROM flac_audit f JOIN tracks t ON t.rel=f.rel "
                               "JOIN albums a ON a.id=t.album_id JOIN artists r ON r.id=a.artist_id WHERE f.err IS NOT NULL AND f.ver=? AND f.mtime IS t.mtime AND t.missing=0 "
                               "ORDER BY r.name COLLATE NOCASE, a.name COLLATE NOCASE LIMIT ? OFFSET ?", (VER, lim, off)).fetchall()
            return _nostore(jsonify({"items": [{"id": r["tid"], "title": r["title"], "artist": r["artist"], "album": r["album"], "album_id": r["album_id"], "err": r["err"]} for r in rows],
                                     "total": len(rows), "level": lv}))
        wh = _LEVELS.get(lv, _LEVELS["flag"])
        args = [VER]
        if q:
            wh += " AND (t.title LIKE ? OR a.name LIKE ? OR r.name LIKE ?)"
            args += ["%" + q + "%"] * 3
        total = con.execute("SELECT COUNT(*) " + _FROM + " AND " + wh, args).fetchone()[0]
        rows = con.execute(_SEL + _FROM + " AND " + wh + " ORDER BY r.name COLLATE NOCASE, a.name COLLATE NOCASE, t.disc, t.no, t.id LIMIT ? OFFSET ?", args + [lim, off]).fetchall()
        items = [_row(r) for r in rows]
        ast = _album_stats(con)
    finally:
        con.close()
    notes = {}
    for it in items:
        notes.setdefault(it["album_id"], []).append(it)
    return _nostore(jsonify({"items": items, "total": total, "level": lv,
                             "albums": {str(k): album_note(ast.get(k, {"audited": 0}), v) for k, v in notes.items()}}))


@app.get("/api/admin/flacs/track/<int:tid>")
def api_flacs_track(tid):
    con = _pub()
    try:
        r = con.execute(_SEL + _FROM + " AND t.id=?", (VER, tid)).fetchone()
    finally:
        con.close()
    if not r:
        return _err("Ese tema no está auditado todavía", 404)
    return _nostore(jsonify(_row(r, full=True)))


@app.post("/api/admin/flacs/mark")
def api_flacs_mark():
    """{track_ids:[..] | album_id, mark:'fake'|'ok'|null, note}. Con album_id marca (o desmarca) los temas con veredicto del album; mark=null borra las marcas."""
    d = _json()
    mark = d.get("mark")
    if mark not in ("fake", "ok", None):
        return _err("Marca inválida")
    note = str(d.get("note") or "").strip()[:200] or None
    me = current_user()["id"]
    con = _pub()
    try:
        rels = []
        if d.get("album_id") is not None:
            wh = "t.album_id=? AND t.missing=0 AND t.codec='FLAC'"
            if mark is not None:
                wh += " AND t.rel IN (SELECT f.rel FROM flac_audit f WHERE f.ver=%d AND f.verdict IN ('sospechoso','dudoso'))" % VER
            rels = [r[0] for r in con.execute("SELECT t.rel FROM tracks t WHERE " + wh, (_int(d.get("album_id")),))]
        else:
            ids = [_int(x) for x in (d.get("track_ids") or [])][:500]
            if ids:
                rels = [r[0] for r in con.execute("SELECT rel FROM tracks WHERE codec='FLAC' AND missing=0 AND id IN (%s)" % ",".join("?" * len(ids)), ids)]
        for rel in rels:
            if mark is None:
                con.execute("DELETE FROM flac_mark WHERE rel=?", (rel,))
            else:
                con.execute("INSERT OR REPLACE INTO flac_mark(rel,mark,author,ts,note) VALUES(?,?,?,?,?)", (rel, mark, me, time.time(), note))
        con.commit()
    finally:
        con.close()
    upg_invalidate()
    log.info("FLACs: %s marco %d temas como %s", me, len(rels), mark or "sin marca")
    try:
        write_report_files(force=True)
    except Exception:  # noqa: BLE001
        log.exception("flac_audit: no pude reescribir el reporte")
    return jsonify({"ok": True, "n": len(rels)})


@app.get("/api/admin/flacs/report.md")
def api_flacs_report_md():
    rep = build_report(with_ok=request.args.get("all") == "1")
    r = Response(render_md(rep), content_type="text/markdown; charset=utf-8")
    r.headers["Content-Disposition"] = 'attachment; filename="flac_audit.md"' if request.args.get("dl") == "1" else 'inline; filename="flac_audit.md"'
    return _nostore(r)


@app.get("/api/admin/flacs/report.json")
def api_flacs_report_json():
    rep = build_report(with_ok=request.args.get("all") == "1")
    r = Response(json.dumps(rep, ensure_ascii=False, indent=1), content_type="application/json; charset=utf-8")
    r.headers["Content-Disposition"] = 'attachment; filename="flac_audit.json"' if request.args.get("dl") == "1" else 'inline; filename="flac_audit.json"'
    return _nostore(r)


@app.get("/api/admin/flacs/spec/<int:tid>.png")
def api_flacs_spec(tid):
    """Espectrograma del FLAC de la biblioteca (para juzgar a ojo). Se guarda en <data>/flac_spec/ con el mtime en el nombre: si el archivo cambia, se rehace.
    Se arma en segundo plano (spectro.py): el pedido devuelve el PNG, o 202 «generando», o el motivo real si falla."""
    from .spectro import spec_response  # import diferido: spectro se carga antes, pero asi no depende del orden
    con = _pub()
    try:
        t = con.execute("SELECT rel,mtime FROM tracks WHERE id=? AND missing=0", (tid,)).fetchone()
    finally:
        con.close()
    if not t:
        abort(404)
    src = MUSIC_DIR / t["rel"]
    if not src.is_file():
        return _err("El archivo ya no está", 404)
    d = DATA_DIR / "flac_spec"
    d.mkdir(parents=True, exist_ok=True)
    png = d / ("%d_%d.png" % (tid, int(t["mtime"] or 0)))
    if not png.is_file():
        for old in d.glob("%d_*.png" % tid):
            try:
                old.unlink()
            except OSError:
                pass
    return spec_response(("flac", tid, int(t["mtime"] or 0)), src, png)
