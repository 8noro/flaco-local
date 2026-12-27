"""Rachas diarias, insignias, recompensas de perfil y secretos."""
from __future__ import annotations

import base64
import json
import time
from datetime import date, timedelta

from flask import abort, jsonify

from .db import db
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user, rl_add, rl_over
from .inbox import notify, user_unlocks
from .public_profiles import _prof_allowed, _prof_load

SAVER_EVERY, SAVER_MAX = 7, 2  # cada 7 dias de racha se gana un comodin (hasta 2): cubre un dia sin escuchar

# Nombres y frases de los secretos, codificados a proposito (para no arruinarlos al leer el codigo).
_SECRETS = json.loads(base64.b64decode("eyJrMDEiOiBbIjMzIHJldm9sdWNpb25lcyIsICJMZSBwZWRpc3RlIGFsIGJ1c2NhZG9yIHF1ZSBnaXJhcmEuIl0sICJrMDIiOiBbIlNpbGVuY2lvIiwgIkN1YXRybyBtaW51dG9zIHkgdHJlaW50YSB5IHRyZXMgc2VndW5kb3MgZGUgbmFkYS4iXSwgImswMyI6IFsiTGFkbyBCIiwgIlRvZGEgbW9uZWRhIHkgdG9kbyBkaXNjbyB0aWVuZW4gb3RybyBsYWRvLiJdLCAiazA0IjogWyJIYXN0YSBlbCBvbmNlIiwgIkVzdGUgdmEgaGFzdGEgb25jZS4iXSwgImswNSI6IFsiQmFyYWphciB5IGRhciBkZSBudWV2byIsICJUYW50byBtZXpjbGFyIHF1ZSBzZSBtYXJlYW4gbGFzIGNhcnRhcy4iXSwgImswNiI6IFsiVnVlbHRhIHRyYXMgdnVlbHRhIiwgIlkgb3RyYSB2ZXosIHkgb3RyYSB2ZXouIl0sICJrMDciOiBbIkxhIHDDumEiLCAiQXBveWFzdGUgZWwgZGVkbyBlbiBlbCBkaXNjbyBxdWUgc29uYWJhLiJdLCAiazA4IjogWyJQb2x2byBlbiBsYSBiYW5kZWphIiwgIlF1ZWTDsyBlbiBwYXVzYSB0YW50byBxdWUganVudMOzIHBvbHZvLiJdLCAiazA5IjogWyJQaXN0YSBwZXJkaWRhIiwgIkluc2lzdGlzdGUgZW4gbGEgcGlzdGEgcXVlIG5vIGV4aXN0ZS4iXSwgImsxMCI6IFsiRW4gbG9vcCIsICJMYSBtaXNtYSwgbGEgbWlzbWEsIGxhIG1pc21hLiJdLCAiazExIjogWyJJbmRlY2lzacOzbiIsICJUZSBndXN0YSwgbm8gdGUgZ3VzdGEsIHRlIGd1c3RhLi4uIl0sICJrMTIiOiBbIlNpbiBzZcOxYWwiLCAiU2UgY2F5w7MgbGEgcmVkIHkgbGEgbcO6c2ljYSBzaWd1acOzLiJdLCAiazEzIjogWyJDcsOpZGl0b3MgZmluYWxlcyIsICJUZSBxdWVkYXN0ZSBoYXN0YSBxdWUgcHJlbmRpZXJvbiBsYXMgbHVjZXMuIl0sICJrMTQiOiBbIkxhIGNhcmEgb2N1bHRhIiwgIkhheSBkaXJlY2Npb25lcyBxdWUgbmFkaWUgZW5sYXphLiJdLCAiazE1IjogWyJFbCBlc3Blam8iLCAiVGUgbWlyYXN0ZSBkZW1hc2lhZG8uIl0sICJrMTYiOiBbIkNvbnRhbmRvIGTDrWFzIiwgIk1pcmFzdGUgbGEgbGxhbWEgbXV5IGRlIGNlcmNhLiJdLCAiazE3IjogWyJSZWxvaiBkZSBhcmVuYSIsICJFbCB0aWVtcG8gdGFtYmnDqW4gc2UgdG9jYS4iXSwgImsxOCI6IFsiTWVkaWFub2NoZSIsICJVbmEgY2FuY2nDs24gY3J1esOzIGRlIHVuIGTDrWEgYWwgb3RybyBjb24gdm9zLiJdLCAiazE5IjogWyJDb3BpYSBpbXByZXNhIiwgIkZMQUMgZW4gcGFwZWw6IHNpbiBww6lyZGlkYSBkZSB0aW50YS4iXSwgImsyMCI6IFsiQ2l0YW5kbyBsYSBmdWVudGUiLCAiVGUgbGxldmFzdGUgZWwgbm9tYnJlLiJdLCAiazIxIjogWyJDw7NkaWdvIGRlIGxhIHZpZWphIGVzY3VlbGEiLCAiQXJyaWJhLCBhcnJpYmEsIGFiYWpvLCBhYmFqby4iXSwgImsyMiI6IFsiU2lldGUgZ29scGVzIiwgIlRvY2FzdGUgbGEgcHVlcnRhIGRlbCBsb2dvLiJdLCAiczAxIjogWyJMYXMgdHJlcyB5IHBpY28iLCAiQWxndWllbiBtw6FzIGVzdGFiYSBkZXNwaWVydG8sIGFkZW3DoXMgZGUgbGEgbcO6c2ljYS4iXSwgInMwMiI6IFsiTWFydGVzIDEzIiwgIk5pIHRlIGNhc2VzIG5pIHRlIGVtYmFycXVlcywgcGVybyBlc2N1Y2jDoS4iXSwgInMwMyI6IFsiRGVsIG90cm8gbGFkbyBkZSBsYSBncmlldGEiLCAiQ2HDrXN0ZSB5IGVuY29udHJhc3RlIGVsIGZvbmRvLiJdLCAiazIzIjogWyJMYSByZXNwdWVzdGEiLCAiQSBsYSBncmFuIHByZWd1bnRhIGRlIGxhIHZpZGEsIGVsIHVuaXZlcnNvIHkgdG9kbyBsbyBkZW3DoXMuIl0sICJrMjQiOiBbIlBlcm1pc28gZGVuZWdhZG8iLCAiQWPDoSBubyBzb3Mgcm9vdC4gVG9kYXbDrWEuIl0sICJrMjUiOiBbIkhvbGEsIG11bmRvIiwgIkVsIHByaW1lciBwcm9ncmFtYSBkZSB0b2Rvcy4iXSwgImsyNiI6IFsiSGFibMOhcyBiaW5hcmlvIiwgIlNpbiBww6lyZGlkYSwgaGFzdGEgZW4gY2Vyb3MgeSB1bm9zLiJdLCAiazI3IjogWyJOaSB1biBiaXQgbWVub3MiLCAiTG8gZXNjcmliaXN0ZSBjb21vIHNlIGRlYmU6IGxvc3NsZXNzLiJdLCAiazI4IjogWyJMYWRvIEEsIGxhZG8gQiB5IHVuIGzDoXBpeiIsICJSZWJvYmluYXIgY2FzZXRlcyBlcmEgdW4gYXJ0ZS4iXSwgImsyOSI6IFsiTGEgbGxhbWEiLCAiVG9kYXbDrWEgbGUgZGEgcGVsZWEgYSBjdWFscXVpZXIgcmVwcm9kdWN0b3IuIl0sICJrMzAiOiBbIkJ1c2NhciBsYSBuYWRhIiwgIlkgZW5jb250cmFzdGUgZXhhY3RhbWVudGUgZXNvLiJdLCAiazMxIjogWyJCaXMiLCAiQXBsYXVkaXN0ZSB5IHBlZGlzdGUgb3RyYS4iXSwgImszMiI6IFsiRGVkbyBuZXJ2aW9zbyIsICJQbGF5LCBwYXVzYSwgcGxheSwgcGF1c2HigKYiXSwgImszMyI6IFsiWmFwcGluZyIsICJOaW5ndW5hIHRlIGNvbnZlbmNlLCDCv25vPyJdLCAiazM0IjogWyJNYXJjaGEgYXRyw6FzIiwgIlRhbnRvIHJlYm9iaW5hciBzZSBnYXN0YSBsYSBjaW50YS4iXSwgImszNSI6IFsiRGVsIGNlcm8gYWwgb25jZSIsICJEZWwgc2lsZW5jaW8gYWJzb2x1dG8gYWwgdm9sdW1lbiBtw6F4aW1vLiJdLCAiazM2IjogWyJNw7pzaWNhIGRlIGZvbmRvIiwgIlNvbsOzIHVuIGJ1ZW4gcmF0byBzaW4gcXVlIGxhIG1pcmFyYXMuIl0sICJrMzciOiBbIlByb2JhZG9yIiwgIlRlIHByb2Jhc3RlIGRlIHRvZG8geSBubyB0ZSBsbGV2YXN0ZSBuYWRhLiJdLCAiazM4IjogWyJQYWxhYnJhIG3DoWdpY2EiLCAiWSBubyBwYXPDsyBuYWRhLiBPIGVzbyBjcmXDrWFzLiJdLCAiazM5IjogWyJOYWRhIG9jdXJyZSIsICJVbiBjbMOhc2ljbyBkZSBsYXMgYXZlbnR1cmFzIGRlIHRleHRvLiJdLCAiazQwIjogWyJBdGFxdWUgZXNwZWNpYWwiLCAiU2UgZXNjdWNow7MgZWwgZ3JpdG8uIl0sICJrNDEiOiBbIkd1YXJkYXIgaW1hZ2VuIGNvbW8iLCAiRnVpc3RlIGEgYnVzY2FyIGVsIG1lbsO6IGRlIHNpZW1wcmUuIl0sICJrNDIiOiBbIkVzY3VjaGFyIGRlIHZlcmRhZCIsICJWZWludGUgbWludXRvcyBzaW4gdG9jYXIgbmFkYTogc29sbyBtw7pzaWNhLiJdLCAiazQzIjogWyJDaW5lIiwgIlBhbnRhbGxhIGNvbXBsZXRhLCBvdHJhIHZleiwgb3RyYSB2ZXouIl0sICJzMDQiOiBbIkJyaW5kaXMiLCAiU29uw7MgbcO6c2ljYSBlbiBlbCBjYW1iaW8gZGUgYcOxby4iXSwgInMwNSI6IFsiTm9jaGUgZGUgYnJ1amFzIiwgIkxhIG3DunNpY2EgdGFtYmnDqW4gYXN1c3RhLiJdLCAiczA2IjogWyJOb2NoZSBkZSBwYXoiLCAiU29uw7MgYXVucXVlIGZ1ZXJhIE5hdmlkYWQuIl0sICJzMDciOiBbIkTDrWEgZGUgUGkiLCAiMywxNDogdW4gbsO6bWVybyBzaW4gZmluLCBjb21vIHR1IGxpc3RhLiJdLCAiczA4IjogWyJEw61hIGRlIGxvcyBlbmFtb3JhZG9zIiwgIlVuIHRlbWEgcGFyYSB2b3MgeSBhbGd1aWVuIG3DoXMuIl0sICJzMDkiOiBbIlF1ZSBsYSBmdWVyemEgdGUgYWNvbXBhw7FlIiwgIkN1YXRybyBkZSBtYXlvLCBiYW5kYXMgc29ub3JhcyBhcGFydGUuIl0sICJzMTAiOiBbIkVsIGTDrWEgcXVlIG5vIGV4aXN0ZSIsICJVbiAyOSBkZSBmZWJyZXJvIGNvbiBtw7pzaWNhLiJdLCAiczExIjogWyJIb3JhIGVzcGVqbyIsICJMYXMgYWd1amFzIHNlIG1pcmFyb24geSB2b3MgZXNjdWNoYWJhcy4iXSwgInMxMiI6IFsiTWFyYXTDs24iLCAiQ2llbiB0ZW1hcyBlbiB1biBzb2xvIGTDrWEuIl0sICJzMTMiOiBbIlNpbiBwYXJhciIsICJTZWlzIGhvcmFzIGRlIG3DunNpY2EgZW4gdW4gZMOtYS4iXSwgInMxNCI6IFsiVGVtYSBkZSBjYWJlY2VyYSIsICJWZWludGljaW5jbyB2dWVsdGFzIGFsIG1pc21vIHRlbWEuIl0sICJzMTUiOiBbIkRpc2NvIGVudGVybyIsICJEZSBwdW50YSBhIHB1bnRhLCBjb21vIHNlIGhhY8OtYS4iXSwgInMxNiI6IFsiRmFuIG7Dum1lcm8gdW5vIiwgIkRvc2NpZW50YXMgdmVjZXMgZWwgbWlzbW8gYXJ0aXN0YS4iXSwgInMxNyI6IFsiTGFyZ28gYWxpZW50byIsICJVbiB0ZW1hIGRlIGRpZXogbWludXRvcywgc2luIHNhbHRlYXJsby4iXSwgInMxOCI6IFsiRGUgbHVuZXMgYSBkb21pbmdvIiwgIkVzY3VjaGFzdGUgdG9kb3MgbG9zIGTDrWFzIGRlIGxhIHNlbWFuYS4iXSwgInMxOSI6IFsiTGFzIGN1YXRybyBkZWwgZMOtYSIsICJNYWRydWdhZGEsIG1hw7FhbmEsIHRhcmRlIHkgbm9jaGUgZW4gdW4gbWlzbW8gZMOtYS4iXSwgInMyMCI6IFsiVW4gYcOxbyBjb24gdm9zIiwgIkhhY2UgbcOhcyBkZSB1biBhw7FvIHF1ZSB0ZW7DqXMgY3VlbnRhLiJdLCAiczIxIjogWyJEw6ljYWRhIHByb2RpZ2lvc2EiLCAiTcO6c2ljYSBkZSBjaW5jbyBkw6ljYWRhcyBkaXN0aW50YXMuIl0sICJzMjIiOiBbIlZpYWplIGVuIGVsIHRpZW1wbyIsICJEZSBhbnRlcyBkZSAxOTcwIGEgMjAyMCBvIGRlc3B1w6lzLiJdfQ=="))
_ALL = len(_SECRETS)  # meta de las recompensas de «todos los secretos»

