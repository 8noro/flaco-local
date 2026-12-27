"""Instancia Flask y configuracion basica."""
from __future__ import annotations

import html

from flask import Flask, jsonify

from .config import DONATE_MAX_MB, UG, UG_FILE_MAX_MB


# ----------------------------------------------------------------------------
# Flask
# ----------------------------------------------------------------------------
app = Flask(__name__)
app.json.ensure_ascii = False
app.json.sort_keys = False
app.config["MAX_CONTENT_LENGTH"] = (max(DONATE_MAX_MB, UG_FILE_MAX_MB if UG else 0) + 4) << 20  # solo las donaciones (en _FLACo!: los aportes) suben archivos
esc = html.escape


@app.errorhandler(413)
def _too_big(_e):
    from flask import request  # import local: solo para elegir el mensaje
    if request.path.startswith("/api/admin/update"):
        return jsonify({"error": "El paquete supera el maximo de 120 MB"}), 413
    return jsonify({"error": "El archivo supera el maximo de %d MB" % DONATE_MAX_MB}), 413
