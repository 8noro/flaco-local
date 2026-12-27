"""Fechas festivas, hora de referencia y aniversario."""
from __future__ import annotations

import json
import time

from flask import jsonify

from .config import log
from .settings import is_admin, set_setting, settings_all
from .flask_app import app
from .web import _nostore


# ---- fechas festivas, hora de referencia y aniversario (2.2) ---------------------------------
# Los temas festivos los calcula el cliente (hora de Argentina, con el reloj corregido contra /api/time).
# El servidor solo aporta: la hora de referencia, y el mensaje del aniversario (que el admin deja escrito
# de antemano y que NO se expone a nadie hasta el dia).
FOUNDED = (2026, 9, 19)  # FLACo! se creo el 2026-09-19: cada 19/9 es su aniversario
ANNIV_REMIND_DAYS = 14   # desde cuantos dias antes se le avisa al admin que falta el mensaje
try:
    from zoneinfo import ZoneInfo as _ZI
    FEST_TZ = _ZI("America/Argentina/Mendoza")
except Exception:  # noqa  (sin tzdata: Argentina no tiene horario de verano, es UTC-3 fijo)
    from datetime import timedelta as _td, timezone as _tz
    FEST_TZ = _tz(_td(hours=-3))


def fest_now():
    from datetime import datetime as _dt
    return _dt.now(FEST_TZ)


def _anniv_key(year):
    return "anniv_msg_%d" % int(year)


def anniv_msg(year):
    raw = settings_all().get(_anniv_key(year))
    if not raw:
        return None
    try:
        m = json.loads(raw)
        return m if isinstance(m, dict) and (m.get("text") or m.get("title")) else None
    except ValueError:
        return None


def anniv_state():
    """Proximo (o actual) aniversario: anio, cuantos anios cumple, dias que faltan y si hoy es el dia."""
    from datetime import date as _d
    t = fest_now().date()
    y = t.year if (t.month, t.day) <= (FOUNDED[1], FOUNDED[2]) else t.year + 1
    days = (_d(y, FOUNDED[1], FOUNDED[2]) - t).days
    return {"year": y, "years": y - FOUNDED[0], "days": days, "today": days == 0}


def fest_json(u):
    """Lo que /api/me le cuenta al cliente sobre festivos."""
    st = anniv_state()
    out = {"today": fest_now().strftime("%Y-%m-%d")}
    if st["today"]:
        m = anniv_msg(st["year"])
        out["anniv"] = {"year": st["year"], "years": st["years"],
                        "title": (m or {}).get("title", ""), "text": (m or {}).get("text", "")}
    if u and is_admin(u) and 0 <= st["days"] <= ANNIV_REMIND_DAYS and not anniv_msg(st["year"]):
        out["anniv_missing"] = {"year": st["year"], "years": st["years"], "days": st["days"]}
    return out


@app.get("/api/time")
def api_time():
    # hora de referencia del servidor (ms Unix). El cliente la usa para sincronizar su reloj
    return _nostore(jsonify({"t": int(time.time() * 1000), "ar": fest_now().strftime("%Y-%m-%d %H:%M:%S")}))


@app.get("/api/admin/fest")
def admin_fest():
    st = anniv_state()
    rows = []
    for k, v in sorted(settings_all().items()):
        if k.startswith("anniv_msg_"):
            try:
                m = json.loads(v)
            except ValueError:
                continue
            rows.append({"year": int(k[10:]), "title": m.get("title", ""), "text": m.get("text", ""), "by": m.get("by", ""), "ts": m.get("ts", 0)})
    return _nostore(jsonify({"anniv": st, "founded": "%04d-%02d-%02d" % FOUNDED, "now": fest_now().strftime("%Y-%m-%d %H:%M:%S"),
                             "msgs": rows, "next": anniv_msg(st["year"])}))


@app.post("/api/admin/fest/anniv")
def admin_fest_anniv():
    from .accounts import _err, _int, _json, current_user  # import diferido: accounts se carga despues
    d, me = _json(), current_user()
    y = _int(d.get("year"), 0)
    st = anniv_state()
    if not (FOUNDED[0] + 1 <= y <= st["year"] + 20):
        return _err("Año inválido")
    title = str(d.get("title") or "").strip()[:80]
    text = str(d.get("text") or "").strip()[:1200]
    if not title and not text:
        set_setting(_anniv_key(y), None)
        log.info("Aniversario %d: mensaje borrado por %s", y, me["name"])
        return jsonify({"ok": True, "cleared": True})
    set_setting(_anniv_key(y), json.dumps({"title": title, "text": text, "by": me["name"], "ts": int(time.time())}, ensure_ascii=False))
    log.info("Aniversario %d: mensaje guardado por %s", y, me["name"])
    return jsonify({"ok": True})
