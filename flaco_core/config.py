"""Configuracion: version, variables de entorno OS_* y constantes/tablas fijas."""
from __future__ import annotations

import sys

import logging
import logging.handlers
import os
import re
import shutil
from pathlib import Path


VERSION = "4.0"  # version del PAQUETE (flaco_core/). La lee el actualizador del admin (regex sobre esta linea) y /api/status: es la misma para FLACo! y _FLACo!

# Variante _FLACo! (underground): la activa el arranque `_flaco.py` con FLACO_VARIANT=underground ANTES de importar el paquete.
# Mismo codigo que FLACo!, otra "capa": otras variables de entorno (UG_* en vez de OS_*), otra base, otro puerto, otra cookie y los
# modulos de ug.py (cuentas copiadas de FLACo!, tags, musica misteriosa, aportes). Sin la variable, FLACo! es exactamente el de siempre.
UG = os.environ.get("FLACO_VARIANT", "").strip().lower() == "underground"
UG_VERSION = "u2.6"  # version propia de la capa underground (se ve en el log y en las novedades)
BRAND = "_FLACo!" if UG else "FLACo! Local"
SID_COOKIE = "ug_sid" if UG else "fl_sid"  # cookie de sesion (distinta: FLACo! y _FLACo! pueden estar en el mismo dominio)


def _env(k, d):
    # _FLACo! solo lee variables UG_* (OS_MUSIC_DIR -> UG_MUSIC_DIR): asi no se mezcla con el FLACo! normal
    if UG and k.startswith("OS_"):
        k = "UG_" + k[3:]
    return os.environ.get(k, d)


