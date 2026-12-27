"""Contenido extra sin subir ni copiar: enlaces a tus archivos; los DVD se abren desde su carpeta."""
import json
import os
from pathlib import Path

from flask import abort, jsonify, request, send_file

from . import config

EXT = {"video": {".mp4", ".m4v", ".webm"}, "photo": {".jpg", ".jpeg", ".png", ".webp", ".gif"}, "doc": {".pdf"}}
SUB = {"video": "videos", "photo": "fotos", "doc": "docs", "song": ""}


def registry():
    try:
        return set(json.loads((config.DATA_DIR / "enlaces.json").read_text("utf-8")))
    except (OSError, ValueError):
        return set()


SLOTS = ("tapa", "contratapa", "lomo", "exterior", "exterior2", "interior", "interior2", "interior3", "interior4",
         "disco", "disco2", "disco3")
CASES = ("jewel", "dvd", "dvd2", "digi2", "digi3", "digi4", "digi2v", "digi3v", "digi4v")


def _case(folder):
    try:
        return json.loads((folder / "arte" / "caja.json").read_text("utf-8"))["case"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _item(aid, kind, key):
    """La carpeta de un DVD o álbum extra de ese artista, o None."""
    from flaco_core import extra_up as up
    ar = up._artist(aid)
    base = up._xdir(ar) if ar else None
    if not base:
        return None
    if kind == "dvd":
        folder = base / "dvds" / os.path.basename(key)
    else:
        con = up.db()
        try:
            r = con.execute("SELECT path FROM albums WHERE id=?", (key,)).fetchone()
        finally:
            con.close()
        folder = up._mdir() / r["path"] if r else base
    return folder if folder != base and folder.is_dir() and base.resolve() in folder.resolve().parents else None


def _art(folder, slot):
    return next((p for p in sorted((folder / "arte").glob(slot + ".*")) if p.is_file()), None)


def _pick(folder):
    import webview
    return webview.windows[0].create_file_dialog(
        webview.FOLDER_DIALOG if folder else webview.OPEN_DIALOG, allow_multiple=not folder)


def _has_dvd(folder):
    return (folder / "VIDEO_TS").is_dir() or (folder / "VIDEO_TS.IFO").is_file()


def register(app, api, rescan):
    @app.get("/_local/api/extra/arte/<int:aid>/<kind>/<key>")
    def extra_slots(aid, kind, key):
        folder = _item(aid, kind, key)
        return jsonify({"slots": [s for s in SLOTS if folder and _art(folder, s)], "case": _case(folder) if folder else ""})

    @app.get("/_local/api/extra/arte/<int:aid>/<kind>/<key>/<slot>")
    def extra_art(aid, kind, key, slot):
        folder = _item(aid, kind, key)
        path = _art(folder, slot) if folder and slot in SLOTS else None
        if not path:
            abort(404)
        return send_file(path, max_age=0)

    @app.post("/_local/api/extra/caja")
    def extra_case():
        d = request.get_json(silent=True) or {}
        folder = _item(int(d.get("aid") or 0), d.get("kind"), str(d.get("key") or ""))
        if not folder or d.get("case") not in CASES:
            return jsonify({"error": "No se puede cambiar la caja"}), 400
        (folder / "arte").mkdir(exist_ok=True)
        (folder / "arte" / "caja.json").write_text(json.dumps({"case": d["case"]}), "utf-8")
        return jsonify({"ok": True})

    @app.post("/_local/api/extra/arte/<int:aid>/<kind>/<key>/<slot>")
    def extra_art_set(aid, kind, key, slot):
        """Guarda la imagen ya encuadrada. Tu archivo original no se toca."""
        folder = _item(aid, kind, key)
        data = request.get_data()
        if not folder or slot not in SLOTS or data[:3] != b"\xff\xd8\xff" or len(data) > 12 << 20:
            return jsonify({"error": "No se pudo usar esa imagen"}), 400
        (folder / "arte").mkdir(exist_ok=True)
        old = _art(folder, slot)
        previous = old.read_bytes() if old else None
        for p in list((folder / "arte").glob(slot + ".*")):
            p.unlink()          # antes de escribir: si era un enlace, escribir encima pisaría el original
        (folder / "arte" / (slot + ".jpg")).write_bytes(data)
        if slot == "tapa" and kind == "album":
            covers = list(folder.glob("cover.*"))
            # solo reemplazar una portada que hayamos puesto nosotros
            if all(c.is_symlink() or c.read_bytes() == previous for c in covers):
                for c in covers:
                    c.unlink()
                (folder / "cover.jpg").write_bytes(data)
                rescan()
        return jsonify({"ok": True})

    @app.post("/_local/api/extra/add")
    def extra_add():
        from flaco_core import extra_up as up
        from flaco_core.config import AUDIO_EXT
        d = request.get_json(silent=True) or {}
        kind, aid = d.get("kind"), int(d.get("aid") or 0)
        group = up._ug_clean(d.get("group"), 100)
        ar = up._artist(aid)
        if not ar or kind not in (*SUB, "album", "dvd", "iso"):
            return jsonify({"error": "No se puede agregar eso"}), 400
        if kind in ("album", "dvd", "iso") and not group:
            return jsonify({"error": "Poné un nombre"}), 400
        try:
            picked = (getattr(api, "pick", None) or _pick)(kind == "dvd")
        except Exception:
            return jsonify({"error": "Solo funciona en la ventana propia de FLACo!"}), 409
        if not picked:
            return jsonify({"added": 0})
        folder = up._xdir(ar, True)
        if kind in ("dvd", "iso"):
            src = Path(picked[0])
            if kind == "dvd" and src.name.upper() == "VIDEO_TS":
                src = src.parent
            ok = (src / "VIDEO_TS").is_dir() if kind == "dvd" else src.suffix.lower() == ".iso"
            if not ok:
                return jsonify({"error": "Ahí no hay un DVD (carpeta VIDEO_TS o archivo .iso)"}), 400
            dest = folder / "dvds" / group
            dest.mkdir(parents=True, exist_ok=True)
            up._dvd_save(dest, {**up._dvd_load(dest), "title": group, "path": str(src)})
            return jsonify({"added": 1})
        base = folder / (group if kind == "album" else SUB[kind])
        base.mkdir(parents=True, exist_ok=True)
        allowed = EXT.get(kind) or (AUDIO_EXT | (EXT["photo"] | {".lrc"} if kind == "album" else set()))
        links, added = registry(), 0
        for src in map(Path, picked):
            if src.suffix.lower() not in allowed:
                continue
            dest = up._unique(base / src.name)
            try:
                os.symlink(src, dest)
            except OSError as e:
                quien = "Windows" if os.name == "nt" else "El sistema"
                return jsonify({"error": f"{quien} no dejó crear el enlace: {e.strerror or e}"}), 500
            links.add(dest.relative_to(up._mdir()).as_posix())
            added += 1
        (config.DATA_DIR / "enlaces.json").write_text(json.dumps(sorted(links)), "utf-8")
        if added and kind in ("song", "album"):
            rescan()
        return jsonify({"added": added, "skipped": len(picked) - added})

    @app.post("/_local/api/extra/dvd")
    def extra_dvd():
        from flaco_core import extra_up as up
        d = request.get_json(silent=True) or {}
        ar = up._artist(int(d.get("aid") or 0))
        folder = up._xdir(ar) if ar else None
        slug = os.path.basename(str(d.get("slug") or ""))
        dest = folder / "dvds" / slug if folder and slug else None
        if not dest or not dest.is_dir():
            return jsonify({"error": "Ese DVD ya no está"}), 404
        data = up._dvd_load(dest)
        path = data.get("path")
        if path and not os.path.exists(path):
            return jsonify({"error": "No encuentro ese DVD: ¿está puesto o conectado el disco?"}), 404
        if not path:                        # sin ruta guardada: buscarlo en su carpeta o pedirlo una sola vez
            path = next((str(p) for p in (dest, dest / ".src") if _has_dvd(p)), "")
        if not path:
            try:
                picked = (getattr(api, "pick", None) or _pick)(True)
            except Exception:
                return jsonify({"error": "Solo funciona en la ventana propia de FLACo!"}), 409
            if not picked:
                return jsonify({"ok": True})
            if not _has_dvd(Path(picked[0])):
                return jsonify({"error": "En esa carpeta no hay un DVD (VIDEO_TS)"}), 400
            path = str(picked[0])
            up._dvd_save(dest, {**data, "path": path})
        if not getattr(api, "dvd", None):
            return jsonify({"error": "Solo funciona en la ventana propia de FLACo!"}), 409
        err = api.dvd(path)
        return (jsonify({"error": err}), 409) if err else jsonify({"ok": True})
