"""Junta tus carpetas en una sola "vista" de enlaces simbolicos con la forma
Artista/Album/tema que espera FLACo!. Tus archivos no se copian ni se tocan.

Si una carpeta ya esta ordenada asi (como la de tu servidor) se respetan las
rutas; si no, se arma a partir de las etiquetas.
"""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import mutagen

from . import config, enlaces

AUDIO = {".flac", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".aif", ".aiff", ".wv", ".wma", ".ape"}
SIDE = (".lrc", ".txt", ".ttml")
IMG = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf"}
COVERS = {"cover", "folder", "front", "album", "portada", "tapa", "back", "booklet"}
SPECIAL = ("_extra", "_misterio")
DISC_DIR = re.compile(r"^(?:cd|disc|disco|disk)\s*[-_.]?\s*(\d{1,2})$", re.I)

SYSTEM_DIRS = ("$recycle.bin", "system volume information")   # aparecen al elegir un disco entero
WIN_CHARS = str.maketrans('<>:"|?*\\', "\uff1c\uff1e\uff1a\uff02\uff5c\uff1f\uff0a\uff3c")   # parecidos que Windows sí acepta
WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)\s*(\.|$)", re.I)

def view_dir():
    return config.DATA_DIR / "vista"

def _norm(s):
    s = unicodedata.normalize("NFKD", s).casefold()
    return "".join(c for c in s if c.isalnum())

def _safe(name, fallback="Desconocido"):
    """Un nombre de carpeta valido (255 bytes como mucho)."""
    name = name.replace("/", "\u2215").replace("\0", "").strip() or fallback
    if name.startswith((".", "_")):
        name = "\u00b7" + name
    if sys.platform != "win32":
        return name.encode()[:180].decode("utf-8", "ignore")
    name = "".join(c for c in name.translate(WIN_CHARS) if c >= " ")
    if WIN_RESERVED.match(name):
        name = "\u00b7" + name
    # Windows además borra los puntos y espacios del final
    return name.encode()[:180].decode("utf-8", "ignore").rstrip(" .") or fallback

def _tags(path):
    out = {"artist": "", "albumartist": "", "album": "", "year": ""}
    try:
        f = mutagen.File(path, easy=True)
        t = f.tags or {} if f is not None else {}
    except Exception:
        return out
    for key, names in (("artist", ["artist"]), ("albumartist", ["albumartist", "album artist"]),
                       ("album", ["album"]), ("year", ["date", "year"])):
        for n in names:
            try:
                v = t.get(n)
            except (KeyError, ValueError):
                v = None
            if v:
                out[key] = str(v[0] if isinstance(v, list) else v).strip()
                break
    out["year"] = out["year"][:4]
    return out

def _walk(root):
    seen = set()
    for base, dirs, files in os.walk(root, followlinks=True):
        real = os.path.realpath(base)
        if real in seen:
            dirs[:] = []
            continue
        seen.add(real)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.casefold() not in SYSTEM_DIRS)
        files = sorted(f for f in files if not f.startswith("."))
        try:
            base.encode()
            files = [f for f in files if f.encode()]
        except UnicodeEncodeError:
            print("aviso: nombre que no es UTF-8, salteo", ascii(base))
            continue
        yield Path(base), files

