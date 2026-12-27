"""Escaneo de la biblioteca (publica y Admin Music)."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from .config import ADM_DIR, AUDIO_EXT, EXTRA, GAMES, GON, LINK_ROOTS, META_REV, MISSING_EXT, MISTERIO, RESCAN_S, UG, XON, log
from .db import _TL, _mdir, db
from .util import album_name_year, find_cover, natural_key, sort_key, strip_remaster
from .meta import _upsert_missing, album_date_tag, has_lyrics, read_meta


# ----------------------------------------------------------------------------
# Escaneo de la biblioteca
# ----------------------------------------------------------------------------
SCAN = {"running": False, "last": 0.0, "files": 0, "error": None}
SCAN_LOCK = threading.Lock()
SCAN_ADM = {"running": False, "last": 0.0, "files": 0, "error": None}  # estado del escaneo de Admin Music
SCAN_ADM_LOCK = threading.Lock()


def _link_ok(p):
    """Un symlink de la biblioteca solo vale si apunta dentro de la carpeta de la biblioteca (o de una carpeta de OS_LINK_ROOTS): si no, el escaner indexaria
    (y el servidor serviria) archivos arbitrarios del disco. Lo que no es un enlace pasa directo."""
    if not os.path.islink(str(p)):
        return True
    try:
        rp = os.path.realpath(str(p))
    except OSError:
        return False
    for r in (str(_mdir()),) + LINK_ROOTS:
        r = os.path.realpath(r).rstrip(os.sep)
        if rp == r or rp.startswith(r + os.sep):
            return True
    log.warning("Escaneo: se ignora %s: es un enlace que sale de la biblioteca (apunta a %s). Si es a proposito, suma esa carpeta a OS_LINK_ROOTS", p, rp)
    return False


def _album_files(d: Path):
    out = []
    for root, dirs, files in os.walk(d):
        dirs[:] = sorted([x for x in dirs if not x.startswith(".") and _link_ok(os.path.join(root, x))], key=natural_key)
        for f in sorted(files, key=natural_key):
            if not f.startswith(".") and Path(f).suffix.lower() in AUDIO_EXT | {MISSING_EXT} and _link_ok(os.path.join(root, f)):
                out.append(Path(root) / f)
    return out


def _extra_dirs(root=None):
    """Carpetas de _extra/<Artista>/ (el «Contenido extra» de cada artista) o, con root=GAMES, de _juegos/<Compositor>/ (musica de juegos).
    Se escanean al final, cuando el artista ya existe."""
    x = _mdir() / (root or EXTRA)
    try:
        if not x.is_dir() or not _link_ok(x):
            return []
        return sorted((p for p in x.iterdir() if p.is_dir() and not p.name.startswith(".") and _link_ok(p)), key=lambda p: natural_key(p.name))
    except OSError:
        return []


def scan_library(sc=None, lk=None):
    sc = SCAN if sc is None else sc
    lk = SCAN_LOCK if lk is None else lk
    if not lk.acquire(False):
        return
    sc.update(running=True, error=None, files=0)
    try:
        if not _mdir().is_dir():
            raise RuntimeError("No existe la carpeta de musica: %s" % _mdir())
        stamp = time.time()
        con = db()
        known = {r["rel"]: r for r in con.execute("SELECT rel,mtime,size FROM tracks")}
        don_lyr = {r[0] for r in con.execute("SELECT track_rel FROM lyrics_don WHERE status='approved'")}
        force = con.execute("PRAGMA user_version").fetchone()[0] < META_REV  # cambio la lectura de metadatos
        artist_dirs = sorted((p for p in _mdir().iterdir() if p.is_dir() and not p.name.startswith(".") and _link_ok(p)
                              and not (XON and p.name == EXTRA) and not (GON and p.name == GAMES)), key=lambda p: natural_key(p.name))
        if XON:
            artist_dirs += _extra_dirs()
        if GON:
            artist_dirs += _extra_dirs(GAMES)
        for ad in artist_dirs:
            is_g = GON and ad.parent.name == GAMES and ad.parent.parent == _mdir()  # _juegos/<Compositor>: el compositor es el artista; cada subcarpeta es el album de un juego
            is_x = (XON and ad.parent.name == EXTRA and ad.parent.parent == _mdir()) or is_g  # _extra/<Artista>: el artista es el real, la carpeta es su contenido extra
            groups = []
            kids = sorted((k for k in ad.iterdir() if _link_ok(k)), key=lambda p: natural_key(p.name))
            singles = [p for p in kids if p.is_file() and p.suffix.lower() in AUDIO_EXT | {MISSING_EXT} and not p.name.startswith(".")]
            if singles and not is_g:  # en _juegos los temas sueltos no cuentan: cada juego va en su carpeta
                groups.append(("Sueltas", ad, singles, False))
            for sd in kids:
                if sd.is_dir() and not sd.name.startswith("."):
                    fl = _album_files(sd)
                    if fl:
                        groups.append((sd.name, sd, fl, True))
            if not groups:
                continue
            if is_x:  # el artista real (por carpeta o por nombre, sin distinguir mayusculas); si no existe se crea solo con su contenido extra
                arow0 = (con.execute("SELECT id FROM artists WHERE fname=? COLLATE NOCASE", (ad.name,)).fetchone()
                         or con.execute("SELECT id FROM artists WHERE name=? COLLATE NOCASE", (ad.name,)).fetchone())
            else:
                arow0 = con.execute("SELECT id FROM artists WHERE fname=?", (ad.name,)).fetchone()
            if not arow0:
                nm = "???" if (UG and ad.name == MISTERIO) else ad.name  # _FLACo!: la carpeta misteriosa sale como «???»
                while con.execute("SELECT 1 FROM artists WHERE name=?", (nm,)).fetchone():  # nombre tomado por un renombre
                    nm += " (2)"
                con.execute("INSERT INTO artists(name,sort,fname) VALUES(?,?,?)", (nm, sort_key(nm), ad.name))
                arow0 = con.execute("SELECT id FROM artists WHERE fname=?", (ad.name,)).fetchone()
            aid = arow0[0]
            for raw, d, files, isdir in groups:
                name, year = album_name_year(raw)
                if UG and ad.name == MISTERIO:
                    name, year = "???", None
                a_rmk = strip_remaster(raw)[1] or ""
                flags = []
                if re.search(r"vinyl|vinilo|\bvlp\b|\blp\b", raw, re.I):
                    flags.append("vinyl")
                if isdir and ((d / ".continuous").exists() or (d / "continuous").exists()
                              or re.search(r"\[cont(inuo|inuous)?\]", raw, re.I)):
                    flags.append("continuous")
                files = [f for f in files if f.suffix.lower() != MISSING_EXT  # un .missing con un audio del mismo nombre al lado ya esta resuelto: se ignora
                         or not any(f.with_suffix(e).exists() for e in AUDIO_EXT)]
                added = max((f.stat().st_mtime for f in files if f.suffix.lower() != MISSING_EXT), default=stamp)
                rel_dir = d.relative_to(_mdir()).as_posix() + ("" if isdir else "#singles")
                con.execute(
                    "INSERT INTO albums(artist_id,name,year,kind,cover,added,path,rmk) VALUES(?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(path) DO UPDATE SET artist_id=excluded.artist_id,name=CASE WHEN albums.nset=1 THEN albums.name ELSE excluded.name END,"
                    "year=CASE WHEN albums.date_set=1 AND albums.date IS NOT NULL THEN substr(albums.date,1,4) ELSE excluded.year END,kind=excluded.kind,cover=excluded.cover,added=excluded.added,rmk=CASE WHEN excluded.rmk='' THEN albums.rmk ELSE excluded.rmk END",
                    (aid, name, year, ",".join(flags) or "album", find_cover(d), added, rel_dir, a_rmk))
                arow = con.execute("SELECT id,date,date_set FROM albums WHERE path=?", (rel_dir,)).fetchone()
                alid = arow["id"]
                f_aud = next((x for x in files if x.suffix.lower() != MISSING_EXT), None)
                if not arow["date_set"] and not arow["date"] and f_aud:
                    dt = album_date_tag(f_aud)
                    if dt:
                        con.execute("UPDATE albums SET date=? WHERE id=?", (dt, alid))
                for n, f in enumerate(files):
                    if f.suffix.lower() == MISSING_EXT:  # tema faltante: sin audio que leer, se relee siempre (es un archivo chico)
                        _upsert_missing(con, alid, f, n, stamp)
                        sc["files"] += 1
                        continue
                    rel = f.relative_to(_mdir()).as_posix()
                    st = f.stat()
                    k = known.get(rel)
                    if k and not force and abs(k["mtime"] - st.st_mtime) < 1 and k["size"] == st.st_size:
                        con.execute("UPDATE tracks SET album_id=?,ord=?,seen=? WHERE rel=?", (alid, n, stamp, rel))
                    else:
                        m = read_meta(f, st.st_size)
                        m["title"], t_rmk = strip_remaster(m["title"])
                        # La subcarpeta («CD 2», «Disco 2», «CD-2», «CD_2»...) manda sobre el tag discnumber: hay rips de cada CD por
                        # separado que traen discnumber=1 en todos los temas y, si el tag ganara, los dos discos quedarian como «Disco 1».
                        dm = None
                        if isdir:
                            ms = re.findall(r"(?:^|[\\/])[^\\/]*?(?<![a-z])(?:disc|disco|cd)[\s._-]*(\d+)", str(f.parent.relative_to(d)), re.I)
                            dm = int(ms[-1]) if ms else None  # si hay carpetas anidadas, manda la mas cercana al archivo
                        if dm:
                            m["disc"] = dm
                        elif not m["disc"]:
                            m["disc"] = 1
                        con.execute(
                            "INSERT INTO tracks(album_id,rel,title,no,disc,dur,codec,sr,bits,ch,kbps,size,mtime,lyr,ord,seen,genre,rmk) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rel) DO UPDATE SET album_id=excluded.album_id,"
                            "title=CASE WHEN tracks.tset=1 THEN tracks.title ELSE excluded.title END,no=excluded.no,disc=excluded.disc,dur=excluded.dur,codec=excluded.codec,"
                            "sr=excluded.sr,bits=excluded.bits,ch=excluded.ch,kbps=excluded.kbps,size=excluded.size,"
                            "mtime=excluded.mtime,lyr=excluded.lyr,ord=excluded.ord,seen=excluded.seen,genre=excluded.genre,rmk=excluded.rmk",
                            (alid, rel, m["title"], m["no"], m["disc"], m["dur"], m["codec"], m["sr"], m["bits"], m["ch"],
                             m["kbps"], st.st_size, st.st_mtime, 1 if (rel in don_lyr or has_lyrics(f)) else 0, n, stamp, m.get("genre"),
                             t_rmk or ""))
                    sc["files"] += 1
            con.commit()
        if sc["files"] == 0 and known:  # montaje caido / carpeta vacia: no borrar la biblioteca ni, con ella, los ids
            con.close()
            raise RuntimeError("No encontre archivos de audio en %s (¿montaje caido?). No toco la biblioteca." % _mdir())
        con.execute("DELETE FROM tracks WHERE seen IS NOT ?", (stamp,))
        con.execute("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks)")
        con.execute("DELETE FROM album_discs WHERE album_id NOT IN (SELECT id FROM albums)")
        try:
            con.execute("DELETE FROM album_formats WHERE album_id NOT IN (SELECT id FROM albums)")
        except Exception:
            pass
        con.execute("DELETE FROM artists WHERE id NOT IN (SELECT DISTINCT artist_id FROM albums)")
        con.commit()
        con.execute("PRAGMA user_version=%d" % META_REV)
        con.commit()
        con.close()
        sc["last"] = time.time()
        log.info("Escaneo listo: %d archivos en %.1fs", sc["files"], time.time() - stamp)
    except Exception as e:  # noqa
        sc["error"] = str(e)
        log.exception("Error escaneando")
    finally:
        sc["running"] = False
        lk.release()


def scan_loop():
    while True:
        scan_library()
        time.sleep(max(60, RESCAN_S))


def scan_adm_library():
    """Escanea la carpeta de Admin Music hacia admin_music.db (mismo escaner, otra carpeta y otra base)."""
    if ADM_DIR is None:
        return
    _TL.admscan = True
    try:
        scan_library(SCAN_ADM, SCAN_ADM_LOCK)
    finally:
        _TL.admscan = False


def scan_adm_loop():
    while True:
        scan_adm_library()
        time.sleep(max(60, RESCAN_S))
