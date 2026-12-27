"""FLACo! local: el nucleo de FLACo! 4.0 sin las partes de servidor publico.

El orden de los imports importa: las rutas y los hooks de Flask se registran en el orden en que se cargan.
"""
from __future__ import annotations

from . import config  # noqa: F401
from . import pages  # noqa: F401
from . import db  # noqa: F401
from . import util  # noqa: F401
from . import meta  # noqa: F401
from . import scanner  # noqa: F401
from . import settings  # noqa: F401
from . import queries  # noqa: F401
from . import covers  # noqa: F401
from . import quality  # noqa: F401
from . import transcode  # noqa: F401
from . import flask_app  # noqa: F401
from . import logs  # noqa: F401
from . import web  # noqa: F401
from . import fest  # noqa: F401
from . import api_library  # noqa: F401
from . import api_quality  # noqa: F401
from . import stream  # noqa: F401
from . import accounts  # noqa: F401
from . import admin_music  # noqa: F401
from . import api_v1  # noqa: F401
from . import auth  # noqa: F401
from . import twofa  # noqa: F401
from . import inbox  # noqa: F401
from . import account_profile  # noqa: F401
from . import likes  # noqa: F401
from . import stats  # noqa: F401
from . import playlists  # noqa: F401
from . import taste  # noqa: F401
from . import recommend  # noqa: F401
from . import friends  # noqa: F401
from . import jams  # noqa: F401
from . import donations  # noqa: F401
from . import spectro  # noqa: F401
from . import lyrics_don  # noqa: F401
from . import admin_tools  # noqa: F401
from . import audio_feat  # noqa: F401
from . import fakeflac  # noqa: F401
from . import flow  # noqa: F401
from . import images  # noqa: F401
from . import ratings  # noqa: F401
from . import custom_art  # noqa: F401
from . import pendientes  # noqa: F401
from . import formatos  # noqa: F401
from . import booklet  # noqa: F401
from . import public_profiles  # noqa: F401
from . import streaks  # noqa: F401
from . import secret_albums  # noqa: F401
from . import translations  # noqa: F401
from . import pwa  # noqa: F401
if config.XON:  # contenido extra (_extra/<Artista>/): FLACo! y _FLACo! (ver extra.py)
    from . import extra  # noqa: F401
    from . import extra_up  # noqa: F401  # subir contenido extra desde la web (4.0)
