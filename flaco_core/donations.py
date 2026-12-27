"""Donacion de FLACs: subida, verificacion (ffprobe/ffmpeg + espectro), aprobacion, puntos y ranking."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path

from flask import jsonify, request

from .config import BONUS_MIN_TRACKS, DATA_DIR, LOSSLESS, DONATE_MAX_MB, DONATE_MAX_PENDING, FFMPEG, FFPROBE, PTS_ALBUM, PTS_BASE, PTS_HIRES, PTS_LRC, PTS_TTML, PTS_UPGRADE, PTS_UPGRADE_HIRES, TOS_VERSION, UG, UG_SECRET, UG_URL, log
from .db import _mdir, db
from .meta import read_meta
from .scanner import SCAN_LOCK
from .settings import don_invalidate, don_state, upg_allowed, upg_invalidate
from .queries import get_track_any
from .flask_app import app
from .web import _nostore
from .util import fmt_time
from .accounts import _err, _json, current_user, rl_add, rl_over
from .inbox import notify, unlock


# ----------------------------------------------------------------------------
# Donacion de FLACs: subida, verificacion (ffprobe/ffmpeg + espectro), aprobacion con reemplazo, puntos y ranking
# ----------------------------------------------------------------------------
UG_PROG = {}  # uid -> {"t0","n","last"}: progreso del huevo de pascua (lo informa el cliente, el servidor valida ritmo y tiempo)
UG_MIN_STEPS, UG_MIN_SECS = 15, 3.0


@app.post("/api/ug-step")
def api_ug_step():
    """El cliente avisa cada vez que la grieta avanza un escalon. Sin esto /api/ug-ticket no entrega nada:
    antes bastaba un POST suelto desde la consola (F12) para llevarse el premio sin jugar."""
    u = current_user()
    if not (u and UG_URL):
        return jsonify({"ok": True})
    try:
        k = max(1, min(int(_json().get("k", 1)), 4))
    except (TypeError, ValueError):
        k = 1
    now = time.time()
    st = UG_PROG.get(u["id"])
    if not st or now - st["t0"] > 900:
        st = UG_PROG[u["id"]] = {"t0": now, "n": 0, "last": 0.0}
    if now - st["last"] >= 0.08:  # los escalones llegan a ritmo humano
        st["n"] = min(st["n"] + k, 40)
        st["last"] = now
    if len(UG_PROG) > 2000:
        for kk in [x for x, v in UG_PROG.items() if now - v["t0"] > 900]:
            UG_PROG.pop(kk, None)
    return jsonify({"ok": True})


@app.post("/api/ug-ticket")
def api_ug_ticket():
    u = current_user()
    if not (u and UG_URL):
        return _nostore(jsonify({"t": ""}))
    st = UG_PROG.get(u["id"])
    if not st or st["n"] < UG_MIN_STEPS or time.time() - st["t0"] < UG_MIN_SECS:
        log.warning("UG: ticket pedido sin completar la grieta (@%s, pasos=%s)", u["id"], st["n"] if st else 0)
        return _nostore(jsonify({"t": ""}))
    UG_PROG.pop(u["id"], None)
    unlock(u["id"], "abyss")  # romper la grieta: premio = tema Abismo (+ aviso en la bandeja)
    if not UG_SECRET:
        return _nostore(jsonify({"t": ""}))
    if rl_over("ugt:" + u["id"], 20, 600):
        return _err("Demasiados intentos", 429)
    rl_add("ugt:" + u["id"])
    body = ("%s|%d|%s" % (u["id"], int(time.time()), secrets.token_hex(8))).encode().hex()
    return _nostore(jsonify({"t": body + "." + hmac.new(UG_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()}))


@app.get("/api/ug-door")
def api_ug_door():
    return _nostore(jsonify({"url": UG_URL if (UG_URL and current_user()) else ""}))


class DonErr(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg, self.code = msg, code


def _don_dir():
    return DATA_DIR / "donations"


def don_cleanup(did, keep_png=False):
    d = _don_dir()
    for suf in (".raw", ".flac", ".part") + (() if keep_png else ("_new.png", "_orig.png")):
        try:
            (d / ("%d%s" % (did, suf))).unlink()
        except OSError:
            pass


LOSSLESS_FF = {"flac", "alac", "wavpack", "ape", "tak", "tta", "mlp", "truehd"}
# Contenedores de audio que se aceptan en una donacion. Todo lo demas (playlists hls/concat/sdp, scripts, imagenes, video...) se rechaza ANTES de
# que ffmpeg lo procese: asi un archivo que "parece" audio no puede hacer que ffmpeg lea otros archivos del servidor ni abra conexiones.
DON_CONTAINERS = {"flac", "wav", "aiff", "caf", "ape", "wv", "mov", "mp4", "m4a", "tak", "tta", "w64", "ogg", "matroska", "mlp", "truehd", "rf64"}


def don_container_ok(container):
    toks = {t.strip() for t in str(container or "").split(",") if t.strip()}
    return bool(toks) and bool(toks & DON_CONTAINERS)


def ff_probe(path):
    """Datos del primer stream de audio segun ffprobe, o None si no es audio legible."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-protocol_whitelist", "file,pipe", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                           capture_output=True, timeout=120)
        d = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except Exception:  # noqa
        return None
    st = next((x for x in d.get("streams") or [] if x.get("codec_type") == "audio"), None)
    if not st:
        return None
    fm = d.get("format") or {}

    def num(v, f=float):
        try:
            return f(v)
        except (TypeError, ValueError):
            return 0

    bits = num(st.get("bits_per_raw_sample"), int) or num(st.get("bits_per_sample"), int)
    if not bits:
        bits = {"s16": 16, "s16p": 16, "s32": 32, "s32p": 32, "flt": 32, "fltp": 32, "dbl": 64, "dblp": 64, "u8": 8}.get(st.get("sample_fmt") or "", 0)
    return {"codec": st.get("codec_name") or "", "sr": num(st.get("sample_rate"), int), "ch": num(st.get("channels"), int), "bits": bits,
            "dur": num(fm.get("duration")) or num(st.get("duration")), "container": fm.get("format_name") or ""}