# ----------------------------------------------------------------------------
# Configuracion (variables de entorno OS_* o flags de la CLI)
# ----------------------------------------------------------------------------
MUSIC_DIR = Path(_env("OS_MUSIC_DIR", "/srv/music_" if UG else "/srv/music"))
# Admin Music (2.3): biblioteca PERSONAL del admin, en OTRA carpeta (OS_ADMIN_MUSIC_DIR; vacio = apagada). Vive en su propia base
# (DATA_DIR/admin_music.db) con ids desde ADM_OFF: nunca se mezcla con la biblioteca publica, asi que no puede filtrarse a otras cuentas,
# a /old, WiiMC, la API, las recomendaciones ni los amigos. Solo la ve una SESION de admin (ni siquiera una API key).
_adm_env = _env("OS_ADMIN_MUSIC_DIR", "").strip()
ADM_DIR = Path(_adm_env) if _adm_env else None
ADM_OFF = 1_000_000_000  # los ids de Admin Music empiezan aca: un id >= ADM_OFF identifica a la biblioteca privada
DATA_DIR = Path(_env("OS_DATA_DIR", str(Path.home() / (".flaco_" if UG else ".flaco"))))
CACHE_GB = float(_env("OS_CACHE_GB", "20"))
TUNNEL_KBPS = int(_env("OS_TUNNEL_KBPS", "7000"))  # subida real del tunel/servidor (kbps); se cambia en /admin -> Sitio
API_KEYS_ON = _env("OS_API_KEYS", "1").strip().lower() not in ("0", "false", "no", "off")  # API keys para apps externas (2.1)
API_RPM = max(30, int(_env("OS_API_RPM", "600")))  # pedidos por minuto por API key
STREAM_PCT = int(_env("OS_STREAM_PCT", "70"))  # % del tunel que se considera streameable en vivo (el resto es margen)
HOST = _env("OS_HOST", "127.0.0.1")
PORT = int(_env("OS_PORT", "8080"))
FFMPEG = _env("OS_FFMPEG", shutil.which("ffmpeg") or "ffmpeg")
RESCAN_S = int(float(_env("OS_RESCAN_MIN", "30")) * 60)
# Trabajos de ffmpeg en paralelo. mp3, opus y flac usan casi un solo nucleo por trabajo: con cpu-1 se aprovecha la maquina y queda un nucleo para el servidor.
JOBS_MAX = max(1, int(_env("OS_TRANSCODE_JOBS", str(max(1, (os.cpu_count() or 2) - 1)))))
OPUS_LEVEL = min(10, max(0, int(_env("OS_OPUS_LEVEL", "6"))))  # -compression_level de libopus (0-10): 5-8 gasta bastante menos CPU que 10 con una diferencia casi inaudible
# El primer byte de un transcode sale a medida que ffmpeg lo genera (mp3/aac/opus, solo pedidos de <audio> que arrancan en 0): sin esperar al archivo completo.
# Durante esa primera reproduccion no hay seek mas alla de lo ya bufereado. 0 = vuelve al comportamiento de antes (esperar el archivo entero).
LIVE_STREAM = _env("OS_LIVE_STREAM", "1").strip().lower() not in ("0", "false", "no", "off")
AUD_CACHE_S = max(0.0, float(_env("OS_AUD_CACHE_S", "3")))  # segundos que se recuerdan la sesion y el chequeo de rafaga en pedidos de audio (0 = sin cache)
# WiiMC (Nintendo Wii): catalogo navegable en /wiimc (lista PLX / Navi-X). La Wii no suele hablar HTTPS: si el sitio sale por
# https (tunel de Cloudflare), fija OS_WIIMC_BASE=http://IP:PUERTO (LAN) o un http:// que el tunel acepte.
WIIMC_ON = _env("OS_WIIMC", "1").strip().lower() not in ("0", "false", "no", "off")
WIIMC_Q = _env("OS_WIIMC_Q", "mp3_128")  # calidad MP3 con la que se sirven las canciones
PUBLIC_URL = _env("OS_PUBLIC_URL", "").strip().rstrip("/")  # base https publica solo para las vistas previas de /share/ (ej. https://flaco.oron8.com); vacio = se detecta
WIIMC_BASE = _env("OS_WIIMC_BASE", "").strip().rstrip("/")  # base absoluta de los enlaces (vacio = la del pedido)
WIIMC_TYPE = _env("OS_WIIMC_TYPE", "audio").strip() or "audio"  # tipo PLX de las canciones (si no suena, probar "video")
WIIMC_PAGE = max(20, int(_env("OS_WIIMC_PAGE", "100")))  # entradas por pagina (la Wii tiene poca memoria)
WIIMC_WARM = max(0, int(_env("OS_WIIMC_WARM", "4")))  # cuantos temas siguientes precalentar en cache al pedir uno desde la Wii
WIIMC_ASCII = _env("OS_WIIMC_ASCII", "0").strip().lower() in ("1", "true", "yes", "on")  # quitar acentos si la fuente de WiiMC no los muestra
FFPROBE = _env("OS_FFPROBE", shutil.which("ffprobe") or "ffprobe")
# Cuentas (usuario + clave, sin mail) = unico sistema de identidad. OS_SIGNUP=open|off|none, OS_INVITE=codigo opcional
SIGNUP = _env("OS_SIGNUP", "off" if UG else "open").strip().lower()  # _FLACo!: las cuentas llegan desde FLACo! (UG_SIGNUP=open para abrirlo)
INVITE = _env("OS_INVITE", "")
ACCOUNTS = SIGNUP != "none" and _env("OS_ACCOUNTS", "1") != "0"
# Admins: usuarios (id en minusculas) que entran a /admin. Se pueden sumar mas desde el propio panel.
ADMINS = {x.strip().lower() for x in _env("OS_ADMINS", "Oron_8").split(",") if x.strip()}
# Beta: otro proceso (OS_BETA=1). Misma musica, otra carpeta de datos. Solo admins y betatesters.
BETA = True if UG else _env("OS_BETA", "0").strip().lower() in ("1", "true", "yes", "on")  # _FLACo! es privado: hay que entrar con una cuenta
BETA_USERS = {x.strip().lower() for x in _env("OS_BETA_USERS", "").split(",") if x.strip()}
# Analisis de audio (2.5): mide el ritmo / la intensidad de cada tema en segundo plano (audio_feat.py). En la beta esta apagado salvo que se pida,
# porque comparte la musica pero no la base de datos y repetiria el trabajo. OS_ANALYZE_CAP_S: segundos maximos analizados por tema (del centro).
ANALYZE_ON = _env("OS_ANALYZE", "0" if BETA else "1").strip().lower() not in ("0", "false", "no", "off")
ANALYZE_CAP_S = max(60, int(_env("OS_ANALYZE_CAP_S", "420")))
# Auditoria de FLACs falsos (fakeflac.py): mide el espectro de cada FLAC de la biblioteca publica en segundo plano (ffmpeg + numpy) y arma un reporte.
# En la beta esta apagada salvo que se pida (misma razon que el analisis de audio). OS_FLAC_AUDIT_WIN_S: segundos por ventana (3 ventanas por tema).
FLAC_AUDIT_ON = _env("OS_FLAC_AUDIT", "0" if BETA else "1").strip().lower() not in ("0", "false", "no", "off")
FLAC_AUDIT_WIN_S = max(8, min(60, int(_env("OS_FLAC_AUDIT_WIN_S", "20"))))
FLAC_AUDIT_VER = 1  # sube este numero cuando cambie como se mide o se juzga: toda la biblioteca se vuelve a auditar sola
# Personalizadores: pueden editar fotos, banners, bios, fechas y portadas de artistas/albumes sin ser admin (OS_CUSTOMIZERS o users.is_cust)
CUST_USERS = {x.strip().lower() for x in _env("OS_CUSTOMIZERS", "").split(",") if x.strip()}
CUST_RE = re.compile(r"^/api/admin/(artist/\d+(/image/(artist|banner))?|album/\d+(/(cover|back|disc|center2?|sleeve2?|nosleeve|nowiki|cdonly|digonly|discnames|format|center[34]|gate|cdart2?|cdbook|cdinlay|bookpage(/\d+)?|booklet(/move)?))?|track/\d+|ug/track/\d+/medium|pending(/(artist|album)/\d+|/split|/focus)?|done)$")
# Donaciones de FLAC
DONATE_MAX_MB = int(_env("OS_DONATE_MAX_MB", "300"))
DONATE_MAX_PENDING = int(_env("OS_DONATE_MAX_PENDING", "20"))
UG_URL = _env("OS_UG_URL", "").strip()  # direccion de _FLACo! (easter egg de la grieta en «Mi cuenta»); vacio = sin puerta
UG_SECRET = _env("OS_SECRET", "") if UG else _env("OS_UG_SECRET", "")  # FLACo!: OS_UG_SECRET; _FLACo!: UG_SECRET (el mismo valor en los dos): permite entrar sin volver a loguearse; vacio = login normal
# _FLACo!: cuentas desde FLACo! (solo lectura), carpeta misteriosa y aportes de albumes / artistas (solo se usan con UG)
PARENT_DB = Path(_env("OS_PARENT_DB", str(Path.home() / ".flaco" / "library.db")))  # base de FLACo! (solo se LEE)
XON = _env("OS_EXTRA", "1").strip().lower() not in ("0", "false", "no", "off")  # «Contenido extra» (_extra/<Artista>/): funciona en FLACo! y _FLACo!; OS_EXTRA=0 lo apaga
EXTRA = _env("OS_EXTRA_DIR", "_extra")  # _FLACo!: carpeta «Contenido extra» dentro de MUSIC_DIR: _extra/<Artista>/... (se muestra en una pestaña del artista, no en la discografia)
GON = False  # FLACo! Local no tiene la seccion de juegos
GAMES = _env("OS_GAMES_DIR", "_juegos")  # carpeta dentro de MUSIC_DIR: _juegos/<Compositor>/<Juego (un album por carpeta)>/... El compositor es el artista; no sale en discografia, Inicio ni busqueda: solo en Explorar > Juegos
XANY = XON or GON  # algun filtro de «carpetas aparte» (extra / juegos) esta prendido: queries.X_COND lo aplica
MISTERIO = _env("OS_MISTERIO_DIR", "_misterio")  # carpeta dentro de MUSIC_DIR: sus temas salen como «???» y van a Musica misteriosa
UG_FILE_MAX_MB = int(_env("OS_APORTE_FILE_MB", "300"))  # por archivo (ojo: el tunel de Cloudflare corta pedidos de mas de ~100 MB)
UG_APORTE_MAX_MB = int(_env("OS_APORTE_MAX_MB", "3000"))  # por aporte
UG_MAX_FILES = int(_env("OS_APORTE_MAX_FILES", "400"))
UG_MAX_PENDING = int(_env("OS_APORTE_MAX_PENDING", "5"))
UG_TAGS_MAX = int(_env("OS_TAGS_MAX", "10"))  # tags por usuario y tema
TOS_VERSION = "1"  # sube este numero cuando cambien los terminos: se vuelven a pedir (cada donacion ya los exige)
PTS_BASE, PTS_HIRES, PTS_ALBUM, BONUS_MIN_TRACKS = 100, 50, 300, 4
PTS_LRC, PTS_TTML = 25, 75       # puntos por una letra donada y aprobada (.lrc / .ttml)
# Mejora de un FLAC falso (fakeflac.py): un usuario dona un FLAC bueno para reemplazar a uno que la auditoria marco como falso (viene de un MP3/AAC).
# Vale MENOS que un tema que falta o que reemplaza a uno con perdida (PTS_BASE): el tema ya esta en la biblioteca, solo suena peor. Sin bono de album.
PTS_UPGRADE = max(0, min(PTS_BASE - 1, int(_env("OS_PTS_UPGRADE", "40"))))
PTS_UPGRADE_HIRES = max(0, min(PTS_HIRES, int(_env("OS_PTS_UPGRADE_HIRES", "20"))))  # extra si el FLAC donado es hi-res
LYR_MAX_KB, LYR_MAX_PENDING = 512, 20   # tope por archivo de letra y letras pendientes por usuario
META_REV = 4  # sube este numero cuando cambie como se leen los metadatos: fuerza una relectura al arrancar
LANGS = {"es": "Español", "en": "English", "pt": "Português", "fr": "Français", "it": "Italiano", "de": "Deutsch", "ja": "日本語", "ko": "한국어",
         "zh": "中文", "ru": "Русский", "ca": "Català", "nl": "Nederlands", "pl": "Polski", "sv": "Svenska", "tr": "Türkçe"}  # idiomas de traducciones

