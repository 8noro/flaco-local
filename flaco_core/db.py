"""Base de datos SQLite: conexion, migraciones, carpetas de datos y Admin Music (esquema)."""
from __future__ import annotations

import re
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

from flask import g, has_request_context

from .config import ADM_DIR, ADM_OFF, DATA_DIR, JOBS_MAX, MUSIC_DIR, PTS_LRC, PTS_TTML, UG, log
from .pages import SCHEMA


# ----------------------------------------------------------------------------
# Base de datos
# ----------------------------------------------------------------------------


_TL = threading.local()  # hilos que trabajan para Admin Music (escaneo, transcodeo) marcan aca de que biblioteca son


def _adm_active():
    """True si ESTE pedido (o hilo) trabaja con la biblioteca privada de Admin Music."""
    if ADM_DIR is None:
        return False
    if getattr(_TL, "adm", False):
        return True
    return has_request_context() and bool(getattr(g, "adm", False))

EXTRA_SCHEMA = "CREATE TABLE IF NOT EXISTS ug_media(rel TEXT PRIMARY KEY, medium TEXT, label TEXT, year TEXT, note TEXT, user_id TEXT, ts REAL);\nCREATE TABLE IF NOT EXISTS games_unlock(user_id TEXT PRIMARY KEY, ts REAL);"  # soportes del contenido extra (extra.py) + cuentas que abrieron la musica de juegos (games.py)


def _mdir():
    """Carpeta de la biblioteca activa: la publica (OS_MUSIC_DIR) o, en Admin Music, OS_ADMIN_MUSIC_DIR."""
    if ADM_DIR is not None and (getattr(_TL, "admscan", False) or _adm_active()):
        return ADM_DIR
    return MUSIC_DIR


def _adm_spawn(fn, *args):
    """Hilo que hereda de que biblioteca es el pedido (los hilos no ven `g`)."""
    flag = _adm_active()

    def run():
        _TL.adm = flag
        try:
            fn(*args)
        finally:
            _TL.adm = False
    threading.Thread(target=run, daemon=True).start()


_HIDE_HOOK = [None]  # lo registra secret_albums.py: esconde los albumes secretos con vistas TEMP en las conexiones de un pedido


