"""Parte nativa (Rust u otro lenguaje) de un plugin o tema: un proceso aparte que habla JSON por línea.

Va en proceso aparte y no como .dll/.so cargada: si se cae no arrastra a FLACo!, se puede actualizar
sin reiniciar y no depende de la versión de Python. Protocolo en NATIVO.md.
"""
import atexit
import itertools
import json
import os
import platform
import queue
import re
import subprocess
import sys
import threading
import weakref

WIN = sys.platform == "win32"
_ARCH = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}
PLATFORM = "{}-{}".format({"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux"),
                          _ARCH.get(platform.machine().lower(), platform.machine().lower()))
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
MAX_LINE = 4 << 20
_alive = weakref.WeakSet()


def binary(name, plat=PLATFORM):
    """Ruta del ejecutable dentro del paquete."""
    if not NAME.fullmatch(str(name)):
        raise ValueError('"native" solo puede tener a-z, 0-9, - y _')
    return f"bin/{plat}/{name}" + (".exe" if plat.startswith("windows") else "")


class Native:
    def __init__(self, ident, folder, name, data_dir, settings, log=print):
        self.ident, self.log, self.vars, self.rev = ident, log, {}, 0
        exe = folder / binary(name)
        if not exe.is_file():
            raise ValueError(f"no trae el binario para {PLATFORM} ({binary(name)})")
        if not WIN:
            exe.chmod(exe.stat().st_mode | 0o755)     # el zip no conserva el permiso
        self._ids, self._waiting, self._closed = itertools.count(1), {}, False
        self._out = queue.Queue(maxsize=200)
        self.process = subprocess.Popen(
            [str(exe)], cwd=str(folder), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
        _alive.add(self)
        for target in (self._write, self._read, self._errors):
            threading.Thread(target=target, daemon=True, name=f"nativo-{ident}").start()
        self.send({"type": "init", "id": ident, "data_dir": str(data_dir), "settings": settings})

    @property
    def running(self):
        return not self._closed and self.process.poll() is None

    def send(self, message):
        """No bloquea nunca: un plugin colgado no puede trabar la app."""
        if not self.running:
            return False
        try:
            self._out.put_nowait((json.dumps(message, ensure_ascii=False, default=str) + "\n").encode())
            return True
        except queue.Full:
            return False

    def _write(self):
        try:
            while (line := self._out.get()) is not None:
                self.process.stdin.write(line)
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass

    def _read(self):
        try:
            while line := self.process.stdout.readline(MAX_LINE):
                try:
                    self._handle(json.loads(line))
                except (ValueError, TypeError, AttributeError):
                    self.log(f"nativo {self.ident}: línea inválida: {line[:200]!r}")
        except (OSError, ValueError):
            pass
        for slot in list(self._waiting.values()):    # se cayó: nadie se queda esperando
            slot[0].set()
        if not self._closed:
            self.log(f"nativo {self.ident}: el proceso terminó (código {self.process.wait()})")

    def _errors(self):
        try:
            while line := self.process.stderr.readline(4096):
                self.log(f"nativo {self.ident}: {line.decode('utf-8', 'replace').rstrip()}")
        except (OSError, ValueError):
            pass

    def _handle(self, m):
        kind = m.get("type")
        if kind == "response":
            slot = self._waiting.get(m.get("id"))
            if slot:
                slot[1] = m
                slot[0].set()
        elif kind == "log":
            self.log(f"nativo {self.ident}: {str(m.get('message', ''))[:2000]}")
        elif kind == "vars" and isinstance(m.get("vars"), dict):
            if m["vars"] != self.vars:
                self.vars, self.rev = m["vars"], self.rev + 1

    def request(self, method, path, query=None, body="", timeout=10):
        """Pide algo y espera la respuesta. None si no contestó."""
        ident = next(self._ids)
        slot = self._waiting[ident] = [threading.Event(), None]
        try:
            if not self.send({"type": "request", "id": ident, "method": method, "path": path,
                              "query": query or {}, "body": body}):
                return None
            slot[0].wait(timeout)
            return slot[1]
        finally:
            self._waiting.pop(ident, None)

    def stop(self):
        if self._closed:
            return
        self.send({"type": "shutdown"})
        self._closed = True
        try:
            self._out.put_nowait(None)
        except queue.Full:
            pass
        try:
            self.process.wait(1.5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(3)
        for pipe in (self.process.stdin,):
            try:
                pipe.close()
            except OSError:
                pass


@atexit.register
def _stop_all():
    for native in list(_alive):
        try:
            native.stop()
        except (OSError, subprocess.SubprocessError):
            pass