# (clave, nombre, descripcion, dato, meta)
BADGES = (
    ("st3", "Encendido", "3 días seguidos", "best", 3),
    ("st7", "Una semana", "7 días seguidos", "best", 7),
    ("st30", "Un mes entero", "30 días seguidos", "best", 30),
    ("st100", "Centenario", "100 días seguidos", "best", 100),
    ("st365", "La vuelta al sol", "365 días seguidos", "best", 365),
    ("d50", "Habitué", "50 días con música", "days", 50),
    ("p100", "Primeras cien", "100 reproducciones", "plays", 100),
    ("p1000", "Milla de surcos", "1000 reproducciones", "plays", 1000),
    ("p10000", "Aguja gastada", "10 000 reproducciones", "plays", 10000),
    ("h24", "Un día de música", "24 horas escuchadas", "hours", 24),
    ("h500", "Vive acá", "500 horas escuchadas", "hours", 500),
    ("a25", "Curioso", "25 artistas distintos", "artists", 25),
    ("a100", "Explorador", "100 artistas distintos", "artists", 100),
    ("night", "Búho", "50 temas entre las 0 y las 5", "night", 50),
    ("early", "Madrugador", "50 temas entre las 5 y las 9", "early", 50),
    ("like50", "Corazón grande", "50 me gusta", "likes", 50),
    ("pl5", "Curador", "5 playlists", "playlists", 5),
    ("sec1", "Algo raro pasó", "Encontraste un secreto", "secrets", 1),
    ("sec10", "Detective", "10 secretos", "secrets", 10),
    ("sec25", "Cazador de secretos", "25 secretos", "secrets", 25),
    ("sec40", "Archivo X", "40 secretos", "secrets", 40),
    ("secall", "Lo viste todo", "Todos los secretos", "secrets", len(_SECRETS)),
)

