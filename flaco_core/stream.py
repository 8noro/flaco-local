"""Streaming de audio, anti-descarga y album continuo."""
from __future__ import annotations

import json
import os
import re
import time

from flask import Response, abort, g, jsonify, request, send_file

from .config import ADMINS, ADMIN_SESSION_H, API_KEYS_ON, AUD_CACHE_S, AUD_ANON_10M, AUD_ANON_DAY, AUD_ANON_SECS_10M, AUD_ANON_SECS_DAY, AUD_BLOCK_S, AUD_BURST, AUD_SCRIPT_10M, AUD_SECS_10M, AUD_SECS_DAY, AUD_TRACKS_10M, AUD_TRACKS_DAY, SRC_MIME, STREAM_ANON, log
from .db import _adm_spawn, _mdir, db
from .settings import is_admin
from .queries import get_track, get_track_lite, src_ext
from .transcode import _JL, _SEQ_BAD, _SEQ_ERR, _SEQ_JOBS, _seq_offsets, _seq_ok, _seq_q, _seq_rows, ensure_rendition, live_ok, rendition_job, rendition_path, resolve_quality, seq_build, seq_path, warm_next
from .flask_app import app
from .web import _nostore, _private


# ---- Streaming ---------------------------------------------------------------
_NAV_DESTS = {"document", "iframe", "frame", "embed", "object"}


def _ip_private(ip):
    import ipaddress
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
        return a.is_private or a.is_loopback or a.is_link_local
    except ValueError:
        return False


_AUD_ALERT = {}


def _alert_exempt(ident):
    """Admins, personalizadores y betatesters nunca generan avisos de descarga masiva (ni se anotan). Se mira el rol "crudo": en _FLACo!
    is_beta() es True para todas las cuentas, y is_admin() exige 2FA de la sesion; aca importa solo el rol guardado."""
    from .settings import is_admin_raw  # noqa: PLC0415
    from .config import BETA_USERS, CUST_USERS  # noqa: PLC0415
    u = getattr(g, "_user", None)
    if u is None and str(ident).startswith("@"):
        try:
            con = db()
            u = con.execute("SELECT * FROM users WHERE id=?", (ident[1:],)).fetchone()
            con.close()
        except Exception:  # noqa
            u = None
    if not u:
        return False
    if is_admin_raw(u) or u["id"] in CUST_USERS or u["id"] in BETA_USERS:
        return True
    for col in ("is_cust", "is_beta"):
        try:
            if u[col]:
                return True
        except (KeyError, IndexError):
            pass
    return False


def _alert_wanted(uid):
    """Ajuste del admin «Avisos de descarga masiva» (S.cfg.dlalert en users.settings; prendido salvo que valga false)."""
    try:
        con = db()
        r = con.execute("SELECT settings FROM users WHERE id=?", (uid,)).fetchone()
        con.close()
        return json.loads((r["settings"] if r else None) or "{}").get("dlalert") is not False
    except Exception:  # noqa
        return True


def _aud_alert(ident, why, tid, kind="descarga masiva"):
    """Deja rastro del intento (log nivel 2 + aviso a los admins, como mucho 1 por hora y por cuenta/IP).
    No toca el estado de cuenta: si corresponde un aviso, lo anota un administrador a mano (/admin -> Usuarios -> Estado de cuenta).
    Los avisos de «descarga masiva» no se generan para admins, personalizadores ni betatesters, y solo llegan a los admins que no los apagaron
    (Ajustes -> Avisos de descarga masiva). Otros tipos (p. ej. uso raro de una sesion de admin) siguen avisando siempre."""
    from .accounts import client_ip  # import diferido: accounts se carga despues
    from .inbox import notify  # import diferido: inbox se carga despues
    if kind == "descarga masiva" and _alert_exempt(ident):
        log.info("aviso omitido (rol exento) %s: %s", ident, why)
        return
    msg = "RIP? %s -> tema %s | %s | ip=%s | ua=%s" % (ident, tid, why, client_ip(), (request.headers.get("User-Agent") or "-")[:120])
    log.warning(msg)
    now = time.time()
    if now - _AUD_ALERT.get(ident, 0) < 3600:
        return
    _AUD_ALERT[ident] = now
    for a in list(ADMINS):
        if kind == "descarga masiva" and not _alert_wanted(a):
            continue
        notify(a, "info", "Posible %s: %s" % (kind, ident), "%s (tema %s, ip %s)" % (why, tid, client_ip()), "")


