"""Volumen parejo según las etiquetas ReplayGain (solo baja o compensa hasta el 100 %)."""
import mutagen

from . import config


def factor(path):
    if not config.load().get("replaygain"):
        return 1.0
    try:
        tags = mutagen.File(path).tags
        found = {}
        for key in tags.keys():
            low = key.lower()
            for kind in ("album", "track"):
                if low.endswith(f"replaygain_{kind}_gain"):
                    v = tags[key]
                    v = getattr(v, "text", v)
                    v = v[0] if isinstance(v, list) else v
                    v = v.decode() if isinstance(v, bytes) else str(v)
                    found[kind] = float(v.lower().replace("db", "").strip())
        db = found.get("album", found.get("track", 0.0))
        return min(1.0, 10 ** (db / 20))
    except Exception:
        return 1.0