_SECRET_BADGES = tuple(k for k, _n, _d, f, _g in BADGES if f == "secrets")

# recompensas: clave -> (nombre, dato, meta). "" = libre. Las de «secrets» van de 3 a todos (_ALL); el resto, de lo facil a lo muy dificil.
FRAMES = {"": ("Sin marco", "", 0),
          "brasa": ("Brasa", "best", 3), "latido": ("Latido", "hours", 100), "vinilo": ("Vinilo", "plays", 100), "laurel": ("Laurel", "dons", 1),
          "oro": ("Disco de oro", "best", 30), "platino": ("Disco de platino", "plays", 1000), "aurora": ("Aurora", "best", 100),
          "solar": ("Corona solar", "best", 365), "diamante": ("Diamante", "plays", 10000),
          "neon": ("Neón", "secrets", 3), "glitch": ("Glitch", "secrets", 10), "espectro": ("Espectro", "secrets", 25),
          "eclipse": ("Eclipse", "secrets", 40), "vacio": ("El vacío", "secrets", _ALL)}
TITLES = {"": ("Sin título", "", 0),
          "oyente": ("Oyente", "plays", 10), "curioso": ("Curioso", "artists", 25), "constante": ("Constante", "best", 7), "oidofino": ("Oído fino", "hours", 24),
          "mecenas": ("Mecenas", "dons", 1), "buho": ("Criatura nocturna", "night", 50), "inquebrantable": ("Inquebrantable", "best", 30),
          "explorador": ("Explorador de bateas", "artists", 100), "centenario": ("Centenario", "best", 100), "vive": ("Vive acá", "hours", 500),
          "archivista": ("Archivista", "dons", 25), "aguja": ("Aguja gastada", "plays", 10000), "leyenda": ("Leyenda del surco", "best", 365),
          "sabueso": ("Sabueso de secretos", "secrets", 5), "rastreador": ("Rastreador de pistas", "secrets", 15), "guardian": ("Guardián del misterio", "secrets", 25),
          "oraculo": ("Oráculo del 42", "secrets", 40), "omnisciente": ("Lo sabe todo", "secrets", _ALL)}