def _bind_mismatch():
    """Sesion ligada al cliente (2.2.2): devuelve (familia_guardada, familia_actual) si la cookie de sesion llega desde otra familia de
    navegador + sistema que la que inicio sesion, o None si todo coincide (o no hay cookie de sesion: API key / sin cuenta).
    Las sesiones anteriores a 2.2.2 no tienen familia guardada: aprenden la del primer pedido protegido que hagan."""
    from .accounts import client_family  # import diferido: accounts se carga despues
    tokh = getattr(g, "_stok", None)
    if not tokh:
        return None
    fam, saved = client_family(), getattr(g, "_scf", None)
    if not saved:
        try:
            con = db()
            con.execute("UPDATE sessions SET cf=? WHERE tok=? AND cf IS NULL", (fam, tokh))
            con.commit()
            con.close()
            g._scf = fam
        except Exception:  # noqa
            log.debug("bind: no pude guardar la familia de la sesion", exc_info=True)
        return None
    return (saved, fam) if saved != fam else None


def _bind_check(ident, tid):
    """Guardia de audio: si la cookie viene de otra familia de cliente, se avisa a los admins y se rechaza."""
    from .api_v1 import _jerr  # import diferido: api_v1 se carga despues
    mm = _bind_mismatch()
    if mm:
        _aud_alert(ident, "sesion abierta desde %s usada desde %s (cookie copiada a un script?)" % mm, tid)
        abort(_jerr("Esta sesión se abrió desde otro dispositivo o navegador: volvé a iniciar sesión", 403))


def _admin_guard(u):
    """Rutas /api/admin: la sesion tiene que ser del mismo tipo de cliente que la abrio y tener menos de ADMIN_SESSION_H horas.
    Una cookie de admin robada y usada desde otro sistema/navegador, o una sesion olvidada hace semanas, no manda en el panel."""
    from .accounts import _err  # import diferido: accounts se carga despues
    if not getattr(g, "_stok", None):
        return None
    if ADMIN_SESSION_H and time.time() - getattr(g, "_sc", time.time()) > ADMIN_SESSION_H * 3600:
        return _err("Tu sesión de administrador venció: cerrá sesión y volvé a entrar", 401)
    mm = _bind_mismatch()
    if mm:
        _aud_alert("@" + u["id"], "sesion de admin abierta desde %s usada desde %s" % mm, "admin", kind="uso raro de una sesion de admin")
        return _err("Esta sesión se abrió desde otro dispositivo o navegador: volvé a iniciar sesión", 403)
    return None


def _aud_secs(tid):
    """Segundos de audio que implica empezar este tema (o el album continuo entero)."""
    try:
        con = db()
        if isinstance(tid, int):
            r = con.execute("SELECT dur FROM tracks WHERE id=?", (tid,)).fetchone()
        else:
            m = re.match(r"album:(\d+)$", str(tid))
            r = con.execute("SELECT SUM(dur) FROM tracks WHERE album_id=?", (int(m.group(1)),)).fetchone() if m else None
        con.close()
        return float((r[0] if r else 0) or 240)
    except Exception:  # noqa
        return 240.0


_AUD_B = {}  # ident -> cuando se vio que NO estaba frenado por rafaga (cache de OS_AUD_CACHE_S segundos; solo se recuerda el "no")


