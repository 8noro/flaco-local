"""DVD-Video con sus menús, dentro de la ventana (libVLC)."""
import hashlib
import os
import struct
import sys


SECTOR = 2048

def is_video_dvd(path):
    """¿La raíz del disco (lectora o .iso) o la carpeta tiene VIDEO_TS? No monta nada."""
    if os.path.isdir(path):
        return os.path.isdir(os.path.join(path, "VIDEO_TS"))
    if not hasattr(os, "O_NONBLOCK"):       # Windows: una lectora vacía llega acá
        return False
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        pvd = os.pread(fd, SECTOR, 16 * SECTOR)
        if len(pvd) < SECTOR or pvd[1:6] != b"CD001":
            return False
        lba, size = struct.unpack_from("<I4xI", pvd, 158)
        data = os.pread(fd, min(size, 32 * SECTOR), lba * SECTOR)
        i = 0
        while i < len(data):
            n = data[i]
            if not n:                       # el resto del sector está vacío
                i = (i // SECTOR + 1) * SECTOR
                continue
            if data[i + 33:i + 33 + data[i + 32]] == b"VIDEO_TS":
                return True
            i += n
        return False
    except (OSError, struct.error, IndexError):
        return False
    finally:
        os.close(fd)

def find():
    """Ruta del primer DVD-Video puesto, o "". FLACO_DVD permite probar con un .iso o una carpeta."""
    test = os.environ.get("FLACO_DVD")
    if test:
        return test if is_video_dvd(test) else ""
    from . import cd
    paths = cd.devices()                        # la lectora elegida, o todas
    if sys.platform == "win32":
        from . import cdwin
        paths = map(cdwin.root, paths)
    return next((p for p in paths if is_video_dvd(p)), "")

def label(path):
    """Nombre del disco, prolijo, a partir de la etiqueta del volumen."""
    name = ""
    try:
        if sys.platform == "win32" and path.endswith(("\\", ":")):
            import ctypes
            buf = ctypes.create_unicode_buffer(261)
            ctypes.windll.kernel32.GetVolumeInformationW(path, buf, 261, None, None, None, None, 0)
            name = buf.value
        elif os.path.isdir(path):
            name = os.path.basename(path.rstrip("/\\"))
        else:
            with open(path, "rb") as f:
                f.seek(16 * SECTOR + 40)
                name = f.read(32).decode("ascii", "replace").strip(" \0")
    except OSError:
        pass
    name = " ".join(name.replace("_", " ").split())
    if not name or name.upper().replace(" ", "") in ("DVD", "DVDVIDEO", "DVDVOLUME"):
        return "DVD de video"
    return name.title() if name.isupper() else name

_seen = {}      # lectora -> datos del disco puesto (o None): no se relee en cada consulta

def current():
    """El DVD-Video puesto, como disco para la pantalla de CD: {disc, title}, o None."""
    path = os.environ.get("FLACO_DVD")
    if not path:
        from . import cd, datos
        dev = None
        for d in cd.devices():
            if datos.has_disc(d):
                dev = d
                break
            _seen.pop(d, None)
        if not dev:
            return None
        if dev in _seen:
            return _seen[dev]
        path = dev
        if sys.platform == "win32":
            from . import cdwin
            path = cdwin.root(dev)
    info = None
    if is_video_dvd(path):
        title = label(path)
        info = {"disc": "dvd-" + hashlib.sha1(f"{path}|{title}".encode("utf-8", "replace")).hexdigest()[:20], "title": title}
    if not os.environ.get("FLACO_DVD") and (info or sys.platform != "win32" or os.path.isdir(path)):
        _seen[dev] = info
    return info

def Screen(on_close, on_full):
    """La pantalla de reproducción en Linux (libVLC). En Windows es local/dvdwin.py."""
    from .dvdgtk import Screen as Gtk
    return Gtk(on_close, on_full)
