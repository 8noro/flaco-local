"""Para lo que el navegador no puede abrir (ALAC, APE, WavPack, AIFF, WMA...): suena por ffplay.

El PCM sale del archivo original (misma frecuencia, 32 bits) a local/salida.py, con 80 ms de
colchón: el volumen se aplica justo antes, así que se oye al instante."""
import atexit
import os
import shutil
import subprocess
import threading
import time
from array import array
from pathlib import Path

from flask import jsonify, request

from . import salida

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_lock = threading.Lock()        # sesion actual
_out = threading.Lock()         # escritura en la salida
_player, _rate = None, 0
_next = None                    # (id actual, tema, rate, decodificador) para empalmar sin corte
_id, _prev, _vol = 0, 0, 1.0
_pedido = 0                     # ultimo play pedido (para descartar los que se quedaron esperando)
_done = {}                      # id -> [Event, termino solo, empalme]


def _tools():
    from flaco_core.config import FFMPEG
    name = "ffplay.exe" if os.name == "nt" else "ffplay"
    near = os.path.join(os.path.dirname(shutil.which(FFMPEG) or FFMPEG), name)
    return FFMPEG, shutil.which("ffplay") or (near if os.path.isfile(near) else None)


def _kill(proc):
    if proc:
        proc.kill()
        proc.wait()


def _ensure_player(rate):
    """Con _out tomado."""
    global _player, _rate
    if not (_player and _player.ok() and _rate == rate):
        if _player:
            _player.close()
            _player = None
        _player, _rate = salida.abrir(rate, _tools()[1]), rate
    return _player


def _decoder(rel, rate, pos=0.0, mal=False):
    from flaco_core.db import _mdir
    from flaco_core.maldito import FILTRO
    return subprocess.Popen(
        [_tools()[0], "-v", "error", "-nostdin", "-ss", "%.3f" % max(0.0, pos), "-i", str(_mdir() / rel),
         "-map", "0:a:0", *(["-af", FILTRO] if mal else []), "-f", "s32le", "-ar", str(rate), "-ac", "2", "pipe:1"],
        stdout=subprocess.PIPE, creationflags=NOWIN)


def _drop_next():
    """Con _lock tomado."""
    global _next
    if _next:
        _kill(_next[3])
    _next = None


def _cut():
    """Con _lock tomado: deja de sonar YA, tirando tambien lo que habia en cola."""
    global _id
    _id += 1
    _drop_next()
    with _out:                  # espera como mucho un bloque (20 ms)
        if _player:
            _player.flush()


def _session(sid):
    _done[sid] = [threading.Event(), False, None]
    _done.pop(sid - 20, None)


def _finish(sid, ended, chain=None):
    s = _done.get(sid)
    if s and not s[0].is_set():
        s[1], s[2] = ended, chain
        s[0].set()


def _boundary(old, chain):
    """El empalmado ya se esta escuchando: recien ahora termino el anterior."""
    _finish(old, chain["id"] == _id or _prev != old, chain)


def _rg(rel):
    from flaco_core.db import _mdir
    from .replaygain import factor
    return factor(str(_mdir() / rel))


def _gain(data, g0, g1):
    """Pasa de g0 a g1 dentro del bloque, para que mover el volumen no haga clics."""
    if g0 == g1:
        if g1 >= 0.999:
            return data         # al 100 % pasan las muestras tal cual
        return array("i", [int(x * g1) for x in array("i", data)]).tobytes()
    src = array("i", data)
    step = (g1 - g0) / len(src)
    return array("i", [int(x * (g0 + step * i)) for i, x in enumerate(src)]).tobytes()


