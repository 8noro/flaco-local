"""Utilidades de texto y de nombres de archivo."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from .config import COVER_EXT, COVER_NAMES
from .db import _mdir


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------
def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def sort_key(name):
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"^(the|el|la|los|las)\s+", "", n)


YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
LEAD_YEAR_RE = re.compile(r"^[\(\[]?((?:19|20)\d{2})[\)\]]?(?:\s*[-\u2013._]\s*|\s+)")
MARK_RE = re.compile(r"\s*\[cont(?:inuo|inuous)?\]", re.I)


_RM_BR = re.compile(r"\s*[\(\[]([^\)\]]*remaster[^\)\]]*)[\)\]]", re.I)
_RM_DASH = re.compile(r"\s+[-\u2013]\s+([^-\u2013]*remaster[^-\u2013]*)$", re.I)
_RM_WORDS = re.compile(r"^(?:\s|[-,/]|\b(?:19|20)\d{2}\b|\b(?:digital(?:ly)?|version|versi[o\u00f3]n|edition|edici[o\u00f3]n|"
                       r"remaster\w*|de|en|in|the|el|la)\b)+$", re.I)


def strip_remaster(s):
    """'Titulo (Remasterizado 2009)' -> ('Titulo', '2009'); sin anio -> '*'; sin marca -> (s, None).
    Solo quita el parentesis/guion si todo su contenido es 'remaster' + anio + palabras de relleno."""
    s0 = s or ""
    for rx in (_RM_BR, _RM_DASH):
        m = rx.search(s0)
        if m and _RM_WORDS.match(m.group(1)):
            clean = (s0[:m.start()] + s0[m.end():]).strip()
            if clean:
                y = YEAR_RE.search(m.group(1))
                return clean, (y.group(1) if y else "*")
    return s0, None


WIKI_RE = re.compile(r"^https?://(?:[a-z0-9-]+\.)*wikipedia\.org/\S+$", re.I)


def _wiki_clean(v):
    """(url|None, error|None): vacio = borrar; solo URLs de wikipedia.org."""
    v = (v or "").strip()
    if not v:
        return None, None
    if len(v) > 300 or not WIKI_RE.match(v):
        return None, "La URL debe ser de wikipedia.org"
    return v, None


LINK_RE = re.compile(r"^https?://[^\s<>\"']+$", re.I)
LINK_MAX = 8  # enlaces personalizados por album


def _links_clean(v):
    """(lista|None, error|None): enlaces personalizados [{name,url}] (Bandcamp, tienda, etc.). Vacio = borrar todos."""
    if v in (None, "", []):
        return [], None
    if not isinstance(v, list):
        return None, "Los enlaces tienen que ser una lista"
    if len(v) > LINK_MAX:
        return None, "Máximo %d enlaces" % LINK_MAX
    out = []
    for it in v:
        if not isinstance(it, dict):
            return None, "Enlace inválido"
        n, u = str(it.get("name") or "").strip(), str(it.get("url") or "").strip()
        if not n and not u:
            continue
        if not n or not u:
            return None, "Cada enlace necesita un nombre y una URL"
        if len(n) > 30 or "<" in n or ">" in n:
            return None, "El nombre del enlace puede tener hasta 30 caracteres y no puede llevar < ni >"
        if len(u) > 300 or not LINK_RE.match(u):
            return None, "La URL de «%s» tiene que empezar con http:// o https://" % n
        out.append({"name": n, "url": u})
    return out, None


def album_name_year(raw):
    raw, _rm = strip_remaster(raw)
    m = YEAR_RE.search(raw)
    year = m.group(1) if m else ""
    name = MARK_RE.sub("", LEAD_YEAR_RE.sub("", raw)).strip() or raw
    return name, year


def find_cover(d: Path):
    try:
        for f in sorted(d.iterdir(), key=lambda p: p.name.lower()):
            if f.is_file() and f.suffix.lower() in COVER_EXT and f.stem.lower() in COVER_NAMES:
                return f.relative_to(_mdir()).as_posix()
    except OSError:
        pass
    return None


def _int_head(v):
    m = re.match(r"\s*(\d+)", str(v or ""))
    return int(m.group(1)) if m else 0


def fmt_time(s):
    s = int(s or 0)
    return "%d:%02d" % (s // 60, s % 60)
