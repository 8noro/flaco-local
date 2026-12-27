"""Arranca FLACo! adentro de la app: cuenta local, solo en tu PC."""
import json
import os
import secrets
import shutil
import sys
import threading
from pathlib import Path

from . import DEV_VERSION, VERSION, api as local_api, archivo, cd, config, datos, ffplay, letras, updates, vista, viz
from . import dvd, enlaces, eventos, plugins, soportes

TOKEN = secrets.token_urlsafe(24)
HERE = Path(__file__).parent
STATUS = {"scanning": False, "offline": []}
_lock = threading.Lock()
_again = threading.Event()
API = None

def import_data(src):
    """Copia la carpeta de datos de tu servidor (~/.flaco), solo la primera vez."""
    src, dst = Path(src).expanduser(), config.DATA_DIR / "flaco"
    if not (src / "flaco.db").is_file():
        raise SystemExit(f"En {src} no hay un flaco.db")
    if (dst / "flaco.db").exists():
        raise SystemExit(f"Ya hay datos en {dst}. Renombrá esa carpeta si querés importar de nuevo.")
    shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("cache*", "logs", "*.log"))

def _roots():
    """Carpetas a las que pueden apuntar los enlaces de la biblioteca: todo el disco."""
    if os.name != "nt":
        return "/"
    return ",".join(_drives())

def _drives():
    """Windows: las unidades que hay ahora (C:\\, D:\\, pendrives, discos de red con letra)."""
    import ctypes
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [f"{chr(65 + i)}:\\" for i in range(26) if mask >> i & 1]

def _allow_links():
    """El escáner solo sigue enlaces a lugares permitidos. Se rehace en cada escaneo: un disco
    enchufado después de abrir la app, o una carpeta de red, también valen."""
    if os.name == "nt":
        from flaco_core import scanner
        scanner.LINK_ROOTS = tuple(_drives()) + tuple(config.load()["folders"])

def _environment(port):
    data = config.DATA_DIR / "flaco"
    env = {"OS_MUSIC_DIR": str(vista.view_dir()), "OS_DATA_DIR": str(data), "OS_HOST": "127.0.0.1",
           "OS_PORT": str(port), "OS_LINK_ROOTS": _roots(), "OS_WIIMC": "0", "OS_API_KEYS": "0",
           "OS_SIGNUP": "off", "OS_ADMINS": "local", "OS_BETA": "0", "OS_ADMIN_2FA": "off",
           "OS_ADMIN_MUSIC_DIR": "", "OS_CACHE_GB": "5"}
    os.environ.update(env)
    os.environ.setdefault("OS_FLAC_AUDIT", "0")   # auditar FLAC falsos gasta mucha CPU

def _user():
    """La cuenta con la que entra la app: la del admin importado o una nueva."""
    from flaco_core.accounts import new_code
    from flaco_core.db import db
    con = db()
    r = (con.execute("SELECT id FROM users WHERE id='local'").fetchone()
         or con.execute("SELECT id FROM users WHERE id='oron_8'").fetchone())
    if r:
        uid = r["id"]
    else:
        uid = "local"
        name = (os.environ.get("USER") or os.environ.get("USERNAME") or "Yo").capitalize()
        con.execute("INSERT INTO users(id,name,created,code) VALUES(?,?,?,?)", (uid, name, __import__("time").time(), new_code(con)))
    con.execute("UPDATE users SET is_admin=1, banned=0, suspended_until=0 WHERE id=?", (uid,))
    try:
        con.execute("UPDATE users SET totp_on=0 WHERE id=?", (uid,))
    except Exception:
        pass
    con.commit()
    con.close()
    return uid

def rescan():
    """Sincroniza las carpetas y le pide a FLACo! que escanee (en segundo plano)."""
    _again.set()
    if not _lock.acquire(False):
        return
    STATUS["scanning"] = True

    def run():
        from flaco_core.scanner import scan_library
        try:
            while _again.is_set():
                _again.clear()
                offline, changed = vista.sync()
                STATUS["offline"] = offline
                if changed:
                    _allow_links()
                    if config.load()["folders"]:
                        scan_library()
                    else:
                        _forget_if_empty()
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            STATUS["scanning"] = False
            _lock.release()
            if _again.is_set():
                rescan()
    threading.Thread(target=run, daemon=True).start()

