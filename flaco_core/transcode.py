"""Transcodeo con ffmpeg y cache en disco; album continuo como UN solo stream."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

import mutagen
from flask import abort

from .config import CACHE_GB, FFMPEG, JOBS_MAX, LIVE_STREAM, LOSSLESS, NATIVE_EXT, RESCAN_S, _env, log
from .db import _adm_spawn, _mdir, cache_dir, db
from .queries import TRACK_ORDER, TRACK_Q, src_ext
from .quality import LADDER_BY_ID, options_for


# ----------------------------------------------------------------------------
# Transcodeo (ffmpeg) con cache en disco, trabajos deduplicados
# ----------------------------------------------------------------------------
class Job:
    def __init__(self, bg=False):
        self.ev = threading.Event()
        self.err = None
        self.t0 = time.time()   # cuando se pidio
        self.run = None         # cuando empezo a correr ffmpeg (None = en fila esperando un lugar)
        self.pct = 0.0          # progreso (0-99) de armado del stream unico de un album
        self.exp = 0.0          # duracion total esperada (s), para calcular el progreso
        self.bg = bg            # prioridad baja (precalentar, armado en segundo plano): nunca ocupa el ultimo lugar libre
        # Streaming en vivo (solo trabajos de renditions que escriben a una tuberia):
        self.cv = threading.Condition()
        self.live = None        # None = todavia no se sabe, True = hay bytes para ir leyendo de `part`, False = este trabajo no sale en vivo
        self.live_done = False  # ffmpeg termino bien: lo escrito en `part` esta completo
        self.part = None        # archivo con los bytes que salen por la tuberia (sin seek: es lo que se manda en vivo)
        self.written = 0        # bytes ya escritos en `part`


class _PrioSem:
    """Lugares de ffmpeg con prioridades: lo que pide el usuario (bg=False) puede usar todos; lo de fondo (bg=True) nunca ocupa el ultimo
    lugar libre y, ademas, espera mientras haya alguien del usuario en fila. Un trabajo de fondo que pasa a ser pedido por el usuario
    se asciende (job.bg = False + promote())."""

    def __init__(self, n):
        self.n = max(1, int(n))
        self.bg_max = max(1, self.n - 1)
        self.run = 0
        self.bg_run = 0
        self.waiting = set()   # trabajos esperando lugar (se mira job.bg en vivo: asi un ascenso se nota al instante)
        self.cv = threading.Condition()

    def acquire(self, job):
        """Espera un lugar. Devuelve si se tomo como trabajo de fondo (hay que pasarlo a release)."""
        with self.cv:
            self.waiting.add(job)
            try:
                while True:
                    if job.bg:
                        if (self.run < self.n and self.bg_run < self.bg_max
                                and not any(not j.bg for j in self.waiting if j is not job)):
                            break
                    elif self.run < self.n:
                        break
                    self.cv.wait(1.0)
            finally:
                self.waiting.discard(job)
            bg = bool(job.bg)
            self.run += 1
            if bg:
                self.bg_run += 1
            self.cv.notify_all()
            return bg

    def release(self, bg):
        with self.cv:
            self.run -= 1
            if bg:
                self.bg_run -= 1
            self.cv.notify_all()

    def promote(self, job):
        job.bg = False
        with self.cv:
            self.cv.notify_all()


_JOBS = {}
_JL = threading.Lock()
_SEM = _PrioSem(JOBS_MAX)


def rendition_path(tr, q):
    import hashlib
    key = hashlib.sha1(("%s|%s|%s|%s|1" % (tr["rel"], tr["mtime"], tr["size"], q["id"])).encode()).hexdigest()
    return cache_dir() / "r" / key[:2] / ("%s.%s" % (key, q["ext"]))


# ---- Limite de la cache --------------------------------------------------------------------------------------
# Antes se recorria TODA la cache (rglob + stat de cada archivo) despues de cada trabajo. Ahora se lleva el total de bytes en memoria y
# solo se recorre el disco: la primera vez, cuando el total pasa del limite (como mucho una vez por minuto) y cada tanto para corregir
# desvios (archivos que alguien borro a mano, portadas que no pasan por aca).
PRUNE_MIN_S = 60
PRUNE_RECOUNT_S = 1800
_PR = {"bytes": None, "last_scan": 0.0, "last_full": 0.0}
_PR_L = threading.Lock()
_PRUNING = threading.Lock()


def prune_cache(added=0):
    limit = int(CACHE_GB * 1e9)
    now = time.time()
    with _PR_L:
        if _PR["bytes"] is not None:
            _PR["bytes"] += max(0, int(added or 0))
        known = _PR["bytes"] is not None
        over = known and _PR["bytes"] > limit
        if known and not over and now - _PR["last_full"] < PRUNE_RECOUNT_S:
            return
        if known and over and now - _PR["last_scan"] < PRUNE_MIN_S:
            return
        _PR["last_scan"] = now
    if not _PRUNING.acquire(blocking=False):  # ya hay una limpieza en curso
        return
    try:
        files, total = [], 0
        for p in cache_dir().rglob("*"):
            if p.is_file() and p.suffix != ".part":
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append((st.st_mtime, st.st_size, p))
                total += st.st_size
        if total > limit:
            files.sort()
            for _mt, sz, p in files:
                if total <= limit * 0.9:
                    break
                try:
                    p.unlink()
                    total -= sz
                except OSError:
                    pass
        with _PR_L:
            _PR["bytes"] = total
            _PR["last_full"] = time.time()
    finally:
        _PRUNING.release()


def _size(p):
    try:
        return os.path.getsize(p)
    except OSError:
        return 0


# ---- Transcodeo de una rendition ------------------------------------------------------------------------------
_LIVE_FAILS = [0]  # veces que la salida en vivo fallo y lo clasico, con el mismo tema, anduvo: a la tercera se deja de intentar (ffmpeg sin tee, p. ej.)


def live_ok(q):
    """Calidades que se pueden mandar mientras se generan: mp3, aac y opus. FLAC (flac16 / Source convertido) y las de clientes viejos
    (WAV, MSE de Xbox) siguen esperando el archivo entero."""
    return LIVE_STREAM and _LIVE_FAILS[0] < 3 and q.get("group") in ("mp3", "aac", "opus")


def _split_args(q):
    """Separa los argumentos del codec de los del muxer (write_xing, id3v2_version, movflags): con `tee` cada salida lleva los suyos."""
    codec, mux, a, i = [], {}, q["args"], 0
    while i < len(a):
        if a[i] in ("-write_xing", "-id3v2_version", "-movflags") and i + 1 < len(a):
            mux[a[i][1:]] = a[i + 1]
            i += 2
        else:
            codec.append(a[i])
            i += 1
    return codec, mux


def _tee_spec(q, tmp):
    """Una sola codificacion, dos salidas: la tuberia (sin Xing / mp4 fragmentado: no se puede volver atras a escribir la cabecera) que se
    manda en vivo, y el archivo definitivo con todo (Xing, faststart) que queda en la cache."""
    _codec, mux = _split_args(q)
    live = {"f": q["fmt"], **mux}
    if "write_xing" in live:
        live["write_xing"] = "0"
    if "faststart" in live.get("movflags", ""):
        live["movflags"] = "+frag_keyframe+empty_moov+default_base_moof"
    fin = {"f": q["fmt"], **mux}
    opts = lambda d: "[" + ":".join("%s=%s" % kv for kv in d.items()) + "]"
    path = str(tmp).replace("\\", "\\\\").replace("|", "\\|").replace("'", "\\'")
    return opts(live) + "pipe\\:1|" + opts(fin) + path


def _encode_file(tr, q, tmp):
    """Camino clasico: ffmpeg escribe el archivo y se espera a que termine."""
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(_mdir() / tr["rel"]),
           "-map", "0:a:0", "-vn", "-map_metadata", "-1", *q["args"], "-f", q["fmt"], str(tmp)]
    r = subprocess.run(cmd, capture_output=True, timeout=3600)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        raise RuntimeError(r.stderr.decode(errors="replace")[-500:] or "ffmpeg fallo")


def _encode_live(tr, q, out, tmp, job):
    """ffmpeg -> tee (tuberia + archivo definitivo). Un hilo vuelca la tuberia a `job.part` apenas llega cada trozo (aunque nadie la escuche:
    asi ffmpeg nunca se frena por un cliente lento) y avisa a los que van leyendo ese archivo en vivo (stream.py)."""
    codec, _mux = _split_args(q)
    part = out.with_name(out.name + ".live.part")
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(_mdir() / tr["rel"]),
           "-map", "0:a:0", "-vn", "-map_metadata", "-1", *codec, "-f", "tee", _tee_spec(q, tmp)]
    err = []
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def drain():
        try:
            for ln in proc.stderr:
                err.append(ln)
                del err[:-20]
        except (OSError, ValueError):
            pass

    threading.Thread(target=drain, daemon=True).start()
    killer = threading.Timer(3600, proc.kill)
    killer.start()
    try:
        with open(part, "wb") as f:
            job.part, job.written = part, 0
            while True:
                b = proc.stdout.read1(65536)
                if not b:
                    break
                f.write(b)
                f.flush()
                with job.cv:
                    job.written += len(b)
                    job.live = True  # recien con el primer byte: si ffmpeg falla antes (sin soporte de tee, archivo roto) nadie quedo enganchado
                    job.cv.notify_all()
        rc = proc.wait()
        if rc != 0 or not tmp.exists() or tmp.stat().st_size == 0 or job.written == 0:
            raise RuntimeError(b"".join(err).decode(errors="replace")[-500:] or "ffmpeg fallo")
    except BaseException:
        if proc.poll() is None:
            proc.kill()
        with job.cv:
            job.live = False
            job.cv.notify_all()
        raise
    finally:
        killer.cancel()
        try:
            proc.stdout.close()
        except OSError:
            pass


def _run_job(tr, q, out, job):
    part = None
    try:
        bg = _SEM.acquire(job)
        try:
            job.run = time.time()
            if out.exists():
                return
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".part")
            done, live_failed = False, False
            if live_ok(q):
                try:
                    _encode_live(tr, q, out, tmp, job)
                    done = True
                except Exception as e:  # noqa  (tee no disponible, ffmpeg viejo...): se vuelve al camino clasico
                    log.warning("Transcodeo en vivo fallo (%s %s), reintento clasico: %s", tr["rel"], q["id"], e)
                    with job.cv:
                        job.live = False
                        job.cv.notify_all()
                    live_failed = True
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
            else:
                with job.cv:
                    job.live = False
                    job.cv.notify_all()
            part = job.part
            if not done:
                _encode_file(tr, q, tmp)
                if live_failed:  # lo clasico anduvo con este mismo tema: el problema es la salida en vivo, no el archivo
                    _LIVE_FAILS[0] += 1
                    if _LIVE_FAILS[0] >= 3:
                        log.warning("La salida en vivo (ffmpeg -f tee) fallo 3 veces: se desactiva hasta reiniciar. Revisa la version de ffmpeg o pone OS_LIVE_STREAM=0")
            os.replace(tmp, out)
            with job.cv:
                job.live_done = True
                job.cv.notify_all()
        finally:
            _SEM.release(bg)
        prune_cache(_size(out))
    except Exception as e:  # noqa
        job.err = str(e)
        log.error("Transcodeo fallo (%s %s): %s", tr["rel"], q["id"], e)
    finally:
        with _JL:
            _JOBS.pop(out, None)
        with job.cv:
            if job.live is None:
                job.live = False
            job.cv.notify_all()
        job.ev.set()
        if part is not None:
            try:  # los que ya lo tienen abierto siguen leyendo; los nuevos usan el archivo definitivo
                part.unlink()
            except OSError:
                pass


def rendition_job(tr, q, bg=False):
    """-> (ruta, None) si la rendition ya esta en cache; (None, job) si hay (o se pone en marcha) un trabajo para generarla.
    Si un trabajo de fondo ya estaba en fila y ahora lo pide el usuario, pasa a ser prioritario."""
    out = rendition_path(tr, q)
    if out.exists():
        try:
            os.utime(out, None)
        except OSError:
            pass
        return out, None
    with _JL:
        job = _JOBS.get(out)
        if job is None:
            job = _JOBS[out] = Job(bg=bg)
            _adm_spawn(_run_job, tr, q, out, job)
        elif job.bg and not bg:
            _SEM.promote(job)
    return None, job


def ensure_rendition(tr, q, wait=True, timeout=300, bg=False):
    out, job = rendition_job(tr, q, bg=bg)
    if out is not None:
        return out
    if not wait:
        return None
    if not job.ev.wait(timeout):
        raise TimeoutError("transcodeo demasiado lento")
    if job.err:
        raise RuntimeError(job.err)
    return rendition_path(tr, q)


def resolve_quality(tr, qid):
    """-> (q, None) si hay que transcodear, (None, ext) si se sirve el archivo original."""
    if qid == "source":
        e = Path(tr["rel"]).suffix.lower()
        if src_ext(tr) != "flac" or e == ".flac":
            return None, e[1:]
        return LADDER_BY_ID["source_conv"], None
    q = LADDER_BY_ID.get(qid)
    if not q or q["group"] == "source":
        abort(404)
    return q, None


def _page_warm(path, nbytes=8 << 20):
    """Lee el comienzo del archivo para dejarlo en el cache de paginas del SO: el primer byte de la siguiente pista sale sin esperar al disco."""
    try:
        with open(path, "rb") as f:
            while nbytes > 0:
                b = f.read(min(nbytes, 1 << 20))
                if not b:
                    break
                nbytes -= len(b)
    except OSError:
        pass


# ---- Album continuo como UN solo stream -------------------------------------------------------------------
# En un album "continuous" (p. ej. The Dark Side of the Moon) el cruce entre dos <audio> siempre deja un hueco de decenas de ms.
# Solucion: el servidor concatena todas las pistas (ffmpeg, muestra a muestra) en un solo archivo y el cliente lo reproduce en un
# unico <audio>: el limite entre temas es solo una posicion dentro del mismo stream, asi que no hay nada que cruzar.
SEQ_PREBUILD = _env("OS_SEQ_PREBUILD", "1").strip().lower() not in ("0", "false", "no", "off")
_SEQ_JOBS = {}
_SEQ_BAD = set()
_SEQ_OFF = {}
_SEQ_ERR = {}   # ruta -> (cuando, motivo): armados que fallaron (no se reintentan por 10 min)
_FF_PROG = frozenset(("frame", "fps", "bitrate", "total_size", "out_time", "out_time_us", "out_time_ms", "dup_frames", "drop_frames", "speed", "progress"))


def _seq_q(qid):
    if qid == "source":
        return LADDER_BY_ID["source_conv"]
    q = LADDER_BY_ID.get(qid)
    if not q or q["group"] in ("source", "mse"):
        return None
    return q


def _seq_rows(aid):
    con = db()
    rows = con.execute(TRACK_Q + " WHERE t.album_id=?" + TRACK_ORDER, (aid,)).fetchall()
    con.close()
    return rows


def _seq_ok(rows, qid):
    """El album sirve para el stream unico: continuo, 2+ pistas, mismos sr/canales y (para Source) todo FLAC/lossless igual."""
    if len(rows) < 2 or "continuous" not in (rows[0]["kind"] or "") or _seq_q(qid) is None:
        return False
    if len({(r["sr"] or 0, r["ch"] or 0) for r in rows}) != 1 or not rows[0]["sr"]:
        return False
    if qid == "source" and (any(r["codec"] not in LOSSLESS or Path(r["rel"]).suffix.lower() != ".flac" for r in rows)
                            or len({r["bits"] or 0 for r in rows}) != 1):
        return False
    return all((_mdir() / r["rel"]).is_file() for r in rows)


def seq_path(rows, q):
    import hashlib
    key = hashlib.sha1(("|".join("%s:%s:%s" % (r["rel"], r["mtime"], r["size"]) for r in rows) + "|" + q["id"] + "|seq1").encode()).hexdigest()
    return cache_dir() / "seq" / key[:2] / ("%s.%s" % (key, q["ext"]))


def _seq_offsets(rows, out):
    """Inicio y duracion exactos de cada pista dentro del stream (FLAC: muestras/sr, exacto)."""
    k = str(out)
    if k in _SEQ_OFF:
        return _SEQ_OFF[k]
    t, res = 0.0, []
    for r in rows:
        try:
            d = float(mutagen.File(str(_mdir() / r["rel"])).info.length)
        except Exception:  # noqa
            d = float(r["dur"] or 0)
        res.append({"id": r["id"], "start": round(t, 6), "dur": round(d, 6)})
        t += d
    _SEQ_OFF[k] = res
    return res


def _seq_run(rows, q, out, job):
    lst = None
    try:
        bg = _SEM.acquire(job)
        try:
            job.run = time.time()
            if out.exists():
                return
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".part")
            lst = out.with_name(out.name + ".lst")
            lst.write_text("".join("file '%s'\n" % str(_mdir() / r["rel"]).replace("'", "'\\''") for r in rows), encoding="utf-8")
            cmd = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                   "-map", "0:a:0", "-vn", "-map_metadata", "-1", *q["args"], "-f", q["fmt"], str(tmp)]
            exp = sum(o["dur"] for o in _seq_offsets(rows, out))
            job.exp = exp
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            tail, t_end = [], time.time() + 7200
            for line in proc.stdout:   # -progress pipe:1 imprime out_time_us=... cada ~0.5 s: de ahi sale el porcentaje
                line = line.strip()
                k, _, v = line.partition("=")
                if k in ("out_time_us", "out_time_ms"):
                    try:
                        if exp > 0:
                            job.pct = max(job.pct, min(99.0, int(v) / 1e6 / exp * 100))
                    except ValueError:
                        pass
                elif line and k not in _FF_PROG and not k.startswith("stream_"):
                    tail.append(line)
                    del tail[:-12]
                if time.time() > t_end:
                    proc.kill()
                    break
            rc = proc.wait()
            if rc != 0 or not tmp.exists() or tmp.stat().st_size == 0:
                raise RuntimeError("\n".join(tail)[-500:] or "ffmpeg fallo")
            try:
                got = float(mutagen.File(str(tmp)).info.length)
            except Exception:  # noqa
                got = exp
            if abs(got - exp) > 1.0:  # las duraciones no cierran: mejor no usar este stream que mostrar temas corridos
                tmp.unlink()
                _SEQ_BAD.add(str(out))
                raise RuntimeError("duracion del stream unico no coincide (%.2f vs %.2f s)" % (got, exp))
            os.replace(tmp, out)
        finally:
            _SEM.release(bg)
        prune_cache(_size(out))
    except Exception as e:  # noqa
        job.err = str(e)
        _SEQ_ERR[str(out)] = (time.time(), str(e))
        log.error("Stream unico de album fallo (%s): %s", rows[0]["rel"] if rows else "?", e)
    finally:
        try:
            if lst is not None:
                lst.unlink()
        except OSError:
            pass
        with _JL:
            _SEQ_JOBS.pop(out, None)
        job.ev.set()


def seq_build(rows, q, wait=False, bg=False):
    out = seq_path(rows, q)
    if out.exists():
        return out
    if str(out) in _SEQ_BAD:
        return None
    err = _SEQ_ERR.get(str(out))
    if err and time.time() - err[0] < 600:
        return None
    with _JL:
        job = _SEQ_JOBS.get(out)
        if job is None:
            job = _SEQ_JOBS[out] = Job(bg=bg)
            _adm_spawn(_seq_run, rows, q, out, job)
        elif job.bg and not bg:  # lo estaba armando el servidor de fondo y ahora lo pide alguien: pasa a ser prioritario
            _SEM.promote(job)
    if wait:
        job.ev.wait(7300)
        return out if out.exists() else None
    return None


def seq_prebuild_loop():
    """Deja armado en segundo plano el stream unico (Source) de cada album continuo apto, para que el primer play ya sea sin corte."""
    time.sleep(45)
    while True:
        try:
            con = db()
            ids = [r["id"] for r in con.execute("SELECT id FROM albums WHERE kind LIKE '%continuous%'")]
            con.close()
            for aid in ids:
                rows = _seq_rows(aid)
                if not rows or not _seq_ok(rows, "source"):
                    continue
                if sum(r["size"] or 0 for r in rows) > CACHE_GB * 1e9 * 0.25:
                    continue
                q = _seq_q("source")
                if not seq_path(rows, q).exists():
                    log.info("Armando stream unico del album %s", rows[0]["album"])
                    seq_build(rows, q, wait=True, bg=True)  # de fondo: nunca ocupa el ultimo lugar libre de ffmpeg
        except Exception:  # noqa
            log.debug("seq_prebuild fallo", exc_info=True)
        time.sleep(max(600, RESCAN_S))



def warm_next(tid, qid, count=3):
    """Precalienta las proximas pistas del album en la misma calidad (evita esperas al cambiar de tema)."""
    try:
        con = db()
        cur = con.execute("SELECT album_id FROM tracks WHERE id=?", (tid,)).fetchone()
        if not cur:
            return
        rows = con.execute(TRACK_Q + " WHERE t.album_id=?" + TRACK_ORDER, (cur["album_id"],)).fetchall()
        con.close()
        ids = [r["id"] for r in rows]
        if tid not in ids:
            return
        pos = ids.index(tid)
        for r in rows[pos + 1: pos + 1 + count]:
            if qid != "source" and not any(o["id"] == qid for o in options_for(r)):
                continue
            q, native = resolve_quality(r, qid)
            if q is not None:
                out = ensure_rendition(r, q, wait=False, bg=True)  # de fondo: lo que pide el usuario pasa primero
                if out is not None:
                    _page_warm(out)
            else:
                _page_warm(_mdir() / r["rel"])
    except Exception:  # noqa
        log.debug("warm_next fallo", exc_info=True)


# ----------------------------------------------------------------------------
# UI moderna (una sola pagina, sin dependencias externas). Se sirve en "/".
# ----------------------------------------------------------------------------