def is_lossless_ff(codec):
    return codec in LOSSLESS_FF or codec.startswith("pcm_")


def spectrum_cutoff(db, sr):
    """db: espectro medio en dB (rfft). Busca el corte brusco mas grande entre 12 kHz y (Nyquist - 1,5 kHz): bajada de nivel
    entre los 500 Hz de abajo y los 500 Hz de arriba. Es el mismo algoritmo que el del navegador."""
    import numpy as np
    n = len(db) - 1
    hz = sr / 2.0 / n
    w = max(2, int(500 / hz))
    k0, k1 = int(12000 / hz), int((sr / 2.0 - 1500) / hz)
    if k1 <= k0 + w:
        return None
    cs = np.concatenate(([0.0], np.cumsum(db)))
    best_d, best_k = -1e9, k0
    for k in range(k0, k1 + 1, max(1, int(100 / hz))):
        dd = (cs[k] - cs[k - w]) / w - (cs[k + w] - cs[k]) / w
        if dd > best_d:
            best_d, best_k = dd, k
    drop, cut = float(best_d), best_k * hz
    level = "sospechoso" if drop >= 25 else ("dudoso" if drop >= 15 else "ok")
    return {"cutoff_hz": round(cut), "drop_db": round(drop, 1), "level": level, "nyq": round(sr / 2.0)}


