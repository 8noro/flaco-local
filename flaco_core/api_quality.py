"""Speedtest y planes de calidad (/api/st/*, /api/plan, /api/prepare)."""
from __future__ import annotations

import math
import os
import secrets
import time

from flask import Response, abort, jsonify, request

from .config import log
from .queries import get_track, track_json
from .quality import LADDER_BY_ID, PSEUDO_TRACK, generic_mp3_plan, make_plan, summarize_speed
from .transcode import _JL, _JOBS, ensure_rendition, rendition_path, resolve_quality
from .flask_app import app
from .web import _nostore


# ---- Calidad / speedtest -----------------------------------------------------
_BLOCK = os.urandom(1 << 20)  # incompresible: ni Cloudflare ni nadie lo achica


@app.get("/api/st/ping")
def st_ping():
    return _nostore(Response(b"", 204))


@app.get("/api/st/down")
def st_down():
    try:
        n = int(request.args.get("n", 1 << 20))
    except ValueError:
        n = 1 << 20
    n = max(1024, min(n, 16 << 20))
    off = secrets.randbelow(len(_BLOCK) // 2)

    def gen():
        sent = 0
        while sent < n:
            c = min(64 * 1024, n - sent)
            a = (off + sent) % (len(_BLOCK) - c)
            yield _BLOCK[a:a + c]
            sent += c

    r = Response(gen(), mimetype="application/octet-stream", headers={"Content-Length": str(n), "X-Accel-Buffering": "no"})
    return _nostore(r)


@app.post("/api/st/report")
def st_report():
    d = request.get_json(silent=True) or {}
    try:
        s = summarize_speed(d.get("rtts") or [], d.get("windows") or [])
    except ValueError:
        return jsonify({"error": "muestras insuficientes"}), 400
    rec, _ = generic_mp3_plan(s)
    s["old_rec"] = rec
    s["old_rec_label"] = LADDER_BY_ID[rec]["label"]
    log.info("Speedtest: sostenido %s kbps, pico %s kbps, rtt %s ms, %s", s["sustained_kbps"], s["peak_kbps"], s["rtt_ms"], s["grade"])
    return _nostore(jsonify(s))


def _fq(name, default):
    try:
        v = float(request.args.get(name, ""))
        return v if math.isfinite(v) and v >= 0 else default
    except ValueError:
        return default


@app.get("/api/plan")
def api_plan():
    try:
        tid = int(request.args.get("track", 0))
    except ValueError:
        tid = 0
    tr = PSEUDO_TRACK if tid == 0 else get_track(tid)
    if tr is None:
        abort(404)
    caps = set((request.args.get("c") or "mp3,aac,opus,flac,ogg,wav").split(","))
    plan = make_plan(tr, _fq("s", 1500), _fq("p", 3000), _fq("cv", 0.5), caps)
    if tid:
        plan["source"] = track_json(tr)
    return _nostore(jsonify(plan))


@app.post("/api/prepare")
def api_prepare():
    d = request.get_json(silent=True) or {}
    tr = get_track(int(d.get("track", 0) or 0))
    if not tr:
        abort(404)
    qid = str(d.get("q") or "source")
    q, native = resolve_quality(tr, qid)
    if q is None:
        return jsonify({"ready": True})
    ensure_rendition(tr, q, wait=False)
    return jsonify({"ready": rendition_path(tr, q).exists()})


@app.get("/api/tx-status")
def api_tx_status():
    """Estado del transcodeo de una pista+calidad, para avisarle al usuario que el servidor esta trabajando."""
    try:
        tid = int(request.args.get("track", 0))
    except ValueError:
        tid = 0
    tr = get_track(tid)
    if not tr:
        abort(404)
    q, _native = resolve_quality(tr, str(request.args.get("q") or "source"))
    if q is None or rendition_path(tr, q).exists():
        return _nostore(jsonify({"state": "ready"}))
    out = rendition_path(tr, q)
    now = time.time()
    with _JL:
        job = _JOBS.get(out)
        if job is None:
            return _nostore(jsonify({"state": "none"}))
        queued = job.run is None
        pos = 1 + sum(1 for j in _JOBS.values() if j is not job and j.run is None and j.t0 < job.t0)
        running = sum(1 for j in _JOBS.values() if j.run is not None)
        el = now - job.t0
    return _nostore(jsonify({"state": "queued" if queued else "working", "elapsed": round(el), "pos": pos, "running": running}))