def _plan(folders):
    """{ruta en la vista: archivo real}."""
    cache_file = config.DATA_DIR / "tags.json"
    try:
        cache = json.loads(cache_file.read_text("utf-8"))
    except (OSError, ValueError):
        cache = {}
    fresh, items, counts = {}, [], {}
    for root in folders:
        for base, files in _walk(root):
            if "_juegos" in base.parts:
                continue
            for n in files:
                if os.path.splitext(n)[1].lower() not in AUDIO:
                    continue
                p = base / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                key, stamp = str(p), [st.st_mtime, st.st_size]
                hit = cache.get(key)
                if not hit or hit[0] != stamp:
                    hit = [stamp, _tags(p)]
                fresh[key] = hit
                items.append((Path(root), p, hit[1]))
                counts[root] = counts.get(root, 0) + 1
    cache_file.write_text(json.dumps(fresh, ensure_ascii=False), "utf-8")

    # albumes sin "album artist" con varios artistas en la misma carpeta -> Varios artistas
    mixed = {}
    for _, p, t in items:
        mixed.setdefault((p.parent, t["album"]), set()).add(_norm(t["artist"]))

    # carpetas "contenedoras": las que escaneas y todo lo que esta por encima de una carpeta de artista.
    # Un album que cuelga directo de una de ellas no tiene artista: es suelto.
    containers = {Path(f) for f in folders}
    for root, p, _ in items:
        folder = p.parent.parent if DISC_DIR.match(p.parent.name) else p.parent
        for up in folder.parent.parents:
            if up == root or root in up.parents:
                containers.add(up)

    plan, taken, albums = {}, {}, {}

    def put(dest, src):
        stem, ext = os.path.splitext(dest)
        n = 2
        while dest.casefold() in taken and taken[dest.casefold()] != src:
            dest = f"{stem} ~{n}{ext}"
            n += 1
        taken[dest.casefold()] = src
        plan[dest] = src
        return dest

    for root, p, t in items:
        parts = p.relative_to(root).parts
        tagged = [_norm(x) for x in (t["artist"], t["albumartist"]) if x]
        keep = len(parts) >= 3 and (parts[0] in SPECIAL or not tagged or any(
            _norm(parts[0]) and (a.startswith(_norm(parts[0])) or _norm(parts[0]).startswith(a)) for a in tagged if a))
        folder = p.parent
        disc = DISC_DIR.match(folder.name)
        if disc:
            folder = folder.parent
        if keep and not tagged and parts[0] not in SPECIAL and root / parts[0] in containers:
            keep = False
        if keep:
            dest = put("/".join(parts), str(p))
        else:
            artist = t["albumartist"] or (t["artist"] if len(mixed[(p.parent, t["album"])]) == 1 else "Varios artistas")
            artist = artist or ("Sueltas" if folder == root or folder.parent in containers else folder.parent.name)
            album = t["album"] or (folder.name if folder != root else "Sueltas")
            if t["year"] and t["year"] not in album:
                album = f"{album} ({t['year']})"
            middle = f"CD {disc[1]}/" if disc else ""
            dest = put(f"{_safe(artist)}/{_safe(album)}/{middle}{p.name}", str(p))
        albums.setdefault((str(folder), os.path.dirname(dest)), None)
        stem = os.path.splitext(dest)[0]
        for ext in SIDE:
            s = p.with_suffix(ext)
            if s.is_file():
                plan[stem + ext] = str(s)

    # portadas, marcas y temas faltantes de cada carpeta de album
    for folder, dest_dir in albums:
        d = Path(folder)
        parts = dest_dir.split("/")
        target = "/".join(parts[:-1]) if DISC_DIR.match(parts[-1]) else dest_dir
        try:
            extra = [f for f in d.iterdir() if f.is_file()]
        except OSError:
            continue
        for f in extra:
            low = f.suffix.lower()
            if (low in IMG and f.stem.lower() in COVERS) or low == ".missing" or f.name in (".continuous", "continuous"):
                plan.setdefault(f"{target}/{f.name}", str(f))
        artist_dir = target.split("/")[0]
        if d.parent != d and _norm(d.parent.name) == _norm(artist_dir):
            for f in d.parent.iterdir():
                if f.is_file() and f.suffix.lower() in IMG:
                    plan.setdefault(f"{artist_dir}/{f.name}", str(f))
    return plan, counts

def _target(link):
    """A dónde apunta el enlace, sin el prefijo que agrega Windows (\\\\?\\ o \\\\?\\UNC\\)."""
    t = os.readlink(link)
    if t.startswith("\\\\?\\UNC\\"):
        return "\\\\" + t[8:]
    return t.removeprefix("\\\\?\\")

def _apply(plan):
    view = view_dir()
    view.mkdir(parents=True, exist_ok=True)
    mine = enlaces.registry()      # contenido extra que agregaste: no sale de tus carpetas, no se toca
    for base, dirs, files in os.walk(view, topdown=False):
        for n in files + [d for d in dirs if os.path.islink(os.path.join(base, d))]:
            p = os.path.join(base, n)
            if os.path.islink(p):
                rel = os.path.relpath(p, view).replace(os.sep, "/")
                if rel not in mine and plan.get(rel) != _target(p):
                    os.unlink(p)
        if base != str(view) and not os.listdir(base):
            os.rmdir(base)
    for rel, src in plan.items():
        dest = view / rel
        if not os.path.lexists(dest):
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(src, dest)
            except OSError as e:
                print("aviso: no pude enlazar", rel, e)

def sync():
    """Actualiza la vista. Devuelve la lista de carpetas que faltan; si alguna
    tenia musica, no toca nada (asi no se pierde lo personalizado)."""
    folders = config.load()["folders"]
    offline = [f for f in folders if not os.path.isdir(f)]
    state = config.DATA_DIR / "vista.json"
    try:
        before = json.loads(state.read_text("utf-8"))
    except (OSError, ValueError):
        before = {}
    # una carpeta que quitaste vos no cuenta como "desconectada"
    lost = [f for f in folders if before.get(f) and (f in offline or not any(True for _ in _iter_audio(f)))]
    if lost:
        return lost, False
    plan, counts = _plan([f for f in folders if f not in offline])
    _apply(plan)
    state.write_text(json.dumps(counts), "utf-8")
    return offline, True

def _iter_audio(root):
    for base, files in _walk(root):
        for n in files:
            if os.path.splitext(n)[1].lower() in AUDIO:
                yield n
                return