def db():
    if ADM_DIR is not None and getattr(_TL, "admscan", False):  # el escaner de Admin Music escribe directo en SU base
        c = sqlite3.connect(str(DATA_DIR / "admin_music.db"), timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA synchronous=NORMAL")
        return c
    c = sqlite3.connect(str(DATA_DIR / "library.db"), timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA synchronous=NORMAL")  # con WAL alcanza y evita un fsync por cada commit
    if _adm_active():
        # Admin Music: cuentas, sesiones y ajustes siguen en library.db, pero artists/albums/tracks pasan a ser los de la base privada
        # (vistas TEMP: tienen prioridad sobre las tablas publicas), asi todas las consultas de la UI funcionan sin tocarlas.
        c.execute("ATTACH DATABASE ? AS adm", (str(DATA_DIR / "admin_music.db"),))
        for tb in ("artists", "albums", "tracks"):
            c.execute("CREATE TEMP VIEW %s AS SELECT * FROM adm.%s" % (tb, tb))
    elif _HIDE_HOOK[0] is not None and has_request_context():
        _HIDE_HOOK[0](c)
    return c


def _cols(con, table):
    return {r[1] for r in con.execute("PRAGMA table_info(%s)" % table)}


def _migrate_pre(con):
    """v1.3: las cuentas propias son el unico sistema. Si la base trae usuarios de versiones anteriores (sin codigo de
    amigo: invitados, Basic Auth, Access) se descartan las tablas sociales y se empieza limpio. Antes se guarda una
    copia de la base. La biblioteca no se toca."""
    cols = _cols(con, "users")
    if cols and "code" not in cols:
        con.commit()
        bak = DATA_DIR / ("library.db.pre-1.3.%d.bak" % time.time())
        try:
            shutil.copy2(DATA_DIR / "library.db", bak)
            log.warning("v1.3: se descartaron los usuarios antiguos (invitados / Basic Auth / Access). Copia de la base: %s", bak)
        except OSError as e:
            log.warning("v1.3: no pude copiar la base antes de limpiar los usuarios antiguos (%s)", e)
        for t in ("users", "sessions", "likes", "likes_old", "plays", "playlists", "playlist_tracks", "playlist_tracks_old", "friends"):
            con.execute("DROP TABLE IF EXISTS " + t)
        for ix in ("ix_pt_pl", "ix_plays_u", "ix_users_code"):
            con.execute("DROP INDEX IF EXISTS " + ix)
        con.commit()


def _migrate_post(con):
    from .util import album_name_year, strip_remaster  # import diferido: util se carga despues
    con.execute("CREATE TABLE IF NOT EXISTS api_keys(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, name TEXT, prefix TEXT, "
                "hash TEXT UNIQUE NOT NULL, scope TEXT DEFAULT 'read', created REAL, last_used REAL, uses INTEGER DEFAULT 0)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_ak_user ON api_keys(user_id)")
    if "cf" not in _cols(con, "sessions"):  # 2.2.2: familia de cliente (navegador + sistema) con la que se abrio la sesion
        con.execute("ALTER TABLE sessions ADD COLUMN cf TEXT")
    if "tfa" not in _cols(con, "sessions"):  # 2.2.3: la sesion paso la verificacion en dos pasos (codigo TOTP o de recuperacion) al iniciarse
        con.execute("ALTER TABLE sessions ADD COLUMN tfa INTEGER DEFAULT 0")
    for c_, t_ in (("totp", "TEXT"), ("totp_on", "INTEGER DEFAULT 0"), ("totp_step", "INTEGER DEFAULT 0"), ("rcodes", "TEXT")):  # 2.2.3: 2FA (TOTP, RFC 6238)
        if c_ not in _cols(con, "users"):
            con.execute("ALTER TABLE users ADD COLUMN %s %s" % (c_, t_))
    if "exp" not in _cols(con, "events"):  # 3.7+: experiencia del evento (cartelitos, TV, video final), JSON
        con.execute("ALTER TABLE events ADD COLUMN exp TEXT DEFAULT '{}'")
    if "genre" not in _cols(con, "tracks"):
        con.execute("ALTER TABLE tracks ADD COLUMN genre TEXT")
    if "date" not in _cols(con, "albums"):
        con.execute("ALTER TABLE albums ADD COLUMN date TEXT")
    if "date_set" not in _cols(con, "albums"):
        con.execute("ALTER TABLE albums ADD COLUMN date_set INTEGER DEFAULT 0")
    if "bio" not in _cols(con, "artists"):
        con.execute("ALTER TABLE artists ADD COLUMN bio TEXT")
    if "wiki" not in _cols(con, "artists"):
        con.execute("ALTER TABLE artists ADD COLUMN wiki TEXT")
    for col in ("descr", "wiki", "rmk", "links", "section", "ingames"):  # ingames: "1" = album normal que ademas sale en Explorar > Juegos; links: JSON [{name,url}] de enlaces personalizados; section: seccion propia en la discografia del artista (ej. «Reediciones»)
        if col not in _cols(con, "albums"):
            con.execute("ALTER TABLE albums ADD COLUMN %s TEXT" % col)
    if "rmk" not in _cols(con, "tracks"):  # una sola vez: limpia "(Remasterizado AAAA)" de lo ya escaneado
        con.execute("ALTER TABLE tracks ADD COLUMN rmk TEXT")
        for r in con.execute("SELECT id,title FROM tracks").fetchall():
            t, rm = strip_remaster(r["title"])
            if rm:
                con.execute("UPDATE tracks SET title=?,rmk=? WHERE id=?", (t, rm, r["id"]))
        for r in con.execute("SELECT id,path FROM albums").fetchall():
            raw = Path(r["path"].replace("#singles", "")).name
            if strip_remaster(raw)[1]:
                n, y = album_name_year(raw)
                con.execute("UPDATE albums SET name=?,year=?,rmk=? WHERE id=?", (n, y, strip_remaster(raw)[1], r["id"]))
    if "fname" not in _cols(con, "artists"):  # carpeta original: clave del escaneo (name puede renombrarse)
        con.execute("ALTER TABLE artists ADD COLUMN fname TEXT")
    con.execute("UPDATE artists SET fname=name WHERE fname IS NULL")
    if "nset" not in _cols(con, "albums"):  # 1 = nombre puesto a mano, el escaneo no lo pisa
        con.execute("ALTER TABLE albums ADD COLUMN nset INTEGER DEFAULT 0")
    if "tset" not in _cols(con, "tracks"):  # 1 = titulo puesto a mano, el escaneo no lo pisa
        con.execute("ALTER TABLE tracks ADD COLUMN tset INTEGER DEFAULT 0")
    if "instr" not in _cols(con, "tracks"):  # 1 = instrumental / «Sin letra», marcado a mano: el escaneo no lo pisa
        con.execute("ALTER TABLE tracks ADD COLUMN instr INTEGER DEFAULT 0")
    if "missing" not in _cols(con, "tracks"):  # 2.2.2: 1 = tema faltante (placeholder .missing): sin audio, se puede donar
        con.execute("ALTER TABLE tracks ADD COLUMN missing INTEGER DEFAULT 0")
    uc = _cols(con, "users")
    for col, ddl in (("lb_mode", "TEXT DEFAULT 'public'"), ("banned", "INTEGER DEFAULT 0"), ("ban_reason", "TEXT"),
                     ("suspended_until", "REAL DEFAULT 0"), ("susp_reason", "TEXT"), ("is_admin", "INTEGER DEFAULT 0"),
                     ("donate_blocked", "INTEGER DEFAULT 0"), ("pts_adj", "INTEGER DEFAULT 0"), ("is_beta", "INTEGER DEFAULT 0"),
                     ("profile", "TEXT"), ("pvis", "TEXT DEFAULT 'friends'"), ("is_cust", "INTEGER DEFAULT 0"),
                     ("now_pos", "REAL DEFAULT 0"), ("unlocks", "TEXT DEFAULT ''")):
        if col not in uc:
            con.execute("ALTER TABLE users ADD COLUMN %s %s" % (col, ddl))
    con.execute("CREATE TABLE IF NOT EXISTS streak_days(user_id TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(user_id, day))")  # rachas
    for tb in ("badges", "secrets_found"):
        con.execute("CREATE TABLE IF NOT EXISTS %s(user_id TEXT NOT NULL, key TEXT NOT NULL, ts REAL, PRIMARY KEY(user_id, key))" % tb)
    if "sec" not in _cols(con, "plays"):  # segundos escuchados (NULL = reproduccion vieja, sin dato)
        con.execute("ALTER TABLE plays ADD COLUMN sec REAL")
    pc = _cols(con, "playlists")
    for col, ddl in (("descr", "TEXT"), ("color", "TEXT")):  # personalizacion de playlists
        if col not in pc:
            con.execute("ALTER TABLE playlists ADD COLUMN %s %s" % (col, ddl))
    dc = _cols(con, "donations")
    for col, ddl in (("credit", "INTEGER DEFAULT 0"), ("note", "TEXT"), ("kind", "TEXT")):  # creditos del admin (se ven como una donacion mas); kind='upgrade' = mejora de un FLAC falso
        if col not in dc:
            con.execute("ALTER TABLE donations ADD COLUMN %s %s" % (col, ddl))
    # Rebalance letras aprobadas a 25 (LRC) / 75 (TTML). Solo una vez.
    row = con.execute("SELECT v FROM settings WHERE k='lyr_pts_rev'").fetchone()
    if not row or row[0] != "2":
        con.execute("UPDATE lyrics_don SET points=? WHERE status='approved' AND fmt='lrc'", (PTS_LRC,))
        con.execute("UPDATE lyrics_don SET points=? WHERE status='approved' AND fmt='ttml'", (PTS_TTML,))
        con.execute("INSERT OR REPLACE INTO settings(k, v) VALUES('lyr_pts_rev', '2')")


def init_storage():
    global _SEM
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "cache").mkdir(exist_ok=True)
    (DATA_DIR / "donations").mkdir(exist_ok=True)
    (DATA_DIR / "replaced").mkdir(exist_ok=True)
    (DATA_DIR / "lyrics").mkdir(exist_ok=True)
    con = db()
    _migrate_pre(con)
    try:  # WAL: lectores y escritor no se bloquean entre si (el modo queda guardado en el archivo)
        if str(con.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
            log.warning("No pude activar WAL en library.db (carpeta de datos en un disco de red?): sigue el modo normal")
    except sqlite3.Error as e:
        log.warning("No pude activar WAL en library.db (%s)", e)
    con.executescript(SCHEMA)
    con.executescript(EXTRA_SCHEMA)  # tabla de soportes del contenido extra (extra.py)
    if UG:  # _FLACo!: tablas de tags y aportes (ug.py)
        from .ug import UG_SCHEMA  # import diferido: ug se carga despues
        con.executescript(UG_SCHEMA)
    _migrate_post(con)
    con.execute("DELETE FROM rl WHERE ts<?", (time.time() - 172800,))
    con.commit()
    con.close()
    _adm_init_storage()


_ADM_TABLES = ("artists", "albums", "tracks", "lyrics_don")  # lyrics_don queda vacia: el escaner la consulta


def _adm_init_storage():
    """Crea/actualiza DATA_DIR/admin_music.db copiando el esquema ACTUAL de las tablas de biblioteca de library.db (asi sigue sus migraciones),
    con ids autoincrementales desde ADM_OFF."""
    if ADM_DIR is None:
        return
    try:
        a, b = ADM_DIR.resolve(), MUSIC_DIR.resolve()
        if a == b or a in b.parents or b in a.parents:
            sys.exit("OS_ADMIN_MUSIC_DIR (%s) no puede ser la misma carpeta que OS_MUSIC_DIR (%s), ni estar dentro de ella ni contenerla: "
                     "la musica personal se mezclaria con la publica." % (a, b))
    except OSError:
        pass
    src = sqlite3.connect(str(DATA_DIR / "library.db"), timeout=30)
    dst = sqlite3.connect(str(DATA_DIR / "admin_music.db"), timeout=30)
    try:
        dst.execute("PRAGMA journal_mode=WAL")
        have = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tb in _ADM_TABLES:
            row = src.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tb,)).fetchone()
            if not row:
                continue
            if tb not in have:
                ddl = row[0]
                if tb != "lyrics_don":
                    ddl = re.sub(r"(?i)\bINTEGER PRIMARY KEY\b(?!\s+AUTOINCREMENT)", "INTEGER PRIMARY KEY AUTOINCREMENT", ddl, count=1)
                dst.execute(ddl)
                for ix in src.execute("SELECT sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (tb,)).fetchall():
                    dst.execute(ix[0])
            else:  # la publica gano columnas en una migracion: sumarlas tambien aca
                mine = {r[1] for r in dst.execute("PRAGMA table_info(%s)" % tb)}
                for r in src.execute("PRAGMA table_info(%s)" % tb).fetchall():
                    if r[1] not in mine:
                        dst.execute("ALTER TABLE %s ADD COLUMN %s %s%s" % (tb, r[1], r[2] or "", (" DEFAULT %s" % r[4]) if r[4] is not None else ""))
        for tb in ("artists", "albums", "tracks"):
            cur = dst.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (tb,)).fetchone()
            if cur is None:
                dst.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (tb, ADM_OFF))
            elif cur[0] < ADM_OFF:
                dst.execute("UPDATE sqlite_sequence SET seq=? WHERE name=?", (ADM_OFF, tb))
        dst.commit()
    finally:
        src.close()
        dst.close()
    _SEM = threading.Semaphore(JOBS_MAX)


def cache_dir() -> Path:
    return DATA_DIR / "cache"
