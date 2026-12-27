"""CD de audio: leer el indice del disco, escucharlo y copiarlo a FLAC (Linux).

Para escuchar se leen los sectores directo de la lectora (ioctl), asi se puede
adelantar sin esperar. Para copiar se usa cdparanoia, que relee y corrige errores.
"""
import base64
import ctypes
import glob
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path

try:
    import fcntl            # solo Linux; en Windows el CD de audio todavía no está
except ImportError:
    fcntl = None

from . import config, net

SECTOR = 2352                # bytes de audio por sector (1/75 de segundo)
CHUNK = 24                   # sectores por lectura (el kernel admite hasta 75; hay lectoras que no)
TOCHDR, TOCENTRY, READAUDIO, DRIVE_STATUS = 0x5305, 0x5306, 0x530E, 0x5326
LBA, LEADOUT, DISC_OK = 1, 0xAA, 4
DISC_LOADING = 3             # CDS_DRIVE_NOT_READY
EJECT, LOCKDOOR, CLOSETRAY = 0x5309, 0x5329, 0x5319
TRAY_OPEN = 2                # CDS_TRAY_OPEN
SESSION_GAP = 11400          # hueco entre sesiones en los CD con pista de datos

RIP = {"running": False, "done": 0, "total": 0, "error": "", "folder": ""}
_rip_lock = threading.Lock()
_names = {}                  # disc id -> nombres de MusicBrainz

def devices():
    return sorted(glob.glob("/dev/sr[0-9]*"))

def _close(fd):
    os.close(fd)

def _open(dev):
    return os.open(dev, os.O_RDONLY | os.O_NONBLOCK)

def _entry(fd, n):
    buf = bytearray(struct.pack("BBBxiB3x", n, 0, LBA, 0, 0))
    fcntl.ioctl(fd, TOCENTRY, buf)
    _, adr_ctrl, _, lba, _ = struct.unpack("BBBxiB3x", buf)
    return lba, bool((adr_ctrl >> 4) & 4)

def layout(entries, leadout):
    """entries: [(numero, inicio, es_datos)] -> pistas de audio con inicio y largo en sectores."""
    out = []
    for i, (n, start, data) in enumerate(entries):
        if data:
            continue
        end = leadout
        if i + 1 < len(entries):
            end = entries[i + 1][1]
            if entries[i + 1][2]:      # sigue la sesion de datos
                end -= SESSION_GAP
        out.append({"n": n, "start": start, "sectors": end - start, "dur": (end - start) / 75})
    return out

def disc_id(tracks):
    """Identificador de MusicBrainz a partir del indice."""
    offs = [0] * 100
    offs[0] = tracks[-1]["start"] + tracks[-1]["sectors"] + 150
    for t in tracks:
        offs[t["n"]] = t["start"] + 150
    text = "%02X%02X" % (tracks[0]["n"], tracks[-1]["n"]) + "".join("%08X" % o for o in offs)
    return base64.b64encode(hashlib.sha1(text.encode()).digest(), b"._").decode().replace("=", "-")

def loading():
    """True mientras una lectora esta arrancando un disco (todavia no se puede leer)."""
    for dev in devices():
        try:
            fd = _open(dev)
        except OSError:
            continue
        try:
            if fcntl.ioctl(fd, DRIVE_STATUS, 0) == DISC_LOADING:
                return True
        except OSError:
            pass
        finally:
            os.close(fd)
    return False

def tray_open(dev):
    try:
        fd = _open(dev)
        try:
            return fcntl.ioctl(fd, DRIVE_STATUS, 0) == TRAY_OPEN
        finally:
            os.close(fd)
    except OSError:
        return None

def eject(tries=12):
    """Expulsa el CD de la lectora. Devuelve "" o el motivo por el que no se pudo."""
    if RIP["running"]:
        return "Esperá a que termine la copia"
    dev = read_toc()[0] or next(iter(devices()), None)
    if not dev:
        return "No hay lectora"
    error = ""
    for _ in range(tries):             # si se estaba escuchando, la lectura tarda un momento en soltarse
        try:
            fd = _open(dev)
            try:
                fcntl.ioctl(fd, LOCKDOOR, 0)
                fcntl.ioctl(fd, EJECT, 0)
                return ""
            finally:
                os.close(fd)
        except OSError as e:
            error = e.strerror or str(e)
            time.sleep(0.25)
    return f"No se pudo expulsar ({error})"