def _forget_if_empty():
    """FLACo! no vacia la biblioteca si no hay archivos; si quitaste todas las carpetas, hay que hacerlo aca."""
    if config.load()["folders"]:
        return
    from flaco_core.db import db
    con = db()
    for t in ("tracks", "albums", "artists"):
        con.execute(f"DELETE FROM {t}")
    con.commit()
    con.close()

def _list_dirs(path):
    try:
        p = Path(path or Path.home()).expanduser().resolve()
        if not p.is_dir():
            p = Path.home()
    except OSError:                       # unidad sin disco o bloqueada
        p = Path.home()
    dirs = []
    try:
        for d in p.iterdir():
            try:
                if not d.name.startswith(".") and d.name.casefold() not in vista.SYSTEM_DIRS and d.is_dir():
                    dirs.append(d.name)
            except OSError:
                pass
    except OSError:
        pass
    places = [["Carpeta personal", str(Path.home())]]
    if os.name == "nt":
        places += [[f"Disco {d[:2]}", d] for d in _drives()]
    else:
        places += [[b, b] for b in ("/run/media", "/media", "/mnt") if os.path.isdir(b)]
    return {"path": str(p), "parent": str(p.parent), "dirs": sorted(dirs, key=str.casefold), "places": places}

def _log_audio(path, status):
    """Deja en flaco.log qué pasó con cada pedido de audio: si no suena, acá se ve por qué."""
    try:
        from flaco_core.db import _mdir
        from flaco_core.queries import get_track_lite
        tr = get_track_lite(int(path.split("/")[2]))
        p = _mdir() / tr["rel"]
        to = os.readlink(p) if os.path.islink(p) else "(no es un enlace)"
        print(f"audio: {status} {path} existe={p.is_file()} archivo={tr['rel']!r} apunta_a={to!r}")
    except Exception as e:
        print(f"audio: {status} {path} ({type(e).__name__}: {e})")

def _sin_tunel():
    """La calidad por red es de la versión web: acá el archivo está en el disco, así que no hay temas "pesados"
    (que sin service worker sacaban un aviso y sonaban reducidos) y el original siempre entra."""
    from flaco_core import api_quality
    plan = api_quality.make_plan

    def local(tr, sustained, peak, cv, caps):
        p = plan(tr, 10 ** 7, 10 ** 7, 0, caps)
        for o in p["options"]:
            o["heavy"] = False
        return p
    api_quality.make_plan = local