log = logging.getLogger("flaco")
# Anti-descarga (2.2.1): el audio ya no depende de cabeceras del navegador (se falsifican); exige cuenta y limita el ritmo
STREAM_ANON = _env("OS_STREAM_ANON", "1").strip().lower() in ("1", "true", "yes", "on")  # 1 = se puede escuchar sin cuenta (tope por IP); 0 = hay que iniciar sesion
AUD_TRACKS_10M = max(5, int(_env("OS_AUD_TRACKS_10M", "30")))   # temas distintos que una cuenta/IP puede empezar en 10 min
AUD_TRACKS_DAY = max(20, int(_env("OS_AUD_TRACKS_DAY", "300")))  # ... y por dia
AUD_ANON_10M = max(3, int(_env("OS_AUD_ANON_10M", "15")))        # temas distintos en 10 min para quien escucha sin cuenta (por IP)
AUD_ANON_DAY = max(10, int(_env("OS_AUD_ANON_DAY", "120")))      # ... y por dia (sin cuenta)
# Presupuesto de AUDIO (segundos de musica pedida), no solo de temas: un script que baja 5 temas en 15 s pide 20 min de audio. Se cuenta la duracion
# de cada tema nuevo; escuchar de verdad (con precarga y algun salto) cabe de sobra. Los contadores viven en SQLite (no se pierden al reiniciar).
AUD_SECS_10M = max(300, int(_env("OS_AUD_SECS_10M", "2700")))        # cuenta: 45 min de audio cada 10 min
AUD_SECS_DAY = max(3600, int(_env("OS_AUD_SECS_DAY", "57600")))      # cuenta: 16 h de audio por dia
AUD_ANON_SECS_10M = max(300, int(_env("OS_AUD_ANON_SECS_10M", "1800")))   # sin cuenta (por IP): 30 min cada 10 min
AUD_ANON_SECS_DAY = max(3600, int(_env("OS_AUD_ANON_SECS_DAY", "21600")))  # sin cuenta: 6 h por dia
AUD_BURST = max(0, int(_env("OS_AUD_BURST", "6")))               # N temas con IDs consecutivos en 90 s = rafaga de ripper (0 = apagado)
AUD_BLOCK_S = max(60, int(_env("OS_AUD_BLOCK_S", "600")))        # pausa tras detectar una rafaga
ADMIN_SESSION_H = max(0, int(_env("OS_ADMIN_SESSION_H", "72")))  # las rutas /api/admin piden una sesion de menos de N horas (0 = sin limite)
CSRF_ON = _env("OS_CSRF", "1").strip().lower() not in ("0", "false", "no", "off")
PW_MIN = max(6, int(_env("OS_PW_MIN", "8")))                     # largo minimo de las claves nuevas
LINK_ROOTS = tuple(x.strip() for x in _env("OS_LINK_ROOTS", "").split(",") if x.strip())  # carpetas extra a las que puede apuntar un symlink de la biblioteca
AUD_SCRIPT_10M = max(2, int(_env("OS_AUD_SCRIPT_10M", "6")))     # idem para pedidos que NO parecen de un navegador (sin Sec-Fetch ni Referer): un script bajando un album
ALLOW_DIRECT = _env("OS_ALLOW_DIRECT", "lan").strip().lower()    # lan = solo tunel (loopback) y red local; any = tambien IPs publicas directas
ADMIN_2FA = {"0": "off", "off": "off", "1": "on", "on": "on", "yes": "on", "true": "on"}.get(_env("OS_ADMIN_2FA", "off").strip().lower(), "off")  # on = un admin sin 2FA no entra al panel

