"""Metadatos de audio, letras (.lrc/.ttml/incrustadas) y portadas embebidas."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import mutagen

from .config import CODEC_NAMES, DATA_DIR, FFPROBE, log
from .db import _mdir, db
from .util import _int_head, strip_remaster


# ----------------------------------------------------------------------------
# Metadatos, letras, portadas embebidas
# ----------------------------------------------------------------------------
def read_meta(p: Path, size: int):
    d = dict(title=None, genre=None, no=0, disc=0, dur=0.0, codec=p.suffix.lstrip(".").upper(), sr=0, bits=0, ch=0, kbps=0)
    try:
        mf = mutagen.File(str(p), easy=True)
    except Exception:
        mf = None
    if mf is not None and getattr(mf, "info", None) is not None:
        i = mf.info
        cn = type(mf).__name__
        d["dur"] = float(getattr(i, "length", 0) or 0)
        d["sr"] = int(getattr(i, "sample_rate", 0) or 0)
        d["bits"] = int(getattr(i, "bits_per_sample", 0) or 0)
        d["ch"] = int(getattr(i, "channels", 0) or 0)
        d["kbps"] = int((getattr(i, "bitrate", 0) or 0) / 1000)
        kind = cn.removeprefix("Easy")  # con easy=True las clases son EasyMP4, EasyMP3...
        d["codec"] = CODEC_NAMES.get(kind, d["codec"])
        if kind == "MP4":  # un .m4a puede traer AAC, ALAC u otra cosa
            mc = str(getattr(i, "codec", "")).lower()
            if mc and not mc.startswith("mp4a"):
                d["codec"] = "ALAC" if mc.startswith("alac") else mc.upper()

        def first(k):
            try:
                v = mf.get(k)
                return v[0] if v else None
            except Exception:
                return None

        d["title"] = first("title")
        d["no"] = _int_head(first("tracknumber"))
        d["disc"] = _int_head(first("discnumber"))
        d["genre"] = first("genre")
    if not d["kbps"] and d["dur"]:
        d["kbps"] = int(size * 8 / d["dur"] / 1000)
    m = re.match(r"^\s*(\d{1,3})\s*[-._)\s]+\s*(.+)$", p.stem)
    if not d["no"] and m:
        d["no"] = int(m.group(1))
    if not d["title"]:
        d["title"] = (m.group(2) if m else p.stem).strip()
    return d


def album_date_tag(f: Path):
    """Fecha de lanzamiento del tag 'date' (o 'originaldate') normalizada a AAAA, AAAA-MM o AAAA-MM-DD; '' si no hay."""
    try:
        mf = mutagen.File(str(f), easy=True)
        v = (mf.get("date") or mf.get("originaldate")) if mf is not None else None
        v = str(v[0]).strip() if v else ""
    except Exception:
        return ""
    m = re.match(r"^(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?", v)
    if not m:
        return ""
    out = m.group(1)
    if m.group(2) and 1 <= int(m.group(2)) <= 12:
        out += "-%02d" % int(m.group(2))
        if m.group(3) and 1 <= int(m.group(3)) <= 31:
            out += "-%02d" % int(m.group(3))
    return out


def _dur_text(v):
    """'3:45' o '225' (segundos) -> segundos; 0 si no se entiende."""
    v = str(v or "").strip()
    m = re.match(r"^(\d{1,3}):(\d{1,2})$", v)
    if m:
        return float(int(m.group(1)) * 60 + int(m.group(2)))
    if re.match(r"^\d+(\.\d+)?$", v):
        return float(v)
    return 0.0


def read_missing(p: Path):
    """Tema faltante (2.2.2). El archivo puede estar vacio (se toma numero y titulo del nombre: «03 - Titulo.missing») o traer lineas
    «title: ...», «no: 3», «disc: 1», «dur: 3:45» que mandan sobre el nombre."""
    d = dict(title=None, no=0, disc=0, dur=0.0)
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")[:2000] if p.stat().st_size else ""
    except OSError:
        raw = ""
    for ln in raw.splitlines():
        k, sep, v = ln.partition(":")
        if not sep:
            continue
        k, v = k.strip().lower(), v.strip()
        if k in ("title", "titulo", "t\u00edtulo") and v:
            d["title"] = v[:200]
        elif k in ("no", "track", "pista", "numero", "n\u00famero"):
            d["no"] = _int_head(v)
        elif k in ("disc", "disco"):
            d["disc"] = _int_head(v)
        elif k in ("dur", "duracion", "duraci\u00f3n", "length"):
            d["dur"] = _dur_text(v)
    m = re.match(r"^\s*(\d{1,3})\s*[-._)\s]+\s*(.+)$", p.stem)
    if not d["no"] and m:
        d["no"] = int(m.group(1))
    if not d["title"]:
        d["title"] = (m.group(2) if m else p.stem).strip()
    return d


def _upsert_missing(con, alid, f, n, stamp):
    rel = f.relative_to(_mdir()).as_posix()
    st = f.stat()
    m = read_missing(f)
    title, t_rmk = strip_remaster(m["title"])
    con.execute(
        "INSERT INTO tracks(album_id,rel,title,no,disc,dur,codec,sr,bits,ch,kbps,size,mtime,lyr,ord,seen,genre,rmk,missing) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1) ON CONFLICT(rel) DO UPDATE SET album_id=excluded.album_id,"
        "title=CASE WHEN tracks.tset=1 THEN tracks.title ELSE excluded.title END,no=excluded.no,disc=excluded.disc,dur=excluded.dur,"
        "codec=excluded.codec,sr=0,bits=0,ch=0,kbps=0,size=0,mtime=excluded.mtime,ord=excluded.ord,seen=excluded.seen,rmk=excluded.rmk,missing=1",
        (alid, rel, title, m["no"], m["disc"] or 1, m["dur"], "MISSING", 0, 0, 0, 0, 0, st.st_mtime, 0, n, stamp, None, t_rmk or ""))
    return rel


def sidecar(p: Path, ext):
    for e in (ext, ext.upper()):
        q = p.with_suffix(e)
        if q.is_file():
            return q
    return None


def _txt(v):
    """Convierte lo que devuelve mutagen (str, bytes, listas, frames ID3) en texto."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return "\n".join(x for x in (_txt(i) for i in v) if x)
    if isinstance(v, bytes):
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                return v.decode(enc)
            except Exception:  # noqa
                continue
    t = getattr(v, "text", None)  # frames ID3 (USLT / TXXX)
    return _txt(t) if t is not None else str(v)