BGS = {"": ("Liso", "", 0),
       "surcos": ("Surcos", "best", 3), "llamas": ("Llamas", "best", 14), "ondas": ("Ondas", "hours", 24), "dorado": ("Cortina dorada", "dons", 1),
       "estrellas": ("Estrellas", "night", 50), "atardecer": ("Atardecer", "best", 60), "vinilos": ("Plato giratorio", "plays", 1000),
       "ciudad": ("Ciudad de noche", "night", 100),
       "cinta": ("Cinta magnética", "secrets", 5), "codigo": ("Lluvia de código", "secrets", 15), "galaxia": ("Galaxia", "secrets", 25),
       "senal": ("Señal rota", "secrets", 40), "abismo": ("Abismo", "secrets", _ALL)}

def _today():
    return date.today()


def sync_days(con, uid):
    """Guarda los dias con escuchas aparte del historial: borrar el historial no corta la racha."""
    con.execute("INSERT OR IGNORE INTO streak_days(user_id,day) SELECT DISTINCT user_id, date(ts,'unixepoch','localtime') "
                "FROM plays WHERE user_id=?", (uid,))


FREEZE_GRACE = 7  # dias para volver a escuchar despues de que FLACo! reabre


def _freeze_table(con):
    con.execute("CREATE TABLE IF NOT EXISTS streak_freeze(user_id TEXT, day TEXT, until TEXT, PRIMARY KEY(user_id,day))")


