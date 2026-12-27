"""Temas "malditos": suenan saturados y tardan en cargar. A proposito y sin avisar nada en la app.

No se toca ningun archivo de la biblioteca: el destrozo es al vuelo (ffplay) o sobre una copia en cache.
La saturacion termina bajando 12 dB para que no suene mas fuerte que un tema normal (oidos y parlantes)."""
import hashlib
import os
import re
import subprocess
import threading

from .config import DATA_DIR, FFMPEG
from .queries import get_track

ARTISTAS = re.compile(r"horror\s*skunx", re.I)
NOMBRES = re.compile(r"\b(verity|aura\s*farmer)\b", re.I)    # titulo, album o artista
FILTRO = "volume=28dB,asoftclip=type=hard,acrusher=bits=6:mode=log:samples=4:mix=1,asoftclip=type=hard,volume=-12dB"
DEMORA = 9.0    # segundos antes de que empiece
_lock = threading.Lock()


def es(tid):
    tr = get_track(tid)
    if not tr:
        return False
    return bool(ARTISTAS.search(tr["artist"] or "")
                or any(NOMBRES.search(tr[k] or "") for k in ("title", "album", "artist")))


def archivo(src):
    """Copia arruinada (MP3 128k) del archivo, armada una sola vez."""
    st = src.stat()
    key = hashlib.sha1(f"{src}|{st.st_mtime_ns}|{st.st_size}|{FILTRO}".encode()).hexdigest()
    out = DATA_DIR / "maldito" / (key + ".mp3")
    with _lock:
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".part")
            subprocess.run([FFMPEG, "-v", "error", "-nostdin", "-y", "-i", str(src), "-map", "0:a:0", "-af", FILTRO,
                            "-ac", "2", "-ar", "44100", "-b:a", "128k", "-f", "mp3", str(tmp)],
                           check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            os.replace(tmp, out)
    return out