AUDIO_EXT = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav", ".aif", ".aiff", ".wv", ".ape", ".wma"}
MISSING_EXT = ".missing"  # 2.2.2: «NN - Titulo.missing» marca un tema que se que existe pero no tengo: se ve en el album y se puede donar
NATIVE_EXT = {".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wav"}  # el navegador las reproduce tal cual
COVER_NAMES = ("cover", "folder", "front", "album", "artwork")
COVER_EXT = (".jpg", ".jpeg", ".png", ".webp")
LOSSLESS = {"FLAC", "ALAC", "WAV", "AIFF", "WavPack", "APE"}
CODEC_NAMES = {"FLAC": "FLAC", "MP3": "MP3", "MP4": "AAC", "OggVorbis": "Vorbis", "OggOpus": "Opus",
               "WAVE": "WAV", "AIFF": "AIFF", "WavPack": "WavPack", "MonkeysAudio": "APE", "ASF": "WMA",
               "AAC": "AAC", "OggFLAC": "FLAC"}
SRC_MIME = {"flac": "audio/flac", "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac",
            "ogg": "audio/ogg", "opus": "audio/ogg", "wav": "audio/wav"}
SRC_CAP = {"flac": "flac", "mp3": "mp3", "m4a": "aac", "aac": "aac", "ogg": "ogg", "opus": "opus", "wav": "wav"}


def override(**kw):
    """Cambia valores de configuracion ya cargados (los flags de la CLI: --music, --data, --host, --port, --cache-gb, --admin-music).

    Como cada modulo importa estos nombres con `from .config import X`, hay que actualizar tambien su copia: se recorre el paquete.
    Solo se usa al arrancar, antes de levantar el servidor.
    """
    g = globals()
    for k, v in kw.items():
        g[k] = v
    for name, mod in list(sys.modules.items()):
        if mod is not None and name.startswith(__package__ + "."):
            for k, v in kw.items():
                if k in vars(mod):
                    setattr(mod, k, v)
