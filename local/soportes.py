"""Personalización de los soportes 3D: se guarda aparte, en la carpeta de datos."""
import json
import re

from flask import abort, jsonify, request, send_file

from . import config


def register(app):
    def folder(aid, sid):
        return config.DATA_DIR / "soportes" / f"{aid}-{re.sub(r'[^A-Za-z0-9_-]', '_', sid)[:80]}"

    @app.route("/_local/api/extra/sop/<int:aid>/<sid>", methods=["GET", "POST"])
    def sop(aid, sid):
        d = folder(aid, sid)
        if request.method == "POST":
            d.mkdir(parents=True, exist_ok=True)
            (d / "cfg.json").write_text(json.dumps(request.get_json(silent=True) or {}), "utf-8")
            return jsonify({"ok": True})
        try:
            cfg = json.loads((d / "cfg.json").read_text("utf-8"))
        except (OSError, ValueError):
            cfg = {}
        return jsonify({"cfg": cfg, "foto": (d / "foto").is_file(), "fuente": (d / "fuente").is_file()})

    @app.route("/_local/api/extra/sop/<int:aid>/<sid>/<any(foto,fuente):que>", methods=["GET", "POST"])
    def sop_file(aid, sid, que):
        d = folder(aid, sid)
        if request.method == "POST":
            data = request.get_data()
            if not data or len(data) > 12 << 20:
                return jsonify({"error": "Archivo demasiado grande"}), 400
            d.mkdir(parents=True, exist_ok=True)
            (d / que).write_bytes(data)
            return jsonify({"ok": True})
        if not (d / que).is_file():
            abort(404)
        return send_file(d / que, mimetype="image/jpeg" if que == "foto" else "font/ttf", max_age=0)
