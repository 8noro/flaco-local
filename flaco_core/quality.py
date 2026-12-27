"""Escalera de calidades y clasificacion segun el test de red."""
from __future__ import annotations

import statistics
import time

from .config import LOSSLESS, OPUS_LEVEL, SRC_CAP, STREAM_PCT, TUNNEL_KBPS
from .settings import settings_all
from .queries import source_info, src_ext


# ----------------------------------------------------------------------------
# Escalera de calidades
# ----------------------------------------------------------------------------
LADDER = []
LADDER_BY_ID = {}


def _note(score):
    if score >= 300: return "Transparente"
    if score >= 220: return "Muy alta"
    if score >= 150: return "Alta"
    if score >= 100: return "Buena"
    if score >= 60: return "Aceptable"
    if score >= 35: return "Reducida"
    if score >= 18: return "Radio / voz"
    return "Radio AM"


def _add(qid, group, label, kbps, score, ext, mime, fmt, args, detail):
    q = dict(id=qid, group=group, label=label, kbps=kbps, score=score, ext=ext, mime=mime, fmt=fmt,
             args=args, detail=detail, note=_note(score), cap=group)
    LADDER.append(q)
    LADDER_BY_ID[qid] = q


def _build_ladder():
    # MP3 (libmp3lame): VBR V0/V2 + CBR de 320 a 8 kbps
    mp3 = [("v0", "MP3 V0", 245, ["-q:a", "0"], 44100, 2, "VBR \u2248245 kbps"),
           ("320", "MP3 320", 320, ["-b:a", "320k"], 44100, 2, "CBR"),
           ("v2", "MP3 V2", 190, ["-q:a", "2"], 44100, 2, "VBR \u2248190 kbps")]
    for k in (256, 224, 192, 160, 128, 112, 96):
        mp3.append((str(k), "MP3 %d" % k, k, ["-b:a", "%dk" % k], 44100, 2, "CBR"))
    for k, sr, ch in ((80, 32000, 2), (64, 32000, 2), (48, 32000, 1), (32, 22050, 1), (24, 22050, 1), (16, 16000, 1), (8, 8000, 1)):
        mp3.append((str(k), "MP3 %d" % k, k, ["-b:a", "%dk" % k], sr, ch, "CBR" + (" mono" if ch == 1 else "")))
    for suf, label, kb, a, sr, ch, det in mp3:
        args = ["-c:a", "libmp3lame", *a, "-ar", str(sr), "-ac", str(ch), "-id3v2_version", "3", "-write_xing", "1"]
        _add("mp3_" + suf, "mp3", label, kb, kb, "mp3", "audio/mpeg", "mp3", args, "%s \u00b7 %g kHz" % (det, sr / 1000.0))
    # AAC-LC (encoder nativo de ffmpeg, contenedor m4a)
    for k in (256, 192, 160, 128, 96, 64):
        args = ["-c:a", "aac", "-b:a", "%dk" % k, "-ar", "44100", "-ac", "2", "-movflags", "+faststart"]
        _add("aac_%d" % k, "aac", "AAC %d" % k, k, int(k * 1.25), "m4a", "audio/mp4", "mp4", args, "AAC-LC \u00b7 44.1 kHz")
    # AAC-LC en MP4 fragmentado (ftyp+moov vacio+moof/mdat cada 2 s): lo que necesita el MSE de la app de YouTube de Xbox 360
    _add("mse_aac", "mse", "AAC fMP4 (MSE)", 128, 0, "mp4", "audio/mp4", "mp4",
         ["-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
          "-movflags", "+empty_moov+default_base_moof+omit_tfhd_offset", "-frag_duration", "2000000",
          "-avoid_negative_ts", "make_zero"], "AAC-LC fragmentado para MSE")
    # Opus (libopus, contenedor ogg)
    for k in (192, 160, 128, 96, 80, 64, 48, 32, 24, 16, 12, 8):
        ch = 1 if k <= 24 else 2
        args = ["-c:a", "libopus", "-b:a", "%dk" % k, "-vbr", "on", "-application", "audio",
                "-compression_level", str(OPUS_LEVEL), "-ac", str(ch), "-ar", "48000"]
        _add("opus_%d" % k, "opus", "Opus %d" % k, k, int(k * 1.7), "opus", "audio/ogg; codecs=opus", "ogg", args,
             "Opus VBR \u00b7 %s" % ("mono" if ch == 1 else "est\u00e9reo"))
    # Ogg Vorbis para el cliente de Minecraft (el juego solo decodifica Vorbis). Grupo "mc": fuera de los menus; solo se pide con ?q=mc_vorbis_*
    # 44.1 kHz estereo fijo: el cliente de MC abre un solo contexto de audio y engancha los temas sin cortes (gapless).
    for _id, _qv, _kb in (("mc_vorbis_q8", "8", 256), ("mc_vorbis_q5", "5", 160), ("mc_vorbis_q3", "3", 112)):
        _add(_id, "mc", "Vorbis q" + _qv, _kb, 0, "ogg", "audio/ogg", "ogg",
             ["-c:a", "libvorbis", "-q:a", _qv, "-ar", "44100", "-ac", "2"], "Ogg Vorbis \u00b7 44.1 kHz \u00b7 est\u00e9reo")
    # FLAC 16/44.1 (solo para fuentes hi-res) y Source convertido (formatos que el navegador no entiende)
    _add("flac16", "lossless", "FLAC 16-bit / 44.1 kHz", 900, 5000, "flac", "audio/flac", "flac",
         ["-c:a", "flac", "-sample_fmt", "s16", "-ar", "44100", "-compression_level", "4",
          "-af", "aresample=dither_method=triangular"], "Lossless reducido")
    # WAV PCM 16-bit / 44.1 kHz estereo para el cliente nativo de Xbox 360 (XAudio2 no decodifica MP3/FLAC).
    # Grupo "xbox": queda fuera de options_for(), asi que no aparece en los menus; solo se pide con ?q=xbox_pcm_wav.
    # -ac 2 + aresample fuerzan estereo real (sin canales extra ni mono) y el dither evita ruido de cuantizacion en hi-res.
    _add("xbox_pcm_wav", "xbox", "WAV PCM 16-bit (Xbox 360)", 1411, 0, "wav", "audio/wav", "wav",
         ["-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", "-af", "aresample=dither_method=triangular"],
         "PCM sin comprimir \u00b7 44.1 kHz \u00b7 est\u00e9reo")
    # WAV PCM para equipos muy lentos (cliente nativo FLACo en Windows 95/98): no hay nada que decodificar, casi 0 % de CPU.
    # wav16 = 16-bit / 44.1 kHz estereo; wav22m = 16-bit / 22.05 kHz mono (la cuarta parte de datos). Grupo "xbox": no salen en los menus.
    _add("wav16", "xbox", "WAV PCM 16-bit / 44.1 kHz", 1411, 0, "wav", "audio/wav", "wav",
         ["-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", "-af", "aresample=dither_method=triangular"],
         "PCM sin comprimir \u00b7 44.1 kHz \u00b7 est\u00e9reo")
    _add("wav22m", "xbox", "WAV PCM mono 22 kHz", 353, 0, "wav", "audio/wav", "wav",
         ["-c:a", "pcm_s16le", "-ar", "22050", "-ac", "1", "-af", "aresample=dither_method=triangular"],
         "PCM sin comprimir \u00b7 22.05 kHz \u00b7 mono")
    # WAV PCM de 8 bits sin signo para una Sound Blaster Pro / 16 en modo 8 bits (cliente DOS en una 486): sin nada que decodificar.
    # wav8m = 22.05 kHz mono (22 KB/s); wav8s = 22.05 kHz estereo (44 KB/s, el maximo de una Pro). La cabecera sale de 44 bytes exactos
    # (-fflags +bitexact evita el chunk LIST de ffmpeg) para que el reproductor pueda saltarla sin leer chunks. Grupo "xbox": fuera de los menus.
    for _id, _ch, _lbl, _kb, _det in (("wav8m", 1, "WAV PCM 8-bit mono 22 kHz", 176, "mono"), ("wav8s", 2, "WAV PCM 8-bit est\u00e9reo 22 kHz", 353, "est\u00e9reo")):
        _add(_id, "xbox", _lbl, _kb, 0, "wav", "audio/wav", "wav",
             ["-c:a", "pcm_u8", "-ar", "22050", "-ac", str(_ch), "-af", "aresample=dither_method=triangular", "-fflags", "+bitexact", "-flags:a", "+bitexact"],
             "PCM 8-bit sin signo \u00b7 22.05 kHz \u00b7 %s" % _det)
    LADDER_BY_ID["source_conv"] = dict(id="source_conv", group="source", label="Source", kbps=900, score=10000, ext="flac",
                                       mime="audio/flac", fmt="flac", args=["-c:a", "flac", "-compression_level", "4"],
                                       detail="", note="", cap="flac")


