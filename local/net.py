"""Pedidos HTTP a APIs externas."""
import urllib.request

from . import VERSION

UA = f"FLACoLocal/{VERSION} (reproductor personal de escritorio)"
MAX = 8 * 1024 * 1024

def get(url, headers=None, timeout=12):
    if not url.lower().startswith(("http://", "https://")):
        raise OSError("la direccion tiene que empezar con http:// o https://")
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(MAX + 1)
    if len(data) > MAX:
        raise OSError("respuesta demasiado grande")
    return data
