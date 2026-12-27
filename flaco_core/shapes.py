"""Tapas con forma propia (troqueladas) para el visor 3D.

Cada entrada tiene los PNG de frente y dorso (con transparencia, en `assets/shapes/<id>_front.png` y `<id>_back.png`,
los dos en un lienzo cuadrado igual al de la tapa 3D) y donde va la funda interior: un cuadrado de lado `w` con centro
(`cx`, `cy`) y giro `rot` (grados, negativo = antihorario), todo en fracciones del lienzo. `peek` es cuanto asoma la funda
sin sacar (fraccion del lienzo) y `pull` cuanto recorre al sacarla.

Los discos se reconocen por artista y nombre, nunca por id: el id depende de cada biblioteca.
Para sumar otro album: copiar sus PNG a `assets/shapes/` y agregarlo en FORMS.
"""
from __future__ import annotations

from collections.abc import Mapping

from .pages import ASSETS_DIR

# (artistas posibles, álbum, nombre de sus PNG, medidas)
FORMS = [
    # Artaud: tapa con forma de "hoja doblada"; la funda sale por el costado derecho, inclinada
    (("pescado rabioso", "spinetta"), "artaud", "39",
     {"w": 0.6406, "cx": 0.5258, "cy": 0.5417, "rot": -14.0, "peek": 0.13, "pull": 0.5, "v": 1}),
]


def _found():
    """{id de álbum en ESTA biblioteca: (nombre de los PNG, medidas)}"""
    from .db import db
    out = {}
    con = db()
    try:
        for artists, album, files, meta in FORMS:
            rows = con.execute("SELECT al.id, ar.name, al.name FROM albums al JOIN artists ar ON ar.id = al.artist_id "
                               "WHERE al.name LIKE ?", (album + "%",)).fetchall()
            for r in rows:
                name = r[2].casefold().strip()
                if (name == album or name.startswith((album + " (", album + " ["))) \
                        and any(a in r[1].casefold() for a in artists):
                    out[r[0]] = (files, meta)
    finally:
        con.close()
    return out


class _Shapes(Mapping):
    def __getitem__(self, alid):
        return _found()[alid][1]

    def __iter__(self):
        return iter(_found())

    def __len__(self):
        return len(_found())


SHAPES = _Shapes()


def shape_file(alid, side):
    hit = _found().get(alid)
    if side not in ("front", "back") or not hit:
        return None
    p = ASSETS_DIR / "shapes" / ("%s_%s.png" % (hit[0], side))
    return p if p.is_file() else None


def shape_meta(alid):
    if not (shape_file(alid, "front") and shape_file(alid, "back")):
        return None
    return dict(SHAPES[alid])


def shaped_ids():
    return [i for i in SHAPES if shape_meta(i)]