def _best_lyrics(cands):
    cands = [c.strip() for c in cands if c and c.strip()]
    for c in cands:  # preferir la que trae marcas de tiempo
        if LRC_RE.search(c):
            return c
    return cands[0] if cands else None


def _mutagen_lyrics(p: Path):
    mf = mutagen.File(str(p))
    t = getattr(mf, "tags", None)
    if t is None:
        return None
    cands = []
    if hasattr(t, "getall"):  # ID3 (mp3, y flac/wav con tags ID3)
        for fr in t.getall("SYLT"):
            if getattr(fr, "format", 2) == 2:  # tiempos en ms
                rows = []
                for text, ms in fr.text:
                    s = ms / 1000.0
                    rows.append("[%02d:%05.2f]%s" % (int(s // 60), s % 60, text.strip()))
                cands.append("\n".join(rows))
        for fr in t.getall("USLT"):
            cands.append(_txt(fr.text))
        for fr in t.values():
            if getattr(fr, "FrameID", "") == "TXXX" and "lyric" in str(getattr(fr, "desc", "")).lower():
                cands.append(_txt(fr.text))
        return _best_lyrics(cands)
    try:
        items = list(t.items())
    except Exception:  # noqa
        return None
    for k, v in items:  # MP4 \xa9lyr / ----:...:LYRICS, Vorbis LYRICS / UNSYNCEDLYRICS, ASF WM/Lyrics, APE
        if "lyr" in str(k).lower():
            cands.append(_txt(v))
    return _best_lyrics(cands)


def _ffprobe_lyrics(p: Path):
    """Ultimo recurso: lo que ffprobe ve como tag de letra (cualquier clave que contenga 'lyric')."""
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_entries",
                            "format_tags:stream_tags", str(p)], capture_output=True, timeout=30)
        data = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except Exception:  # noqa
        return None
    blocks = [(data.get("format") or {}).get("tags") or {}] + [(s.get("tags") or {}) for s in data.get("streams") or []]
    cands = []
    for tags in blocks:
        for k, v in tags.items():
            if ("lyric" in k.lower() or k.lower() in ("uslt", "sylt")) and isinstance(v, str):
                cands.append(v)
    return _best_lyrics(cands)


def embedded_lyrics(p: Path, probe=False):
    try:
        s = _mutagen_lyrics(p)
    except Exception:  # noqa
        s = None
    if s or not probe:
        return s
    return _ffprobe_lyrics(p)


def has_lyrics(p: Path):
    return 1 if (sidecar(p, ".lrc") or sidecar(p, ".txt") or embedded_lyrics(p)) else 0


LRC_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
LRC_META = re.compile(r"^\[(ar|ti|al|by|offset|length|au|re|ve|la|id):", re.I)


def parse_lyrics(text):
    timed, plain = [], []
    for raw in text.replace("\r", "").split("\n"):
        if LRC_META.match(raw.strip()):
            continue
        stamps = list(LRC_RE.finditer(raw))
        body = LRC_RE.sub("", raw).strip()
        if stamps:
            for m in stamps:
                frac = int(m.group(3).ljust(3, "0")[:3]) / 1000.0 if m.group(3) else 0.0
                timed.append((int(m.group(1)) * 60 + int(m.group(2)) + frac, body))
        else:
            plain.append(raw.rstrip())
    if timed:
        timed.sort(key=lambda x: x[0])
        return {"synced": True, "lines": [{"t": round(t, 2), "text": s} for t, s in timed]}
    while plain and not plain[0].strip():
        plain.pop(0)
    while plain and not plain[-1].strip():
        plain.pop()
    return {"synced": False, "lines": [{"t": None, "text": s} for s in plain]}


def read_text(p: Path):
    b = p.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", "replace")


def _decode_bytes(b):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return b.decode("utf-16")
        except Exception:  # noqa
            pass
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except Exception:  # noqa
            continue
    return b.decode("utf-8", "replace")


def _lname(tag):
    return str(tag).rsplit("}", 1)[-1]


def _ttml_time(s):
    """Tiempo de un TTML a segundos: 12.5s, 1250ms, 00:12.500, 00:00:12.500 ... (None si no se entiende)."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)(h|ms|m|s)", s)
        if m:
            return float(m.group(1)) * {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}[m.group(2)]
        parts = s.split(":")
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(s)
    except ValueError:
        return None


def _ttml_text(el):
    out = [el.text or ""]
    for c in el:
        out.append(" " if _lname(c.tag) == "br" else _ttml_text(c))
        out.append(c.tail or "")
    return "".join(out)


def _ttml_lines(raw):
    """Lineas de un TTML (Apple Music / Spicy Lyrics) EN EL ORDEN DEL ARCHIVO. Devuelve (lineas, cantidad_sin_tiempo).
    Cada linea: {t, text} y, si trae sincronia por palabra, w=[[inicio, fin, texto], ...]. ValueError si no sirve."""
    import xml.etree.ElementTree as ET
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if re.search(rb"<!(?:DOCTYPE|ENTITY)", raw[:65536], re.I):
        raise ValueError("El TTML no puede incluir DOCTYPE ni ENTITY")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise ValueError("El TTML no es un XML valido: %s" % e)
    if _lname(root.tag) != "tt":
        raise ValueError("No parece un TTML (falta el elemento <tt>)")
    lines, untimed, agents = [], 0, {}
    for p in root.iter():
        if _lname(p.tag) != "p":
            continue
        # Los TTML de Apple Music / Spicy Lyrics / AMLL llevan tiempos absolutos en cada
        # <p> y <span> (respecto al inicio del audio). El begin del <div>/<body> marca la
        # seccion, NO es un offset a sumar: sumarlo dejaba las letras desfasadas (p.ej. +9 s).
        b, words = _ttml_time(p.get("begin")), []
        bgs = set()  # spans dentro de una voz de fondo (role="x-bg")
        for sp in p.iter():
            if sp is not p and _lname(sp.tag) == "span" and any(_lname(k) == "role" and v == "x-bg" for k, v in sp.attrib.items()):
                bgs.update(sp.iter())
        for sp in p.iter():
            if sp is p or _lname(sp.tag) != "span" or any(_lname(c.tag) == "span" for c in sp):
                continue
            wb, we = _ttml_time(sp.get("begin")), _ttml_time(sp.get("end"))
            tx = re.sub(r"\s+", " ", _ttml_text(sp))
            if tx.strip() and (sp.tail or "")[:1].isspace() and not tx.endswith(" "):
                tx += " "  # el espacio entre <span> marca el fin de palabra (sin espacio = silabas de la misma palabra)
            if wb is not None and tx.strip():
                words.append([wb, we, tx, 1] if sp in bgs else [wb, we, tx])
        if b is not None and words and words[0][0] < b - 0.01:  # tiempos de las palabras relativos a la linea
            for w in words:
                w[0] += b
                w[1] = None if w[1] is None else w[1] + b
        if b is None and words:
            b = words[0][0]
        text = re.sub(r"\s+", " ", _ttml_text(p)).strip()
        if b is None:
            if text:
                untimed += 1
            continue
        ln = {"t": round(b, 2), "text": text}
        ag = next((v for k, v in p.attrib.items() if _lname(k) == "agent"), None)
        if ag:  # cantante: el primero que aparece va a la izquierda, el resto a la derecha (duetos)
            agents.setdefault(ag, len(agents))
            if agents[ag] % 2:
                ln["o"] = 1
        if len(words) >= 2:
            ln["w"] = [[round(w[0], 2), None if w[1] is None else round(w[1], 2), w[2]] + w[3:] for w in words]
        lines.append(ln)
    return lines, untimed


def parse_ttml(raw):
    lines, _ = _ttml_lines(raw)
    if not lines:
        raise ValueError("El TTML no tiene lineas con tiempo (begin=...)")
    lines.sort(key=lambda x: x["t"])
    return {"synced": True, "lines": lines}


def lyrics_from_bytes(raw, fmt):
    return parse_ttml(raw) if fmt == "ttml" else parse_lyrics(_decode_bytes(raw))


def lyrics_check(raw, fmt, dur=0):
    """Revisa un archivo de letra donado. Devuelve estadisticas y avisos; ValueError si no se puede usar (sin tiempos, XML roto...)."""
    from .util import fmt_time
    dur = dur or 0
    warns, seq, allt = [], [], []
    if fmt == "ttml":
        lines, untimed = _ttml_lines(raw)
        timed, words = len(lines), sum(1 for x in lines if x.get("w"))
        seq = [x["t"] for x in lines]
        allt = list(seq)
        if timed and not words:
            warns.append("Es un TTML sin sincronia por palabra (solo por linea)")
    else:
        text = _decode_bytes(raw)
        timed = untimed = words = 0
        for raw_ln in text.replace("\r", "").split("\n"):
            s = raw_ln.strip()
            if not s or LRC_META.match(s):
                continue
            st = list(LRC_RE.finditer(s))
            if st:
                timed += 1
                ts = [int(m.group(1)) * 60 + int(m.group(2)) + (int(m.group(3).ljust(3, "0")[:3]) / 1000.0 if m.group(3) else 0.0) for m in st]
                allt += ts
                if len(ts) == 1:
                    seq.append(ts[0])
            elif LRC_RE.sub("", s).strip():
                untimed += 1
        if re.search(r"\[offset:", text, re.I):
            warns.append("Trae una etiqueta [offset:], que FLACo! no aplica")
        if "\ufffd" in text:
            warns.append("Posibles errores de codificacion (caracteres raros)")
    if timed == 0:
        raise ValueError("La letra no tiene marcas de tiempo: hace falta un .lrc con [mm:ss.xx] o un .ttml con begin=...")
    first, last = min(allt), max(allt)
    ooo = sum(1 for a, b in zip(seq, seq[1:]) if b < a - 0.05)
    past = sum(1 for t in allt if dur > 0 and t > dur + 1.5)
    srt = sorted(allt)
    gaps = sum(1 for a, b in zip(srt, srt[1:]) if b - a > 40)
    if untimed:
        warns.append("%d de %d lineas no tienen marca de tiempo" % (untimed, untimed + timed))
    if ooo:
        warns.append("%d lineas estan fuera de orden en el archivo (el visor las ordena por tiempo)" % ooo)
    if past:
        warns.append("%d lineas empiezan despues de que termina la cancion (dura %s)" % (past, fmt_time(dur)))
    if dur > 0 and last < dur * 0.55 and not past:
        warns.append("La ultima marca esta en %s y la cancion dura %s: la letra podria estar incompleta" % (fmt_time(last), fmt_time(dur)))
    if first > 60:
        warns.append("La primera linea entra recien a los %s" % fmt_time(first))
    if gaps >= 4:
        warns.append("%d pausas de mas de 40 s entre lineas (normal si hay partes instrumentales)" % gaps)
    return {"fmt": fmt, "timed": timed, "untimed": untimed, "words": words, "first": round(first, 1), "last": round(last, 1),
            "dur": round(dur, 1), "ooo": ooo, "past": past, "warnings": warns}


def _lyr_dir():
    return DATA_DIR / "lyrics"


def lyr_cleanup(lid):
    for e in ("lrc", "ttml"):
        try:
            (_lyr_dir() / ("%d.%s" % (lid, e))).unlink()
        except OSError:
            pass


def lyr_credit(con, uid):
    if uid == "archivo":  # letra bajada del Archivo FLACo!
        return {"by": "Archivo FLACo!", "anon": False, "deleted": False}
    u = con.execute("SELECT name,lb_mode FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        return {"by": None, "anon": False, "deleted": True}
    if (u["lb_mode"] or "public") != "public":
        return {"by": None, "anon": True, "deleted": False}
    return {"by": u["name"], "anon": False, "deleted": False}


def get_lyrics(tr):
    try:  # 1) la letra donada y aprobada mas reciente reemplaza a cualquier otra
        con = db()
        try:
            r = con.execute("SELECT id,fmt,user_id FROM lyrics_don WHERE track_rel=? AND status='approved' ORDER BY reviewed DESC, id DESC LIMIT 1",
                            (tr["rel"],)).fetchone()
            cr = lyr_credit(con, r["user_id"]) if r else None
        finally:
            con.close()
        if r:
            out = lyrics_from_bytes((_lyr_dir() / ("%d.%s" % (r["id"], r["fmt"]))).read_bytes(), r["fmt"])
            if out["lines"]:
                out["credit"] = cr
                return out
    except Exception as e:  # noqa
        log.warning("Letra donada ilegible (%s): %s", tr["rel"], e)
    p = _mdir() / tr["rel"]
    for ext in (".lrc", ".txt"):
        s = sidecar(p, ext)
        if s:
            return parse_lyrics(read_text(s))
    t = embedded_lyrics(p, probe=True)
    return parse_lyrics(t) if t else None


def embedded_art(p: Path):
    try:
        mf = mutagen.File(str(p))
        if mf is None:
            return None
        if getattr(mf, "pictures", None):
            return mf.pictures[0].data
        t = getattr(mf, "tags", None)
        if t is not None:
            if hasattr(t, "getall"):
                for fr in t.getall("APIC"):
                    return fr.data
            if "covr" in t:
                return bytes(t["covr"][0])
    except Exception:
        return None
    return None