def freezes(con, uid):
    """Periodos protegidos por el salvarrachas: (desde, hasta); sin reapertura todavia, hasta = date.max."""
    _freeze_table(con)
    return [(date.fromisoformat(a), date.fromisoformat(b) if b else date.max)
            for a, b in con.execute("SELECT day, until FROM streak_freeze WHERE user_id=?", (uid,))]


def freeze_active(con, uid):
    _freeze_table(con)
    return bool(con.execute("SELECT 1 FROM streak_freeze WHERE user_id=? AND until IS NULL", (uid,)).fetchone())


def end_freezes(con):
    """Al reabrir: los salvarrachas activos cubren hasta FREEZE_GRACE dias mas."""
    _freeze_table(con)
    con.execute("UPDATE streak_freeze SET until=? WHERE until IS NULL", ((_today() + timedelta(days=FREEZE_GRACE)).isoformat(),))


def _missed(a, b, frozen):
    """Dias sin escuchar entre a y b (sin contarlos) que no estaban protegidos."""
    n, d = 0, a + timedelta(days=1)
    while d < b:
        if not any(x <= d <= y for x, y in frozen):
            n += 1
        d += timedelta(days=1)
    return n


def compute_streak(days, today=None, frozen=()):
    """days: fechas ordenadas. Un dia sin escuchar gasta un comodin; sin comodines, la racha vuelve a cero."""
    today = today or _today()
    run = best = savers = used = 0
    prev = None
    for d in days:
        if d > today:
            break
        gap = _missed(prev, d, frozen) if prev else 0
        if prev and gap > 0:
            if gap <= savers:
                savers -= gap
                used += gap
            else:
                run = savers = 0
        run += 1
        if run % SAVER_EVERY == 0:
            savers = min(SAVER_MAX, savers + 1)
        best = max(best, run)
        prev = d
    done = prev == today
    if prev is None:
        cur = 0
    else:
        missed = _missed(prev, today, frozen)  # dias completos sin escuchar; hoy todavia no cuenta como perdido
        if missed <= savers:
            cur, savers, used = run, savers - missed, used + missed
        else:
            cur = savers = 0
    return {"cur": cur, "best": best, "savers": savers, "saved": used, "today": done}


def _days(con, uid):
    return [date.fromisoformat(r[0]) for r in con.execute("SELECT day FROM streak_days WHERE user_id=? AND day IS NOT NULL ORDER BY day", (uid,))]


