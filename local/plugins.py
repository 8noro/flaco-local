"""Plugins de FLACo!: cada carpeta dentro de plugins/ (junto a flaco.py) es uno. Ver PLUGINS.md."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
import zipfile

from werkzeug.routing import Map, Rule

from . import DEV_VERSION, VERSION, nativo

API_VERSION = 1
HOST = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
OS_NAMES = {"windows": "Windows", "linux": "Linux", "macos": "macOS"}
BLOCKED = {}                             # instalados por el usuario que no se pueden cargar acá
RESTART = False                          # flaco.py vuelve a abrir la app al salir
quit_app = None                          # la pone cada ventana
EVENTS = ("start", "track", "play", "pause", "dvd_open", "dvd_close")
LOADED = {}                              # id -> datos para la lista
FAILED = []                              # carpetas que no cargaron
BUTTONS, KEYS, DRAW = [], {}, []         # agregados al reproductor de DVD
FILTERS = {}
_patches = []                            # (id, objeto, nombre, original)
reload = None                            # reload(id): lo pone el servidor
ROUTES = {}                              # id -> rutas del plugin
_unload = {}                             # id -> limpieza que declaró con on_unload
_threads = set()                         # plugins que dejaron hilos corriendo
_lock = threading.RLock()                # cargar y descargar de a uno
_started = False

def safe(ident, function, *args, default=None):
    try:
        return function(*args)
    except Exception:
        print(f"plugin {ident}: error\n{traceback.format_exc()}")
        return default

def apply(name, value, *args):
    """Pasa un valor por los filtros de los plugins."""
    for ident, function in FILTERS.get(name, []):
        value = safe(ident, function, value, *args, default=value)
    return value

def key(name, screen):
    """True si un plugin usó la tecla."""
    if name not in KEYS:
        return False
    ident, function = KEYS[name]
    safe(ident, function, screen)
    return True

TYPES = ("text", "bool", "number", "select")

def _schema(meta):
    """Valida la lista "settings" de plugin.json."""
    fields = meta.get("settings", [])
    for f in fields:
        if not f.get("key") or f.get("type") not in TYPES or "default" not in f:
            raise ValueError(f"ajuste mal definido en plugin.json: {f}")
    return fields

def _values(fields, data):
    try:
        saved = json.loads((data / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {f["key"]: saved.get(f["key"], f["default"]) for f in fields}

def _clean(field, value):
    kind = field["type"]
    if kind == "bool":
        return bool(value)
    if kind == "number":
        return float(value)
    value = str(value)[:500]
    if kind == "select" and value not in [o["value"] for o in field.get("options", [])]:
        return field["default"]
    return value

def _forget(ident):
    """Deshace todo lo que registró un plugin que no terminó de cargar."""
    for owner, target, name, original in reversed(_patches):
        if owner == ident:
            setattr(target, name, original)
    for items in [BUTTONS, DRAW, _patches, *FILTERS.values(), *_handlers.values()]:
        items[:] = [i for i in items if i[0] != ident]
    for k in [k for k, v in KEYS.items() if v[0] == ident]:
        del KEYS[k]
_handlers = {e: [] for e in EVENTS}

class Plugin:
    """Lo que recibe setup(): la única parte de FLACo! que un plugin debería tocar."""

    def __init__(self, app, ident, folder, data):
        self.app, self.id, self.folder, self.data_dir = app, ident, folder, data
        self.base = f"/_plugins/{ident}"
        self.fields, self._changed = [], None
        self.native = None                            # el proceso nativo, si el plugin trae uno

    def settings(self):
        """Los valores actuales de los ajustes declarados en plugin.json."""
        return _values(self.fields, self.data_dir)

    def on_settings(self, handler):
        self._changed = handler                       # handler(valores), al guardar

    def route(self, rule, methods=("GET",)):
        def add(view):
            # Mapa propio: Flask no deja agregar ni sacar rutas con la app andando.
            ROUTES.setdefault(self.id, Map()).add(Rule(rule, endpoint=view, methods=list(methods)))
            return view
        return add

    def on(self, event, handler):
        if event not in _handlers:
            raise ValueError(f"evento desconocido: {event}")
        _handlers[event].append((self.id, handler))

    def module(self, name):
        """Cualquier módulo de la app: "local.osd", "local.dvdwin", "flaco_core.db"..."""
        return importlib.import_module(name)

    def patch(self, target, name, wrapper):
        """Envuelve o reemplaza una función o método. wrapper(original, *args, **kwargs)."""
        if isinstance(target, str):
            module, _, inner = target.partition(":")
            target = self.module(module)
            if inner:
                target = getattr(target, inner)
        original = getattr(target, name)

        def patched(*args, **kwargs):
            return wrapper(original, *args, **kwargs)
        setattr(target, name, patched)
        _patches.append((self.id, target, name, original))

    def on_unload(self, handler):
        """handler() frena hilos y suelta recursos; así se puede actualizar sin reiniciar."""
        _unload[self.id] = handler

    def dvd_button(self, text, on_click):
        BUTTONS.append((self.id, text, on_click))     # on_click(osd)

    def dvd_key(self, name, handler):
        KEYS[name] = (self.id, handler)               # handler(screen)

    def dvd_draw(self, painter):
        DRAW.append((self.id, painter))               # painter(canvas, osd)

    def filter(self, name, function):
        FILTERS.setdefault(name, []).append((self.id, function))

    def log(self, message):
        print(f"plugin {self.id}: {message}")

def emit(event, **data):
    """Avisa en otro hilo, así un plugin lento o roto no traba ni tira la app."""
    global _started
    _started = _started or event == "start"
    def run(handlers):
        for ident, handler in handlers:
            try:
                handler(**data)
            except Exception:
                print(f"plugin {ident}: falló en {event}\n{traceback.format_exc()}")
    from . import temas
    themed = temas.native()                      # el tema activo también se entera
    if themed:
        themed.send({"type": "event", "event": event, **data})
    if _handlers.get(event):
        threading.Thread(target=run, args=(list(_handlers[event]),), daemon=True).start()

def _complete(folder, z):
    """True si la carpeta ya tiene todo el paquete."""
    try:
        return all((folder / i.filename).stat().st_size == i.file_size for i in z.infolist() if not i.is_dir())
    except OSError:
        return False

def _unpack(package, base):
    """Descomprime en base/<hash del paquete> sin pisar nada: en Windows una DLL cargada
    no se puede borrar ni reescribir. Las carpetas viejas se borran cuando se pueda."""
    digest = hashlib.sha1(package.read_bytes()).hexdigest()[:12]
    with zipfile.ZipFile(package) as z:
        for n in range(10):
            out = base / f"{digest}-{n}"
            if _complete(out, z):
                break
            shutil.rmtree(out, ignore_errors=True)
            if not out.exists():
                z.extractall(out)
                break
        else:
            raise OSError("no hay dónde descomprimirlo: reiniciá FLACo! Local")
    for old in base.iterdir():              # incluye lo que dejaba la versión anterior, suelto en base
        if old != out:
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                try:
                    old.unlink()
                except OSError:
                    pass
    return out

PACKAGES = (".flacth", ".flacpl")     # temas y plugins: el mismo zip (los temas viejos siguen siendo .flacpl)

def package(root, ident):
    """El paquete de ese id que haya en la carpeta (o dónde estaría un plugin)."""
    return next((root / (ident + e) for e in PACKAGES if (root / (ident + e)).is_file()), root / f"{ident}.flacpl")

def extension(meta):
    return ".flacth" if meta.get("type") == "theme" else ".flacpl"

def drop_other(user, ident, keep):
    """Al instalar, que no queden los dos formatos del mismo id."""
    for e in PACKAGES:
        if e != keep:
            (user / (ident + e)).unlink(missing_ok=True)

def _sources(root, data_root, only=None):
    """(id, carpeta) de cada plugin o tema: los paquetes se descomprimen; las carpetas sirven para desarrollar."""
    for item in sorted(root.iterdir()):
        if item.name.startswith(("_", ".")):          # con _ adelante = desactivado
            continue
        if only and only not in (item.name, item.stem):   # no pisar los que están cargados
            continue
        if item.is_dir():
            yield item.name, item
        elif item.suffix.lower() in PACKAGES and not (root / item.stem).is_dir():
            if item.suffix.lower() == ".flacpl" and (root / f"{item.stem}.flacth").is_file():
                continue
            try:
                out = _unpack(item, data_root / item.stem)
            except (OSError, zipfile.BadZipFile):
                print(f"plugin {item.name}: no se pudo abrir\n{traceback.format_exc()}")
                FAILED.append(item.name)
                continue
            yield item.stem, out

def incompatible(meta):
    """Por qué un plugin no sirve acá ("" si sirve). Sin "os" sirve en todos."""
    nums = lambda v: tuple(int(n) for n in re.findall(r"\d+", str(v)))
    systems = meta.get("os") or []
    if systems and HOST not in systems:
        return "Requiere " + " o ".join(OS_NAMES.get(s, str(s)) for s in systems)
    if nums(meta.get("min_app", "")) > nums(DEV_VERSION):
        return f"Requiere FLACo! Local {meta['min_app']}"
    built = meta.get("platforms") or []          # lo declaran los que traen parte nativa
    if meta.get("native") and built and nativo.PLATFORM not in built:
        return f"Sin versión nativa para {nativo.PLATFORM}"
    return ""

def _version(folder):
    try:
        v = json.loads((folder / "plugin.json").read_text("utf-8-sig")).get("version", "")
    except (OSError, ValueError):
        v = ""
    return tuple(int(n) for n in re.findall(r"\d+", str(v)))

def _listed(user):
    try:
        return set(json.loads((user / ".desinstalados.json").read_text("utf-8")))
    except (OSError, ValueError, TypeError):
        return set()

def _save(user, ids):
    user.mkdir(parents=True, exist_ok=True)
    (user / ".desinstalados.json").write_text(json.dumps(sorted(ids)), "utf-8")

def removed(user):
    """Desinstalados, más las carpetas desactivadas a mano con _ adelante."""
    return _listed(user) | {p.name[1:] for p in user.glob("_*") if p.is_dir() and not p.name.endswith(".anterior")}

def _delete(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)

def uninstall(user, ident, data_root):
    """Borra archivos y datos. Los que trae la app no se pueden borrar de ahí: quedan anotados."""
    for name in [pre + ident + e for pre in ("", "_") for e in ("", *PACKAGES)]:
        _delete(user / name)
    for old in user.glob(f"_{ident}.*.anterior"):
        _delete(old)
    _delete(data_root / ident)
    for label in ("user", "app"):       # la DLL puede seguir cargada: lo que quede se borra al arrancar
        shutil.rmtree(data_root / "_unpacked" / label / ident, ignore_errors=True)
    _save(user, _listed(user) | {ident})

def restore(user, ident):
    _save(user, _listed(user) - {ident})
    _delete(user / f"_{ident}") if (user / f"_{ident}").is_dir() else None

def _migrate(user, data_root):
    """Convierte las marcas _ que dejaba la desinstalación vieja."""
    for p in list(user.glob("_*")):
        if p.is_file() and (p.suffix in PACKAGES or not p.stat().st_size):
            uninstall(user, p.name[1:].removesuffix(".flacpl").removesuffix(".flacth"), data_root)

def _find(bundled, user, data_root, only=None):
    found = {}
    for label, root in (("app", bundled), ("user", user)):
        if root.is_dir():
            for ident, folder in _sources(root, data_root / "_unpacked" / label, only):
                if (not only or ident == only) and (ident not in found or _version(folder) >= _version(found[ident])):
                    found[ident] = folder
    return found

def _wire(ident, plugin):
    """Manda a la parte nativa los eventos de la app."""
    for event in EVENTS:
        def send(event=event, **data):
            plugin.native.send({"type": "event", "event": event, **data})
        _handlers[event].append((ident, send))

def _stop_native(ident):
    info = LOADED.get(ident)
    if info and info["plugin"].native:
        info["plugin"].native.stop()

def start_native(ident, info):
    plugin = info["plugin"]
    return nativo.Native(ident, info["folder"], info["native_name"], plugin.data_dir, plugin.settings())

def _info(ident, meta, folder, plugin):
    from . import temas
    return {"name": meta.get("name", ident), "version": meta.get("version", ""),
            "description": str(meta.get("description", "")), "folder": folder, "plugin": plugin,
            "type": "theme" if meta.get("type") == "theme" else "plugin",
            "native_name": str(meta.get("native") or ""), "colors": temas.colors(meta), "base": temas.base(meta),
            "author": str(meta.get("author") or ", ".join(
                str(a.get("name", "")) for a in meta.get("authors", []) if isinstance(a, dict)))}

def _load_one(app, ident, folder, user, data_root):
    plugin = None
    try:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", ident):
            raise ValueError("el nombre de la carpeta solo puede tener a-z, 0-9, - y _")
        meta = json.loads((folder / "plugin.json").read_text("utf-8-sig"))
        if meta.get("api") != API_VERSION:
            raise ValueError(f'plugin.json tiene que decir "api": {API_VERSION}')
        reason = incompatible(meta)
        if reason:
            if user in folder.parents or data_root / "_unpacked" / "user" in folder.parents:
                BLOCKED[ident] = {"id": ident, "name": str(meta.get("name", ident)), "reason": reason,
                                  "type": "theme" if meta.get("type") == "theme" else "plugin",
                                  "version": str(meta.get("version", "")), "description": str(meta.get("description", ""))}
            return
        data = data_root / ident
        data.mkdir(parents=True, exist_ok=True)
        fields = _schema(meta)
        plugin = Plugin(app, ident, folder, data)
        plugin.fields = fields
        info = _info(ident, meta, folder, plugin)
        if info["native_name"] and not (folder / nativo.binary(info["native_name"])).is_file():
            raise ValueError(f"no trae el binario para {nativo.PLATFORM}")
        if info["type"] == "theme":
            info["web"] = set()                  # un tema no corre Python ni JavaScript
        else:
            before = set(threading.enumerate())
            main = folder / "main.py"
            if info["native_name"]:              # antes que main.py, que puede usar flaco.native
                plugin.native = start_native(ident, info)
                before = set(threading.enumerate())
            if main.exists():
                spec = importlib.util.spec_from_file_location(f"flaco_plugin_{ident}", main)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.setup(plugin)
            if set(threading.enumerate()) - before:
                _threads.add(ident)
            if plugin.native:
                _wire(ident, plugin)
            info["web"] = {n for n in FILES if (folder / n).exists()}
        LOADED[ident] = info
        print(f"plugin {ident}: cargado")
    except Exception:
        if plugin and plugin.native:
            plugin.native.stop()
        _forget(ident)
        FAILED.append(ident)
        print(f"plugin {ident}: no se pudo cargar\n{traceback.format_exc()}")

def load(app, bundled, user, data_root):
    """Los que vienen con la app (solo lectura) más los del usuario; gana la versión más nueva."""
    user.mkdir(parents=True, exist_ok=True)
    _migrate(user, data_root)
    found = _find(bundled, user, data_root)
    off = removed(user)
    for label, root in (("app", bundled), ("user", user)):      # restos de desinstalados
        for old in (data_root / "_unpacked" / label).glob("*"):
            if not package(root, old.name).is_file():
                shutil.rmtree(old, ignore_errors=True)
    for ident, folder in sorted(found.items()):
        if ident not in off:
            _load_one(app, ident, folder, user, data_root)

def _web(ident):
    """Archivos que el plugin mete en la página."""
    return LOADED[ident]["web"] if ident in LOADED else set()    # se anota al cargar: borrar saca los archivos antes

def _can_unload(ident):
    """False si quedaría algo vivo que no se puede sacar con la app andando."""
    return not any(p[0] == ident for p in _patches) and (ident not in _threads or ident in _unload)

def reload_one(app, ident, bundled, user, data_root):
    """Aplica en caliente una instalación, actualización o borrado.
    Devuelve qué hay que recargar: "no", "page" o "app"."""
    with _lock:
        had = ident in LOADED
        old_web = _web(ident)
        if had:
            if not _can_unload(ident):
                return "app"
            if ident in _unload:
                safe(ident, _unload.pop(ident))
            _stop_native(ident)
            from . import temas
            if temas.native(ident):                  # soltar el ejecutable antes de reemplazarlo
                temas.stop()
            _forget(ident)
            LOADED.pop(ident, None)
            ROUTES.pop(ident, None)
            _threads.discard(ident)
        BLOCKED.pop(ident, None)
        if ident in FAILED:
            FAILED.remove(ident)
        if ident not in removed(user):
            folder = _find(bundled, user, data_root, only=ident).get(ident)
            if folder:
                _load_one(app, ident, folder, user, data_root)
            if ident in FAILED:
                return "app"
            from . import temas
            if temas.active() == ident:
                temas.start()
            if _started and ident in LOADED:
                for owner, handler in _handlers["start"]:
                    if owner == ident:
                        safe(ident, handler)
        # Lo que ya corrió en la página no se puede sacar; early.js va antes que la app.
        return "page" if old_web or "early.js" in _web(ident) else "no"

FILES = ("early.js", "ui.js", "ui.css")

def _tags(name, template):
    return "".join(template.format(f"/_plugins/{i}/{name}") for i, p in list(LOADED.items()) if name in p["web"] and (p["folder"] / name).exists())

def head_tags():
    return _tags("early.js", '<script src="{}"></script>')     # antes que la app

def tags():
    return _tags("ui.css", '<link rel="stylesheet" href="{}">') + _tags("ui.js", '<script src="{}"></script>')

def _marca(path):
    """Cambia cuando cambia el archivo: va en la URL para que no quede el icono anterior."""
    try:
        return str(path.stat().st_mtime_ns)
    except OSError:
        return ""

def register(app, bundled, root, data_root):
    from flask import Response, abort, jsonify, request, send_from_directory
    from werkzeug.exceptions import NotFound
    from werkzeug.routing import RoutingException

    @app.get("/_plugins")
    def plugin_list():
        return jsonify({i: {"name": p["name"], "version": p["version"]} for i, p in list(LOADED.items())})

    @app.get("/_plugins/<ident>/<any('early.js', 'ui.js', 'ui.css'):name>")
    def plugin_file(ident, name):
        if ident not in LOADED or name not in LOADED[ident]["web"]:
            abort(404)
        return send_from_directory(LOADED[ident]["folder"], name, max_age=0)

    @app.get("/_plugins/status")
    def plugin_status():
        off = removed(root)
        from . import temas
        return jsonify({"folder": str(root), "failed": [f for f in FAILED if f not in off], "blocked": [v for i, v in BLOCKED.items() if i not in off],
                        "platform": nativo.PLATFORM, "theme": temas.active(),
                        "plugins": [{"id": i, "name": p["name"], "version": p["version"], "description": p["description"],
                                     "type": p["type"], "native": bool(p["native_name"]), "colors": p["colors"], "base": p["base"],
                                     "author": p["author"], "icon_v": _marca(p["folder"] / "icon.svg"), "configurable": bool(p["plugin"].fields)} for i, p in list(LOADED.items()) if i not in off]})

    @app.route("/_plugins/<ident>/settings", methods=["GET", "POST"])
    def plugin_settings(ident):
        if ident not in LOADED:
            abort(404)
        plugin = LOADED[ident]["plugin"]
        if request.method == "POST":
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                abort(400)
            values = plugin.settings()
            try:
                values.update({f["key"]: _clean(f, body[f["key"]]) for f in plugin.fields if f["key"] in body})
            except (TypeError, ValueError):
                abort(400)
            (plugin.data_dir / "settings.json").write_text(json.dumps(values), "utf-8")
            if plugin._changed:
                safe(ident, plugin._changed, values)
            from . import temas
            for native in (plugin.native, temas.native(ident)):
                if native:
                    native.send({"type": "settings", "settings": values})
        return jsonify({"fields": plugin.fields, "values": plugin.settings()})

    @app.get("/_plugins/<ident>/icon.svg")
    def plugin_icon(ident):
        if ident not in LOADED:
            abort(404)
        r = send_from_directory(LOADED[ident]["folder"], "icon.svg", max_age=0)
        r.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        return r

    @app.post("/_plugins/folder")
    def plugin_folder():
        root.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(root)
        else:
            subprocess.Popen(["xdg-open", str(root)])
        return jsonify({"ok": True})

    @app.post("/_plugins/restart")
    def plugin_restart():
        global RESTART
        if not quit_app:                         # modo navegador: no hay ventana que cerrar
            return jsonify({"ok": False}), 409
        RESTART = True
        threading.Timer(0.3, quit_app).start()   # primero sale la respuesta
        return jsonify({"ok": True})

    @app.route("/_plugins/<ident>/<path:rest>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def plugin_route(ident, rest):
        if ident not in LOADED:
            abort(404)
        if ident in ROUTES:                          # primero las rutas de Python
            try:
                view, args = ROUTES[ident].bind("localhost").match("/" + rest, method=request.method)
                return view(**args)
            except RoutingException as e:
                if not isinstance(e, NotFound):
                    raise
        from . import temas
        native = LOADED[ident]["plugin"].native or temas.native(ident)
        if not native:
            abort(404)
        reply = native.request(request.method, "/" + rest, request.args.to_dict(), request.get_data(as_text=True))
        if not reply:
            return jsonify({"error": "la parte nativa no contestó"}), 502
        try:
            return Response(str(reply.get("body", "")), int(reply.get("status", 200)),
                            content_type=str(reply.get("content_type", "application/json")))
        except (TypeError, ValueError):
            return jsonify({"error": "la parte nativa contestó mal"}), 502

    from . import tienda
    from . import temas
    tienda.register(app, bundled, root, data_root)
    temas.register(app, data_root)
    load(app, bundled, root, data_root)
    temas.start()