def _no_direct_open(wii=False, tid=None):
    """Guardia de TODO el audio (/s/, /s/album, /api/stream, /wiimc/s). Antes miraba cabeceras del cliente (Sec-Fetch-*, Accept):
    un script (PowerShell/curl) o un navegador viejo las ignora o las falsifica, y /s/ no pedia ni cuenta. Ahora:
      1. identidad real: sesion o API key (la UI vieja / WiiMC por LAN pueden seguir sin cuenta solo si OS_STREAM_ANON=1 o es la Wii en la LAN),
      2. nada desde otro sitio (hotlink) ni abriendo la URL en una pestana,
      3. tope de temas distintos por cuenta/IP (un ripper recorre los IDs; un oyente no),
      4. todo lo raro queda en el log y avisa a los admins."""
    from .accounts import _rl_recent, client_ip, current_user, ip_key, rl_add, rl_over, rl_sum  # import diferido: accounts se carga despues
    from .api_v1 import _jerr, _key_supplied  # import diferido: api_v1 se carga despues
    h = request.headers
    u = current_user()
    keyed = bool(API_KEYS_ON and _key_supplied() and u is not None)
    scripty = False
    if getattr(g, "_blocked", None):
        abort(403)
    if u is not None:
        ident = "@" + u["id"]
    else:
        lan_wii = wii and (_ip_private(client_ip()) and not h.get("CF-Connecting-IP"))
        if not (STREAM_ANON or lan_wii):
            abort(401)
        ident = "ip:" + ip_key(client_ip())
    if u is not None and not keyed:
        _bind_check(ident, tid)  # 2.2.2: la cookie de sesion solo vale para audio desde el mismo tipo de cliente que inicio sesion
    if not keyed:
        dest = (h.get("Sec-Fetch-Dest") or "").lower()
        mode = (h.get("Sec-Fetch-Mode") or "").lower()
        site = (h.get("Sec-Fetch-Site") or "").lower()
        if dest in _NAV_DESTS or mode == "navigate" or h.get("Sec-Fetch-User") or site == "cross-site":
            _aud_alert(ident, "abrio/embebio el audio fuera de la app", tid)
            abort(403)
        if not dest and not mode and "text/html" in (h.get("Accept") or "").lower():
            abort(403)
        if not wii and not dest and not h.get("Referer"):  # un <audio> del navegador manda Sec-Fetch-Dest o Referer; un script, ninguno
            scripty = True
            _aud_alert(ident, "pedido sin Referer ni Sec-Fetch (script?)", tid)
    key = "aud:" + ident
    now = time.time()
    seen = _AUD_B.get(ident) if AUD_CACHE_S else None
    if not (seen and now - seen < AUD_CACHE_S):  # un hi-res pide trozos de 1 MiB sin parar: el chequeo de rafaga (SQLite) se repite cada unos segundos
        if rl_over("audB:" + ident, 1, AUD_BLOCK_S):  # frenado por rafaga: mientras dure la pausa no sale audio (ni trozos Range)
            _AUD_B.pop(ident, None)
            resp = _jerr("Demasiados temas en poco tiempo", 429)
            resp.headers["Retry-After"] = str(AUD_BLOCK_S)
            abort(resp)
        if AUD_CACHE_S:
            if len(_AUD_B) > 4000:
                _AUD_B.clear()
            _AUD_B[ident] = now
    tkey = "audt:%s:t%s" % (ident, tid)  # (memoria) cada tema DISTINTO cuenta una vez cada 10 min, venga como venga el Range (bytes=1- no esquiva el tope)
    if not rl_over(tkey, 1, 600):
        rl_add(tkey)
        secs = _aud_secs(tid)
        lim10 = AUD_SCRIPT_10M if scripty else (AUD_TRACKS_10M if u is not None else AUD_ANON_10M)
        limd = AUD_TRACKS_DAY if u is not None else AUD_ANON_DAY
        s10, sd = (AUD_SECS_10M, AUD_SECS_DAY) if u is not None else (AUD_ANON_SECS_10M, AUD_ANON_SECS_DAY)
        why = None
        if rl_over(key, lim10, 600):
            why = "demasiados temas distintos en 10 min (tope)"
        elif rl_over(key, limd, 86400):
            why = "demasiados temas distintos en el dia (tope)"
        elif rl_sum("audS:" + ident, 600) >= s10:
            why = "demasiado audio pedido en 10 min (tope)"
        elif rl_sum("audS:" + ident, 86400) >= sd:
            why = "demasiado audio pedido en el dia (tope)"
        elif AUD_BURST and isinstance(tid, int):  # un oyente no empieza 6 temas con IDs seguidos en un minuto: un ripper si
            rl_add("audT:" + ident, tid)
            ids = [int(w) for _t, w in _rl_recent("audT:" + ident, 90)]
            steps = sum(1 for a, b in zip(ids, ids[1:]) if abs(b - a) == 1)
            if len(ids) >= AUD_BURST and steps >= len(ids) - 2:
                why = "rafaga de %d temas con IDs consecutivos en 90 s" % len(ids)
                rl_add("audB:" + ident)
                _AUD_B.pop(ident, None)  # frenado ahora mismo: el proximo pedido ya lo ve
        if why:
            _aud_alert(ident, why, tid)
            resp = _jerr("Demasiados temas en poco tiempo", 429)
            resp.headers["Retry-After"] = "60"
            abort(resp)
        rl_add(key)
        rl_add("audS:" + ident, secs)


