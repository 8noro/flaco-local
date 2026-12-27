# -*- coding: utf-8 -*-
"""Importar un DVD ripeado (carpeta VIDEO_TS o .iso) a un «menu de DVD» de FLACo! (4.0). Python puro + ffmpeg; no necesita libdvdread.

Que hace:
  * Lee VIDEO_TS.IFO / VTS_nn_0.IFO (titulos, capitulos, celdas, paletas y menus).
  * Cada titulo: junta SOLO los sectores de sus celdas de los VOB (no los trozos de 1 GB sueltos), lo convierte a MP4 (H.264 + AAC, 1er audio),
    con sus capitulos dentro del MP4 y en dvd.json.
  * Cada menu original alcanzable: video de fondo (MP4), graficos de los botones (la capa de «subpicture» decodificada a PNG: normal, seleccionado
    y activado) y la zona de cada boton con su navegacion arriba/abajo/izq/der.
  * Acciones de boton: se entienden las directas (JumpTT, JumpVTS_TT, JumpVTS_PTT, JumpSS/CallSS a un menu, LinkPGCN). Los comandos con condiciones,
    registros (GPRM) o ajustes de audio/subtitulos NO: ese boton se ve pero no hace nada (el reproductor avisa). No hay maquina virtual del disco.
  * Discos cifrados (CSS) no se pueden leer: se avisa. Hay que ripearlos descifrados (MakeMKV, DVD Decrypter «File» mode, etc.).
Todo lo que sale es opcional salvo los titulos: si algo del menu falla, el DVD queda igual con el menu simple.
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path


class DVDError(Exception):
    pass


def _u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def _u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def _bcd(x):
    return (x >> 4) * 10 + (x & 15)


def _bcd_time(t):
    """hh mm ss ff (BCD, los 2 bits altos de ff dan los cuadros por segundo) -> segundos."""
    fps = {1: 25.0, 3: 29.97}.get(t[3] >> 6, 25.0)
    return _bcd(t[0]) * 3600 + _bcd(t[1]) * 60 + _bcd(t[2]) + _bcd(t[3] & 0x3F) / fps


# ---------------------------------------------------------------------------- IFO
def _parse_pgc(b, o):
    nprog, ncell = b[o + 2], b[o + 3]
    cmd_off, pm_off, cp_off = _u16(b, o + 0xE4), _u16(b, o + 0xE6), _u16(b, o + 0xE8)
    pg = {"dur": _bcd_time(b[o + 4:o + 8]), "palette": [_u32(b, o + 0xA4 + 4 * i) for i in range(16)], "programs": [], "cells": [], "pre": []}
    if pm_off and nprog:
        pg["programs"] = [b[o + pm_off + i] for i in range(nprog)]
    if cp_off:
        for i in range(ncell):
            c = o + cp_off + 24 * i
            cat = b[c]
            pg["cells"].append({"bmode": cat >> 6, "btype": (cat >> 4) & 3, "dur": _bcd_time(b[c + 4:c + 8]), "first": _u32(b, c + 8), "last": _u32(b, c + 20)})
    if cmd_off:
        npre = _u16(b, o + cmd_off)
        pg["pre"] = [bytes(b[o + cmd_off + 8 + 8 * i:o + cmd_off + 16 + 8 * i]) for i in range(npre)]
    return pg


def _parse_pgcit(b, sector):
    """VTS_PGCIT (titulos): lista de PGC por numero (1-based)."""
    out = []
    if not sector:
        return out
    base = sector * 2048
    for i in range(_u16(b, base)):
        so = base + 8 + 8 * i
        out.append(_parse_pgc(b, base + _u32(b, so + 4)))
    return out


def _parse_menu_pgcs(b, sector):
    """VMGM_PGCI_UT / VTSM_PGCI_UT: PGC de menu del primer idioma, con su tipo (2 titulos, 3 raiz, 4 subtitulos, 5 audio, 6 angulos, 7 capitulos)."""
    out = []
    if not sector:
        return out
    base = sector * 2048
    if _u16(b, base) < 1:
        return out
    lu = base + _u32(b, base + 8 + 4)
    for j in range(_u16(b, lu)):
        so = lu + 8 + 8 * j
        pg = _parse_pgc(b, lu + _u32(b, so + 4))
        pg.update(menu=b[so] & 0x0F, entry=bool(b[so] & 0x80), pgcn=j + 1)
        out.append(pg)
    return out


def _video_attr(b, off):
    a = b[off]
    return {"pal": ((a >> 4) & 3) == 1, "wide": ((a >> 2) & 3) == 3}


def parse_vmg(b):
    if b[:12] != b"DVDVIDEO-VMG":
        raise DVDError("VIDEO_TS.IFO no es un IFO de DVD válido")
    tt = _u32(b, 0xC4) * 2048
    titles = []
    for i in range(_u16(b, tt)):
        o = tt + 8 + 12 * i
        titles.append({"angles": b[o + 1], "vts": b[o + 6], "ttn": b[o + 7]})
    fp = _parse_pgc(b, _u32(b, 0x84)) if _u32(b, 0x84) else None
    return {"titles": titles, "menus": _parse_menu_pgcs(b, _u32(b, 0xC8)), "fp": fp, "attr": _video_attr(b, 0x100), "has_vob": bool(_u32(b, 0xC0))}


def parse_vts(b):
    if b[:12] != b"DVDVIDEO-VTS":
        raise DVDError("Un VTS_xx_0.IFO no es válido")
    ptt, titles_pgc = _u32(b, 0xC8) * 2048, _parse_pgcit(b, _u32(b, 0xCC))
    ptts = []
    if ptt:
        n, last = _u16(b, ptt), _u32(b, ptt + 4)
        offs = [_u32(b, ptt + 8 + 4 * i) for i in range(n)]
        for i in range(n):
            end = offs[i + 1] if i + 1 < n else last + 1
            ptts.append([(_u16(b, ptt + o), _u16(b, ptt + o + 2)) for o in range(offs[i], end, 4)])
    return {"pgcs": titles_pgc, "ptts": ptts, "menus": _parse_menu_pgcs(b, _u32(b, 0xD0)), "attr": _video_attr(b, 0x200), "mattr": _video_attr(b, 0x100)}


# ---------------------------------------------------------------------------- conjunto de VOB (sectores de 2048 bytes a traves de varios archivos)
class VobSet:
    def __init__(self, files):
        self.files = [Path(f) for f in files]
        self.sizes = [f.stat().st_size // 2048 for f in self.files]

    def total(self):
        return sum(self.sizes)

    def read(self, first, last, chunk=512):
        """Itera bloques de bytes con los sectores first..last (incluidos)."""
        s = first
        base = 0
        for f, n in zip(self.files, self.sizes):
            if s > last:
                break
            if s >= base + n:
                base += n
                continue
            with open(f, "rb") as fh:
                while s <= last and s < base + n:
                    k = min(chunk, last - s + 1, base + n - s)
                    fh.seek((s - base) * 2048)
                    data = fh.read(k * 2048)
                    if not data:
                        break
                    yield data
                    s += len(data) // 2048
            base += n

    def sector(self, s):
        for d in self.read(s, s, 1):
            return d
        return b""


def _title_cells(pg):
    return [c for c in pg["cells"] if c["btype"] == 0 or c["bmode"] == 1]  # un solo angulo


def _cell_ranges(cells):
    return [(c["first"], c["last"]) for c in cells]


def _write_cells(vobs, cells, out_path, cb=None):
    """Copia los sectores de las celdas a un unico .vob; detecta cifrado CSS."""
    total = sum(c["last"] - c["first"] + 1 for c in cells) or 1
    done = 0
    with open(out_path, "wb") as fo:
        for c in cells:
            for data in vobs.read(c["first"], c["last"]):
                if done < 64:
                    for k in range(0, len(data), 2048):
                        sec = data[k:k + 2048]
                        if len(sec) == 2048 and sec[14:17] == b"\x00\x00\x01" and sec[17] in (0xE0, 0xBD, 0xC0) and sec[0x14] & 0x30:
                            raise DVDError("El disco está cifrado (CSS). Hay que ripearlo descifrado: MakeMKV (copia completa) o DVD Decrypter en modo «File».")
                fo.write(data)
                done += len(data) // 2048
                if cb:
                    cb(done / total)


def _chapters(vts, ttn, pg):
    """Inicios de capitulo (segundos) segun la tabla PTT de ese titulo."""
    sel = {id(c) for c in _title_cells(pg)}
    starts, t = [], 0.0
    for c in pg["cells"]:
        if id(c) in sel:
            starts.append(t)
            t += c["dur"]
        else:
            starts.append(None)
    res = []
    if 0 < ttn <= len(vts["ptts"]):
        for pgcn, pgn in vts["ptts"][ttn - 1]:
            if vts["pgcs"] and pgcn - 1 < len(vts["pgcs"]) and vts["pgcs"][pgcn - 1] is pg and 0 < pgn <= len(pg["programs"]):
                cn = pg["programs"][pgn - 1]
                if 0 < cn <= len(starts) and starts[cn - 1] is not None:
                    res.append(round(starts[cn - 1], 3))
    return sorted(set(res)) or [0.0]


# ---------------------------------------------------------------------------- comandos de la maquina virtual (solo los directos)
def decode_cmd(c):
    if len(c) < 8 or (c[0] >> 5) != 1 or (c[1] >> 4) & 7:
        return {"t": "none"}  # condicionales, sets de registros, etc.: no soportado
    jump, op = (c[0] >> 4) & 1, c[1] & 15
    if not jump:
        if op == 4:
            return {"t": "pgc", "n": ((c[6] << 8) | c[7]) & 0x7FFF}
        return {"t": "none"}
    if op == 2:
        return {"t": "title", "n": c[5] & 0x7F}
    if op == 3:
        return {"t": "vtstitle", "n": c[5] & 0x7F}
    if op == 5:
        return {"t": "vtsptt", "n": c[5] & 0x7F, "ch": ((c[2] & 3) << 8) | c[3]}
    if op in (6, 8):
        typ, mid = c[5] >> 6, c[5] & 15
        if typ == 1:
            return {"t": "menu", "dom": "g", "id": mid}
        if typ == 2:
            return {"t": "menu", "dom": "v", "vts": c[4] if op == 6 else 0, "id": mid}
        if typ == 3:
            return {"t": "menu", "dom": "g", "pgcn": ((c[2] & 0x7F) << 8) | c[3]}
    return {"t": "none"}


# ---------------------------------------------------------------------------- NAV (botones) y SPU (graficos de los botones)
def parse_hli(sec):
    if len(sec) < 2048 or sec[0:4] != b"\x00\x00\x01\xba":
        return None
    pos = 14 + (sec[13] & 7)
    if sec[pos:pos + 4] == b"\x00\x00\x01\xbb":
        pos += 6 + _u16(sec, pos + 4)
    if sec[pos:pos + 4] != b"\x00\x00\x01\xbf" or sec[pos + 6] != 0:
        return None
    h = pos + 7 + 0x60
    if _u16(sec, h) & 3 == 0:
        return None
    nbtn = sec[h + 17]
    if not nbtn:
        return None
    coli = [(_u32(sec, h + 22 + 8 * g), _u32(sec, h + 22 + 8 * g + 4)) for g in range(3)]
    btns = []
    for i in range(min(nbtn, 36)):
        o = h + 46 + 18 * i
        v1, v2 = int.from_bytes(sec[o:o + 3], "big"), int.from_bytes(sec[o + 3:o + 6], "big")
        btns.append({"coln": v1 >> 22, "x0": (v1 >> 12) & 0x3FF, "x1": v1 & 0x3FF, "y0": (v2 >> 12) & 0x3FF, "y1": v2 & 0x3FF,
                     "up": sec[o + 6] & 0x3F, "down": sec[o + 7] & 0x3F, "left": sec[o + 8] & 0x3F, "right": sec[o + 9] & 0x3F,
                     "auto": v2 >> 22, "cmd": bytes(sec[o + 10:o + 18])})
    return {"coli": coli, "btns": btns, "start": sec[h + 20] or 1}


def _spu_pieces(sec):
    """(substream, datos) de los paquetes private_stream_1 con subtitulos/subpicture de un sector."""
    out = []
    if sec[0:4] != b"\x00\x00\x01\xba":
        return out
    pos = 14 + (sec[13] & 7)
    while pos + 6 <= 2048 and sec[pos:pos + 3] == b"\x00\x00\x01":
        code, ln = sec[pos + 3], _u16(sec, pos + 4)
        if code == 0xBD and pos + 9 <= 2048:
            hl = sec[pos + 8]
            d = sec[pos + 9 + hl:pos + 6 + ln]
            if d and 0x20 <= d[0] < 0x40:
                out.append((d[0], d[1:]))
        if code == 0xBA:
            break
        pos += 6 + ln
    return out


def _decode_spu(spu):
    """Devuelve (x, y, w, h, filas de indices 0-3, colores[4], contrastes[4]) del primer cuadro del SPU."""
    size, dcsq = _u16(spu, 0), _u16(spu, 2)
    area = off = col = con = None
    p, seen = dcsq, set()
    while p + 4 <= len(spu) and p not in seen:
        seen.add(p)
        nxt, q = _u16(spu, p + 2), p + 4
        while q < len(spu) and spu[q] != 0xFF:
            c = spu[q]
            if c in (0, 1, 2):
                q += 1
            elif c == 3:
                col = [spu[q + 2] & 15, spu[q + 2] >> 4, spu[q + 1] & 15, spu[q + 1] >> 4]  # indexado por valor de pixel 0..3
                q += 3
            elif c == 4:
                con = [spu[q + 2] & 15, spu[q + 2] >> 4, spu[q + 1] & 15, spu[q + 1] >> 4]
                q += 3
            elif c == 5:
                b = spu[q + 1:q + 7]
                area = ((b[0] << 4) | (b[1] >> 4), ((b[1] & 15) << 8) | b[2], (b[3] << 4) | (b[4] >> 4), ((b[4] & 15) << 8) | b[5])
                q += 7
            elif c == 6:
                off = (_u16(spu, q + 1), _u16(spu, q + 3))
                q += 5
            elif c == 7:
                q += 1 + _u16(spu, q + 1)
            else:
                break
        if nxt == p:
            break
        p = nxt
    if not (area and off and col and con):
        raise DVDError("SPU incompleto")
    x0, x1, y0, y1 = area
    w, h = x1 - x0 + 1, y1 - y0 + 1

    def field(start, end):
        rows, pos, nib, half = [], start, 0, 0
        data = spu

        def rd():
            nonlocal pos, half
            v = data[pos] >> 4 if half == 0 else data[pos] & 15
            if half:
                pos += 1
            half ^= 1
            return v

        while pos < end and len(rows) < (h + 1) // 2 + 1:
            line, x = [], 0
            while x < w and pos < end:
                n = rd()
                if n >= 4:
                    run, c = n >> 2, n & 3
                else:
                    v = (n << 4) | rd()
                    if v >= 0x10:
                        run, c = v >> 2, v & 3
                    else:
                        v = (v << 4) | rd()
                        if v >= 0x40:
                            run, c = v >> 2, v & 3
                        else:
                            v = (v << 4) | rd()
                            run, c = v >> 2, v & 3
                            if run == 0:
                                run = w - x
                run = min(run, w - x)
                line += [c] * run
                x += run
            if half:
                half, pos = 0, pos + 1
            rows.append(line + [0] * (w - len(line)))
        return rows

    top, bot = field(off[0], off[1] if off[1] > off[0] else size), field(off[1], size)
    rows = []
    for i in range(h):
        src = top if i % 2 == 0 else bot
        k = i // 2
        rows.append(src[k] if k < len(src) else [0] * w)
    return x0, y0, w, h, rows, col, con


def _rgb(ycc):
    y, cr, cb = (ycc >> 16) & 255, (ycc >> 8) & 255, ycc & 255
    yy = (y - 16) * 1.164
    cl = lambda v: max(0, min(255, int(round(v))))
    return cl(yy + 1.596 * (cr - 128)), cl(yy - 0.813 * (cr - 128) - 0.391 * (cb - 128)), cl(yy + 2.018 * (cb - 128))


def _unpack_coli(v):
    """32 bits: 4 indices de color (e2, e1, patron, fondo) y 4 contrastes -> por valor de pixel 0..3."""
    cols = [(v >> 16) >> (4 * k) & 15 for k in range(4)]
    cons = [v >> (4 * k) & 15 for k in range(4)]
    return cols, cons


def _render(spu, palette, hli, size, out_dir, stem):
    """Escribe stem_n.png (normal), stem_s<k>.png y stem_a<k>.png (boton seleccionado / activado). Devuelve nombres de archivo."""
    from PIL import Image

    x0, y0, w, h, rows, col, con = spu
    W, H = size

    def build(over=None):
        """over = (rect, colores, contrastes): dentro del rect se usa ese mapa de color en vez del normal."""
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        px = img.load()
        for j in range(h):
            y = y0 + j
            if y >= H:
                break
            row = rows[j]
            for i in range(w):
                x = x0 + i
                if x >= W:
                    break
                c = row[i]
                cc, kk = col, con
                if over and over[0][0] <= x <= over[0][2] and over[0][1] <= y <= over[0][3]:
                    cc, kk = over[1], over[2]
                a = kk[c] * 17
                if a:
                    r, g, b = _rgb(palette[cc[c]])
                    px[x, y] = (r, g, b, a)
        return img

    names = {"n": f"{stem}_n.png"}
    build().save(out_dir / names["n"], optimize=True)
    for k, b in enumerate(hli["btns"], 1):
        rect = (b["x0"], b["y0"], b["x1"], b["y1"])
        sel, act = hli["coli"][min(b["coln"], 3) - 1 if b["coln"] else 0]
        for kind, v in (("s", sel), ("a", act)):
            cc, kk = _unpack_coli(v)
            fn = f"{stem}_{kind}{k}.png"
            build((rect, cc, kk)).save(out_dir / fn, optimize=True)
            names[f"{kind}{k}"] = fn
    return names


# ---------------------------------------------------------------------------- ffmpeg
def _ffprobe_dur(ffprobe, p):
    try:
        return float(subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)], capture_output=True, text=True, timeout=60).stdout.strip())
    except Exception:  # noqa
        return 0.0


def _ffmpeg(cmd, dur, cb):
    if shutil.which("nice"):
        cmd = ["nice", "-n", "10"] + cmd
    p = subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    err = []
    import threading

    threading.Thread(target=lambda: err.extend(p.stderr.readlines()[-6:]), daemon=True).start()
    for ln in p.stdout:
        if ln.startswith(("out_time_us=", "out_time_ms=")):
            try:
                us = int(ln.split("=")[1])
            except ValueError:
                continue
            if dur > 0 and us > 0 and cb:
                cb(min(1.0, us / 1e6 / dur))
    p.wait()
    if p.returncode != 0:
        raise DVDError("ffmpeg falló: " + "".join(err).strip()[-200:])


def _vf(w, h, dar):
    ww = int(round(h * dar / 2)) * 2
    return "yadif=mode=0:parity=-1:deint=1,scale=%d:%d,setsar=1" % (ww, h)


# ---------------------------------------------------------------------------- principal
def _find(src, name):
    for p in Path(src).rglob("*"):
        if p.is_file() and p.name.upper() == name.upper():
            return p
    return None


def _from_iso(src, tools_7z):
    iso = next((p for p in Path(src).glob("*") if p.suffix.lower() == ".iso"), None)
    if not iso:
        return
    exe = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
    if not exe:
        raise DVDError("Para abrir un .iso el servidor necesita 7-Zip (p7zip). Instalalo o subí la carpeta VIDEO_TS.")
    r = subprocess.run([exe, "x", "-y", "-o" + str(Path(src) / "iso"), str(iso), "VIDEO_TS/*"], capture_output=True, text=True)
    if r.returncode != 0:
        raise DVDError("No pude abrir el .iso: " + (r.stderr or r.stdout)[-160:])
    iso.unlink(missing_ok=True)


def disc_source(path):
    """Lo que eligió la persona -> su carpeta VIDEO_TS o su .iso. No busca en ningún otro lado."""
    p = Path(path)
    if p.is_file() and p.suffix.lower() == ".iso":
        return p
    if p.is_dir():
        for d in [p] + [c for c in p.iterdir() if c.is_dir() and c.name.upper() == "VIDEO_TS"]:
            if any(f.name.upper() == "VIDEO_TS.IFO" for f in d.iterdir()):
                return d
    raise DVDError("Ahí no hay un DVD: elegí el disco, la carpeta VIDEO_TS (o la que la contiene) o un .iso.")


def _extract_iso(iso, dest):
    exe = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
    if not exe:
        exe = next((p for p in (os.path.join(os.environ.get(v, ""), "7-Zip", "7z.exe") for v in ("ProgramFiles", "ProgramFiles(x86)"))
                    if os.path.isfile(p)), None)
    if not exe:
        raise DVDError("Para abrir un .iso hace falta 7-Zip. Instalalo, o montá el .iso y elegí la unidad.")
    r = subprocess.run([exe, "x", "-y", "-o" + str(dest), str(iso), "VIDEO_TS/*"], capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        raise DVDError("No pude abrir el .iso: " + (r.stderr or r.stdout)[-160:])


def import_dvd(src, out, ffmpeg="ffmpeg", ffprobe="ffprobe", progress=None, name=""):
    """src: carpeta con VIDEO_TS.IFO y VTS_*.IFO/VOB (o un .iso). out: carpeta del DVD en FLACo! (se escriben titulos y menu/). Devuelve {items, menus}."""
    P = progress or (lambda stage, pct: None)
    src, out = Path(src), Path(out)
    iso_tmp = None
    if src.is_file():                    # .iso elegido en el disco: se abre aparte, el original no se toca
        iso_tmp = Path(tempfile.mkdtemp(prefix="dvdiso_", dir=str(out)))
        try:
            _extract_iso(src, iso_tmp)
            return import_dvd(iso_tmp, out, ffmpeg, ffprobe, progress, name)
        finally:
            shutil.rmtree(iso_tmp, ignore_errors=True)
    if src.name == ".src":               # solo lo subido por la web se puede modificar
        _from_iso(src, None)
    ifo = _find(src, "VIDEO_TS.IFO")
    if not ifo:
        raise DVDError("No encuentro VIDEO_TS.IFO: subí la carpeta VIDEO_TS completa (o el .iso).")
    root = ifo.parent
    vmg = parse_vmg(ifo.read_bytes())
    if not vmg["titles"]:
        raise DVDError("El disco no tiene títulos.")
    vts_cache = {}

    def vts(n):
        if n not in vts_cache:
            p = _find(root, "VTS_%02d_0.IFO" % n)
            vts_cache[n] = parse_vts(p.read_bytes()) if p else None
        return vts_cache[n]

    def vobs(n, menu=False):
        if n == 0:
            f = _find(root, "VIDEO_TS.VOB")
            return VobSet([f]) if f else None
        if menu:
            f = _find(root, "VTS_%02d_0.VOB" % n)
            return VobSet([f]) if f else None
        fs = [p for p in sorted(root.iterdir(), key=lambda q: q.name.upper()) if p.is_file() and p.name.upper().startswith("VTS_%02d_" % n) and p.suffix.upper() == ".VOB" and not p.name.upper().endswith("_0.VOB")]
        return VobSet(fs) if fs else None

    tmp = Path(tempfile.mkdtemp(prefix="dvdimp_", dir=str(out)))
    try:
        # ---- titulos
        plan = []
        for gi, t in enumerate(vmg["titles"], 1):
            v = vts(t["vts"])
            if not v or not (0 < t["ttn"] <= len(v["ptts"])) or not v["ptts"][t["ttn"] - 1]:
                continue
            pgcn = v["ptts"][t["ttn"] - 1][0][0]
            if not (0 < pgcn <= len(v["pgcs"])):
                continue
            pg = v["pgcs"][pgcn - 1]
            cells = _title_cells(pg)
            dur = sum(c["dur"] for c in cells)
            if cells and dur >= 3 and vobs(t["vts"]):
                plan.append((gi, t, v, pg, cells, dur))
        if not plan:
            raise DVDError("No encontré títulos reproducibles (¿faltan los VTS_xx_n.VOB?).")
        longest = max(p[5] for p in plan)
        tot = sum(p[5] for p in plan) or 1
        items, tmap, done = [], {}, 0.0
        for gi, t, v, pg, cells, dur in plan:
            vs = vobs(t["vts"])
            tv = tmp / "t.vob"
            P("Título %d de %d: leyendo del disco" % (len(items) + 1, len(plan)), (done / tot) * 0.9)
            _write_cells(vs, cells, tv)
            chs = _chapters(v, t["ttn"], pg)
            meta = tmp / "meta.txt"
            lines = [";FFMETADATA1"]
            for k, s in enumerate(chs):
                e = chs[k + 1] if k + 1 < len(chs) else dur
                lines += ["[CHAPTER]", "TIMEBASE=1/1000", "START=%d" % (s * 1000), "END=%d" % max(e * 1000, s * 1000 + 1), "title=Capítulo %d" % (k + 1)]
            meta.write_text("\n".join(lines) + "\n", "utf-8")
            fn = "titulo%02d.mp4" % gi
            h = 576 if v["attr"]["pal"] else 480
            dar = 16 / 9 if v["attr"]["wide"] else 4 / 3
            base = done

            def cb(f, base=base, dur=dur, gi=gi):
                P("Título %d de %d: convirtiendo a MP4" % (len(items) + 1, len(plan)), ((base + f * dur) / tot) * 0.9)

            _ffmpeg([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-fflags", "+genpts", "-i", str(tv), "-i", str(meta), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "1", "-map_chapters", "1",
                     "-vf", _vf(0, h, dar), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21", "-preset", "veryfast", "-c:a", "aac", "-ac", "2", "-b:a", "160k", "-movflags", "+faststart", str(out / fn)], dur, cb)
            tv.unlink(missing_ok=True)
            done += dur
            tmap[(t["vts"], t["ttn"])] = fn
            tmap[gi] = fn
            items.append({"f": fn, "title": "Título %d" % (len(items) + 1), "kind": "main" if dur >= 0.6 * longest else "extra", "dur": round(dur, 1),
                          "ch": [{"t": s, "n": "Capítulo %d" % (k + 1)} for k, s in enumerate(chs)] if len(chs) > 1 else []})
        # ---- menus (si falla algo, el DVD queda con el menu simple)
        menus = None
        try:
            P("Leyendo los menús originales", 0.92)
            menus = _export_menus(vmg, vts, vobs, root, out, tmp, tmap, ffmpeg, ffprobe, P)
        except Exception as e:  # noqa
            menus = None
            P("Menús originales: %s" % e, 0.98)
        return {"items": items, "menus": menus, "bg": _make_cover(out, menus, items, ffmpeg)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _make_cover(out, menus, items, ffmpeg):
    """cover.jpg: un cuadro del menu de inicio con los botones dibujados (o de la pelicula) para la tarjeta y el fondo del menu simple."""
    try:
        from PIL import Image

        m = menus["list"].get(menus["start"]) if menus else None
        src, t = (out / m["video"], 1) if m else (out / items[0]["f"], max(1, items[0].get("dur", 10) * 0.1))
        tmpf = out / ".cover.png"
        subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(src), "-frames:v", "1", str(tmpf)], check=True, timeout=120)
        im = Image.open(tmpf).convert("RGBA")
        if m:
            im.alpha_composite(Image.open(out / m["normal"]).convert("RGBA").resize(im.size))
        im.convert("RGB").save(out / "cover.jpg", quality=85)
        tmpf.unlink(missing_ok=True)
        return "cover.jpg"
    except Exception:  # noqa
        return ""


def _export_menus(vmg, vts, vobs, root, out, tmp, tmap, ffmpeg, ffprobe, P):
    mdir = out / "menu"
    mdir.mkdir(exist_ok=True)
    def menus_of(dom, vn):
        if dom == "g":
            return vmg["menus"]
        v = vts(vn)
        return v["menus"] if v else []

    def find_menu(dom, vn, mid=None, pgcn=None):
        L = menus_of(dom, vn)
        if pgcn:
            return next((m for m in L if m["pgcn"] == pgcn), None)
        c = [m for m in L if m["menu"] == mid]
        return next((m for m in c if m["entry"]), c[0] if c else None)

    def resolve(dom, vn, a):
        d2 = a["dom"]
        v2 = 0 if d2 == "g" else (a.get("vts") or (vn if dom == "v" else 1))
        tgt = find_menu(d2, v2, a.get("id"), a.get("pgcn"))
        return (d2, v2, tgt["pgcn"]) if tgt else None

    # arranque: comando de «primera reproduccion», o el menu de titulos, o la raiz del primer VTS
    start = None
    fp = vmg["fp"]
    if fp and fp["pre"]:
        a = decode_cmd(fp["pre"][0])
        if a["t"] == "menu":
            start = resolve("g", 0, a)
    if not start:
        m = find_menu("g", 0, 2)
        if m:
            start = ("g", 0, m["pgcn"])
        else:
            fv = next((t["vts"] for t in vmg["titles"]), 1)
            m = find_menu("v", fv, 3) or find_menu("v", fv, 2)
            if m:
                start = ("v", fv, m["pgcn"])
    if not start:
        return None
    todo, seen, result = [start], {}, {}
    while todo and len(result) < 24:
        key = todo.pop(0)
        if key in seen:
            continue
        dom, vn, pgcn = key
        mid = ("mg%d" % pgcn) if dom == "g" else ("mv%02d_%d" % (vn, pgcn))
        seen[key] = mid
        pg = next((m for m in menus_of(dom, vn) if m["pgcn"] == pgcn), None)
        vs = vobs(vn if dom == "v" else 0, menu=True)
        cells = _title_cells(pg) if pg else []
        if not pg or not cells or not vs:
            continue
        attr = vmg["attr"] if dom == "g" else vts(vn)["mattr"]
        size = (720, 576 if attr["pal"] else 480)
        dar = 16 / 9 if attr["wide"] else 4 / 3
        # NAV (botones) y SPU (graficos): primer VOBU con resaltado
        hli, spu_parts, got = None, {}, None
        n = 0
        for c in cells:
            for data in vs.read(c["first"], min(c["last"], c["first"] + 4000)):
                for k in range(0, len(data), 2048):
                    sec = data[k:k + 2048]
                    if hli is None:
                        hli = parse_hli(sec)
                    for sid, d in _spu_pieces(sec):
                        buf = spu_parts.setdefault(sid, bytearray())
                        buf += d
                        if len(buf) >= 2 and len(buf) >= _u16(buf, 0) and got is None:
                            got = bytes(buf[:_u16(buf, 0)])
                    n += 1
            if hli and got:
                break
        if not hli or not got:
            continue
        spu = _decode_spu(got)
        names = _render(spu, pg["palette"], hli, size, mdir, mid)
        mv = tmp / "m.vob"
        _write_cells(vs, cells[:3], mv)
        dur = min(120.0, max(2.0, sum(c["dur"] for c in cells[:3])))
        mfn = mid + ".mp4"
        _ffmpeg([ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-fflags", "+genpts", "-i", str(mv), "-t", str(dur), "-map", "0:v:0", "-map", "0:a:0?", "-vf", _vf(0, size[1], dar),
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "25", "-preset", "veryfast", "-c:a", "aac", "-ac", "2", "-b:a", "128k", "-movflags", "+faststart", str(mdir / mfn)], dur, None)
        mv.unlink(missing_ok=True)
        btns = []
        for k, b in enumerate(hli["btns"], 1):
            a = decode_cmd(b["cmd"])
            act = {"t": "none"}
            if a["t"] == "title" and a["n"] in tmap:
                act = {"t": "title", "f": tmap[a["n"]]}
            elif a["t"] == "vtstitle" and (vn, a["n"]) in tmap:
                act = {"t": "title", "f": tmap[(vn, a["n"])]}
            elif a["t"] == "vtsptt" and (vn, a["n"]) in tmap:
                act = {"t": "title", "f": tmap[(vn, a["n"])], "ch": max(0, a["ch"] - 1)}
            elif a["t"] in ("menu", "pgc"):
                if a["t"] == "pgc":
                    tgt = find_menu(dom, vn, pgcn=a["n"])
                    nk = (dom, vn, tgt["pgcn"]) if tgt else None
                else:
                    nk = resolve(dom, vn, a)
                if nk:
                    act = {"t": "menu", "id": ("mg%d" % nk[2]) if nk[0] == "g" else ("mv%02d_%d" % (nk[1], nk[2]))}
                    todo.append(nk)
            btns.append({"n": k, "x": b["x0"] / size[0], "y": b["y0"] / size[1], "w": (b["x1"] - b["x0"] + 1) / size[0], "h": (b["y1"] - b["y0"] + 1) / size[1],
                         "up": b["up"], "down": b["down"], "left": b["left"], "right": b["right"], "sel": names.get("s%d" % k), "act": names.get("a%d" % k), "do": act})
        result[mid] = {"video": "menu/" + mfn, "normal": "menu/" + names["n"], "dar": round(dar, 4), "start": min(hli["start"], len(btns)),
                       "buttons": [dict(b, sel="menu/" + b["sel"], act="menu/" + b["act"]) for b in btns]}
        P("Menú %d" % len(result), 0.95)
    if not result:
        return None
    sid = seen[start]
    if sid not in result:
        return None
    # acciones que apuntan a menus que no se pudieron exportar: ninguna
    for m in result.values():
        for b in m["buttons"]:
            if b["do"]["t"] == "menu" and b["do"]["id"] not in result:
                b["do"] = {"t": "none"}
    return {"start": sid, "list": result}