def _numbers(con, uid):
    one = lambda sql: con.execute(sql, (uid,)).fetchone()[0] or 0
    hour = "CAST(strftime('%H', ts,'unixepoch','localtime') AS INTEGER)"
    return {
        "plays": one("SELECT COUNT(*) FROM plays WHERE user_id=?"),
        "hours": one("SELECT SUM(COALESCE(p.sec,t.dur,0)) FROM plays p LEFT JOIN tracks t ON t.rel=p.rel WHERE p.user_id=?") / 3600.0,
        "artists": one("SELECT COUNT(DISTINCT a.artist_id) FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id WHERE p.user_id=?"),
        "night": one("SELECT COUNT(*) FROM plays WHERE user_id=? AND %s<5" % hour),
        "early": one("SELECT COUNT(*) FROM plays WHERE user_id=? AND %s BETWEEN 5 AND 8" % hour),
        "likes": one("SELECT COUNT(*) FROM likes WHERE user_id=?"),
        "playlists": one("SELECT COUNT(*) FROM playlists WHERE user_id=?"),
        "friends": con.execute("SELECT COUNT(*) FROM friends WHERE status='accepted' AND (a=? OR b=?)", (uid, uid)).fetchone()[0],
        "dons": one("SELECT COUNT(*) FROM donations WHERE user_id=? AND status='approved'"),
    }


def _add_secret(con, uid, key):
    return con.execute("INSERT OR IGNORE INTO secrets_found(user_id,key,ts) VALUES(?,?,?)", (uid, key, time.time())).rowcount > 0


def clear_secrets(con, uid):
    """Borra los secretos de una cuenta y lo que dependia de ellos (insignias de secretos y recompensas que los pedian).
    Devuelve cuantos secretos tenia. No commitea."""
    n = con.execute("DELETE FROM secrets_found WHERE user_id=?", (uid,)).rowcount
    con.execute("DELETE FROM badges WHERE user_id=? AND key IN (%s)" % ",".join("?" * len(_SECRET_BADGES)), (uid,) + _SECRET_BADGES)
    _unequip_locked(con, uid)
    return n


def clear_secrets_all(con):
    """Lo mismo para todas las cuentas. Devuelve (cuentas tocadas, secretos borrados)."""
    ids = [r[0] for r in con.execute("SELECT DISTINCT user_id FROM secrets_found")]
    total = sum(clear_secrets(con, i) for i in ids)
    # insignias de secretos sueltas (por si quedaron sin secretos)
    con.execute("DELETE FROM badges WHERE key IN (%s)" % ",".join("?" * len(_SECRET_BADGES)), _SECRET_BADGES)
    return len(ids), total


def _unequip_locked(con, uid):
    """Si el marco, titulo o fondo puesto exigia secretos que ya no estan, vuelve a «sin nada»."""
    row = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        return
    p = _prof_load(row)
    lk = p.get("look") if isinstance(p.get("look"), dict) else {}
    if not lk:
        return
    nums = {"secrets": 0}
    changed = False
    for field, table in (("frame", FRAMES), ("title", TITLES), ("bg", BGS)):
        v = lk.get(field, "")
        if v in table and table[v][1] == "secrets":
            lk[field] = ""
            changed = True
    if changed:
        p["look"] = lk
        con.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(p, ensure_ascii=False), uid))


