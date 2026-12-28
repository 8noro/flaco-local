"""Temas: paquetes "type": "theme". Solo hay uno activo.
Se cambia sin recargar, salvo que el tema que entra o sale traiga ui.js."""
import json
import re

from . import plugins

HEX = re.compile(r"#[0-9a-fA-F]{6}")
KEYS = ("bg", "s1", "s2", "s3", "tx", "mu", "acc", "like")
_file = None                    # dónde se guarda el elegido
_native = None                  # parte nativa del tema activo


def colors(meta):
    """Solo #rrggbb y claves conocidas: esto termina dentro de un CSS."""
    source = meta.get("colors") if isinstance(meta, dict) else None
    return {k: v for k, v in (source or {}).items() if k in KEYS and isinstance(v, str) and HEX.fullmatch(v)} \
        if isinstance(source, dict) else {}


def base(meta):
    """"auto" deja el tema claro u oscuro que la persona eligió en Ajustes."""
    return meta.get("base") if meta.get("base") in ("light", "auto") else "dark"


def _rgb(value):
    return ",".join(str(int(value[i:i + 2], 16)) for i in (1, 3, 5))


def _ink(value):
    """Blanco o casi negro, el que más contraste tenga sobre ese color."""
    r, g, b = (((c / 255 + .055) / 1.055) ** 2.4 for c in (int(value[i:i + 2], 16) for i in (1, 3, 5)))
    return "#ffffff" if .2126 * r + .7152 * g + .0722 * b < .18 else "#14101c"


def css(values):
    out = []
    for key, value in values.items():
        if key in ("acc", "like"):
            continue
        out.append(f"--{key}:{value}")
    if "tx" in values:
        out.append(f"--fg:{_rgb(values['tx'])}")
    if "like" in values:
        out.append(f"--like:{values['like']}")
    if "acc" in values:        # la app pone el acento de la portada en línea: hace falta !important
        out.append(f"--acc:{_rgb(values['acc'])}!important;--pacc:{_rgb(values['acc'])}!important")
    sheet = ":root,:root body{" + ";".join(out) + "}\n" if out else ""
    if "acc" in values:        # el texto de los botones principales tiene que leerse sobre el acento
        sheet += f":root body .btn.pri{{color:{_ink(values['acc'])}}}\n"
    return sheet


def themes():
    return {i: p for i, p in list(plugins.LOADED.items()) if p["type"] == "theme"}


def active():
    try:
        ident = json.loads(_file.read_text("utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        return None
    return ident if ident in themes() else None


def stop():
    global _native
    if _native:
        _native.stop()
        _native = None


def start():
    """Arranca la parte nativa del tema activo (solo corre mientras está puesto)."""
    global _native
    stop()
    ident = active()
    if not ident:
        return
    theme = themes()[ident]
    if theme["native_name"]:
        try:
            _native = plugins.start_native(ident, theme)
            if plugins._started:
                _native.send({"type": "event", "event": "start"})
        except (OSError, ValueError) as e:
            print(f"tema {ident}: no arrancó la parte nativa: {e}")


def native(ident=None):
    return _native if _native and (ident is None or _native.ident == ident) else None


def select(ident):
    if ident is not None and ident not in themes():
        raise ValueError("ese tema no está instalado")
    _file.parent.mkdir(parents=True, exist_ok=True)
    _file.write_text(json.dumps({"id": ident}), "utf-8")
    start()


def state():
    ident = active()
    if not ident:
        return {"active": None}
    theme = themes()[ident]
    sheet = theme["folder"] / "theme.css"
    mark = f"{plugins._marca(theme['folder'] / 'plugin.json')}-{plugins._marca(sheet)}"
    script = theme["folder"] / "ui.js"
    js = f"{ident}:{plugins._marca(script)}" if script.is_file() else ""     # si cambia, hay que recargar la página
    return {"active": ident, "base": theme["base"], "v": mark, "css": sheet.is_file(), "js": js,
            "live": bool(theme["native_name"]), "rev": _native.rev if _native else 0}


def tags():
    """Las hojas del tema al final de la página, así le ganan a las de la app sin parpadeo."""
    s = state()
    if not s["active"]:
        return ""
    base_url = f"/_themes/{s['active']}"
    out = f'<link rel="stylesheet" data-tema="colores" href="{base_url}/colores.css?v={s["v"]}">'
    if s["css"]:
        out += f'<link rel="stylesheet" data-tema="hoja" href="{base_url}/files/theme.css?v={s["v"]}">'
    if s["js"]:
        out += f'<script data-tema-js="{s["js"]}" src="{base_url}/files/ui.js?v={s["js"].rsplit(":", 1)[1]}"></script>'
    return out


def register(app, data_root):
    global _file
    _file = data_root / ".tema.json"
    from flask import Response, abort, jsonify, request, send_from_directory

    @app.get("/_themes")
    def theme_state():
        return jsonify(state())

    @app.post("/_themes")
    def theme_select():
        d = request.get_json(silent=True)          # exigir JSON: otra página no puede mandarlo sin permiso
        if not isinstance(d, dict) or not (d.get("id") is None or isinstance(d["id"], str)):
            return jsonify({"error": "Pedido inválido"}), 400
        try:
            select(d.get("id"))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(state())

    @app.get("/_themes/<ident>/colores.css")
    def theme_colors(ident):
        theme = themes().get(ident)
        if not theme:
            abort(404)
        values = dict(theme["colors"])
        live = native(ident)
        if live:
            values.update(colors({"colors": live.vars}))
        return Response(css(values), mimetype="text/css", headers={"Cache-Control": "no-store"})

    @app.get("/_themes/<ident>/files/<path:name>")
    def theme_asset(ident, name):
        theme = themes().get(ident)
        allowed = (".css", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".woff", ".woff2", ".ttf", ".otf")
        script = name == "ui.js" and ident == active()      # el código, solo el del tema puesto
        if not theme or not (script or name.lower().endswith(allowed)):
            abort(404)
        r = send_from_directory(theme["folder"], name, max_age=0)
        if name.lower().endswith(".svg"):
            r.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        return r
