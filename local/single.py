"""Una sola app abierta: abrirla de nuevo muestra la que ya está en la bandeja."""
import os
import socket
import sys
import threading

from . import config


def _path():
    run = os.environ.get("XDG_RUNTIME_DIR")
    return os.path.join(run, "flaco-local.sock") if run else str(config.CACHE_DIR / "app.sock")


WIN = sys.platform == "win32"
PORT = 47801             # Windows: no hay sockets de archivo, se usa uno local


def send(msg):
    """True si había otra instancia y recibió el mensaje."""
    with socket.socket(socket.AF_INET if WIN else socket.AF_UNIX) as s:
        s.settimeout(1 if WIN else 3)
        try:
            s.connect(("127.0.0.1", PORT) if WIN else _path())
            s.sendall(msg.encode())
            return True
        except OSError:
            return False


def listen(on_message):
    config.ensure_dirs()
    path = ("127.0.0.1", PORT) if WIN else _path()
    if not WIN:
        try:
            os.unlink(path)
        except OSError:
            pass
    s = socket.socket(socket.AF_INET if WIN else socket.AF_UNIX)
    try:
        s.bind(path)
        if not WIN:
            os.chmod(path, 0o600)
        s.listen(4)
    except OSError as e:
        print(f"aviso: no pude crear {path} ({e})")
        return

    def run():
        while True:
            c, _ = s.accept()
            with c:
                c.settimeout(3)
                try:
                    on_message(c.recv(64).decode("utf-8", "replace"))
                except OSError:
                    pass
    threading.Thread(target=run, daemon=True).start()
