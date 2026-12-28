"""Tienda de plugins: lee index.json de github.com/8noro/flaco-plugins e instala en la carpeta del usuario."""
import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import urllib.request
import zipfile

from flask import Response, abort, has_request_context, jsonify, request

from . import VERSION, nativo, plugins, temas

BASE = "https://raw.githubusercontent.com/8noro/flaco-plugins/"
REFS = "https://github.com/8noro/flaco-plugins.git/info/refs?service=git-upload-pack"
ID = re.compile(r"[a-z0-9][a-z0-9_-]*")
IMG = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(png|jpe?g|webp|gif|svg)")
EXTRA = ("author", "author_url", "created", "updated", "about", "min_app")


_ref = {"sha": "main", "vence": 0.0, "v": ""}
_lock = threading.Lock()


def _commit(v):
    """Último commit de main. La dirección "main" de raw queda varios minutos en caché; la de un commit no.
    Se pregunta como lo hace git (sin el límite de la API), una vez por minuto o al actualizar."""
    with _lock:
        if time.monotonic() >= _ref["vence"] or (v and v != _ref["v"]):
            try:
                req = urllib.request.Request(REFS, headers={"User-Agent": "FLACo-Local/" + VERSION})
                with urllib.request.urlopen(req, timeout=5) as r:
                    refs = r.read(1 << 20)
                sha = re.search(rb"([0-9a-f]{40}) refs/heads/main\n", refs)[1].decode()
            except Exception as e:                  # si falla: como antes
                print(f"tienda: commit: {type(e).__name__}: {e}")
                sha = "main"
            _ref.update(sha=sha, vence=time.monotonic() + 60, v=v or _ref["v"])
        return _ref["sha"]


def _get(path, limit):
    v = request.args.get("v", "") if has_request_context() else ""
    url = BASE + _commit(v if v.isdigit() else "") + "/" + path
    req = urllib.request.Request(url, headers={"User-Agent": "FLACo-Local/" + VERSION})
    with urllib.request.urlopen(req, timeout=15) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("el archivo es demasiado grande")
    return data


def _num(v):
    return tuple(int(n) for n in re.findall(r"\d+", str(v)))


def _pares(lista, clave):
    """[{clave, url}] con la url solo si es https; lo mal formado se descarta."""
    out = []
    for x in lista if isinstance(lista, list) else []:
        if isinstance(x, dict) and str(x.get(clave, "")).strip():
            url = str(x.get("url", ""))
            out.append({clave: str(x[clave]).strip(), "url": url if url.startswith("https://") else ""})
    return out[:12]


def index():
    """Solo las entradas bien formadas; los archivos siempre salen del mismo repo."""
    out = []
    for p in json.loads(_get("index.json", 1 << 20))["plugins"]:
        if (ID.fullmatch(str(p.get("id", ""))) and p.get("file") in [f"plugins/{p['id']}{e}" for e in plugins.PACKAGES]
                and re.fullmatch(r"[0-9a-f]{64}", str(p.get("sha256", "")))):
            out.append(p)
    return out