_TS = "ts,'unixepoch','localtime'"
_PT = "p.ts,'unixepoch','localtime'"
_JOIN = "FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id WHERE p.user_id=?"
_YEAR = " AND a.year GLOB '[12][0-9][0-9][0-9]*'"
# secretos que se calculan con la base: (clave, consulta con un solo ? = usuario; si devuelve una fila, se gano)
_SRV_SQL = (
    ("s01", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%H',{_TS})='03' AND strftime('%M',{_TS}) BETWEEN '30' AND '39' LIMIT 1"),
    ("s02", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%w',{_TS})='2' AND strftime('%d',{_TS})='13' LIMIT 1"),
    ("s04", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d %H',{_TS}) IN ('12-31 23','01-01 00','01-01 01') LIMIT 1"),
    ("s05", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS})='10-31' LIMIT 1"),
    ("s06", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS}) IN ('12-24','12-25') LIMIT 1"),
    ("s07", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS})='03-14' LIMIT 1"),
    ("s08", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS})='02-14' LIMIT 1"),
    ("s09", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS})='05-04' LIMIT 1"),
    ("s10", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%m-%d',{_TS})='02-29' LIMIT 1"),
    ("s11", f"SELECT 1 FROM plays WHERE user_id=? AND strftime('%H',{_TS})=strftime('%M',{_TS}) LIMIT 1"),
    ("s12", f"SELECT 1 FROM plays WHERE user_id=? GROUP BY date({_TS}) HAVING COUNT(*)>=100 LIMIT 1"),
    ("s13", f"SELECT 1 FROM plays p LEFT JOIN tracks t ON t.rel=p.rel WHERE p.user_id=? GROUP BY date({_PT}) HAVING SUM(COALESCE(p.sec,t.dur,0))>=21600 LIMIT 1"),
    ("s14", "SELECT 1 FROM plays WHERE user_id=? GROUP BY rel HAVING COUNT(*)>=25 LIMIT 1"),
    ("s15", f"SELECT 1 {_JOIN} GROUP BY t.album_id, date({_PT}) HAVING COUNT(DISTINCT t.id)>=8 LIMIT 1"),
    ("s16", f"SELECT 1 {_JOIN} GROUP BY a.artist_id HAVING COUNT(*)>=200 LIMIT 1"),
    ("s17", "SELECT 1 FROM plays WHERE user_id=? AND COALESCE(sec,0)>=600 LIMIT 1"),
    ("s18", f"SELECT 1 FROM (SELECT COUNT(DISTINCT strftime('%w',{_TS})) n FROM plays WHERE user_id=?) WHERE n=7"),
    ("s19", f"SELECT 1 FROM plays WHERE user_id=? GROUP BY date({_TS}) HAVING COUNT(DISTINCT CAST(strftime('%H',{_TS}) AS INTEGER)/6)=4 LIMIT 1"),
    ("s21", f"SELECT 1 FROM (SELECT COUNT(DISTINCT substr(a.year,1,3)) n {_JOIN}{_YEAR}) WHERE n>=5"),
    ("s22", f"SELECT 1 FROM (SELECT MIN(CAST(substr(a.year,1,4) AS INTEGER)) lo, MAX(CAST(substr(a.year,1,4) AS INTEGER)) hi {_JOIN}{_YEAR}) WHERE lo<=1969 AND hi>=2020"),
)
_SRV_LAST = {}  # usuario -> ultima revision de los secretos que consultan plays (no se repite en cada pantalla)
SRV_EVERY = 60


def _server_secrets(con, u):
    """Secretos que se comprueban solos en el servidor. Devuelve los nuevos."""
    uid, new, now = u["id"], [], time.time()
    have = {r[0] for r in con.execute("SELECT key FROM secrets_found WHERE user_id=?", (uid,))}
    if "s03" not in have and "abyss" in user_unlocks(u):
        new.append("s03")
    if "s20" not in have:
        c = con.execute("SELECT created FROM users WHERE id=?", (uid,)).fetchone()
        if c and c[0] and now - c[0] >= 365 * 86400:
            new.append("s20")
    if now - _SRV_LAST.get(uid, 0) >= SRV_EVERY:
        _SRV_LAST[uid] = now
        for k, sql in _SRV_SQL:
            if k not in have and k in _SECRETS and con.execute(sql, (uid,)).fetchone():
                new.append(k)
    return [k for k in new if _add_secret(con, uid, k)]


def _secret_json(k):
    return {"k": k, "name": _SECRETS[k][0], "text": _SECRETS[k][1]}


def _evaluate(con, u):
    """Estado completo de la cuenta. Registra insignias y secretos nuevos y avisa (salvo la primera vez, para no llenar la bandeja)."""
    uid = u["id"]
    first = not con.execute("SELECT 1 FROM badges WHERE user_id=? LIMIT 1", (uid,)).fetchone()
    sync_days(con, uid)
    new_secrets = _server_secrets(con, u)
    days = _days(con, uid)
    st = compute_streak(days, frozen=freezes(con, uid))
    found = {r[0]: r[1] for r in con.execute("SELECT key,ts FROM secrets_found WHERE user_id=?", (uid,)) if r[0] in _SECRETS}
    nums = dict(_numbers(con, uid), best=st["best"], days=len(days), secrets=len(found))
    have = {r[0]: r[1] for r in con.execute("SELECT key,ts FROM badges WHERE user_id=?", (uid,))}
    if "secall" in have and nums["secrets"] < len(_SECRETS):  # se sumaron secretos: ya no los tiene todos
        con.execute("DELETE FROM badges WHERE user_id=? AND key='secall'", (uid,))
        del have["secall"]
    new_badges = []
    for k, name, _desc, field, goal in BADGES:
        if k not in have and nums[field] >= goal:
            have[k] = time.time()
            con.execute("INSERT OR IGNORE INTO badges(user_id,key,ts) VALUES(?,?,?)", (uid, k, have[k]))
            new_badges.append({"k": k, "name": name})
    if first and len(new_badges) > 1:
        notify(uid, "info", "Rachas e insignias", "Por lo que ya escuchaste tenés %d insignias." % len(new_badges), "#/racha", con=con)
    else:
        for b in new_badges:
            notify(uid, "info", "Insignia nueva: " + b["name"], "Miralas en tu racha.", "#/racha", con=con)
    con.commit()
    return st, days, nums, have, found, new_badges, new_secrets