def spectral_check(path, dur, sr):
    try:
        import numpy as np
    except ImportError:
        return {"ok": False, "note": "numpy no esta instalado en el servidor: sin analisis espectral"}
    try:
        start = max(0.0, dur * 0.3 - 30) if dur > 120 else 0.0
        r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-ss", "%.1f" % start, "-t", "90", "-protocol_whitelist", "file,pipe", "-i", str(path), "-vn", "-ac", "1",
                            "-f", "f32le", "-"], capture_output=True, timeout=600)
        x = np.frombuffer(r.stdout[: len(r.stdout) // 4 * 4], dtype="<f4")
        n = 4096
        if x.size < n * 16 or not sr:
            return {"ok": False, "note": "audio demasiado corto para analizar"}
        nf = (x.size - n) // (n // 2)
        sel = np.linspace(0, nf - 1, min(nf, 400)).astype(int)
        fr = np.stack([x[i * n // 2: i * n // 2 + n] for i in sel]) * np.hanning(n)
        pw = (np.abs(np.fft.rfft(fr, axis=1)) ** 2).mean(axis=0)
        res = spectrum_cutoff(10 * np.log10(pw + 1e-20), sr)
        if res is None:
            return {"ok": False, "note": "frecuencia de muestreo muy baja para este analisis"}
        res["ok"] = True
        return res
    except Exception as e:  # noqa
        return {"ok": False, "note": "fallo el analisis: %s" % e}


def to_flac(src, dst, pr):
    """Normaliza a FLAC conservando frecuencia y profundidad. Un FLAC se copia tal cual (solo se re-empaqueta)."""
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file,pipe", "-i", str(src), "-map", "0:a:0", "-vn", "-map_metadata", "0"]
    if pr["codec"] == "flac":
        cmd += ["-c:a", "copy"]
    else:
        cmd += ["-c:a", "flac", "-compression_level", "8", "-sample_fmt", "s32" if pr["bits"] > 16 else "s16"]
    cmd += ["-f", "flac", str(dst)]
    r = subprocess.run(cmd, capture_output=True, timeout=3600)
    if r.returncode != 0 or not Path(dst).exists() or Path(dst).stat().st_size == 0:
        raise RuntimeError(r.stderr.decode(errors="replace")[-300:] or "ffmpeg fallo al convertir")


class _AutoReject(Exception):
    """El procesado descarta la donacion con un motivo para el donante (no es un fallo del servidor)."""


def audio_md5(path):
    """MD5 del audio ya decodificado (no del archivo): dos FLAC con el mismo audio dan lo mismo aunque cambien los tags o la compresion."""
    r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(path), "-map", "0:a:0", "-f", "md5", "-"],
                       capture_output=True, timeout=3600)
    o = r.stdout.decode(errors="replace").strip()
    return o.split("=", 1)[1] if o.startswith("MD5=") else None


def _slim_audit(a):
    return {k: a.get(k) for k in ("verdict", "kind", "cutoff_hz", "drop_db", "spread_hz", "wins", "sr", "bits", "eff_bits", "reasons", "hint")}


DUR_REJECT_S = 15  # mas diferencia que esta y no es la misma cancion (entre 3 y 15 s solo se avisa: remasters con otro fade)


def _claim_note(pr, a):
    """Si el archivo dice ser hi-res, por que el analisis no lo confirma (para el motivo del rechazo)."""
    out = []
    if (a.get("sr") or 0) > 48000 and "upsample" in (a.get("kind") or ""):
        out.append("dice %g kHz pero el contenido es de un audio de 44,1 / 48 kHz reescalado" % (pr["sr"] / 1000.0))
    if (pr["bits"] or 0) > 16 and (a.get("bits") or 0) > 16 and a.get("eff_bits") is None:
        out.append("dice %d bits pero no pude medir cuántos usa de verdad" % pr["bits"])
    elif (pr["bits"] or 0) > 16 and (a.get("eff_bits") or 99) <= 16:
        out.append("dice %d bits pero solo usa %d de verdad (el resto es relleno)" % (pr["bits"], a.get("eff_bits")))
    return "; ".join(out)


def quality_gate(tr, out, pr, warns):
    """Toda donacion sobre un tema que ya tiene archivo tiene que ser DEMOSTRABLEMENTE mejor, medido sobre el audio (no por lo que diga el encabezado):
    misma cancion, otro audio, sin trampa de MP3 convertido / bits de relleno / reescalado, y de un nivel de calidad real mas alto que el actual
    (fakeflac.tier_of: 0 con perdida o falso < 1 sin perdida CD < 2 hi-res verdadero). Si no, se rechaza solo con el motivo. Devuelve las auditorias."""
    if not tr or tr["missing"]:
        return {}  # un tema faltante no tiene con que compararse: cualquier FLAC es mejor que nada
    cur = _mdir() / tr["rel"]
    if not cur.is_file():
        return {}
    if tr["dur"] and pr["dur"] and abs(pr["dur"] - tr["dur"]) > DUR_REJECT_S:
        raise _AutoReject("No parece la misma canción: el archivo dura %s y la de la biblioteca %s." % (fmt_time(pr["dur"]), fmt_time(tr["dur"])))
    try:
        m_new, m_old = audio_md5(out), audio_md5(cur)
    except Exception:  # noqa: BLE001
        m_new = m_old = None
    if m_new and m_new == m_old:
        raise _AutoReject("Es exactamente el mismo audio que ya está en la biblioteca: no es una mejora.")
    from .fakeflac import TIER_NAME, audit_file, np as _np, tier_of  # import diferido: fakeflac se carga despues
    if _np is None:
        warns.append("El servidor no tiene numpy: no pude verificar que sea una mejora real. Revisalo a mano con los espectrogramas")
        return {}
    try:
        new = audit_file(out, pr["dur"], pr["sr"], pr["bits"])
        lossless_cur = tr["codec"] in LOSSLESS
        old = audit_file(cur, tr["dur"] or 0, tr["sr"] or 0, tr["bits"] or 0) if lossless_cur else None
    except Exception as e:  # noqa: BLE001
        warns.append("No pude analizar el audio para verificar la mejora (%s): revisalo a mano" % str(e)[:100])
        return {}
    con = db()
    try:
        mk = con.execute("SELECT mark FROM flac_mark WHERE rel=?", (tr["rel"],)).fetchone()
    finally:
        con.close()
    t_new, t_cur = tier_of(new, True), tier_of(old, lossless_cur, mk["mark"] if mk else None)
    if t_new == 0:
        why = "; ".join((new.get("reasons") or [])[:2]) or "el espectro se corta como en un archivo con pérdida"
        raise _AutoReject("El análisis del audio no lo confirma como calidad real: %s%s. Hace falta un FLAC hecho de una fuente sin pérdida de verdad."
                          % (why, " · " + new["hint"] if new.get("hint") else ""))
    if t_new <= t_cur:
        claim = _claim_note(pr, new) if (pr["bits"] > 16 or pr["sr"] > 48000) else ""
        if t_cur == 2:
            raise _AutoReject("El tema ya es hi-res verdadero (%s): esta versión no es mejor." % (tr["codec"] + " " + ("%g kHz" % (tr["sr"] / 1000.0) if tr["sr"] else "")))
        raise _AutoReject("No es una mejora demostrable: el archivo actual ya es «%s» y este también%s. Para mejorarlo hay que subir una versión hi-res verdadera "
                          "(más de 16 bits reales o más de 48 kHz con contenido real)." % (TIER_NAME[t_cur], " (%s)" % claim if claim else ""))
    if new["verdict"] == "dudoso":
        warns.append("El análisis duda de este FLAC (corte en %.1f kHz): revisá los espectrogramas antes de aprobar" % ((new["cutoff_hz"] or 0) / 1000.0))
    if old is not None and old["cutoff_hz"] and new["cutoff_hz"] and new["verdict"] != "ok" and abs(new["cutoff_hz"] - old["cutoff_hz"]) <= 600:
        warns.append("Tiene el mismo corte espectral que el archivo actual (%.1f kHz vs %.1f kHz)" % (new["cutoff_hz"] / 1000.0, old["cutoff_hz"] / 1000.0))
    return {"audit": _slim_audit(new), "current": _slim_audit(old) if old else None, "tier_new": t_new, "tier_cur": t_cur}


_PROC_SEM = threading.Semaphore(2)  # un album son muchas donaciones juntas: se verifican de a 2 para no clavar el CPU del servidor


def _process_limited(did):
    with _PROC_SEM:
        process_donation(did)


def process_donation(did):
    """Segundo plano: convierte a FLAC, verifica integridad, compara con la cancion y analiza el espectro."""
    con = db()
    try:
        d = con.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
        if not d:
            return
        raw, out = _don_dir() / ("%d.raw" % did), _don_dir() / ("%d.flac" % did)
        tr = con.execute("SELECT * FROM tracks WHERE rel=?", (d["track_rel"],)).fetchone()
        pr0 = json.loads(d["probe"] or "{}")
        to_flac(raw, out, pr0)
        pr = ff_probe(out)
        if not pr or pr["codec"] != "flac":
            raise RuntimeError("la conversion no produjo un FLAC valido")
        warns = []
        chk = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(out), "-f", "null", "-"], capture_output=True, timeout=3600)
        bad = chk.stderr.decode(errors="replace").strip()
        if bad:
            warns.append("Errores al decodificar el audio: %s" % bad[:160])
        if tr and (tr["dur"] or 0) > 0 and pr["dur"] and abs(pr["dur"] - tr["dur"]) > 3:
            warns.append("La duración no coincide: el FLAC dura %s y la canción de la biblioteca %s" % (fmt_time(pr["dur"]), fmt_time(tr["dur"])))
        if tr and tr["ch"] and pr["ch"] and tr["ch"] != pr["ch"]:
            warns.append("Distinta cantidad de canales (%d vs %d)" % (pr["ch"], tr["ch"]))
        spec = spectral_check(out, pr["dur"], pr["sr"])
        extra = quality_gate(tr, out, pr, warns)
        dup = spec.get("ok") and spec["level"] == "sospechoso" and (extra.get("audit") or {}).get("verdict") == "sospechoso"  # quality_gate ya avisó lo mismo
        if spec.get("ok") and spec["level"] != "ok" and not dup:
            warns.append("%s: el espectro se corta de golpe en %.1f kHz (salto de %.0f dB). Puede venir de un MP3/AAC convertido a FLAC"
                         % ("Sospechoso" if spec["level"] == "sospechoso" else "Dudoso", spec["cutoff_hz"] / 1000.0, spec["drop_db"]))
        elif not spec.get("ok"):
            warns.append("Análisis espectral no disponible (%s)" % spec.get("note"))
        sc = {"warnings": warns, "spectrum": spec, "probe": pr, "from": {"codec": pr0.get("codec"), "container": pr0.get("container")},
              "integrity": not bad, "ts": time.time(), **extra}
        hires = 1 if (pr["bits"] > 16 or pr["sr"] > 48000) else 0
        con.execute("UPDATE donations SET status='pending', server_check=?, size=?, dur=?, hires=? WHERE id=? AND status='processing'",
                    (json.dumps(sc), out.stat().st_size, pr["dur"], hires, did))
        con.commit()
        try:
            raw.unlink()
        except OSError:
            pass
        try:  # los espectrogramas A/B se arman ya, en segundo plano: cuando el admin abre la donacion estan listos
            from .spectro import spec_enqueue  # import diferido: spectro se carga despues
            spec_enqueue(("don", did, "new"), out, _don_dir() / ("%d_new.png" % did))
            if tr and d["orig_codec"] != "MISSING" and (_mdir() / tr["rel"]).is_file():
                spec_enqueue(("don", did, "orig"), _mdir() / tr["rel"], _don_dir() / ("%d_orig.png" % did))
        except Exception:  # noqa: BLE001 - es solo un adelanto: si falla, se arma al pedirlo
            log.warning("Donacion %s: no pude encolar los espectrogramas", did, exc_info=True)
    except Exception as e:  # noqa
        (log.info if isinstance(e, _AutoReject) else log.error)("Donacion %s: fallo el procesado: %s", did, e)
        why = str(e)[:300] if isinstance(e, _AutoReject) else "No se pudo procesar el archivo: %s" % str(e)[:200]
        con.execute("UPDATE donations SET status='rejected', reason=?, reviewed=?, reviewer='sistema', seen=0 WHERE id=?", (why, time.time(), did))
        try:
            dr = con.execute("SELECT user_id,title FROM donations WHERE id=?", (did,)).fetchone()
            if dr:
                notify(dr["user_id"], "rejected", "Donación rechazada: %s" % (dr["title"] or "FLAC"), why[:160], "#/donations", con=con)
        except Exception:  # noqa
            pass
        con.commit()
        don_cleanup(did)
    finally:
        con.close()


@app.post("/api/donate/<int:tid>")
def api_donate(tid):
    if UG:
        return _err("En _FLACo! se aportan albumes y artistas, no FLACs sueltos", 404)
    u = current_user()
    if u["donate_blocked"]:
        return _err("El administrador bloqueo tus donaciones", 403)
    if rl_over("don:" + u["id"], 40, 3600):
        return _err("Demasiadas donaciones seguidas, proba mas tarde", 429)
    tr = get_track_any(tid)  # incluye los temas faltantes (.missing): se donan igual que uno con perdida
    if not tr:
        return _err("Esa cancion ya no esta en la biblioteca", 404)
    upg = False
    if tr["codec"] == "FLAC":  # sobre un FLAC solo se dona una MEJORA: de uno falso a uno bueno, o de calidad CD a hi-res verdadero (lo verifica quality_gate)
        ok, why = upg_allowed(tr["rel"])
        if not ok:
            return _err(why)
        upg = True
    f = request.files.get("file")
    if not f:
        return _err("Falta el archivo")
    if request.form.get("tos") != "1" or request.form.get("tos_version") != TOS_VERSION:
        return _err("Tenes que aceptar los terminos y condiciones vigentes (recarga la pagina si cambiaron)")
    cc = (request.form.get("client_check") or "")[:4000]
    try:
        json.loads(cc or "{}")
    except ValueError:
        cc = ""
    con = db()
    try:
        if con.execute("SELECT COUNT(*) FROM donations WHERE user_id=? AND status IN ('processing','pending')", (u["id"],)).fetchone()[0] >= DONATE_MAX_PENDING:
            return _err("Ya tenes %d donaciones pendientes: espera a que se revisen" % DONATE_MAX_PENDING, 429)
        if con.execute("SELECT 1 FROM donations WHERE user_id=? AND track_rel=? AND status IN ('processing','pending')", (u["id"], tr["rel"])).fetchone():
            return _err("Ya donaste un FLAC para esta cancion y esta pendiente de revision", 409)
        al = con.execute("SELECT path FROM albums WHERE id=?", (tr["album_id"],)).fetchone()
        cur = con.execute("INSERT INTO donations(user_id,user_name,track_id,track_rel,title,artist,album,album_path,orig_codec,status,filename,"
                          "client_check,tos_version,tos_ts,created,seen,kind) VALUES(?,?,?,?,?,?,?,?,?,'processing',?,?,?,?,?,1,?)",
                          (u["id"], u["name"], tid, tr["rel"], tr["title"], tr["artist"], tr["album"], al["path"] if al else "", tr["codec"],
                           Path(f.filename or "").name[:200], cc or None, TOS_VERSION, time.time(), time.time(), "upgrade" if upg else None))
        did = cur.lastrowid
        con.commit()
        raw = _don_dir() / ("%d.raw" % did)

        def fail(msg, code=400):
            con.execute("DELETE FROM donations WHERE id=?", (did,))
            con.commit()
            don_cleanup(did)
            return _err(msg, code)

        try:
            f.save(str(raw))
        except OSError as e:
            return fail("No pude guardar el archivo: %s" % e, 500)
        size = raw.stat().st_size
        if size > DONATE_MAX_MB << 20:
            return fail("El archivo supera el maximo de %d MB" % DONATE_MAX_MB, 413)
        pr = ff_probe(raw)
        if not pr:
            return fail("No pude leer audio en ese archivo")
        if not don_container_ok(pr.get("container")):
            return fail("Ese tipo de archivo no se acepta (%s). Subi un FLAC, WAV, ALAC, AIFF o similar" % (pr.get("container") or "desconocido")[:40])
        if not is_lossless_ff(pr["codec"]):
            return fail("Ese archivo no es sin perdida (%s). Subi un FLAC, WAV, ALAC, AIFF o similar" % (pr["codec"] or "desconocido").upper())
        if not (8000 <= pr["sr"] <= 655350) or pr["ch"] < 1 or pr["ch"] > 8:
            return fail("Formato de audio no soportado")
        con.execute("UPDATE donations SET probe=?, size=? WHERE id=?", (json.dumps(pr), size, did))
        con.commit()
    finally:
        con.close()
    rl_add("don:" + u["id"])
    threading.Thread(target=_process_limited, args=(did,), daemon=True).start()
    return jsonify({"ok": True, "id": did})


def _don_row_json(r, admin=False):
    sc = json.loads(r["server_check"] or "{}") if r["server_check"] else {}
    out = {"id": r["id"], "status": r["status"], "reason": r["reason"] or "", "title": r["title"], "artist": r["artist"], "album": r["album"],
           "created": r["created"], "reviewed": r["reviewed"], "points": r["points"] or 0, "bonus": r["bonus"] or 0, "hires": bool(r["hires"]),
           "warnings": sc.get("warnings") or [], "orig_codec": r["orig_codec"], "seen": bool(r["seen"]), "kind": r["kind"] or ""}
    if admin:
        out.update(user_id=r["user_id"], user_name=r["user_name"], track_id=r["track_id"], filename=r["filename"], size=r["size"], dur=r["dur"],
                   server_check=sc, client_check=json.loads(r["client_check"] or "{}") if r["client_check"] else None, reviewer=r["reviewer"],
                   tos_version=r["tos_version"], tos_ts=r["tos_ts"], credit=bool(r["credit"]), note=r["note"] or "",
                   audit=sc.get("audit"), current=sc.get("current"), tier_new=sc.get("tier_new"), tier_cur=sc.get("tier_cur"))
    return out


@app.get("/api/donations")
def api_donations():
    from .lyrics_don import _lyr_row_json  # import diferido: lyrics_don se carga despues
    from .translations import _tr_row_json  # import diferido: translations se carga despues
    u, con = current_user(), db()
    rows = con.execute("SELECT * FROM donations WHERE user_id=? ORDER BY created DESC LIMIT 500", (u["id"],)).fetchall()
    lrows = con.execute("SELECT * FROM lyrics_don WHERE user_id=? ORDER BY created DESC LIMIT 300", (u["id"],)).fetchall()
    trows = con.execute("SELECT * FROM lyrics_tr WHERE user_id=? ORDER BY created DESC LIMIT 300", (u["id"],)).fetchall()
    con.close()
    ds = don_state()
    return _nostore(jsonify({"items": [_don_row_json(r) for r in rows], "lyrics": [_lyr_row_json(r) for r in lrows], "translations": [_tr_row_json(r) for r in trows], "points": ds["pts"].get(u["id"], 0), "approved": ds["cnt"].get(u["id"], 0),
                             "rank": ds["rank"].get(u["id"]), "lb_mode": u["lb_mode"] or "public", "max_pending": DONATE_MAX_PENDING,
                             "pending": sum(1 for r in rows if r["status"] in ("processing", "pending")), "blocked": bool(u["donate_blocked"])}))


@app.post("/api/donations/seen")
def api_donations_seen():
    u, con = current_user(), db()
    con.execute("UPDATE donations SET seen=1 WHERE user_id=? AND status IN ('approved','rejected')", (u["id"],))
    con.execute("UPDATE lyrics_don SET seen=1 WHERE user_id=? AND status IN ('approved','rejected')", (u["id"],))
    con.execute("UPDATE lyrics_tr SET seen=1 WHERE user_id=? AND status IN ('approved','rejected')", (u["id"],))
    con.commit()
    con.close()
    return jsonify({"ok": True})


@app.post("/api/donations/<int:did>/cancel")
def api_donation_cancel(did):
    u, con = current_user(), db()
    r = con.execute("SELECT id FROM donations WHERE id=? AND user_id=? AND status IN ('processing','pending')", (did, u["id"])).fetchone()
    if not r:
        con.close()
        return _err("No se puede cancelar esa donacion", 404)
    con.execute("DELETE FROM donations WHERE id=?", (did,))
    con.commit()
    con.close()
    don_cleanup(did)
    return jsonify({"ok": True})


@app.get("/api/leaderboard")
def api_leaderboard():
    u = current_user()
    ds = don_state()
    return _nostore(jsonify({"entries": [dict(e, me=(e["id"] == u["id"]), id=(None if e.get("anon") else e["id"])) for e in ds["board"][:100]],
                             "me": {"points": ds["pts"].get(u["id"], 0), "n": ds["cnt"].get(u["id"], 0), "l": ds["lcnt"].get(u["id"], 0), "t": ds["tcnt"].get(u["id"], 0), "rank": ds["rank"].get(u["id"]),
                                    "mode": u["lb_mode"] or "public"},
                             "rules": {"base": PTS_BASE, "hires": PTS_HIRES, "album": PTS_ALBUM, "album_min": BONUS_MIN_TRACKS, "upgrade": PTS_UPGRADE, "upgrade_hires": PTS_UPGRADE_HIRES,
                                       "lrc": PTS_LRC, "ttml": PTS_TTML}}))


# ---- aprobar / rechazar ----------------------------------------------------------------------
APPROVE_LOCK = threading.Lock()


def remux_with_tags(newf, orig, out):
    """Copia el audio del FLAC donado y le pone los tags (y la portada embebida) del archivo original."""
    for art in (True, False):
        cmd = [FFMPEG, "-v", "error", "-nostdin", "-y", "-i", str(newf), "-i", str(orig), "-map", "0:a:0", "-c:a", "copy"]
        if art:
            cmd += ["-map", "1:v?", "-c:v", "copy", "-disposition:v", "attached_pic"]
        cmd += ["-map_metadata", "1", "-f", "flac", str(out)]
        r = subprocess.run(cmd, capture_output=True, timeout=1800)
        if r.returncode == 0 and Path(out).exists() and Path(out).stat().st_size > 0:
            return True
        try:
            Path(out).unlink()
        except OSError:
            pass
    return False


def tag_missing_flac(newf, out, tr, artist, album):
    """FLAC donado para un tema faltante: no hay archivo original del que copiar tags, asi que se le ponen los de la biblioteca."""
    md = {"title": tr["title"] or "", "artist": artist or "", "album": album or ""}
    if tr["no"]:
        md["tracknumber"] = str(tr["no"])
    if (tr["disc"] or 1) > 1:
        md["discnumber"] = str(tr["disc"])
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-y", "-i", str(newf), "-map", "0:a:0", "-c:a", "copy", "-map_metadata", "0"]
    for k, v in md.items():
        if v:
            cmd += ["-metadata", "%s=%s" % (k, v)]
    cmd += ["-f", "flac", str(out)]
    r = subprocess.run(cmd, capture_output=True, timeout=1800)
    if r.returncode == 0 and Path(out).exists() and Path(out).stat().st_size > 0:
        return True
    try:
        Path(out).unlink()
    except OSError:
        pass
    return False


def approve_donation(did, admin_id):
    with APPROVE_LOCK:
        if not SCAN_LOCK.acquire(timeout=180):
            raise DonErr("Hay un escaneo de la biblioteca en curso: reintenta en un minuto", 409)
        try:
            return _approve_locked(did, admin_id)
        finally:
            SCAN_LOCK.release()


def _approve_locked(did, admin_id):
    con = db()
    try:
        d = con.execute("SELECT * FROM donations WHERE id=?", (did,)).fetchone()
        if not d:
            raise DonErr("No existe esa donacion", 404)
        if d["status"] != "pending":
            raise DonErr("Esa donacion no esta pendiente", 409)
        tr = con.execute("SELECT * FROM tracks WHERE rel=?", (d["track_rel"],)).fetchone()
        if not tr:
            raise DonErr("La cancion original ya no esta en la biblioteca (rechaza la donacion)", 409)
        is_upg = d["kind"] == "upgrade"  # mejora de un FLAC falso: el FLAC bueno toma el lugar del malo (mismo nombre)
        if tr["codec"] == "FLAC" and not is_upg:
            raise DonErr("La cancion ya es FLAC (rechaza la donacion)", 409)
        if is_upg and (tr["codec"] != "FLAC" or tr["missing"]):
            raise DonErr("El tema ya no es un FLAC de la biblioteca: rechaza esta donacion", 409)
        src, newf = _mdir() / tr["rel"], _don_dir() / ("%d.flac" % did)
        if not src.is_file() or not newf.is_file():
            raise DonErr("Falta el archivo original o el donado en el disco", 409)
        dest = src if is_upg else src.with_suffix(".flac")
        if dest.exists() and not is_upg:
            raise DonErr("Ya existe %s junto a la cancion original: resolvelo a mano" % dest.name, 409)
        tmp = dest.with_name("." + dest.name + ".donating")  # empieza con punto: el escaner lo ignora
        try:
            if tr["missing"]:  # no hay archivo original: el .missing se guarda en replaced/ y el FLAC toma su lugar con los tags de la biblioteca
                al_ = con.execute("SELECT a.name AS album, r.name AS artist FROM albums a JOIN artists r ON r.id=a.artist_id WHERE a.id=?", (tr["album_id"],)).fetchone()
                ok_tags = tag_missing_flac(newf, tmp, tr, al_["artist"] if al_ else "", al_["album"] if al_ else "")
            else:
                ok_tags = remux_with_tags(newf, src, tmp)
            if not ok_tags:
                shutil.copyfile(newf, tmp)
                log.warning("Donacion %s: no pude copiar los tags del original, se usa el FLAC tal cual", did)
            rdest = DATA_DIR / "replaced" / ("%d_%s" % (did, src.name))
            shutil.move(str(src), str(rdest))
            try:
                os.replace(tmp, dest)
            except OSError:
                shutil.move(str(rdest), str(src))
                raise
        except OSError as e:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise DonErr("No pude escribir en la biblioteca (permisos / montaje de solo lectura?): %s" % e, 500)
        st = dest.stat()
        m = read_meta(dest, st.st_size)
        new_rel = dest.relative_to(_mdir()).as_posix()
        hires = 1 if (m["bits"] > 16 or m["sr"] > 48000) else 0
        pts, bonus = (PTS_UPGRADE + (PTS_UPGRADE_HIRES if hires else 0)) if is_upg else (PTS_BASE + (PTS_HIRES if hires else 0)), 0
        if not is_upg and d["album_path"] and not d["album_path"].endswith("#singles"):  # las mejoras no cuentan para el bono de album
            alb = con.execute("SELECT id FROM albums WHERE path=?", (d["album_path"],)).fetchone()
            if alb:
                n_tr = con.execute("SELECT COUNT(*) FROM tracks WHERE album_id=?", (alb["id"],)).fetchone()[0]
                mine = con.execute("SELECT COUNT(*) FROM donations WHERE user_id=? AND album_path=? AND status='approved' AND COALESCE(kind,'')<>'upgrade'", (d["user_id"], d["album_path"])).fetchone()[0] + 1
                had = con.execute("SELECT 1 FROM donations WHERE user_id=? AND album_path=? AND bonus>0", (d["user_id"], d["album_path"])).fetchone()
                if n_tr >= BONUS_MIN_TRACKS and mine * 2 > n_tr and not had:
                    bonus = PTS_ALBUM
        con.execute("UPDATE tracks SET missing=0,rel=?,codec=?,sr=?,bits=?,ch=?,kbps=?,size=?,mtime=?,dur=?,seen=? WHERE id=?",
                    (new_rel, m["codec"], m["sr"], m["bits"], m["ch"], m["kbps"], st.st_size, st.st_mtime, m["dur"] or tr["dur"], time.time(), tr["id"]))
        for t in ("likes", "plays", "playlist_tracks"):
            con.execute("UPDATE %s SET rel=? WHERE rel=?" % t, (new_rel, tr["rel"]))
        for t in ("views", "ratings", "comments", "rec_sig", "rec_log"):  # views/puntajes/comentarios (y lo aprendido por el motor de gustos) siguen al tema aunque cambie la extension
            con.execute("UPDATE OR IGNORE %s SET rel=? WHERE rel=?" % t, (new_rel, tr["rel"]))
        con.execute("UPDATE OR IGNORE rec_hide SET key=? WHERE kind='track' AND key=?", (new_rel, tr["rel"]))
        con.execute("UPDATE lyrics_don SET track_rel=? WHERE track_rel=?", (new_rel, tr["rel"]))
        con.execute("UPDATE lyrics_tr SET track_rel=? WHERE track_rel=?", (new_rel, tr["rel"]))
        con.execute("DELETE FROM flac_mark WHERE rel=?", (tr["rel"],))  # el archivo es otro: la marca (y la auditoria vieja) ya no valen
        con.execute("DELETE FROM flac_audit WHERE rel=?", (tr["rel"],))
        now = time.time()
        con.execute("UPDATE donations SET status='approved', new_rel=?, replaced=?, reviewed=?, reviewer=?, points=?, bonus=?, hires=?, seen=0, reason=NULL WHERE id=?",
                    (new_rel, str(rdest), now, admin_id, pts + bonus, bonus, hires, did))
        orows = con.execute("SELECT id,user_id,title FROM donations WHERE track_rel=? AND status IN ('pending','processing') AND id<>?", (tr["rel"], did)).fetchall()
        others = [r["id"] for r in orows]
        notify(d["user_id"], "approved", ("Mejora aprobada: %s" if is_upg else "Donación aprobada: %s") % (d["title"] or "FLAC"),
               "+%d puntos%s" % (pts + bonus, " (incluye el bono de álbum)" if bonus else ""), "#/donations", con=con)
        for r in orows:
            notify(r["user_id"], "rejected", "Donación rechazada: %s" % (r["title"] or "FLAC"),
                   "Otra donación para esta canción fue aprobada primero.", "#/donations", con=con)
        con.execute("UPDATE donations SET status='rejected', reason='Otra donacion para esta cancion fue aprobada primero', reviewed=?, reviewer=?, seen=0 "
                    "WHERE track_rel=? AND status IN ('pending','processing') AND id<>?", (now, admin_id, tr["rel"], did))
        con.commit()
    finally:
        con.close()
    for o in others:
        don_cleanup(o)
    don_cleanup(did, keep_png=True)
    don_invalidate()
    upg_invalidate()
    try:
        from .fakeflac import kick  # import diferido: fakeflac se carga despues
        kick()  # que el hilo audite el archivo nuevo enseguida
    except ImportError:
        pass
    log.info("Donacion %s aprobada por %s: %s -> %s (+%d pts)", did, admin_id, d["track_rel"], new_rel, pts + bonus)
    return {"ok": True, "new_rel": new_rel, "points": pts + bonus, "bonus": bonus, "hires": bool(hires)}


def reject_donation(did, admin_id, reason):
    con = db()
    d = con.execute("SELECT status,user_id,title FROM donations WHERE id=?", (did,)).fetchone()
    if not d:
        con.close()
        raise DonErr("No existe esa donacion", 404)
    if d["status"] not in ("pending", "processing"):
        con.close()
        raise DonErr("Esa donacion ya fue resuelta", 409)
    why = (reason or "").strip()[:300] or "Sin motivo indicado"
    con.execute("UPDATE donations SET status='rejected', reason=?, reviewed=?, reviewer=?, seen=0 WHERE id=?",
                (why, time.time(), admin_id, did))
    notify(d["user_id"], "rejected", "Donación rechazada: %s" % (d["title"] or "FLAC"), "Motivo: " + why, "#/donations", con=con)
    con.commit()
    con.close()
    don_cleanup(did)
    return {"ok": True}
