"""CD/DVD de datos con música (MP3, FLAC…): se monta, se leen las etiquetas y se escucha desde el disco."""
import hashlib
import os
import subprocess
import sys
import threading
import time
from collections import Counter

try:
    import fcntl
except ImportError:
    fcntl = None

from . import cd

MAX_FILES = 999
_lock = threading.Lock()
_st = {"dev": None, "gen": 0, "busy": False, "disc": None, "note": ""}


def mountpoint(dev):
    """Dónde está montada la lectora, o ""."""
    if sys.platform == "win32":      # Windows la monta solo, con letra de unidad
        from . import cdwin
        return cdwin.root(dev) if cdwin.has_disc(dev) else ""
    real = os.path.realpath(dev)
    try:
        with open("/proc/mounts", encoding="utf-8", errors="surrogateescape") as f:
            for line in f:
                src, target = line.split()[:2]
                if src.startswith("/dev/") and os.path.realpath(src) == real:
                    for code, ch in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
                        target = target.replace(code, ch)
                    return target
    except OSError:
        pass
    return ""


def _udisks(action, dev):
    try:
        return subprocess.run(["udisksctl", action, "-b", dev, "--no-user-interaction"],
                              capture_output=True, timeout=40).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def mount(dev):
    """El escritorio suele montarlo solo; si no, se lo pide a udisks (no necesita contraseña)."""
    for _ in range(3):
        mp = mountpoint(dev)
        if mp:
            return mp
        _udisks("mount", dev)
        mp = mountpoint(dev)
        if mp:
            return mp
        time.sleep(1.5)
    return ""


def release(tries=8):
    """Desmonta antes de expulsar (con el disco montado la bandeja no sale)."""
    if sys.platform == "win32":
        return
    for dev in cd.devices():
        for _ in range(tries):
            if not mountpoint(dev) or _udisks("unmount", dev):
                break
            time.sleep(0.25)


def has_disc(dev):
    if sys.platform == "win32":
        from . import cdwin
        return cdwin.has_disc(dev)
    try:
        fd = cd._open(dev)
    except OSError:
        return False
    try:
        return fcntl.ioctl(fd, cd.DRIVE_STATUS, 0) == cd.DISC_OK
    except OSError:
        return False
    finally:
        os.close(fd)


def _clean(text):
    """Los nombres de discos viejos a veces no son UTF-8."""
    return str(text).encode("utf-8", "surrogateescape").decode("utf-8", "replace").strip()


def scan(root):
    """Las canciones de una carpeta montada, como un disco: {disc, tracks, meta, files}."""
    import mutagen
    from flaco_core.config import AUDIO_EXT   # recién acá: antes de que la app fije sus carpetas, no
    found = []
    base = os.path.realpath(root)
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=str.casefold)
        for name in sorted(files, key=str.casefold):
            path = os.path.join(folder, name)
            if (not name.startswith(".") and os.path.splitext(name)[1].lower() in AUDIO_EXT
                    and os.path.realpath(path).startswith(base + os.sep)):     # nada de enlaces hacia afuera
                found.append(path)
    found = found[:MAX_FILES]
    if not found:
        return None
    tracks, sig = [], hashlib.sha1()
    for n, path in enumerate(found, 1):
        tags, dur = {}, 0.0
        try:
            f = mutagen.File(path, easy=True)
            if f is not None:
                tags, dur = f.tags or {}, float(getattr(f.info, "length", 0) or 0)
        except Exception as e:            # un archivo roto no tira abajo el disco
            print(f"cd: no pude leer las etiquetas de {_clean(path)}: {e}")

        def tag(key):
            try:
                return _clean((tags.get(key) or [""])[0])
            except (TypeError, ValueError, KeyError):
                return ""
        stem = _clean(os.path.splitext(os.path.basename(path))[0])
        tracks.append({"n": n, "dur": dur, "title": tag("title") or stem, "artist": tag("artist"), "album": tag("album"),
                       "ext": os.path.splitext(path)[1][1:].lower()})
        sig.update(f"{os.path.relpath(path, root)}|{os.path.getsize(path)}\n".encode("utf-8", "surrogateescape"))
    disc = "datos-" + sig.hexdigest()[:20]
    albums, artists = (Counter(t[k] for t in tracks if t[k]) for k in ("album", "artist"))
    label = _clean(os.path.basename(root.rstrip("/\\"))) or "CD de música"
    album = albums.most_common(1)[0][0] if len(albums) == 1 else label
    same = len(artists) == 1 and sum(artists.values()) == len(tracks)      # si a alguno le falta, no se adivina
    artist = next(iter(artists)) if same else ("Varios artistas" if artists else "")
    meta = {"id": disc, "data": True, "artist": artist, "album": album, "year": "",
            "titles": {str(t["n"]): t["title"] for t in tracks}, "source": "Archivos del disco"}
    return {"disc": disc, "tracks": tracks, "meta": meta, "files": found, "root": root}


def reset():
    with _lock:
        _st.update(dev=None, gen=_st["gen"] + 1, busy=False, disc=None, note="")


def state():
    """(leyendo, disco o None, aviso). La lectura va aparte: un CD lleno tarda."""
    dev = next((d for d in cd.devices() if has_disc(d)), None)
    if not dev:
        reset()
        return False, None, ""
    with _lock:
        if _st["dev"] != dev:
            _st.update(dev=dev, gen=_st["gen"] + 1, busy=True, disc=None, note="")
            threading.Thread(target=_load, args=(dev, _st["gen"]), daemon=True).start()
        return _st["busy"], _st["disc"], _st["note"]


def _load(dev, gen):
    disc, note = None, ""
    try:
        root = mount(dev)
        if not root:
            note = "No pude abrir este disco (¿está vacío o dañado?)"
        else:
            disc = scan(root)
            if not disc:
                note = "Este disco no tiene archivos de música"
    except OSError as e:
        note = f"No pude leer el disco ({e.strerror or e})"
    with _lock:
        if _st["gen"] == gen:
            _st.update(busy=False, disc=disc, note=note)


def cover():
    """Tapa del disco de datos: una imagen en la carpeta o la incrustada en el primer tema."""
    disc = _st["disc"]
    if not disc:
        return None
    folder = os.path.dirname(disc["files"][0])
    try:
        for name in ("cover", "folder", "front", "portada"):
            for f in os.listdir(folder):
                if os.path.splitext(f)[0].lower() == name and os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png"):
                    with open(os.path.join(folder, f), "rb") as h:
                        return h.read(8_000_000)
        import mutagen
        m = mutagen.File(disc["files"][0])
        pics = list(getattr(m, "pictures", []) or [])
        if not pics and m is not None and m.tags:
            pics = [v for k, v in m.tags.items() if str(k).startswith("APIC")]
            pics += list(m.tags.get("covr", []) if hasattr(m.tags, "get") else [])
        for p in pics:
            return bytes(getattr(p, "data", p))
    except Exception as e:
        print(f"cd: sin tapa en el disco: {e}")
    return None
