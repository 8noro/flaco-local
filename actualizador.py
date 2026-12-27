"""Cambia el código de la app al arrancar y vuelve atrás si la versión nueva no anda.

Solo librería estándar y sin importar nada de la app: tiene que funcionar aunque lo nuevo esté roto.
Todo vive en <app>/.update: nuevo/ (bajado y verificado), anterior/ (copia) y estado.json.
Fases: listo -> cambiando -> probando -> ok   (o "revertida" si falló).
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".update"
# lo que se reemplaza; todo lo demás (venv, etc.) no se toca
ITEMS = ("local", "flaco_core", "plugins", "widget", "flaco-local-ctl", "requirements-windows.txt",
         "paquetes-arch.txt", "actualizador.py", "flaco.py")
REQUIRED = ("flaco.py", "actualizador.py", "local/__init__.py", "local/servidor.py", "local/updates.py",
            "flaco_core/__init__.py")
WIN = sys.platform == "win32"


def install_dir():
    if WIN:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "Programs" / "FLACoLocal"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "flaco-local" / "app"


def installed():
    """Solo se actualiza sola una copia instalada: nunca un clon donde estás programando."""
    try:
        return ROOT == install_dir().resolve() and not (ROOT / ".git").exists()
    except OSError:
        return False


def state():
    try:
        d = json.loads((WORK / "estado.json").read_text("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = WORK / "estado.tmp"
    tmp.write_text(json.dumps(d), "utf-8")
    os.replace(tmp, WORK / "estado.json")


def prepare(archive, sha, version, dev_version):
    """Descomprime y verifica el .tar.gz del repo. No toca la app que está andando."""
    tmp, new = WORK / "tmp", WORK / "nuevo"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(new, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(tmp, filter="data")       # sin rutas absolutas, "..", ni enlaces hacia afuera
    tops = [p for p in tmp.iterdir() if p.is_dir()]
    if len(tops) != 1:
        raise ValueError("el paquete descargado no tiene la forma esperada")
    src = tops[0]
    for name in REQUIRED:
        if not (src / name).is_file():
            raise ValueError(f"al paquete le falta {name}")
    for py in [src / "flaco.py", src / "actualizador.py", *(src / "local").rglob("*.py"), *(src / "flaco_core").rglob("*.py")]:
        compile(py.read_bytes(), str(py.relative_to(src)), "exec")   # un error de sintaxis no se instala
    init = (src / "local" / "__init__.py").read_text("utf-8")
    for key, value in (("VERSION", version), ("DEV_VERSION", dev_version)):
        if f'\n{key} = "{value}"' not in "\n" + init:
            raise ValueError(f"version.json dice {value} pero local/__init__.py no coincide ({key})")
    os.replace(src, new)
    shutil.rmtree(tmp, ignore_errors=True)
    _save({"fase": "listo", "sha": sha, "dev_version": dev_version, "fallida": state().get("fallida", "")})


def _remove(p):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()


def _swap(st):
    new, old = WORK / "nuevo", WORK / "anterior"
    shutil.rmtree(old, ignore_errors=True)
    old.mkdir(parents=True)
    st.update(fase="cambiando", agregados=[n for n in ITEMS if (new / n).exists() and not (ROOT / n).exists()])
    _save(st)
    for name in ITEMS:
        src, dst, back = new / name, ROOT / name, old / name
        if not src.exists():
            continue
        if src.is_file():
            if dst.exists():
                shutil.copy2(dst, back)
            os.replace(src, dst)             # atómico: flaco.py nunca falta
        else:
            if dst.exists():
                os.replace(dst, back)
            os.replace(src, dst)
    st.update(fase="probando", intentos=0)
    _save(st)


def rollback():
    """Vuelve a la versión anterior. True si había algo que deshacer."""
    st = state()
    if st.get("fase") not in ("cambiando", "probando") or not lock():
        return False
    old = WORK / "anterior"
    for name in ITEMS:
        back, dst = old / name, ROOT / name
        if back.is_file():
            os.replace(back, dst)
        elif back.is_dir():
            _remove(dst)
            os.replace(back, dst)
        elif name in st.get("agregados", []):
            _remove(dst)
    _save({"fase": "revertida", "fallida": st.get("sha", ""), "dev_version": st.get("dev_version", "")})
    return True


_lock = None


def lock():
    """Una sola copia manda desde el primer instante. True = es esta; se suelta sola al cerrarse el proceso."""
    global _lock
    if _lock or not installed():
        return True
    f = None
    try:
        WORK.mkdir(parents=True, exist_ok=True)
        f = open(WORK / "lock", "a+b")
        if WIN:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        if f:
            f.close()
        return False
    _lock = f
    return True


def unlock():
    """Antes de volver a abrir la app: la copia nueva tiene que poder tomar el lugar."""
    global _lock
    if _lock:
        _lock.close()
        _lock = None


def _other_running():
    """La misma dirección que usa local/single.py."""
    if WIN:
        family, address = socket.AF_INET, ("127.0.0.1", 47801)
    else:
        run = os.environ.get("XDG_RUNTIME_DIR")
        cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "flaco-local"
        family, address = socket.AF_UNIX, os.path.join(run, "flaco-local.sock") if run else str(cache / "app.sock")
    with socket.socket(family) as s:
        s.settimeout(1)
        try:
            s.connect(address)
            return True
        except OSError:
            return False


def relaunch():
    subprocess.Popen([sys.executable, "-X", "utf8", str(ROOT / "flaco.py"), *sys.argv[1:]])


def boot():
    """Al arrancar, antes de importar la app.
    "reabrir" = cambió el código: volver a abrir y salir. "ocupada" = otra copia está arrancando: salir."""
    if not installed():
        return ""
    mine = lock()
    st = state()
    phase = st.get("fase")
    if phase not in ("listo", "cambiando", "probando"):
        return ""
    if not mine:
        # con la app ya abierta y una descarga lista, se sigue: más adelante se le pide que se muestre
        return "" if phase == "listo" and _other_running() else "ocupada"
    if _other_running():
        return ""
    try:
        if phase == "listo":
            _swap(st)
            return "reabrir"
        # se cortó el cambio, se cayó al arrancar, o dos veces se cerró sin que llegara a verse la ventana
        if phase == "cambiando" or st.get("intentos", 0) >= 1 or st.get("cierres", 0) >= 2:
            return "reabrir" if rollback() else ""
    except OSError as e:
        print(f"actualización: {e}")
        return "reabrir" if rollback() else ""
    return ""


def begin():
    """Justo antes de arrancar de verdad. True = la versión está a prueba hasta que se vea la ventana."""
    st = state()
    if st.get("fase") != "probando" or not _lock:
        return False
    st["intentos"] = 1
    _save(st)
    return True


def abandon():
    """Se cerró normalmente antes de confirmar: no es una caída, pero se cuenta."""
    st = state()
    if st.get("fase") == "probando" and _lock and st.get("intentos"):
        st.update(intentos=0, cierres=st.get("cierres", 0) + 1)
        _save(st)


def confirm():
    """La ventana de la versión nueva cargó: se borra la copia anterior y se pone al día lo que está fuera de la app."""
    st = state()
    if st.get("fase") != "probando":
        return
    _save({"fase": "ok", "dev_version": st.get("dev_version", "")})
    shutil.rmtree(WORK / "anterior", ignore_errors=True)
    shutil.rmtree(WORK / "nuevo", ignore_errors=True)
    if WIN:
        return
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    try:
        ctl = Path.home() / ".local/bin/flaco-local-ctl"
        if ctl.is_file() and (ROOT / "flaco-local-ctl").is_file():
            shutil.copy(ROOT / "flaco-local-ctl", ctl)
            ctl.chmod(0o755)
        icon = data / "icons/hicolor/scalable/apps/flaco-local.svg"
        if icon.is_file():
            shutil.copy(ROOT / "local/icon.svg", icon)
        widget = data / "plasma/plasmoids/org.oron8.flacomedia"
        if widget.is_dir() and (ROOT / "widget/org.oron8.flacomedia").is_dir():
            shutil.copytree(ROOT / "widget/org.oron8.flacomedia", widget, dirs_exist_ok=True)
    except OSError as e:
        print(f"actualización: no pude copiar ctl, icono o widget: {e}")
