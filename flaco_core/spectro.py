"""Espectrogramas del panel admin (donaciones y FLACs falsos): se generan en SEGUNDO PLANO, con cola y cache, y nunca fallan en silencio.

Por que asi (el bug mas viejo de FLACo!: «los espectrogramas nunca cargan»): antes el PNG se armaba DENTRO del pedido HTTP. Detras del tunel de
Cloudflare un pedido que tarda mas de ~100 s se corta (524), un servidor lento o ocupado con transcodeos lo demoraba sin limite, y cualquier excepcion
que no fuera de subprocess terminaba en un 500 sin texto. Ahora:
  - el pedido solo MIRA: si el PNG existe lo manda; si no, lo encola y contesta 202 «generando» (el panel vuelve a preguntar cada 1,5 s);
  - un par de hilos (prioridad baja) hacen el trabajo y GUARDAN el motivo si falla (con el traceback en el log);
  - las donaciones lo pre-generan al terminar de procesarse, asi que al abrirlas ya esta listo;
  - `flaco.py spec-test [archivo]` y el boton «Probar espectrogramas» (Herramientas) corren paso a paso todo el camino (python, numpy, ffmpeg, disco,
    generacion real) y dicen cual falla.
"""
from __future__ import annotations

import os
import platform
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib
from collections import deque
from pathlib import Path

from flask import jsonify, request, send_file

from .config import DATA_DIR, FFMPEG, FFPROBE, log
from .flask_app import app
from .web import _nostore
from .accounts import _err

ROWS, COLS, MARGIN = 400, 900, 40      # imagen: 900 columnas de tiempo, 400 filas de frecuencia, 40 px de margen con el eje en kHz
SECS = 180                             # se mira hasta el segundo 180 del tema
MAX_SR = 96000                         # por encima se remuestrea: un FLAC de 192 / 384 kHz pesaria cientos de MB en memoria sin mostrar nada util
RETRY_S = 15                           # un error se recuerda 15 s (despues un pedido nuevo reintenta); «Reintentar» lo salta
DIAG = deque(maxlen=30)                # ultimos trabajos: clave, estado, segundos, error (para el panel de diagnostico)

_DIG = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111", "4": "101101111001001",
        "5": "111100111001111", "6": "111100111101111", "7": "111001001010010", "8": "111101111101111", "9": "111101111001111", "k": "101110110101101"}
_SPEC_GRAPH = "[0:a:0]aformat=channel_layouts=mono,showspectrumpic=s=900x420%s[v]"


def _why(stderr):
    """Una sola linea con la causa, de lo que imprimio ffmpeg (que suele traer 4 o 5 lineas de consecuencias)."""
    lines = [x.strip() for x in (stderr.decode(errors="replace") if isinstance(stderr, bytes) else stderr).splitlines() if x.strip()]
    for x in lines:
        if re.search(r"invalid data|no such file|permission denied|unknown|error opening|moov atom|does not contain|not found|cannot open|unsupported", x, re.I):
            return x[:180]
    return (lines[-1] if lines else "")[:180]


def _short(e):
    return ("%s: %s" % (type(e).__name__, e))[:300]


