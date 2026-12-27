"""Jams: sala compartida con cola y reproduccion sincronizada (estado en memoria)."""
from __future__ import annotations

import secrets
import threading
import time

from flask import jsonify

from .db import db
from .settings import is_admin, is_cust
from .flask_app import app
from .web import _nostore
from .accounts import _err, _json, current_user


# ----------------------------------------------------------------------------
# Jams: sala compartida con cola y reproduccion sincronizada (estado en memoria)
# ----------------------------------------------------------------------------
JAMS = {}
JL = threading.Lock()
JAM_ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _jam_pos(j):
    return j["pos"] + ((time.time() - j["ts"]) if j["playing"] else 0.0)


XF_MAX = 12      # segundos maximos de crossfade
XF_VOTE_S = 60   # plazo para que todos acepten una propuesta


def _xf_state(j):
    return j.setdefault("xf", {"sec": 0, "prop": None, "res": None, "n": 0})


def _active_ids(j, now):
    return [k for k, v in j["members"].items() if now - v["seen"] < 15]


def _xf_eval(j):
    """Crossfade del jam: se activa solo si TODOS los integrantes activos aceptan la propuesta (unanimidad) dentro del plazo.
    Se evalua cada vez que se arma la vista (los clientes sondean cada segundo), asi que vence solo y se recalcula si alguien se va."""
    xf = _xf_state(j)
    p = xf["prop"]
    if not p:
        return
    now = time.time()
    act = _active_ids(j, now)

    def close(ok, why, by=""):
        xf["n"] += 1
        xf["res"] = {"n": xf["n"], "ok": ok, "why": why, "by": by, "sec": p["sec"]}
        if ok:
            xf["sec"] = p["sec"]
        xf["prop"] = None
        j["v"] += 1

    for uid, vote in p["votes"].items():
        if vote is False:
            nm = (j["members"].get(uid) or {}).get("name") or p["names"].get(uid) or uid
            return close(False, "no", nm)
    if now > p["exp"]:
        return close(False, "timeout")
    if act and all(p["votes"].get(i) is True for i in act):
        return close(True, "ok")


def _jam_view(j):
    _xf_eval(j)
    now = time.time()
    xf = _xf_state(j)
    p = xf["prop"]
    prop = None
    if p:
        act = _active_ids(j, now)
        prop = {"by": p["by"], "by_name": p["names"].get(p["by"], ""), "sec": p["sec"], "exp": round(p["exp"], 2),
                "votes": {i: p["votes"].get(i) for i in act}, "names": {i: j["members"][i]["name"] for i in act}}
    mem = [{"id": k, "name": v["name"], "admin": bool(v.get("admin")), "cust": bool(v.get("cust"))} for k, v in j["members"].items() if now - v["seen"] < 15]
    return {"code": j["code"], "v": j["v"], "queue": j["queue"], "idx": j["idx"], "playing": j["playing"], "pos": round(_jam_pos(j), 2),
            "ctrl": j["ctrl"], "host": j["host"], "public": bool(j.get("public")), "members": mem, "now": now,
            "by": (list(j.get("by") or []) + [""] * len(j["queue"]))[:len(j["queue"])],
            "xf": {"sec": xf["sec"], "prop": prop, "res": xf["res"]}}


def _jam_touch(j, u):
    j["members"][u["id"]] = {"name": u["name"], "seen": time.time(), "admin": is_admin(u), "cust": is_cust(u)}
    j["last"] = time.time()


def _jam_gc():
    now = time.time()
    for c in [c for c, j in JAMS.items() if now - j["last"] > 6 * 3600]:
        JAMS.pop(c, None)


def _live_jam(row):
    """Codigo del jam al que se puede unir un amigo desde su pagina o la lista de amigos: solo si el jam sigue vivo, es publico y la persona esta activa en el (sondeo en los ultimos 15 s). users.jam puede quedar viejo."""
    code = row["jam"]
    if not code:
        return None
    with JL:
        j = JAMS.get(code)
        m = j and j["members"].get(row["id"])
        if j and j.get("public") and m and time.time() - m["seen"] < 15:
            return code
    return None


def _set_user_jam(uid, code):
    con = db()
    con.execute("UPDATE users SET jam=? WHERE id=?", (code, uid))
    con.commit()
    con.close()


@app.post("/api/jam")
def api_jam_new():
    u = current_user()
    with JL:
        _jam_gc()
        code = "".join(secrets.choice(JAM_ALPHA) for _ in range(6))
        while code in JAMS:
            code = "".join(secrets.choice(JAM_ALPHA) for _ in range(6))
        j = {"code": code, "v": 1, "queue": [], "idx": 0, "playing": False, "pos": 0.0, "ts": time.time(), "ctrl": "all",
             "host": u["id"], "members": {}, "last": time.time(), "public": bool(_json().get("public"))}
        _jam_touch(j, u)
        JAMS[code] = j
        view = _jam_view(j)
    _set_user_jam(u["id"], code)
    return jsonify(view)


@app.get("/api/jam/<code>")
def api_jam_get(code):
    u = current_user()
    with JL:
        j = JAMS.get(code.upper())
        if not j:
            return _err("Ese jam no existe o ya terminó", 404)
        if u["id"] not in j["members"] and len(j["members"]) >= 20:
            return _err("El jam está lleno", 403)
        new = u["id"] not in j["members"]
        _jam_touch(j, u)
        view = _jam_view(j)
    if new:
        _set_user_jam(u["id"], code.upper())
    return _nostore(jsonify(view))