def close_tray():
    """Cierra la bandeja (la que esté abierta, si la lectora lo informa). Devuelve "" o el motivo."""
    target, error = None, ""
    for dev in devices():
        try:
            fd = _open(dev)
        except OSError as e:
            error = e.strerror or str(e)
            continue
        try:
            target = target or dev
            if fcntl.ioctl(fd, DRIVE_STATUS, 0) == TRAY_OPEN:
                target = dev
                break
        except OSError:
            pass
        finally:
            os.close(fd)
    if not target:
        return f"No se pudo abrir la lectora ({error})" if error else "No hay lectora"
    try:
        fd = _open(target)
        try:
            fcntl.ioctl(fd, CLOSETRAY, 0)
        finally:
            os.close(fd)
    except OSError as e:
        return f"Esta lectora no se pudo cerrar sola ({e.strerror or e}): empujá la bandeja"
    return ""

def read_toc():
    """(dispositivo, pistas) del primer CD de audio que haya, o (None, [])."""
    for dev in devices():
        try:
            fd = _open(dev)
        except OSError:
            continue
        try:
            if fcntl.ioctl(fd, DRIVE_STATUS, 0) != DISC_OK:
                continue
            hdr = bytearray(2)
            fcntl.ioctl(fd, TOCHDR, hdr)
            entries = [(n, *_entry(fd, n)) for n in range(hdr[0], hdr[1] + 1)]
            tracks = layout(entries, _entry(fd, LEADOUT)[0])
            if tracks:
                return dev, tracks
        except OSError:
            continue
        finally:
            os.close(fd)
    return None, []

def read_sectors(fd, lba, count):
    buf = ctypes.create_string_buffer(SECTOR * count)
    arg = struct.pack("@iBiP", lba, LBA, count, ctypes.addressof(buf))
    fcntl.ioctl(fd, READAUDIO, arg)
    return buf.raw

def wav_header(size):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + size, b"WAVE", b"fmt ", 16, 1, 2, 44100,
                       176400, 4, 16, b"data", size)

