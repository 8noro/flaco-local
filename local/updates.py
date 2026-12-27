"""Actualizaciones desde la rama main: comprobar, bajar y reiniciar (el cambio lo hace actualizador.py)."""
import filecmp
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

import actualizador

from . import DEV_VERSION, VERSION, desarrollador, net, plugins

REPO = "8noro/flaco-local"
REPO_URL = "https://github.com/" + REPO
REFS = REPO_URL + ".git/info/refs?service=git-upload-pack"
RAW = "https://raw.githubusercontent.com/" + REPO
TARBALL = "https://codeload.github.com/" + REPO + "/tar.gz/"
UA = {"User-Agent": "FLACo-Local/" + VERSION}
MAX = 150 * 1024 * 1024
TTL = 300.0

_cache = {}                      # developer_mode -> (momento, datos remotos)
_lock = threading.Lock()
JOB = {"running": False, "step": "", "percent": 0, "error": ""}


def _nums(v):
    return tuple(int(n) for n in re.findall(r"\d+", str(v or "")))


def _head():
    """Último commit de main, preguntado como lo hace git (sin el límite de la API)."""
    refs = net.get(REFS, headers=UA, timeout=8)
    return re.search(rb"([0-9a-f]{40}) refs/heads/main\n", refs)[1].decode()


def _version_at(sha):
    data = json.loads(net.get(f"{RAW}/{sha}/version.json", timeout=8).decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("formato inválido en version.json")
    return data


def _notes(sha):
    """Las secciones de FLACO_LOG.md posteriores a la versión instalada."""
    try:
        log = net.get(f"{RAW}/{sha}/FLACO_LOG.md", timeout=8).decode("utf-8")
    except Exception:
        return ""
    parts = re.split(r"(?m)^## +", log)[1:]
    return "\n".join("## " + p.strip() + "\n" for p in parts
                     if _nums(p.split("\n", 1)[0]) > _nums(DEV_VERSION))[:6000]


def _fetch(developer_mode):
    sha = _head()
    data = _version_at(sha)
    # opcional en version.json: fija qué commit reciben los usuarios sin Developer Mode
    pin = str(data.get("stable_ref") or "")
    if not developer_mode and re.fullmatch(r"[0-9a-f]{40}", pin):
        sha, data = pin, _version_at(pin)
    return {"sha": sha, "version": str(data.get("version") or ""), "dev_version": str(data.get("dev_version") or ""),
            "updated": str(data.get("updated") or "")}


def check(developer_mode=False, force=False):
    base = {"developer_mode": bool(developer_mode), "repo_url": REPO_URL,
            "current": {"version": VERSION, "dev_version": DEV_VERSION}}
    with _lock:
        at, remote = _cache.get(developer_mode, (0.0, None))
        if force or remote is None or time.monotonic() - at >= TTL:
            try:
                remote = _fetch(developer_mode)
                newer = (_nums(remote["version"]) > _nums(VERSION)
                         or (developer_mode and _nums(remote["dev_version"]) > _nums(DEV_VERSION)))
                remote.update(update_available=bool(newer), notes=_notes(remote["sha"]) if newer else "")
            except Exception as e:
                return {**base, "ok": False, "error": str(e)}
            _cache[developer_mode] = (time.monotonic(), remote)
    st = actualizador.state()
    ahead = (_nums(DEV_VERSION) > _nums(remote["dev_version"])
             or _nums(VERSION) > _nums(remote["version"]))
    return {**base, "ok": True, "latest": remote, "update_available": remote["update_available"],
            "ahead": bool(ahead),
            "channel": "dev" if developer_mode else "stable", "notes": remote["notes"],
            "can_install": actualizador.installed(),
            "failed": st.get("fallida") == remote["sha"],
            "rolled_back": st.get("fase") == "revertida"}


def _download(url, dest):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r, open(dest, "wb") as f:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        while chunk := r.read(1 << 16):
            done += len(chunk)
            if done > MAX:
                raise OSError("la descarga es demasiado grande")
            f.write(chunk)
            if total:
                JOB["percent"] = min(99, done * 100 // total)


def _dependencies():
    """Si la versión nueva pide algo más: en Windows se instala; en Arch se avisa qué falta."""
    new = actualizador.WORK / "nuevo"
    if sys.platform == "win32":
        req, old = new / "requirements-windows.txt", actualizador.ROOT / "requirements-windows.txt"
        if req.is_file() and not (old.is_file() and filecmp.cmp(req, old, shallow=False)):
            JOB["step"] = "Instalando librerías"
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-r", str(req)],
                               capture_output=True, text=True, timeout=600)
            if r.returncode:
                raise OSError("pip no pudo instalar las librerías: " + r.stderr.strip()[-300:])
    elif shutil.which("pacman") and (new / "paquetes-arch.txt").is_file():
        wanted = (new / "paquetes-arch.txt").read_text("utf-8").split()
        missing = subprocess.run(["pacman", "-T", "--", *wanted], capture_output=True, text=True).stdout.split()
        if missing:
            raise OSError("faltan paquetes. Corré:  sudo pacman -S --needed " + " ".join(missing))


def _install(remote):
    archive = actualizador.WORK / "descarga.tar.gz"
    try:
        actualizador.WORK.mkdir(parents=True, exist_ok=True)
        JOB["step"] = "Descargando"
        _download(TARBALL + remote["sha"], archive)
        JOB["step"] = "Verificando"
        actualizador.prepare(archive, remote["sha"], remote["version"], remote["dev_version"])
        try:
            _dependencies()
        except Exception:
            shutil.rmtree(actualizador.WORK / "nuevo", ignore_errors=True)
            (actualizador.WORK / "estado.json").unlink(missing_ok=True)
            raise
        JOB.update(percent=100)
        if plugins.quit_app:                    # flaco.py vuelve a abrir la app al salir
            JOB["step"] = "Reiniciando"
            plugins.RESTART = True
            threading.Timer(1.5, plugins.quit_app).start()
        else:                                   # modo navegador: no hay ventana que cerrar
            JOB["step"] = "Listo: cerrá FLACo! Local y volvé a abrirlo"
    except Exception as e:
        JOB.update(error=str(e), step="")
    finally:
        archive.unlink(missing_ok=True)
        JOB["running"] = False


def install():
    """Arranca la instalación en segundo plano. Devuelve un error o ""."""
    if not actualizador.installed():
        return "Esta copia no está instalada (¿un clon de git?): actualizala con git pull"
    developer = desarrollador.enabled(fresh=True)
    info = check(developer, force=True)
    if not info["ok"]:
        return "No se pudo comprobar: " + info["error"]
    if not info["update_available"]:
        return "Ya estás en la última versión"
    with _lock:
        if JOB["running"]:
            return ""
        JOB.update(running=True, step="Preparando", percent=0, error="")
    threading.Thread(target=_install, args=(info["latest"],), daemon=True).start()
    return ""


def register(app):
    from flask import jsonify, request

    @app.get("/_local/api/updates")
    def local_updates():
        fresh = request.args.get("fresh") == "1"
        return jsonify(check(desarrollador.enabled(fresh), force=fresh))

    @app.post("/_local/api/updates/ready")
    def local_updates_ready():
        actualizador.confirm()                  # la ventana cargó: la versión nueva queda
        return jsonify({"ok": True})

    @app.get("/_local/api/updates/job")
    def local_updates_job():
        return jsonify(JOB)

    @app.post("/_local/api/updates/install")
    def local_updates_install():
        err = install()
        return (jsonify({"error": err}), 409) if err else jsonify({"ok": True})