def _feed(sid, dec, player, rate, rg, espera=0.0):
    global _id, _prev, _next
    fin = time.monotonic() + espera
    while sid == _id and time.monotonic() < fin:
        time.sleep(0.05)
    t0 = time.monotonic()
    size = rate // 50 * 8       # 20 ms, estereo, 32 bits
    start, sent, natural, last = None, 0.0, False, None
    try:
        while sid == _id:
            data = dec.stdout.read(size)
            data = data[:len(data) // 8 * 8]
            if not data:
                if dec.wait() != 0:
                    break
                with _lock:
                    if sid != _id:
                        break
                    if not (_next and _next[0] == sid and _next[2] == rate):
                        natural = True
                        break
                    # sin corte: el que sigue entra en el mismo ffplay, pegado a la ultima muestra
                    track, dec, rg, _next = _next[1], _next[3], _next[4], None
                    old, _prev = sid, sid
                    _id += 1
                    sid = _id
                    _session(sid)
                    left = salida.BUF if player.lead is None else max(0.0, sent - (time.monotonic() - start)) if start else 0.0
                    threading.Timer(left, _boundary, (old, {"id": sid, "track": track})).start()
                continue
            if start is None:
                start = time.monotonic()    # el reloj arranca con el primer audio, no antes
                print("ffplay: primer audio del decodificador a los %d ms" % ((start - t0) * 1000), flush=True)
            wait = 0 if player.lead is None else sent - (time.monotonic() - start) - player.lead
            if wait > 0:
                time.sleep(wait)
            with _out:
                if sid != _id:
                    break
                g = min(1.0, max(0.0, _vol * rg))
                player.write(_gain(data, g if last is None else last, g))
                last = g
            sent += len(data) / 8 / rate
        if natural and sid == _id and start:
            if player.lead is not None:
                time.sleep(max(0.0, sent - (time.monotonic() - start)))     # que termine de sonar
            with _out:
                if sid == _id:
                    player.drain()
    except (OSError, ValueError):
        natural = False
    finally:
        dec.kill()
        dec.wait()
        _finish(sid, natural and sid == _id)


def stop(close=True):
    global _player
    with _lock:
        _cut()
        if close and _player:
            with _out:
                _player.close()
                _player = None


def register(app):
    from flaco_core import maldito
    from flaco_core.config import NATIVE_EXT
    from flaco_core.queries import get_track_lite

    @app.get("/_local/api/ffplay/info")
    def ff_info():
        tr = get_track_lite(request.args.get("track", 0, type=int))
        if not tr:
            return jsonify({"native": True})
        e = Path(tr["rel"]).suffix.lower()
        native = e in NATIVE_EXT and (e != ".m4a" or tr["codec"] in ("AAC", "M4A"))
        # el navegador abre FLAC y WAV, pero al cambiar de <audio> deja un hueco: sin crossfade van por el motor
        if native and e in (".flac", ".wav") and request.args.get("gapless") == "1" and shutil.which(_tools()[0]):
            native = False
        return jsonify({"native": native, "dur": tr["dur"] or 0, "gain": _rg(tr["rel"])})

    @app.post("/_local/api/ffplay/play")
    def ff_play():
        """Arrancar, seguir y saltar son lo mismo: cortar lo que suena y abrir un decodificador nuevo."""
        global _vol, _pedido
        d = request.get_json(silent=True) or {}
        tr = get_track_lite(int(d.get("track", 0)))
        if not tr:
            return jsonify({"ok": False}), 404
        _pedido += 1
        mio, mal = _pedido, maldito.es(tr["id"])
        if mal and not float(d.get("pos", 0)):
            stop(close=False)
            time.sleep(maldito.DEMORA)     # la barra tampoco avanza mientras "carga"
            if mio != _pedido:
                return jsonify({"ok": True, "id": -1})
        rate = tr["sr"] or 44100
        with _lock:
            _cut()
            sid, _vol = _id, float(d.get("volume", 1))
            try:
                with _out:
                    player = _ensure_player(rate)
            except OSError as e:
                print(f"audio: {e}", flush=True)
                return jsonify({"ok": False}), 500
            dec = _decoder(tr["rel"], rate, float(d.get("pos", 0)), mal)
            _session(sid)
            threading.Thread(target=_feed, args=(sid, dec, player, rate, _rg(tr["rel"])), daemon=True).start()
        return jsonify({"ok": True, "id": sid})

    @app.post("/_local/api/ffplay/next")
    def ff_next():
        """Deja listo el decodificador del tema que sigue (track=0 lo cancela)."""
        global _next
        d = request.get_json(silent=True) or {}
        sid, track = int(d.get("id", 0)), int(d.get("track", 0))
        tr = get_track_lite(track) if track else None
        with _lock:
            if sid != _id:
                return jsonify({"ok": False})
            _drop_next()
            if tr and not maldito.es(tr["id"]):     # sin empalme: que tenga que "cargar"
                rate = tr["sr"] or 44100
                if rate == _rate:       # con otra frecuencia hay que reabrir ffplay: no se empalma
                    _next = (sid, track, rate, _decoder(tr["rel"], rate), _rg(tr["rel"]))
        return jsonify({"ok": _next is not None})

    @app.post("/_local/api/ffplay/volume")
    def ff_volume():
        global _vol
        _vol = float((request.get_json(silent=True) or {}).get("volume", 1))
        return jsonify({"ok": True})

    @app.get("/_local/api/ffplay/wait")
    def ff_wait():
        """Contesta cuando termina el tema (así el siguiente arranca aunque la ventana esté oculta)."""
        s = _done.get(request.args.get("id", type=int))
        if s:
            s[0].wait()
        return jsonify({"ended": bool(s and s[1]), "next": s[2] if s else None})

    @app.post("/_local/api/ffplay/stop")
    def ff_stop():
        sid = request.args.get("id", type=int)
        if sid is None:
            stop()                      # se cierra la pagina
        elif sid == _id or (sid == _prev and sid in _done and not _done[sid][0].is_set()):
            stop(close=False)           # pausa (tambien justo en el empalme)
        return jsonify({"ok": True})

    atexit.register(stop)