@app.post("/api/jam/<code>/leave")
def api_jam_leave(code):
    u = current_user()
    with JL:
        j = JAMS.get(code.upper())
        if j:
            j["members"].pop(u["id"], None)
            if not j["members"]:
                JAMS.pop(code.upper(), None)
            elif j["host"] == u["id"]:
                j["host"] = next(iter(j["members"]))
                j["v"] += 1
    _set_user_jam(u["id"], None)
    return jsonify({"ok": True})


@app.post("/api/jam/<code>/ctrl")
def api_jam_ctrl(code):
    u, d = current_user(), _json()
    with JL:
        j = JAMS.get(code.upper())
        if not j:
            return _err("Ese jam no existe", 404)
        if j["host"] != u["id"]:
            return _err("Solo quien creó el jam puede cambiar esto", 403)
        if "ctrl" in d:
            j["ctrl"] = "host" if d.get("ctrl") == "host" else "all"
        if "public" in d:
            j["public"] = bool(d.get("public"))
        j["v"] += 1
        return jsonify(_jam_view(j))


@app.post("/api/jam/<code>/act")
def api_jam_act(code):
    u, d = current_user(), _json()
    t = str(d.get("type") or "")
    ids = [int(x) for x in (d.get("ids") or [])][:500]
    with JL:
        j = JAMS.get(code.upper())
        if not j:
            return _err("Ese jam no existe", 404)
        _jam_touch(j, u)
        if j["ctrl"] == "host" and u["id"] != j["host"] and t not in ("ended", "xf_propose", "xf_vote", "xf_off"):
            return _err("En este jam solo controla quien lo creó", 403)
        now, q, n = time.time(), j["queue"], len(j["queue"])
        by = j.setdefault("by", [])  # quien agrego cada tema (paralelo a la cola)
        by += [""] * (n - len(by))
        del by[n:]
        nm = u["name"] or u["id"]

        def advance():
            if j["idx"] + 1 < len(q):
                j.update(idx=j["idx"] + 1, pos=0.0, ts=now, playing=True)
            else:
                j.update(pos=0.0, ts=now, playing=False)

        if t == "set":
            j["queue"] = ids
            j["by"] = [nm] * len(ids)
            j.update(idx=max(0, min(int(d.get("start") or 0), max(0, len(ids) - 1))), pos=0.0, ts=now, playing=bool(ids))
        elif t == "play":
            j.update(pos=_jam_pos(j), ts=now, playing=bool(q))
        elif t == "pause":
            j.update(pos=_jam_pos(j), ts=now, playing=False)
        elif t == "seek":
            j.update(pos=max(0.0, float(d.get("pos") or 0)), ts=now)
        elif t == "idx":
            i = int(d.get("i") or 0)
            if 0 <= i < n:
                j.update(idx=i, pos=0.0, ts=now, playing=True)
        elif t == "next":
            advance()
        elif t == "prev":
            if _jam_pos(j) > 4 or j["idx"] == 0:
                j.update(pos=0.0, ts=now)
            else:
                j.update(idx=j["idx"] - 1, pos=0.0, ts=now, playing=True)
        elif t == "ended":
            if int(d.get("idx", -1)) == j["idx"]:
                advance()
            else:
                return jsonify(_jam_view(j))
        elif t == "xf_propose":
            # cualquiera propone; los demas aceptan o rechazan (ver _xf_eval). El crossfade del jam ignora el ajuste personal de cada uno.
            xf = _xf_state(j)
            sec = int(d.get("sec") or 0)
            if not 1 <= sec <= XF_MAX:
                return _err("El crossfade va de 1 a %d segundos" % XF_MAX)
            if xf["prop"]:
                return _err("Ya hay una propuesta abierta", 409)
            xf["prop"] = {"by": u["id"], "sec": sec, "exp": now + XF_VOTE_S, "votes": {u["id"]: True}, "names": {u["id"]: nm}}
        elif t == "xf_vote":
            xf = _xf_state(j)
            p = xf["prop"]
            if p and u["id"] in _active_ids(j, now):
                p["votes"][u["id"]] = bool(d.get("ok"))
                p["names"][u["id"]] = nm
        elif t == "xf_off":
            xf = _xf_state(j)
            xf["n"] += 1
            xf["res"] = {"n": xf["n"], "ok": True, "why": "off", "by": nm, "sec": 0}
            xf["sec"] = 0
            xf["prop"] = None
        elif t == "add":
            was_empty = not q
            q.extend(ids)
            by.extend([nm] * len(ids))
            if was_empty and ids:
                j.update(idx=0, pos=0.0, ts=now, playing=True)
        elif t == "next_add":
            at = j["idx"] + 1 if q else 0
            q[at:at] = ids
            by[at:at] = [nm] * len(ids)
            if len(q) == len(ids):
                j.update(idx=0, pos=0.0, ts=now, playing=True)
        elif t == "remove":
            i = int(d.get("i", -1))
            if 0 <= i < n and i != j["idx"]:
                del q[i]
                del by[i]
                if i < j["idx"]:
                    j["idx"] -= 1
        elif t == "move":
            f, to = int(d.get("from", -1)), int(d.get("to", -1))
            if 0 <= f < n and 0 <= to < n and f != to:
                x = q.pop(f)
                q.insert(to, x)
                by.insert(to, by.pop(f))
                if j["idx"] == f:
                    j["idx"] = to
                elif f < j["idx"] <= to:
                    j["idx"] -= 1
                elif to <= j["idx"] < f:
                    j["idx"] += 1
        elif t == "clear":
            j["by"] = [by[j["idx"]]] if q and j["idx"] < len(by) else []
            j["queue"] = [q[j["idx"]]] if q else []
            j["idx"] = 0
        else:
            return _err("Acción desconocida")
        j["v"] += 1
        return jsonify(_jam_view(j))