def check_native(meta, data):
    """Si declara parte nativa, el paquete tiene que traer el binario de esta máquina."""
    if meta.get("native"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if nativo.binary(meta["native"]) not in z.namelist():
                raise ValueError(f"no trae versión nativa para {nativo.PLATFORM}")


def install(entry, user):
    if plugins.incompatible(entry):
        raise ValueError(plugins.incompatible(entry))
    ident = entry["id"]
    if (user / ident).is_dir():
        raise ValueError("ya tenés una carpeta con ese nombre (tiene prioridad): sacala primero")
    data = _get(entry["file"], 20 << 20)
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise ValueError("el archivo no coincide con el índice (probá de nuevo en unos minutos)")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        meta = json.loads(z.read("plugin.json").decode("utf-8-sig"))
    if meta.get("api") != plugins.API_VERSION:
        raise ValueError("es para otra versión del sistema de plugins")
    if plugins.incompatible(meta):
        raise ValueError(plugins.incompatible(meta))
    check_native(meta, data)
    if meta.get("type") == "theme" and not entry.get("js"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if "ui.js" in z.namelist():          # sin la marca en el índice no se habría avisado
                raise ValueError("el tema trae código y la tienda no lo declara")
    user.mkdir(parents=True, exist_ok=True)
    tmp = user / f".{ident}.tmp"
    tmp.write_bytes(data)
    ext = plugins.extension(meta)
    os.replace(tmp, user / (ident + ext))
    plugins.drop_other(user, ident, ext)
    plugins.restore(user, ident)

def register(app, bundled, user, data_root):
    def installed(ident):
        """(versión en disco, si es del usuario y se puede quitar)"""
        if ident in plugins.removed(user):
            return None, False
        best, own = None, True
        for root in (bundled, user):
            try:
                if (root / ident).is_dir():
                    meta = json.loads((root / ident / "plugin.json").read_text("utf-8-sig"))
                else:
                    with zipfile.ZipFile(plugins.package(root, ident)) as z:
                        meta = json.loads(z.read("plugin.json").decode("utf-8-sig"))
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                continue
            if plugins.incompatible(meta):
                continue
            v = str(meta.get("version", ""))
            if best is None or _num(v) >= _num(best):
                best = v
        return best, own

    def republicado(p):
        """Mismo número de versión pero otro paquete que el que publica la tienda."""
        path = plugins.package(user, p["id"])
        if (user / p["id"]).is_dir() or not path.is_file():      # carpetas de desarrollo y los incluidos
            return False
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest() != p["sha256"]
        except OSError:
            return False

    @app.get("/_local/api/store")
    def store_list():
        try:
            entries = index()
        except Exception as e:
            print(f"tienda: {type(e).__name__}: {e}")
            return jsonify({"error": "No pude leer la tienda (¿hay internet?)"}), 502
        out = []
        for p in entries:
            have, own = installed(p["id"])
            nueva, puesta = _num(p.get("version")), _num(have)
            state = ("nuevo" if have is None else
                     "actualizar" if nueva > puesta or (nueva == puesta and republicado(p)) else "instalado")
            out.append({**{k: str(p.get(k, "")) for k in ("id", "name", "version", "description")},
                        "state": state, "removable": own, "blocked": plugins.incompatible(p),
                        "type": "theme" if p.get("type") == "theme" else "plugin", "native": bool(p.get("native")),
                        "js": bool(p.get("js")),
                        "colors": temas.colors(p), "base": temas.base(p),
                        "os": [s for s in p.get("os") or [] if s in plugins.OS_NAMES],
                        "icon": p["icon"] if IMG.fullmatch(str(p.get("icon", ""))) else "",
                        **{k: str(p.get(k, "")) for k in EXTRA},
                        "authors": _pares(p.get("authors"), "name"),
                        "links": [l for l in _pares(p.get("links"), "label") if l["url"]],
                        "images": [n for n in p.get("images") or [] if IMG.fullmatch(str(n))][:12]})
        return jsonify({"plugins": out, "theme": temas.active()})

    @app.get("/_local/api/store/media/<ident>/<name>")
    def store_media(ident, name):
        m = IMG.fullmatch(name)
        if not ID.fullmatch(ident) or not m:
            abort(404)
        try:
            data = _get(f"media/{ident}/{name}", 5 << 20)
        except Exception:
            abort(404)
        kind = {"jpg": "jpeg", "svg": "svg+xml"}.get(m[1], m[1])
        return Response(data, mimetype="image/" + kind, headers={"Cache-Control": "max-age=3600",
                        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})

    @app.post("/_local/api/store")
    def store_change():
        d = request.get_json(silent=True)      # exigir JSON: otra página no puede mandarlo sin permiso
        if not isinstance(d, dict) or not ID.fullmatch(str(d.get("id", ""))):
            return jsonify({"error": "Pedido inválido"}), 400
        ident = d["id"]
        try:
            if d.get("remove"):
                plugins.uninstall(user, ident, data_root)
            else:
                entry = next((p for p in index() if p["id"] == ident), None)
                if not entry:
                    raise ValueError("ese plugin ya no está en la tienda")
                install(entry, user)
            reload = plugins.reload_one(app, ident, bundled, user, data_root)
            web = [n for n in plugins.FILES if ident in plugins.LOADED and (plugins.LOADED[ident]["folder"] / n).is_file()]
        except Exception as e:
            print(f"tienda: {ident}: {type(e).__name__}: {e}")
            return jsonify({"error": str(e)}), 400
        return jsonify({"ok": True, "reload": reload,
                        "assets": [f"/_plugins/{ident}/{n}" for n in web] if reload == "no" and not d.get("remove") else []})