# ---- PNG propio (zlib, sin PIL) ---------------------------------------------------------------------------------
def _png_rgb(path, arr):
    h, w, _ = arr.shape
    raw = b"".join(b"\x00" + arr[y].tobytes() for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _sample_rate(src):
    """Frecuencia de muestreo: ffprobe y, si no esta o falla, la linea «Audio: ..., 44100 Hz» que imprime el propio ffmpeg."""
    try:
        o = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", "-protocol_whitelist", "file,pipe", str(src)],
                           capture_output=True, timeout=60).stdout.decode(errors="replace").strip()
        sr = int(o.split(",")[0]) if o else 0
        if sr >= 8000:
            return sr
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        o = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(src)], capture_output=True, timeout=60).stderr.decode(errors="replace")
        m = re.search(r"Audio:.*?(\d{4,6}) Hz", o)
        if m:
            return int(m.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    return 0


def _spec_np(src, png):
    """Espectrograma 900 x 400 con numpy: ffmpeg solo decodifica (mono). Eje vertical en kHz, una linea cada 2 kHz. None = bien; si no, el motivo."""
    try:
        import numpy as np
    except ImportError:
        return "falta numpy (pip install numpy en el entorno del servicio)"
    sr0 = _sample_rate(src)
    sr = sr0 if sr0 >= 8000 else 48000          # si no se pudo medir, se supone 48 kHz (el eje puede salir corrido, pero se ve)
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-t", str(SECS), "-protocol_whitelist", "file,pipe", "-i", str(src), "-map", "0:a:0", "-vn", "-ac", "1"]
    if sr > MAX_SR:
        cmd += ["-ar", str(MAX_SR)]
        sr = MAX_SR
    elif sr0 < 8000:
        cmd += ["-ar", str(sr)]
    cmd += ["-f", "f32le", "-"]
    try:
        rr = subprocess.run(cmd, capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        return "ffmpeg tardo mas de 5 minutos en decodificar"
    except OSError as e:
        return "no pude ejecutar ffmpeg (%s): revisar OS_FFMPEG" % e
    x = np.frombuffer(rr.stdout[: len(rr.stdout) // 4 * 4], dtype="<f4")
    if x.size < 4096:
        return _why(rr.stderr) or "ffmpeg no devolvio audio (codigo %d)" % rr.returncode
    n = 2048
    pos = np.linspace(0, x.size - n, COLS).astype(np.int64)
    win = np.hanning(n).astype(np.float32)
    mag = np.empty((COLS, n // 2 + 1), dtype=np.float32)
    for i in range(0, COLS, 150):               # por trozos: poca memoria
        idx = pos[i:i + 150, None] + np.arange(n)[None, :]
        mag[i:i + 150] = np.abs(np.fft.rfft(x[idx] * win, axis=1))
    db = 20 * np.log10(mag / (n / 4.0) + 1e-9)
    db = np.clip((db + 120.0) / 120.0, 0.0, 1.0)  # -120 dB..0 dB -> 0..1
    bins = np.linspace(0, db.shape[1] - 1, ROWS).astype(np.int64)
    img = db[:, bins].T[::-1]                   # fila 0 = frecuencia mas alta
    stops = np.array([0.0, 0.25, 0.5, 0.75, 1.0], dtype=np.float32)
    pal = np.array([[0, 0, 20], [70, 10, 120], [200, 30, 60], [255, 190, 30], [255, 255, 230]], dtype=np.float32)
    rgb = np.stack([np.interp(img, stops, pal[:, k]) for k in range(3)], axis=-1).astype(np.uint8)
    out = np.zeros((ROWS + 8, MARGIN + COLS, 3), dtype=np.uint8)
    out[4:4 + ROWS, MARGIN:] = rgb
    nyq, k = sr / 2.0, 2000.0
    while k < nyq:
        y = 4 + int(round((1 - k / nyq) * (ROWS - 1)))
        out[y, MARGIN:] = (out[y, MARGIN:] * 0.6 + 255 * 0.4).astype(np.uint8)
        out[y, MARGIN - 4:MARGIN] = 255
        lab = str(int(k // 1000))
        x0 = MARGIN - 6 - 4 * len(lab)
        for ci, ch in enumerate(lab):
            for r in range(5):
                for c in range(3):
                    if _DIG[ch][r * 3 + c] == "1" and 0 <= y - 2 + r < out.shape[0] and x0 + ci * 4 + c >= 0:
                        out[y - 2 + r, x0 + ci * 4 + c] = 255
        k += 2000.0
    tmp = png.with_name(png.stem + ".part.png")
    try:
        _png_rgb(tmp, out)
        os.replace(tmp, png)
    except OSError as e:
        return "no pude escribir el PNG en %s (%s)" % (png.parent, e)
    return None


def _spec_ffmpeg(src, png, first_err):
    """Respaldo: el filtro showspectrumpic de ffmpeg (con y sin leyenda, por si no trae freetype)."""
    tmp = png.with_name(png.stem + ".part.png")
    err = first_err
    for legend in (":legend=1", ""):
        try:
            tmp.unlink()
        except OSError:
            pass
        cmd = [FFMPEG, "-v", "error", "-nostdin", "-y", "-t", "300", "-protocol_whitelist", "file,pipe", "-i", str(src),
               "-filter_complex", _SPEC_GRAPH % legend, "-map", "[v]", "-frames:v", "1", str(tmp)]
        try:
            rr = subprocess.run(cmd, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            return "%s; el filtro de ffmpeg tardo mas de 5 minutos" % first_err
        except OSError as e:
            return "%s; tampoco pude ejecutar ffmpeg (%s)" % (first_err, e)
        if rr.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 1024:
            os.replace(tmp, png)
            return None
        e2 = _why(rr.stderr) or "ffmpeg salio con codigo %d" % rr.returncode
        err = first_err if e2 in first_err else "%s; filtro de ffmpeg: %s" % (first_err, e2)
    try:
        tmp.unlink()
    except OSError:
        pass
    return err


def spec_png(src, png):
    """Genera el espectrograma de `src` en `png` (escritura atomica). Devuelve None si salio bien o el motivo. NUNCA lanza una excepcion."""
    png = Path(png)
    try:
        if not Path(src).is_file():
            return "el archivo de audio no existe: %s" % src
        png.parent.mkdir(parents=True, exist_ok=True)
        try:
            e0 = _spec_np(src, png)
        except Exception as e:  # noqa: BLE001 - cualquier cosa rara de numpy / memoria cae al respaldo, con el traceback en el log
            log.warning("Espectrograma de %s con numpy fallo:\n%s", src, traceback.format_exc())
            e0 = _short(e)
        if e0 is None:
            return None
        log.warning("Espectrograma de %s con numpy: %s; pruebo con el filtro de ffmpeg", src, e0)
        return _spec_ffmpeg(src, png, e0)
    except Exception as e:  # noqa: BLE001
        log.error("Espectrograma de %s:\n%s", src, traceback.format_exc())
        return _short(e)


# ---- cola en segundo plano ---------------------------------------------------------------------------------------
_Q = queue.Queue()
_ST = {}                                # clave -> {"state": queued|running|done|error, "err", "t0", "t1"}
_LK = threading.Lock()
_WK = []


def _worker():
    while True:
        key, src, png = _Q.get()
        with _LK:
            st = _ST.setdefault(key, {})
            st.update(state="running", t0=time.time())
        err = spec_png(src, png)
        with _LK:
            st.update(state="error" if err else "done", err=err, t1=time.time())
            DIAG.append({"key": " ".join(str(k) for k in key), "src": str(src), "ok": not err, "secs": round(st["t1"] - st["t0"], 2), "err": err or "", "ts": time.time()})
        if err:
            log.warning("Espectrograma %s: %s", key, err)


def _ensure_workers():
    with _LK:
        while len(_WK) < 2:
            t = threading.Thread(target=_worker, daemon=True, name="spec-%d" % len(_WK))
            t.start()
            _WK.append(t)


def _ready(png):
    try:
        if png.is_file():
            if png.stat().st_size > 1024:
                return True
            png.unlink()                 # resto de una escritura cortada
    except OSError:
        pass
    return False


def spec_enqueue(key, src, png):
    """Pide el espectrograma sin esperarlo (lo usan las donaciones al terminar de procesarse). No hace nada si ya esta hecho o en cola."""
    png = Path(png)
    if _ready(png):
        return
    _ensure_workers()
    with _LK:
        st = _ST.get(key)
        if st and st.get("state") in ("queued", "running"):
            return
        _ST[key] = {"state": "queued", "err": None, "t0": time.time(), "t1": 0.0}
        if len(_ST) > 2000:              # no crece sin limite
            for k in [k for k, v in _ST.items() if v.get("state") in ("done", "error")][:1000]:
                _ST.pop(k, None)
    _Q.put((key, Path(src), png))


def spec_response(key, src, png):
    """Respuesta HTTP para un espectrograma: el PNG, o 202 «generando», o 500 con el motivo real. Con ?retry=1 se descarta un error anterior."""
    png = Path(png)
    if _ready(png):
        return _nostore(send_file(str(png), mimetype="image/png"))
    if request.args.get("retry"):
        with _LK:
            _ST.pop(key, None)
    with _LK:
        st = _ST.get(key) or {}
        failed = st.get("state") == "error" and time.time() - st.get("t1", 0) < RETRY_S
    if failed:
        return _err("No pude generar el espectrograma: %s" % st.get("err"), 500)
    if not Path(src).is_file():
        return _err("El archivo de audio ya no esta en el servidor", 404)
    spec_enqueue(key, src, png)
    with _LK:
        stt = (_ST.get(key) or {}).get("state", "queued")
    r = jsonify({"pending": True, "state": stt})
    r.status_code = 202
    return _nostore(r)


# ---- diagnostico -------------------------------------------------------------------------------------------------
def _step(steps, name, fn):
    t0 = time.time()
    try:
        r = fn()
        ok, detail = (True, r) if not isinstance(r, tuple) else r
    except Exception as e:  # noqa: BLE001
        ok, detail = False, _short(e)
    steps.append({"name": name, "ok": bool(ok), "detail": str(detail or "")[:400], "secs": round(time.time() - t0, 2)})
    return ok


def spec_diag(path=None):
    """Prueba todo el camino del espectrograma, paso a paso. path = un archivo real (si no, se genera un tono de prueba). -> {"ok", "steps", "recent"}"""
    steps = []
    _step(steps, "Python", lambda: "%s en %s" % (sys.version.split()[0], platform.platform()))

    def np_ver():
        import numpy as np
        return "numpy %s" % np.__version__
    _step(steps, "numpy", np_ver)

    def ver(bin_):
        def f():
            exe = shutil.which(bin_) or bin_
            o = subprocess.run([exe, "-version"], capture_output=True, timeout=30).stdout.decode(errors="replace").splitlines()
            return (True, "%s -> %s" % (exe, o[0] if o else "sin salida"))
        return f
    _step(steps, "ffmpeg", ver(FFMPEG))
    _step(steps, "ffprobe", ver(FFPROBE))

    def disk():
        d = DATA_DIR / "flac_spec"
        d.mkdir(parents=True, exist_ok=True)
        t = d / ".diag"
        t.write_bytes(b"ok")
        t.unlink()
        return "se puede escribir en %s" % d
    _step(steps, "Carpeta de datos", disk)
    tmpd = tempfile.mkdtemp(prefix="flaco_spec_")
    try:
        if path:
            src = Path(path)
            _step(steps, "Archivo", lambda: (src.is_file(), "%s (%d bytes)" % (src, src.stat().st_size) if src.is_file() else "no existe: %s" % src))
        else:
            src = Path(tmpd) / "tono.flac"

            def tone():
                r = subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "sine=f=1000:d=6:r=44100", "-ac", "2", str(src)], capture_output=True, timeout=60)
                return (src.is_file() and src.stat().st_size > 0, "tono de prueba de 6 s" if src.is_file() else r.stderr.decode(errors="replace")[-200:] or "ffmpeg no escribio el archivo")
            _step(steps, "Audio de prueba", tone)
        png = Path(tmpd) / "prueba.png"

        def gen():
            t0 = time.time()
            e = spec_png(src, png)
            if e:
                return (False, e)
            return (True, "PNG de %d bytes en %.1f s" % (png.stat().st_size, time.time() - t0))
        if src.is_file():
            _step(steps, "Generar espectrograma", gen)
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    return {"ok": all(s["ok"] for s in steps), "steps": steps, "recent": list(DIAG)[-10:], "queue": _Q.qsize()}


@app.get("/api/admin/spec/diag")
def api_spec_diag():
    path = None
    try:
        tid = int(request.args.get("tid") or 0)
    except ValueError:
        tid = 0
    if tid:
        from .audio_feat import _pub  # import diferido: audio_feat se carga despues
        from .config import MUSIC_DIR
        con = _pub()
        try:
            t = con.execute("SELECT rel FROM tracks WHERE id=?", (tid,)).fetchone()
        finally:
            con.close()
        if t:
            path = str(MUSIC_DIR / t["rel"])
    return _nostore(jsonify(spec_diag(path)))
