"""Paginas y recursos estaticos (HTML/JS/CSS/SQL) cargados desde assets/."""
from __future__ import annotations

from pathlib import Path

from .config import UG, XON

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def asset(name):
    """Lee un recurso de assets/ tal cual (sin traducir saltos de linea)."""
    with open(ASSETS_DIR / name, encoding="utf-8", newline="") as f:
        return f.read()


SCHEMA = asset('schema.sql')
# jewel case 3D (albumes «solo CD»), rachas, perfil y secretos: su CSS/JS vive aparte y se inserta en la pagina al cargar
MODERN_HTML = (asset('modern.html')
               
               .replace("/*@@JEWEL_CSS@@*/", asset('jewel.css'), 1).replace("/*@@JEWEL_JS@@*/", asset('jewel.js'), 1)
               .replace("/*@@FORMATS_CSS@@*/", asset('formats.css'), 1).replace("/*@@FORMATS_JS@@*/", asset('formats.js'), 1)
               .replace("/*@@BOOKLET_CSS@@*/", asset('booklet.css'), 1).replace("/*@@BOOKLET_JS@@*/", asset('booklet.js'), 1)
               )
BETA_HTML = asset('beta.html')
NOTFOUND_HTML = asset('notfound.html')
MAINT_HTML = asset('maint.html')
API_DOCS_HTML = asset('api_docs.html')
PAIR_HTML = asset('pair.html')
_DOCS = asset('api_docs.txt')
SW_JS = asset('sw.js')

if XON and not UG:  # FLACo! normal: solo el «Contenido extra» (pestaña del artista + soportes), con los parches de ug_ui.py
    from . import ug_ui

    MODERN_HTML = ug_ui.patch_extra(MODERN_HTML, asset('ug_extra.css') + asset('ug_xup.css'), asset('ug_media.js') + asset('ug_extra.js') + asset('ug_xup.js'))
if UG:  # _FLACo! (underground): mismas paginas que FLACo! con los parches de ug_ui.py (en memoria; los archivos de assets/ no se tocan)
    from . import ug_ui

    MODERN_HTML = ug_ui.patch_modern(MODERN_HTML, asset('ug_modern.css') + asset('ug_extra.css') + asset('ug_xup.css'),
                                       asset('ug_modern.js') + asset('ug_media.js') + asset('ug_extra.js') + asset('ug_xup.js'))
    BETA_HTML = ug_ui.patch_static(BETA_HTML)
    NOTFOUND_HTML = ug_ui.patch_static(NOTFOUND_HTML)
    MAINT_HTML = ug_ui.patch_static(MAINT_HTML)
    API_DOCS_HTML = ug_ui.patch_static(API_DOCS_HTML)
    PAIR_HTML = ug_ui.patch_static(PAIR_HTML)