_build_ladder()
LOSSY_GROUPS = ("mp3", "aac", "opus")
# Grupos de calidad que un cliente puede pedir por ?q=.
CAPPED_GROUPS = ("mp3", "aac", "opus", "mc")


def options_for(tr):
    src_kb = tr["kbps"] or 900
    ext = src_ext(tr)
    info = source_info(tr)
    out = [dict(id="source", group="source", label="Source", detail=info["detail"], note=info["note"], kbps=src_kb,
                score=10000, ext=ext, cap=SRC_CAP.get(ext, "flac"), std=info["std"])]
    if tr["codec"] in LOSSLESS and ((tr["sr"] or 0) > 44100 or (tr["bits"] or 0) > 16):
        q = LADDER_BY_ID["flac16"]
        out.append(dict(id="flac16", group="lossless", label=q["label"], detail=q["detail"], note=None,
                        kbps=min(src_kb, 1000), score=5000, ext="flac", cap="flac"))
    for q in LADDER:
        if q["group"] in LOSSY_GROUPS and q["kbps"] <= src_kb * 1.02:
            out.append(dict(id=q["id"], group=q["group"], label=q["label"], detail=q["detail"], note=q["note"],
                            kbps=q["kbps"], score=q["score"], ext=q["ext"], cap=q["cap"]))
    return out


