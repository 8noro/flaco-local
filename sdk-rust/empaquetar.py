#!/usr/bin/env python3
"""Compila un ejemplo (o tu plugin) y arma el .flacpl (o .flacth si es un tema).

    python3 empaquetar.py ejemplo-escuchas
    python3 empaquetar.py ejemplo-escuchas --bin windows-x86_64=ruta/escuchas.exe

Sin --bin compila para esta máquina. Con --bin suma binarios ya compilados (por ejemplo los de CI).
Todo lo que haya en la carpeta, menos src/ y Cargo.toml, va al paquete (theme.css, icon.svg, main.py...).
"""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from local.nativo import PLATFORM, binary  # noqa: E402


def main(args):
    if not args:
        raise SystemExit(__doc__)
    folder = (ROOT / args[0]).resolve()
    meta = json.loads((folder / "plugin.json").read_text("utf-8-sig"))
    name = meta["native"]
    bins = {}
    rest = args[1:]
    while rest:
        if rest[0] != "--bin" or len(rest) < 2 or "=" not in rest[1]:
            raise SystemExit(__doc__)
        plat, path = rest[1].split("=", 1)
        bins[plat] = Path(path)
        rest = rest[2:]
    if PLATFORM not in bins:
        subprocess.run(["cargo", "build", "--release"], cwd=folder, check=True)
        out = json.loads(subprocess.run(["cargo", "metadata", "--format-version=1", "--no-deps"], cwd=folder,
                                        check=True, capture_output=True).stdout)["target_directory"]
        bins[PLATFORM] = Path(out) / "release" / Path(binary(name)).name
    meta["platforms"] = sorted(bins)
    meta["os"] = sorted({p.split("-")[0] for p in bins})
    ext = "flacth" if meta.get("type") == "theme" else "flacpl"
    package = ROOT / "dist" / f"{name}.{ext}"
    package.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("plugin.json", json.dumps(meta, ensure_ascii=False, indent=1))
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder)
            if f.is_file() and rel.parts[0] not in ("src", "target", "bin") and rel.name not in ("plugin.json", "Cargo.toml"):
                z.write(f, rel.as_posix())
        for plat, path in bins.items():
            z.write(path, binary(name, plat))
    print(f"{package}  ({', '.join(meta['platforms'])})")


if __name__ == "__main__":
    main(sys.argv[1:])