def wav_stream(dev, track, first, last, reader=None):
    """Bytes [first, last] (inclusive) del WAV de una pista."""
    head = wav_header(track["sectors"] * SECTOR)
    if first < len(head):
        yield head[first:last + 1]
    pos, end = max(first - len(head), 0), last - len(head) + 1
    if pos >= end:
        return
    fd = None if reader else _open(dev)
    reader = reader or read_sectors
    try:
        while pos < end:
            sector, skip = divmod(pos, SECTOR)
            count = min(CHUNK, track["sectors"] - sector, (end - 1) // SECTOR - sector + 1)
            try:
                data = reader(fd, track["start"] + sector, count)
            except OSError as e:          # disco rayado: silencio en ese tramo y seguimos
                print(f"cd: no pude leer el sector {track['start'] + sector}: {e}")
                data = bytes(SECTOR * count)
            piece = data[skip:skip + end - pos]
            yield piece
            pos += len(piece)
    finally:
        if fd is not None:
            _close(fd)

MB = "https://musicbrainz.org/ws/2"
UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")

def _json(url, tries=3):
    """MusicBrainz contesta 503 cuando esta ocupado y a veces tarda: se reintenta."""
    for i in range(tries):
        try:
            return json.loads(net.get(url, timeout=20))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:
                raise
        except OSError:
            if i == tries - 1:
                raise
        time.sleep(1.5 * (i + 1))

def _saved():
    try:
        return json.loads((Path(config.DATA_DIR) / "cd_names.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}

def _remember(did, out):
    try:
        Path(config.DATA_DIR).mkdir(parents=True, exist_ok=True)
        (Path(config.DATA_DIR) / "cd_names.json").write_text(json.dumps({**_saved(), did: out}), "utf-8")
    except OSError as e:
        print(f"cd: no pude guardar los datos del disco: {e}")

def _artist(rel):
    return "".join(c.get("name", "") + c.get("joinphrase", "") for c in rel.get("artist-credit", []))

def _release(rel, count, did=""):
    """Un resultado de MusicBrainz como {id, artist, album, year, titles}, o None si no coincide el disco."""
    media = rel.get("media", [])
    pick = ([m for m in media if did and any(d.get("id") == did for d in m.get("discs", []))]
            or [m for m in media if len(m.get("tracks", [])) == count])
    if not pick or not rel.get("id"):
        return None
    return {"id": rel["id"], "discs": len(media), "official": rel.get("status") == "Official", "artist": _artist(rel), "album": rel.get("title", ""), "year": (rel.get("date") or "")[:4],
            "titles": {str(t["position"]): t.get("title", "") for t in pick[0].get("tracks", [])},
            "lengths": [(t.get("length") or (t.get("recording") or {}).get("length") or 0) / 1000 for t in pick[0].get("tracks", [])]}

def _fits(r, tracks):
    """¿Las duraciones de todas las pistas coinciden? Una copia grabada cambia unos segundos, no más."""
    got = r.get("lengths") or []
    return len(got) == len(tracks) and all(n and abs(n - t["dur"]) <= (4 if len(tracks) > 3 else 2) for n, t in zip(got, tracks))

def _same_titles(a, b):
    norm = lambda r: ["".join(c for c in v.casefold() if c.isalnum()) for _, v in sorted(r["titles"].items(), key=lambda x: int(x[0]))]
    return norm(a) == norm(b)

def _rank(r):
    """Primero el disco suelto y oficial mas viejo; las cajas y recopilaciones de varios discos al final."""
    return r["discs"] > 1, not r["official"], r["year"] or "9999"

def toc_string(tracks):
    offs = [tracks[0]["n"], tracks[-1]["n"], tracks[-1]["start"] + tracks[-1]["sectors"] + 150]
    return "+".join(str(v) for v in offs + [t["start"] + 150 for t in tracks])

def parse_cdtext(text):
    """Salida de cd-info -> {artist, album, titles}, o {} si el disco no trae CD-TEXT."""
    out, where = {"artist": "", "album": "", "titles": {}}, None
    for line in text.splitlines():
        head = re.match(r"CD-TEXT for (Disc|Track\s+(\d+))", line.strip())
        if head:
            where = head[2] or "disc"
            continue
        field = re.match(r"\s+(TITLE|PERFORMER):\s*(.+)", line)
        if not field or not where:
            continue
        key, value = field[1], field[2].strip()
        if where == "disc":
            out["album" if key == "TITLE" else "artist"] = value
        elif key == "TITLE":
            out["titles"][str(int(where))] = value
    return out if out["album"] or out["titles"] else {}

def _cdtext(dev):
    if not dev or not shutil.which("cd-info"):
        return {}
    try:
        r = subprocess.run(["cd-info", "--no-cddb", "--no-device-info", "-C", dev], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return parse_cdtext(r.stdout.decode("utf-8", "replace"))

def names(tracks, dev=None):
    """Datos del disco: MusicBrainz (por disco exacto o por duraciones) y si no, el CD-TEXT."""
    did = disc_id(tracks)
    if did in _names:
        return _names[did]
    saved = _saved().get(did)
    if saved and "por duraciones" not in saved.get("source", ""):    # lo aproximado de antes se vuelve a mirar                                  # ya se reconocio antes: no hace falta internet
        return saved
    found, error = [], ""
    try:
        data = _json(f"{MB}/discid/{did}?fmt=json&inc=artist-credits+recordings&toc={toc_string(tracks)}")
        found = [r for r in (_release(x, len(tracks), did) for x in data.get("releases", [])) if r]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            error = f"MusicBrainz respondió con error {e.code}"
    except (OSError, ValueError) as e:
        error = f"No pude conectar con MusicBrainz ({getattr(e, 'reason', e)})"
    if error:
        print(f"cd: {error} (disco {did})")
    exact = False
    if found:
        exact = any(d.get("id") == did for m in (x for r in data["releases"] for x in r.get("media", [])) for d in m.get("discs", []))
        if not exact:
            found = [r for r in found if _fits(r, tracks)]
    text = {} if exact else _cdtext(dev)      # una copia puede traer sus propios nombres grabados
    if text:
        found = []
    if found:
        if all(r["discs"] > 1 for r in found):     # solo aparece en cajas: buscar el album suelto con los mismos temas
            try:
                time.sleep(1.1)
                more = _json(f"{MB}/discid/-?fmt=json&inc=artist-credits+recordings&toc={toc_string(tracks)}")
                alone = (_release(x, len(tracks)) for x in more.get("releases", []))
                found += [r for r in alone if r and r["discs"] == 1 and (exact or _fits(r, tracks)) and any(_same_titles(r, b) for b in found)]
            except (OSError, ValueError):
                pass
        found.sort(key=_rank)
        out = {**found[0], "source": "MusicBrainz" if exact else "MusicBrainz (por duraciones, revisalo)", "options": found[:8]}
    else:
        out = {**text, "source": "CD-TEXT"} if text else {}
    if error:
        return {**out, "error": error}         # no se guarda: se puede reintentar
    _names[did] = out
    if found:
        _remember(did, out)
    return out

def save_names(did, meta):
    """Lo que se escribió o eligió a mano queda para la próxima vez que se ponga el disco."""
    out = {k: str(meta.get(k) or "")[:300] for k in ("id", "artist", "album", "year")}
    out["titles"] = {str(k): str(v)[:300] for k, v in dict(meta.get("titles") or {}).items()}
    out["source"] = "Guardado por vos"
    _names[did] = out
    _remember(did, out)

def search(artist, album, count):
    """Busqueda a mano: ediciones con esa cantidad de pistas."""
    esc = lambda v: re.sub(r'(["\\])', r"\\\1", v)
    query = " AND ".join(f'{k}:"{esc(v)}"' for k, v in (("release", album), ("artist", artist)) if v)
    if not query:
        return []
    found = []
    try:
        data = _json(f"{MB}/release?fmt=json&limit=25&query={urllib.parse.quote(query)}")
        same = [r for r in data.get("releases", []) if any(m.get("track-count") == count for m in r.get("media", []))]
        for r in same[:3]:            # MusicBrainz pide como mucho un pedido por segundo
            time.sleep(1.1)
            full = _release(_json(f"{MB}/release/{r['id']}?fmt=json&inc=artist-credits+recordings"), count)
            if full:
                found.append(full)
    except (OSError, ValueError):
        pass
    return found

def cover(mbid, artist, album):
    """Ruta a la tapa (Cover Art Archive y si no, iTunes), o None."""
    mbid = mbid if UUID.fullmatch(mbid or "") else ""
    if not mbid and not (artist and album):
        return None
    out = Path(config.CACHE_DIR) / ("cd-" + hashlib.sha1(f"{mbid}|{artist}|{album}".encode()).hexdigest() + ".jpg")
    if out.is_file():
        return out
    data = b""
    if mbid:
        try:
            data = net.get(f"https://coverartarchive.org/release/{mbid}/front-500")
        except OSError:
            pass
    if not data and artist and album:
        try:
            term = urllib.parse.quote(f"{artist} {album}")
            hits = _json(f"https://itunes.apple.com/search?entity=album&limit=10&term={term}").get("results", [])
            norm = lambda v: "".join(c for c in v.casefold() if c.isalnum())
            hit = next((h for h in hits if norm(h.get("collectionName", "")).startswith(norm(album))
                        and norm(artist) in norm(h.get("artistName", ""))), None)
            if hit:
                data = net.get(hit["artworkUrl100"].replace("100x100", "600x600"))
        except (OSError, ValueError, KeyError):
            pass
    if not data.startswith((b"\xff\xd8", b"\x89PNG")):
        return None
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return out

def _safe(name):
    name = name.replace("/", "\u2215").replace("\0", "").strip().lstrip("._")
    return name.encode()[:180].decode("utf-8", "ignore")

def rip(dev, tracks, meta, done=lambda: None):
    """Copia el disco a <primera carpeta>/Artista/Album/NN - Titulo.flac, en segundo plano."""
    folders = [f for f in config.load()["folders"] if os.path.isdir(f)]
    if not folders:
        return "Primero agregá una carpeta de música en Ajustes"
    missing = [p for p in ("cdparanoia", "ffmpeg") if not shutil.which(p)]
    if missing:
        return "Falta instalar: " + ", ".join(missing)
    if not _rip_lock.acquire(False):
        return "Ya se está copiando un disco"
    artist, album = _safe(meta.get("artist", "")), _safe(meta.get("album", ""))
    # sin artista, el album queda suelto (un solo nivel de carpeta)
    dest = Path(folders[0], *([artist] if artist else []), album or f"CD {disc_id(tracks)[:6]}")
    RIP.update(running=True, done=0, total=len(tracks), error="", folder=str(dest))

    def run():
        try:
            dest.mkdir(parents=True, exist_ok=True)
            art = cover(meta.get("id", ""), meta.get("artist", ""), meta.get("album", ""))
            if art and not (dest / "cover.jpg").exists():
                shutil.copyfile(art, dest / "cover.jpg")
            with tempfile.TemporaryDirectory(dir=config.CACHE_DIR) as tmp:
                for t in tracks:
                    title = meta.get("titles", {}).get(str(t["n"])) or f"Pista {t['n']}"
                    out = dest / f"{t['n']:02d} - {_safe(title) or 'Pista'}.flac"
                    if not out.exists():
                        wav, part = os.path.join(tmp, "p.wav"), out.with_suffix(".part")
                        subprocess.run(["cdparanoia", "-q", "-d", dev, str(t["n"]), wav], check=True, capture_output=True)
                        tags = {"title": title, "artist": meta.get("artist", ""), "album": meta.get("album", "") or dest.name,
                                "date": meta.get("year", ""), "tracknumber": str(t["n"])}
                        args = [a for k, v in tags.items() if v for a in ("-metadata", f"{k}={v}")]
                        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, *args, "-f", "flac", str(part)],
                                       check=True, capture_output=True)
                        os.replace(part, out)
                        os.unlink(wav)
                    RIP["done"] += 1
        except (OSError, subprocess.CalledProcessError) as e:
            err = getattr(e, "stderr", b"") or str(e).encode()
            RIP["error"] = err.decode("utf-8", "replace").strip()[-200:]
        finally:
            RIP["running"] = False
            _rip_lock.release()
            done()
    threading.Thread(target=run, daemon=True).start()
    return ""

if sys.platform == "win32":      # mismas funciones, con la API de Windows
    from . import cdwin
    devices, loading, close_tray = cdwin.devices, cdwin.loading, cdwin.close_tray
    tray_open, tray_busy = cdwin.tray_open, cdwin.tray_busy
    read_sectors, _open, _close = cdwin.read_sectors, cdwin.open_drive, cdwin.close_drive

    def read_toc():
        return cdwin.read_toc(layout)

    def eject(tries=12):
        return "Esperá a que termine la copia" if RIP["running"] else cdwin.eject(tries)

# ---- Varias lectoras: todo lo que pregunta por devices() usa la elegida ----
all_devices = devices        # todas las que hay (ya la versión de Windows o la de Linux)
CHOSEN = None                # sin elegir: la primera que tenga disco, como siempre

def devices():
    found = all_devices()
    return [CHOSEN] if CHOSEN in found else found      # si desenchufaste la elegida, se vuelve a buscar

def choose(dev):
    """Devuelve "" o el motivo por el que no se pudo cambiar."""
    global CHOSEN
    if RIP["running"]:
        return "Esperá a que termine la copia"
    if dev not in all_devices():
        return "Esa lectora ya no está"
    CHOSEN = dev
    return ""

def drive_name(dev):
    if sys.platform == "win32":
        return f"Lectora {dev[-2:]}"
    base = os.path.basename(dev)
    try:
        with open(f"/sys/block/{base}/device/model", encoding="utf-8", errors="replace") as f:
            return f"{f.read().strip()} ({base})"
    except OSError:
        return base

if sys.platform == "win32":
    cdwin.devices = devices      # leer, expulsar y cerrar también respetan la elección