# ----------------------------------------------------------------------------
# Test de red -> clasificacion de calidades
# ----------------------------------------------------------------------------
def _pct(a, p):
    a = sorted(a)
    k = (len(a) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(a) - 1)
    return a[f] + (a[c] - a[f]) * (k - f)


def summarize_speed(rtts, windows):
    w = [float(x) for x in windows if isinstance(x, (int, float)) and 0 < x < 1e7][:3000]
    if len(w) >= 4:
        w = w[1:]  # descarta el arranque lento de TCP
    if not w:
        raise ValueError("sin muestras")
    r = [float(x) for x in rtts if isinstance(x, (int, float)) and 0 <= x < 60000][:50]
    mean = statistics.fmean(w)
    cv = (statistics.pstdev(w) / mean) if mean else 1.0
    peak = _pct(w, 90)
    sustained = min(_pct(w, 25), mean) * 0.9
    rtt = statistics.median(r) if r else 0
    jit = statistics.fmean(abs(a - b) for a, b in zip(r, r[1:])) if len(r) > 1 else 0
    grade = ("excelente" if sustained >= 5000 else "buena" if sustained >= 1500 else "media" if sustained >= 500
             else "mala" if sustained >= 150 else "muy mala")
    return {"sustained_kbps": round(sustained), "peak_kbps": round(peak), "mean_kbps": round(mean), "cv": round(cv, 3),
            "rtt_ms": round(rtt), "jitter_ms": round(jit, 1), "grade": grade, "ts": int(time.time())}


def classify(kbps, sustained, peak, cv):
    # El navegador bufferea por adelantado, asi que una red irregular se compensa en parte: margen 1.35x (red estable)
    # a 2.25x (red muy irregular). Antes era 1.8x..3.3x y un hi-res (>3 Mbps) casi nunca llegaba a "segura".
    safety = 1.35 + min(0.9, 1.2 * cv)
    if kbps > peak * 1.05:
        return "impossible"
    if kbps * safety <= sustained or kbps * 4 <= sustained:  # con mucha holgura no hace falta margen por irregularidad
        return "safe"
    return "risky"


def stream_limit_kbps():
    """Bitrate maximo que se streamea en vivo: tunel x porcentaje (ajustable en /admin). Lo que lo supera es \"heavy\" y el cliente lo cachea."""
    st = settings_all()
    try:
        t = int(st.get("tunnel_kbps") or TUNNEL_KBPS)
    except (TypeError, ValueError):
        t = TUNNEL_KBPS
    try:
        p = int(st.get("stream_pct") or STREAM_PCT)
    except (TypeError, ValueError):
        p = STREAM_PCT
    return max(1, int(max(100, t) * min(100, max(10, p)) / 100))


def make_plan(tr, sustained, peak, cv, caps):
    opts = options_for(tr)
    lim = stream_limit_kbps()
    for o in opts:
        o["url"] = "/s/%d/%s.%s" % (tr["id"], o["id"], o["ext"])
        o["heavy"] = o["id"] == "source" and o["kbps"] > lim  # no entra en el tunel: se cachea en el cliente en vez de streamear
        o["status"] = "unsupported" if o["cap"] not in caps else classify(o["kbps"], sustained, peak, cv)
    opts.sort(key=lambda o: (-o["score"], o["kbps"]))
    sup = [o for o in opts if o["status"] != "unsupported"]
    safe = [o for o in sup if o["status"] == "safe"]
    viable = [o for o in sup if o["status"] != "impossible"]

    def best(a):
        return max(a, key=lambda o: (o["score"], -o["kbps"]))

    rec = best(safe) if safe else (min(sup, key=lambda o: o["kbps"]) if sup else None)
    mx = best(viable) if viable else None
    return {"track": tr["id"], "options": opts, "recommended": rec["id"] if rec else None,
            "recommended_safe": bool(safe), "max_theoretical": mx["id"] if mx else None,
            "safe": [o["id"] for o in safe], "impossible": [o["id"] for o in sup if o["status"] == "impossible"],
            "net": {"sustained_kbps": sustained, "peak_kbps": peak, "cv": cv}, "stream_limit_kbps": lim}


PSEUDO_TRACK = {"id": 0, "codec": "FLAC", "sr": 44100, "bits": 16, "ch": 2, "kbps": 900, "rel": "x.flac", "dur": 0}


def generic_mp3_plan(net):
    """Para la UI vieja: recomienda un MP3 segun el test."""
    p = make_plan(PSEUDO_TRACK, net["sustained_kbps"], net["peak_kbps"], net["cv"], {"mp3"})
    rec = p["recommended"] if p["recommended"] != "source" else "mp3_320"
    return rec, p