def _live_wanted(q):
    """Salida en vivo solo para el <audio> de un navegador que arranca el tema desde el principio (Range: bytes=0-, lo que mandan Chrome y
    Firefox). Todo lo demas (sin Range, sondas bytes=0-0 / bytes=0-1, trozos de la cache hi-res, saltos) espera el archivo como siempre: ahi
    el cliente necesita el tamano total y poder pedir rangos. ?live=0 lo apaga para un pedido."""
    return (request.method == "GET" and live_ok(q) and request.args.get("live") != "0"
            and (request.headers.get("Range") or "").replace(" ", "") == "bytes=0-")


def _file_when_done(tr, q, job):
    if not job.ev.wait(300):
        raise TimeoutError("transcodeo demasiado lento")
    if job.err:
        raise RuntimeError(job.err)
    return _private(send_file(str(rendition_path(tr, q)), mimetype=q["mime"], conditional=True))


def _live_response(tr, q):
    """Manda los bytes del transcode a medida que ffmpeg los genera (el trabajo los vuelca a job.part). Respuesta 200 sin Content-Length ni
    Range, como una radio: el <audio> empieza a sonar al primer trozo, pero durante esta primera reproduccion no puede saltar mas alla de lo
    bufereado. Los pedidos siguientes ya encuentran el archivo completo en la cache (con Range, seek, todo)."""
    out, job = rendition_job(tr, q)
    if out is not None:  # ya estaba en cache
        return _private(send_file(str(out), mimetype=q["mime"], conditional=True))
    with job.cv:
        job.cv.wait_for(lambda: job.live is not None or job.ev.is_set(), timeout=300)
        live, part = job.live, job.part
    f = None
    if live and part is not None:
        try:
            f = open(part, "rb")
        except OSError:  # justo termino y se borro: queda el archivo definitivo
            f = None
    if f is None:
        return _file_when_done(tr, q, job)

    def gen():
        off = 0
        try:
            while True:
                with job.cv:
                    while off >= job.written and job.live and not job.live_done and not job.ev.is_set():
                        job.cv.wait(1.0)
                    avail, ok, fin = job.written, job.live, job.live_done
                if not ok:
                    raise RuntimeError("el transcodeo fallo")  # se corta la conexion (no un final limpio): el cliente lo ve como error de red
                if off < avail:
                    b = f.read(min(65536, avail - off))
                    if not b:
                        time.sleep(0.01)
                        continue
                    off += len(b)
                    yield b
                elif fin:
                    break
                elif job.ev.is_set():
                    if job.err:
                        raise RuntimeError(job.err)
                    break
        finally:
            f.close()

    return Response(gen(), mimetype=q["mime"], headers={"Cache-Control": "no-store", "Accept-Ranges": "none", "X-Accel-Buffering": "no"})


@app.get("/s/<int:tid>/<qid>.<ext>")
def stream(tid, qid, ext):
    _no_direct_open(tid=tid)  # cuenta + tope + sin abrir la URL directo (ver _no_direct_open)
    tr = get_track_lite(tid)  # consulta liviana: se repite por cada trozo Range
    if not tr:
        abort(404)
    p = _mdir() / tr["rel"]
    if not p.is_file():
        abort(404)
    from . import maldito
    if maldito.es(tid):
        if (request.headers.get("Range") or "bytes=0-").startswith("bytes=0-"):
            time.sleep(maldito.DEMORA)
        try:
            return _nostore(send_file(str(maldito.archivo(p)), mimetype="audio/mpeg", conditional=True))
        except Exception:  # noqa
            log.debug("audio: no se pudo preparar el tema %s", tid, exc_info=True)
            abort(500)
    from .accounts import current_user  # import diferido: accounts se carga despues
    q, native = resolve_quality(tr, qid)
    if q is None:
        resp = send_file(str(p), mimetype=SRC_MIME.get(native, "application/octet-stream"), conditional=True)
    elif _live_wanted(q):
        try:
            resp = _live_response(tr, q)
        except Exception as e:  # noqa
            return Response("No se pudo transcodear: %s" % e, 500)
        if resp.headers.get("Accept-Ranges") == "none":  # salida en vivo: queda en no-store (si se corta, el navegador no tiene que guardar un tema a medias)
            _adm_spawn(warm_next, tid, qid)
            return resp
    else:
        try:
            out = ensure_rendition(tr, q)
        except Exception as e:  # noqa
            return Response("No se pudo transcodear: %s" % e, 500)
        resp = send_file(str(out), mimetype=q["mime"], conditional=True)
    rg = request.headers.get("Range", "")
    if not rg or rg.startswith("bytes=0-"):  # el cache del cliente pide por trozos de 1 MiB: precalentar solo en el primero
        _adm_spawn(warm_next, tid, qid)
    return _private(resp)