def _unlocked(table, key, nums, have):
    _n, field, goal = table[key]
    # una vez ganada la insignia equivalente, la recompensa no se pierde aunque bajen los numeros (historial borrado)
    return not field or nums[field] >= goal or any(f == field and g >= goal and k in have for k, _a, _b, f, g in BADGES)


def _look(u, nums=None, have=None):
    p = _prof_load(u)
    lk = p.get("look") if isinstance(p.get("look"), dict) else {}
    return {"frame": lk.get("frame", "") if lk.get("frame", "") in FRAMES else "",
            "title": lk.get("title", "") if lk.get("title", "") in TITLES else "",
            "bg": lk.get("bg", "") if lk.get("bg", "") in BGS else "",
            "showcase": [k for k in (lk.get("showcase") or []) if isinstance(k, str)][:3],
            "share": bool(lk.get("share"))}


def _heat(con, uid, days, weeks=17):
    today = _today()
    start = today - timedelta(days=today.weekday() + 7 * (weeks - 1))
    n = {r[0]: r[1] for r in con.execute("SELECT date(ts,'unixepoch','localtime') d, COUNT(*) FROM plays WHERE user_id=? AND ts>=? GROUP BY d",
                                          (uid, time.mktime(start.timetuple())))}
    have = set(days)
    out = []
    for i in range((today - start).days + 1):
        d = start + timedelta(days=i)
        out.append({"d": d.isoformat(), "n": n.get(d.isoformat(), 0), "on": d in have})
    return out


def _listening(con, uid, days):
    art = con.execute("SELECT r.id, r.name, COUNT(*) n FROM plays p JOIN tracks t ON t.rel=p.rel JOIN albums a ON a.id=t.album_id "
                      "JOIN artists r ON r.id=a.artist_id WHERE p.user_id=? GROUP BY r.id ORDER BY n DESC LIMIT 3", (uid,)).fetchall()
    return {"top_artists": [{"id": r[0], "name": r[1], "n": r[2]} for r in art], "heat": _heat(con, uid, days)}


def _public(u, st, nums, have, found):
    lk = _look(u)
    names = {k: (n, d) for k, n, d, _f, _g in BADGES}
    show = [k for k in lk["showcase"] if k in have] or [k for k, *_ in BADGES if k in have][-3:]
    return {"streak": st, "look": lk, "title": TITLES[lk["title"]][0] if lk["title"] else "",
            "showcase": [{"k": k, "name": names[k][0], "desc": names[k][1]} for k in show],
            "badges_n": len([k for k in have if k in names]), "badges_total": len(BADGES),
            "secrets_n": len(found), "secrets_total": len(_SECRETS),
            "numbers": {"days": nums["days"], "plays": nums["plays"], "hours": round(nums["hours"], 1), "artists": nums["artists"]}}




def _need(t):
    _n, field, goal = t
    if not field:
        return ""
    if field == "secrets" and goal >= _ALL:
        return "Todos los secretos"
    one, many = {"best": ("Racha de %d día", "Racha de %d días"), "plays": ("%d reproducción", "%d reproducciones"),
                 "hours": ("%d hora escuchada", "%d horas escuchadas"), "night": ("%d tema de madrugada", "%d temas de madrugada"),
                 "artists": ("%d artista distinto", "%d artistas distintos"), "dons": ("%d donación aprobada", "%d donaciones aprobadas"),
                 "secrets": ("%d secreto", "%d secretos"), "days": ("%d día con música", "%d días con música"),
                 "likes": ("%d me gusta", "%d me gusta")}[field]
    return (one if goal == 1 else many) % goal