def _install_hooks(app, port):
    _sin_tunel()
    from flask import Response, abort, jsonify, redirect, request, send_file, send_from_directory
    from flaco_core.accounts import new_session, set_session_cookie
    cookie = f"flapp{port}"
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def gate():
        if request.host not in hosts:
            abort(403)
        if request.path == "/" and secrets.compare_digest(request.args.get("t", "").encode(), TOKEN.encode()):
            resp = redirect("/")
            resp.set_cookie(cookie, TOKEN, httponly=True, samesite="Strict")
            return set_session_cookie(resp, new_session(uid[0], tfa=True))
        if not secrets.compare_digest(request.cookies.get(cookie, "").encode(), TOKEN.encode()):
            return Response("Abrí la app con flaco-local", 403, mimetype="text/plain")
        if request.path == "/sw.js":        # sin service worker: que no quede una interfaz vieja en cache
            return Response("", mimetype="application/javascript")
        return None

    uid = [_user()]
    app.before_request_funcs.setdefault(None, []).insert(0, gate)

    @app.after_request
    def inject(resp):
        if request.path.startswith("/s/") and (resp.status_code >= 400 or request.headers.get("Range", "bytes=0-") == "bytes=0-"):
            _log_audio(request.path, resp.status_code)
        if request.path == "/" and resp.status_code == 200 and resp.mimetype == "text/html":
            resp.direct_passthrough = False
            body = resp.get_data()
            if resp.headers.get("Content-Encoding") == "gzip":
                import gzip
                body = gzip.decompress(body)
                del resp.headers["Content-Encoding"]
            tags = (f'<script src="/_local/md.js?v={DEV_VERSION}"></script><script src="/_local/extra.js?v={DEV_VERSION}"></script><script src="/_local/viz.js?v={DEV_VERSION}"></script>{plugins.tags()}</body>').encode()
            head, sep, tail = body.rpartition(b"</body>")
            body = head + tags + tail if sep else body
            # ffplay.js tiene que ir antes que la app: reemplaza el reproductor del navegador
            resp.set_data(body.replace(b"<head>", f'<head><script src="/_local/ffplay.js?v={DEV_VERSION}"></script>{plugins.head_tags()}'.encode(), 1))
            resp.headers.pop("ETag", None)
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/_local/<name>")
    def local_file(name):
        if name not in ("md.js", "extra.js", "viz.js", "ffplay.js"):
            abort(404)
        return send_from_directory(HERE, name, max_age=0)

    @app.post("/_local/api/log")
    def local_log():
        d = request.get_json(silent=True) or {}
        print("reproductor:", str(d.get("msg", ""))[:500].replace("\n", " "))
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    @app.get("/_local/api/status")
    def local_status():
        cfg = config.load()
        return jsonify({**STATUS, "folders": cfg["folders"], "lrclib": cfg["lrclib"], "custom_api": cfg["custom_api"], "version": VERSION, "dev_version": DEV_VERSION,
                        "close_to_tray": cfg["close_to_tray"], "developer_mode": cfg["developer_mode"], "replaygain": cfg["replaygain"], "archive_url": cfg["archive_url"], "api": {**cfg["api"], **API.status()}})

    @app.post("/_local/api/apitoken")
    def local_api_token():
        if (request.get_json(silent=True) or {}).get("act") == "regenerate":
            API.regenerate()
        return jsonify({"token": API.token})

    @app.get("/_local/api/bridge")
    def local_bridge():
        return jsonify(API.bridge.next(request.args.get("p", ""), request.args.get("new") == "1"))

    @app.post("/_local/api/bridge")
    def local_bridge_reply():
        d = request.get_json(silent=True) or {}
        API.bridge.reply(d.get("id"), d.get("result"))
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    @app.get("/_local/os/<any(windows,linux,macos):name>.svg")
    def local_os_icon(name):
        return send_file(Path(__file__).resolve().parent / "os" / f"{name}.svg", mimetype="image/svg+xml", max_age=86400)

    @app.get("/_local/font/<name>")
    def local_font(name):
        if name not in ("latin", "latin-ext"):
            abort(404)
        return send_file(Path(__file__).resolve().parent / f"inter-{name}.woff2", mimetype="font/woff2", max_age=86400 * 30)

    @app.get("/_local/api/dirs")
    def local_dirs():
        return jsonify(_list_dirs(request.args.get("path")))

    @app.post("/_local/api/config")
    def local_config():
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            abort(400)
        cfg = config.load()
        if "folders" in d:
            out = []
            for f in d["folders"]:
                p = Path(f).expanduser().resolve()
                if config.DATA_DIR.resolve().is_relative_to(p) or p.is_relative_to(config.DATA_DIR.resolve()):
                    return jsonify({"error": "Esa carpeta contiene los datos de la app: elegí una solo de música"}), 400
                out.append(str(p))
            cfg["folders"] = list(dict.fromkeys(out))
        if "lrclib" in d:
            cfg["lrclib"] = bool(d["lrclib"])
        if "custom_api" in d:
            cfg["custom_api"].update(d["custom_api"])
            shutil.rmtree(config.DATA_DIR / "lyrics", ignore_errors=True)
        if "replaygain" in d:
            cfg["replaygain"] = bool(d["replaygain"])
        if "close_to_tray" in d:
            cfg["close_to_tray"] = bool(d["close_to_tray"])
        if "developer_mode" in d:
            cfg["developer_mode"] = bool(d["developer_mode"])
        if "archive_url" in d:
            u = str(d["archive_url"]).strip()
            if u and not u.lower().startswith(("http://", "https://")):
                return jsonify({"error": "La dirección tiene que empezar con http:// o https://"}), 400
            cfg["archive_url"] = u or config.DEFAULTS["archive_url"]
        if "api" in d:
            a = dict(d["api"] or {})
            if "enabled" in a:
                cfg["api"]["enabled"] = bool(a["enabled"])
            if "port" in a:
                try:
                    number = int(a["port"])
                except (TypeError, ValueError):
                    number = 0
                if not 1024 <= number <= 65535:
                    return jsonify({"error": "El puerto va de 1024 a 65535"}), 400
                cfg["api"]["port"] = number
        config.save(cfg)
        if "api" in d:
            API.start()
        if "folders" in d:
            rescan()
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    tray = {"open": False}          # lo último que se hizo, por si la lectora no informa

    @app.get("/_local/api/cd/tray")
    def local_cd_tray():
        found = cd.all_devices()
        dev = cd.CHOSEN if cd.CHOSEN in found else next(iter(found), "")
        real = None if not dev or cd.RIP["running"] else cd.tray_open(dev)
        if real is not None:
            tray["open"] = real
        return jsonify({"open": tray["open"], "known": real is not None,
                        "busy": bool(dev) and getattr(cd, "tray_busy", lambda d: False)(dev)})

    @app.get("/_local/api/cd")
    def local_cd():
        dev, tracks = cd.read_toc()
        found = cd.all_devices()
        current = cd.CHOSEN if cd.CHOSEN in found else dev or next((d for d in found if datos.has_disc(d)), next(iter(found), ""))
        base = {"drive": bool(found), "rip": cd.RIP, "note": "", "current": current,
                "drives": [{"id": d, "name": cd.drive_name(d), "disc": datos.has_disc(d)} for d in found]}
        if tracks:
            tray["open"] = False
            datos.reset()
            meta = cd.names(tracks, dev) if request.args.get("names") == "1" else {}
            return jsonify({**base, "disc": cd.disc_id(tracks), "tracks": [{"n": t["n"], "dur": t["dur"]} for t in tracks],
                            "meta": meta, "loading": False})
        movie = dvd.current()
        if movie:       # un DVD de video es un disco más de esta pantalla
            datos.reset()
            return jsonify({**base, "drive": True, "disc": movie["disc"], "tracks": [], "dvd": movie,
                            "meta": {}, "loading": False})
        real = cd.tray_open(current) if current else None
        if real is not None:
            tray["open"] = real
        base["tray"] = tray["open"]
        loading = cd.loading()
        busy, disc, note = (False, None, "") if loading else datos.state()
        if disc:
            return jsonify({**base, "disc": disc["disc"], "tracks": disc["tracks"], "meta": disc["meta"], "loading": False})
        return jsonify({**base, "disc": "", "tracks": [], "meta": {}, "loading": loading or busy, "note": note})

    @app.post("/_local/api/cd/drive")
    def local_cd_drive():
        err = cd.choose((request.get_json(silent=True) or {}).get("id"))
        if err:
            return jsonify({"error": err}), 409
        datos.reset()
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    @app.post("/_local/api/dvd/play")
    def local_dvd_play():
        device = dvd.find()
        if not device:
            return jsonify({"error": "No hay un DVD de video puesto"}), 409
        if not getattr(API, "dvd", None):
            return jsonify({"error": "El DVD se ve solo en la ventana propia de FLACo!, no en el navegador"}), 409
        err = API.dvd(device)
        return (jsonify({"error": err}), 409) if err else jsonify({"ok": True})

    @app.post("/_local/api/cd/names")
    def local_cd_names():
        d = request.get_json(silent=True) or {}
        _, tracks = cd.read_toc()
        if not tracks or d.get("disc") != cd.disc_id(tracks) or not isinstance(d.get("meta"), dict):
            return jsonify({"error": "El disco cambió o no está puesto"}), 409
        cd.save_names(d["disc"], d["meta"])
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    @app.get("/_local/api/cd/search")
    def local_cd_search():
        _, tracks = cd.read_toc()
        a = request.args
        return jsonify({"options": cd.search(a.get("artist", "").strip(), a.get("album", "").strip(), len(tracks)) if tracks else []})

    current_cover = [None]

    @app.get("/api/cover/album/-1")          # la tapa del CD puesto, para la barra del reproductor
    def local_cd_bar_cover():
        if current_cover[0]:
            resp = send_file(current_cover[0])
        else:
            return local_cd_bar_empty()
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def local_cd_bar_empty():
        resp = Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24" fill="#1d1a25"/>'
                            '<circle cx="12" cy="12" r="7" fill="none" stroke="#6c6684"/><circle cx="12" cy="12" r="2" fill="#6c6684"/></svg>',
                            mimetype="image/svg+xml")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/_local/api/cd/cover")
    def local_cd_cover():
        a = request.args
        def none():
            if not a.get("ph"):
                return "", 404
            return local_cd_bar_empty()
        if a.get("id", "").startswith("datos-"):
            disc = datos.state()[1]           # la tapa solo vale para el disco que está puesto
            data = datos.cover() if disc and disc["disc"] == a["id"] else None
            if data:
                path = config.CACHE_DIR / f"{a['id'][:40].replace('/', '')}.img"
                path.write_bytes(data)
                current_cover[0] = path
                kind = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
                return send_file(path, mimetype=kind, max_age=86400)
        path = cd.cover(a.get("id", ""), a.get("artist", ""), a.get("album", ""))
        current_cover[0] = path
        return send_file(path, max_age=86400) if path else none()

    @app.get("/_local/cd/<int:n>.wav")
    def local_cd_track(n):
        dev, tracks = cd.read_toc()
        track = next((t for t in tracks if t["n"] == n), None)
        if not track:
            disc = None if tracks else datos.state()[1]
            if not disc or not 1 <= n <= len(disc["files"]):
                abort(404)
            path = disc["files"][n - 1]
            kind = {"mp3": "audio/mpeg", "flac": "audio/flac", "m4a": "audio/mp4", "aac": "audio/aac", "ogg": "audio/ogg",
                    "opus": "audio/ogg", "wav": "audio/wav", "wma": "audio/x-ms-wma"}.get(disc["tracks"][n - 1]["ext"], "application/octet-stream")
            return send_file(path, mimetype=kind, conditional=True, max_age=0)
        size = 44 + track["sectors"] * cd.SECTOR
        first, last, status = 0, size - 1, 200
        if request.range and len(request.range.ranges) == 1:
            span = request.range.range_for_length(size)
            if not span:
                return Response(status=416, headers={"Content-Range": f"bytes */{size}"})
            first, last, status = span[0], span[1] - 1, 206
        headers = {"Accept-Ranges": "bytes", "Content-Length": str(last - first + 1), "Cache-Control": "no-store"}
        if status == 206:
            headers["Content-Range"] = f"bytes {first}-{last}/{size}"
        return Response(viz.tap((cd.disc_id(tracks), n), size, first, cd.wav_stream(dev, track, first, last)), status, headers=headers, mimetype="audio/wav",
                        direct_passthrough=True)

    @app.post("/_local/api/cd/eject")
    def local_cd_eject():
        if not cd.RIP["running"]:
            datos.release()
            datos.reset()
        err = cd.eject()
        tray["open"] = tray["open"] if err else True
        return (jsonify({"error": err}), 409) if err else jsonify({"ok": True})

    likes_file = config.DATA_DIR / "cd_likes.json"
    likes_lock = threading.Lock()

    def likes():
        try:
            d = json.loads(likes_file.read_text("utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    @app.get("/_local/api/cd/likes")
    def local_cd_likes():
        return jsonify({"likes": likes()})

    @app.post("/_local/api/cd/likes")
    def local_cd_like():
        d = request.get_json(silent=True) or {}
        ident, data = d.get("id"), d.get("data")
        if not isinstance(ident, int) or ident >= 0 or not (data is None or isinstance(data, dict)):
            abort(400)
        with likes_lock:
            all_ = likes()
            if data is None:
                all_.pop(str(ident), None)
            else:
                text = {k: str(data.get(k) or "")[:300] for k in ("disc", "title", "artist", "album", "mbid")}
                try:
                    all_[str(ident)] = {**text, "id": ident, "n": int(data["n"]), "dur": float(data["dur"])}
                except (KeyError, TypeError, ValueError):
                    abort(400)
            tmp = likes_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(all_, ensure_ascii=False), "utf-8")
            os.replace(tmp, likes_file)
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

    @app.post("/_local/api/cd/close")
    def local_cd_close():
        err = cd.close_tray()
        tray["open"] = tray["open"] if err else False
        return (jsonify({"error": err}), 409) if err else jsonify({"ok": True})

    @app.post("/_local/api/cd/rip")
    def local_cd_rip():
        d = request.get_json(silent=True) or {}
        dev, tracks = cd.read_toc()
        if not tracks or d.get("disc") != cd.disc_id(tracks):
            return jsonify({"error": "El disco cambió o no está puesto"}), 409
        titles = {str(k): str(v).strip() for k, v in dict(d.get("titles") or {}).items()}
        meta = {k: str(d.get(k) or "").strip() for k in ("artist", "album", "year", "id")}
        err = cd.rip(dev, tracks, {**meta, "titles": titles}, done=rescan)
        return (jsonify({"error": err}), 400) if err else jsonify({"ok": True})

    @app.post("/_local/api/abyss")
    def local_abyss():
        from flaco_core.inbox import unlock
        return jsonify({"new": unlock(uid[0], "abyss")})

    archivo.register(app)
    viz.register(app, cd)
    enlaces.register(app, API, rescan)
    soportes.register(app)
    ffplay.register(app)
    plugins.register(app, Path(__file__).resolve().parent.parent / "plugins", config.DATA_DIR / "addons",
                     config.DATA_DIR / "plugins")
    plugins.reload = lambda ident: plugins.reload_one(
        app, ident, Path(__file__).resolve().parent.parent / "plugins",
        config.DATA_DIR / "addons", config.DATA_DIR / "plugins")

    @app.route("/_local/api/resume", methods=["GET", "POST"])
    def resume():
        """Lo último que sonaba, en disco: sobrevive a un cierre o un corte."""
        file = config.DATA_DIR / "reanudar.json"
        if request.method == "POST":
            d = request.get_json(silent=True)
            if not isinstance(d, dict) or not isinstance(d.get("q"), list):
                return jsonify({"error": "Pedido inválido"}), 400
            tmp = file.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), "utf-8")
            tmp.replace(file)
            return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))
        try:
            return jsonify(json.loads(file.read_text("utf-8")))
        except (OSError, ValueError):
            return jsonify({})

    @app.post("/_local/api/rescan")
    def local_rescan():
        rescan()
        return jsonify({"ok": True})

    @app.get("/_local/api/updates")
    def local_updates():
        cfg = config.load()
        return jsonify(updates.check(developer_mode=cfg["developer_mode"], force=request.args.get("fresh") == "1"))