def _dl_btn_on(u):
    """Descarga de archivos desde la UI nueva: solo admins que activaron el ajuste «Botón de descargar temas»."""
    if not is_admin(u):
        return False
    try:
        return json.loads(u["settings"] or "{}").get("dlbtn") is True
    except (ValueError, TypeError, AttributeError):
        return False


@app.get("/api/admin/download/<int:tid>")
def api_admin_download(tid):
    from .accounts import _err, current_user  # import diferido: accounts se carga despues
    u = current_user()
    if u is None or not _dl_btn_on(u):
        return _err("La descarga está desactivada: actívala en Ajustes (solo administradores)", 403)
    tr = get_track(tid)
    if not tr:
        abort(404)
    p = _mdir() / tr["rel"]
    if not p.is_file():
        abort(404)
    ext = src_ext(tr)
    nm = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", "%s - %s" % (tr["artist"], tr["title"])).strip(" .")[:150] or ("tema-%d" % tid)
    resp = send_file(str(p), mimetype=SRC_MIME.get(ext, "application/octet-stream"), as_attachment=True,
                     download_name="%s.%s" % (nm, ext), conditional=True)
    return _nostore(resp)


@app.get("/api/album/<int:aid>/seq")
def api_album_seq(aid):
    """Stream unico de un album continuo: {ok, ready, url, tracks:[{id,start,dur}]}.
    Si todavia no esta armado lo pone a armar (salvo con ?peek=1, que solo consulta) y devuelve {building, queued, pct, eta}."""
    qid = str(request.args.get("q") or "source")
    peek = request.args.get("peek") == "1"
    rows = _seq_rows(aid)
    q = _seq_q(qid)
    from . import maldito
    if q is None or not rows or not _seq_ok(rows, qid) or any(maldito.es(r["id"]) for r in rows):
        return _nostore(jsonify({"ok": False}))
    out = seq_path(rows, q)
    if not out.exists() and not peek:
        seq_build(rows, q)
    if out.exists():
        return _nostore(jsonify({"ok": True, "ready": True, "url": "/s/album/%d/%s.%s" % (aid, qid, q["ext"]), "mime": q["mime"],
                                 "tracks": _seq_offsets(rows, out)}))
    err = _SEQ_ERR.get(str(out))
    bad = str(out) in _SEQ_BAD or bool(err and time.time() - err[0] < 600)
    with _JL:
        job = _SEQ_JOBS.get(out)
    d = {"ok": not bad, "ready": False, "building": job is not None}
    if job is not None:
        pct, queued = round(job.pct, 1), job.run is None
        d.update({"pct": pct, "queued": queued})
        if not queued and pct >= 2:
            d["eta"] = round((time.time() - job.run) * (100 - pct) / pct)
    if bad and err:
        d["err"] = err[1][-200:]
    return _nostore(jsonify(d))


@app.get("/s/album/<int:aid>/<qid>.<ext>")
def stream_album(aid, qid, ext):
    _no_direct_open(tid="album:%d" % aid)
    rows = _seq_rows(aid)
    q = _seq_q(qid)
    if q is None or not rows or not _seq_ok(rows, qid):
        abort(404)
    out = seq_path(rows, q)
    if not out.exists():
        abort(404)
    try:
        os.utime(out, None)
    except OSError:
        pass
    return _private(send_file(str(out), mimetype=q["mime"], conditional=True))
