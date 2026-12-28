#!/usr/bin/env python3
"""Cambia la versión de FLACo! Local de forma fácil y sin desincronizar archivos.

Toca los dos lugares que el actualizador exige iguales: version.json y local/__init__.py.
La versión pública también actualiza el badge del README.

Uso:
  python3 versionar.py                  Muestra la versión actual
  python3 versionar.py 3.71             Sube la versión de desarrollo (uso normal)
  python3 versionar.py publica 2.0      Cambia la versión pública (y el badge del README)
  python3 versionar.py ambas 2.0 3.71   Cambia las dos
"""
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
JSON = ROOT / "version.json"
INIT = ROOT / "local" / "__init__.py"
README = ROOT / "README.md"
RE_NUM = r"\d+(?:\.\d+)*"
README_BADGE = re.compile(rf"(badge/Version-){RE_NUM}(-.*?alt=\"Version ){RE_NUM}(\")")


def leer():
    d = json.loads(JSON.read_text("utf-8"))
    return {"version": str(d.get("version", "")), "dev_version": str(d.get("dev_version", "")), "updated": str(d.get("updated", ""))}


def _reemplazar_version(texto, nombre, valor):
    patron = re.compile(rf'(?m)^({nombre} = ")[^"]*(")')
    nuevo, n = patron.subn(rf"\g<1>{valor}\g<2>", texto, count=1)
    if n != 1:
        raise ValueError(f"no encontré la línea {nombre} = \"...\" en local/__init__.py")
    return nuevo


def cambiar(publica=None, dev=None):
    if publica is not None and not re.fullmatch(RE_NUM, publica):
        raise ValueError(f"versión pública inválida: {publica!r} (ejemplo: 2.0)")
    if dev is not None and not re.fullmatch(RE_NUM, dev):
        raise ValueError(f"versión de desarrollo inválida: {dev!r} (ejemplo: 3.71)")
    actual = leer()
    if publica == actual["version"]:
        raise ValueError(f"la versión pública ya es {publica}")
    if dev == actual["dev_version"]:
        raise ValueError(f"la versión de desarrollo ya es {dev}")

    init = INIT.read_text("utf-8")
    if publica is not None:
        init = _reemplazar_version(init, "VERSION", publica)
    if dev is not None:
        init = _reemplazar_version(init, "DEV_VERSION", dev)

    datos = json.loads(JSON.read_text("utf-8"))
    if publica is not None:
        datos["version"] = publica
    if dev is not None:
        datos["dev_version"] = dev
    datos["updated"] = datetime.date.today().isoformat()

    # Primero se valida todo y recién después se escribe.
    INIT.write_text(init, "utf-8")
    JSON.write_text(json.dumps(datos, indent=2) + "\n", "utf-8")
    if publica is not None and README.is_file():
        texto = README.read_text("utf-8")
        nuevo, n = README_BADGE.subn(rf"\g<1>{publica}\g<2>{publica}\g<3>", texto)
        if n:
            README.write_text(nuevo, "utf-8")


def mostrar():
    v = leer()
    print(f"Versión pública:       {v['version']}")
    print(f"Versión de desarrollo: {v['dev_version']}")
    print(f"Actualizado:           {v['updated']}")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        if not args or args[0] in ("-h", "--help", "ayuda"):
            if args:
                print(__doc__.strip())
            else:
                mostrar()
        elif re.fullmatch(RE_NUM, args[0]):               # atajo: versionar.py 3.71
            if len(args) != 1:
                raise ValueError("usá: versionar.py 3.71")
            cambiar(dev=args[0])
            mostrar()
        elif args[0] in ("dev", "desarrollo"):
            if len(args) != 2:
                raise ValueError("usá: versionar.py dev 3.71")
            cambiar(dev=args[1])
            mostrar()
        elif args[0] in ("publica", "pública"):
            if len(args) != 2:
                raise ValueError("usá: versionar.py publica 2.0")
            cambiar(publica=args[1])
            mostrar()
        elif args[0] == "ambas":
            if len(args) != 3:
                raise ValueError("usá: versionar.py ambas 2.0 3.71")
            cambiar(publica=args[1], dev=args[2])
            mostrar()
        else:
            raise ValueError(f"orden desconocida: {args[0]!r}. Usá -h para ver la ayuda")
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