def _no_limits():
    """El freno anti-descargas es para un servidor publico: aca cortaba la musica al saltar de tema
    (429 «Demasiados temas»). La app ya exige su cookie secreta y solo escucha en esta PC."""
    from flaco_core import stream
    stream._no_direct_open = lambda *a, **k: None

def _online_lyrics():
    from flaco_core import api_library
    from flaco_core.meta import parse_lyrics
    original = api_library.get_lyrics

    def get_lyrics(tr):
        found = original(tr)
        if found and found.get("lines"):
            return found
        text = letras.get({k: tr[k] for k in ("artist", "title", "album", "dur")})
        return parse_lyrics(text) if text else found
    api_library.get_lyrics = get_lyrics

def start(port=47800):
    """Devuelve (servidor, url). Hay que llamarlo una sola vez."""
    import socket
    config.ensure_dirs()
    with socket.socket() as s:
        if os.name != "nt":   # en Windows, SO_REUSEADDR deja usar un puerto que ya tiene otro programa
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
    vista.view_dir().mkdir(parents=True, exist_ok=True)
    _environment(port)

    import logging
    from werkzeug.serving import make_server
    import flaco_core
    from flaco_core.db import init_storage
    from flaco_core.flask_app import app
    from flaco_core.settings import set_setting
    from flaco_core.transcode import SEQ_PREBUILD, seq_prebuild_loop
    from flaco_core.config import ANALYZE_ON

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    init_storage()
    set_setting("maintenance", "0")
    global API
    API = local_api.Api()
    _install_hooks(app, port)
    _no_limits()
    _online_lyrics()
    srv = make_server("127.0.0.1", port, app, threaded=True)
    srv.daemon_threads = True
    srv.handle_error = lambda *a: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/?t={TOKEN}"
    API.start(url)
    eventos.start(API, plugins.emit)
    plugins.emit("start")
    rescan()
    if ANALYZE_ON:
        from flaco_core.audio_feat import analyze_loop
        threading.Thread(target=analyze_loop, daemon=True).start()
    if SEQ_PREBUILD:
        threading.Thread(target=seq_prebuild_loop, daemon=True).start()
    return srv, url
