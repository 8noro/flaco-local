"""Datos para los visualizadores: se analiza el audio acá, sin tocar lo que suena.

Cada cuadro (30 por segundo) son 178 bytes: 48 bandas, volumen izq. y der. y 128 puntos de onda.
"""
import subprocess
import threading
from collections import OrderedDict

import numpy as np

RATE, FPS, WIN = 44100, 30, 2048
HOP = RATE // FPS
BANDS, WAVE = 48, 128
REC = BANDS + 2 + WAVE

_hann = np.hanning(WIN).astype(np.float32)
_freq = np.fft.rfftfreq(WIN, 1 / RATE)
_edges = np.searchsorted(_freq, np.geomspace(40, 16000, BANDS + 1))
_edges = np.maximum(_edges, _edges[0] + np.arange(BANDS + 1))       # al menos un bin por banda en los graves
_tilt = 3 * np.log2(np.geomspace(40, 16000, BANDS) / 1000)          # +3 dB por octava: que los agudos se vean


def frames(pcm, count):
    """pcm: (muestras, 2) float32. Devuelve los primeros `count` cuadros."""
    need = (count - 1) * HOP + WIN
    if len(pcm) < need:
        pcm = np.concatenate([pcm, np.zeros((need - len(pcm), 2), np.float32)])
    idx = np.arange(count)[:, None] * HOP + np.arange(WIN)
    win = pcm[idx]                                  # (count, WIN, 2)
    mono = win.mean(axis=2)
    mag = np.abs(np.fft.rfft(mono * _hann, axis=1)) * (4 / WIN)
    band = np.stack([mag[:, _edges[b]:_edges[b + 1]].max(axis=1) for b in range(BANDS)], axis=1)
    db = 20 * np.log10(band + 1e-7) + _tilt
    out = np.zeros((count, REC), np.uint8)
    out[:, :BANDS] = np.clip((db + 66) / 60 * 255, 0, 255)
    rms = 20 * np.log10(np.sqrt((win ** 2).mean(axis=1)) + 1e-7)
    out[:, BANDS:BANDS + 2] = np.clip((rms + 48) / 48 * 255, 0, 255)
    # onda: arranca en un cruce por cero hacia arriba, así no "baila"
    head = mono[:, :1024]
    cross = (head[:, :-1] <= 0) & (head[:, 1:] > 0)
    start = np.where(cross.any(axis=1), cross.argmax(axis=1), 0)
    wave = mono[np.arange(count)[:, None], start[:, None] + np.arange(WAVE) * 8]
    out[:, BANDS + 2:] = np.clip(wave * 127 + 128, 0, 255)
    return out


def _to_float(raw):
    return np.frombuffer(raw, "<i2", len(raw) // 4 * 2).reshape(-1, 2).astype(np.float32) / 32768


def analyze_file(ffmpeg, path):
    proc = subprocess.Popen([ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "s16le", "-ac", "2",
                             "-ar", str(RATE), "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    out, buf, block = [], np.zeros((0, 2), np.float32), 300     # de a 10 s, para no cargar todo el tema
    try:
        while True:
            raw = proc.stdout.read(block * HOP * 4)
            if raw:
                buf = np.concatenate([buf, _to_float(raw)])
            n = (len(buf) - WIN) // HOP + 1 if len(buf) >= WIN else 0
            if not raw:
                n = -(-len(buf) // HOP)
            if n > 0:
                out.append(frames(buf, n).tobytes())
                buf = buf[n * HOP:]
            if not raw:
                return b"".join(out)
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


_cache, _lock = OrderedDict(), threading.Lock()


def cached(key, make):
    with _lock:             # de a un análisis por vez
        if key not in _cache:
            data = make()
            if not data:
                return data
            _cache[key] = data
            while len(_cache) > 4:
                _cache.popitem(last=False)
        _cache.move_to_end(key)
        return _cache[key]


# ---------- CD: se analiza lo que ya se está mandando al reproductor (no se lee dos veces el disco) ----------
_cd = {}


def tap(key, size, first, chunks):
    """Deja pasar los bytes del WAV y de paso llena los cuadros de esa parte."""
    store = _cd.get(key)
    if store is None:
        _cd.clear()                                  # con una pista alcanza (más la precargada)
        store = _cd[key] = bytearray(((size - 44) // 4 // HOP + 1) * REC)
    pos, buf, at = first, b"", None
    for chunk in chunks:
        yield chunk
        data = chunk
        if pos < 44:
            data = chunk[44 - pos:]
        if at is None and data:
            off = max(pos, 44) - 44
            skip = -off % (HOP * 4)                  # alinear al próximo cuadro
            at, data = (off + skip) // (HOP * 4), data[skip:]
            if not data:
                at = None
        pos += len(chunk)
        buf += data
        n = (len(buf) // 4 - WIN) // HOP + 1 if len(buf) >= WIN * 4 else 0
        n = min(n, len(store) // REC - at) if at is not None else 0
        if n > 0:
            store[at * REC:(at + n) * REC] = frames(_to_float(buf), n).tobytes()
            buf, at = buf[n * HOP * 4:], at + n


def cd_data(key):
    return bytes(_cd.get(key, b""))


def register(app, cd):
    from flask import Response, abort

    def send(data):
        return Response(data, mimetype="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.get("/_local/api/viz/<int:tid>")
    def viz_track(tid):
        from flaco_core.config import FFMPEG
        from flaco_core.db import _mdir
        from flaco_core.queries import get_track_lite
        tr = get_track_lite(tid)
        if not tr:
            abort(404)
        path = _mdir() / tr["rel"]
        try:
            return send(cached((tr["rel"], tr["mtime"]), lambda: analyze_file(FFMPEG, path)))
        except OSError as e:
            print(f"visualizador: {e}")
            abort(500)

    @app.get("/_local/api/viz/cd/<int:n>")
    def viz_cd(n):
        _, tracks = cd.read_toc()
        if tracks:
            return send(cd_data((cd.disc_id(tracks), n)))
        from . import datos                       # CD de archivos: se analiza el archivo del disco
        disc = datos.state()[1]
        if not disc or not 1 <= n <= len(disc["files"]):
            return send(b"")
        from flaco_core.config import FFMPEG
        try:
            return send(cached((disc["disc"], n), lambda: analyze_file(FFMPEG, disc["files"][n - 1])))
        except OSError as e:
            print(f"visualizador: {e}")
            return send(b"")
