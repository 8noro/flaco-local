"""Doble clic en un .flacpl o .flacth: pregunta, instala y avisa a la app si está abierta."""
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

from . import config, nativo, plugins, single

WIN = sys.platform == "win32"


def ask(title, text, question=True):
    if WIN:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, title, 0x24 if question else 0x40) == 6
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    d = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION if question else Gtk.MessageType.INFO,
                          buttons=Gtk.ButtonsType.YES_NO if question else Gtk.ButtonsType.OK, text=title)
    d.format_secondary_text(text)
    yes = d.run() == Gtk.ResponseType.YES
    d.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    return yes


def run(path):
    try:
        path = Path(path).expanduser().resolve()
        ident = re.sub(r"\s*\(\d+\)$", "", path.stem).lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", ident):
            raise ValueError("el nombre del archivo solo puede tener a-z, 0-9, - y _")
        if path.stat().st_size > 20 << 20:
            raise ValueError("pesa más de 20 MB")
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read("plugin.json").decode("utf-8-sig"))
        if meta.get("api") != plugins.API_VERSION:
            raise ValueError("es para otra versión del sistema de plugins")
        if plugins.incompatible(meta):
            raise ValueError(plugins.incompatible(meta))
        name = meta.get("name", ident)
        theme = meta.get("type") == "theme"
        if meta.get("native"):
            with zipfile.ZipFile(path) as z:
                if nativo.binary(meta["native"]) not in z.namelist():
                    raise ValueError(f"no trae versión nativa para {nativo.PLATFORM}")
        with zipfile.ZipFile(path) as z:
            script = "ui.js" in z.namelist()
        warning = ("Es un tema: solo cambia cómo se ve." if theme and not meta.get("native") and not script else
                   "Trae código que corre dentro de FLACo!: puede hacer lo mismo que un plugin. "
                   "Instalalo solo si confiás en quien te lo pasó." if theme and not meta.get("native") else
                   "Trae un programa que corre en tu PC: puede leer y borrar tus archivos y usar internet. "
                   "Instalalo solo si confiás en quien te lo pasó.")
        if not ask(f"¿Querés instalar «{name}»?",
                   f"Versión {meta.get('version', '?')} · {meta.get('author') or 'autor sin indicar'}\n\n"
                   f"{meta.get('description', '')}\n\n" + warning):
            return
        user = config.DATA_DIR / "addons"
        user.mkdir(parents=True, exist_ok=True)
        if (user / ident).is_dir():
            raise ValueError("ya tenés una carpeta con ese nombre: sacala primero")
        ext = plugins.extension(meta)
        target = user / (ident + ext)
        if path != target:
            shutil.copyfile(path, target)
        plugins.drop_other(user, ident, ext)
        plugins.restore(user, ident)
        running = single.send(f"plugin:{ident}"[:60])
        ask("Tema instalado" if theme else "Plugin instalado", f"«{name}» quedó instalado. " +
            ("Activalo en Plugins y temas. " if theme else "") +
            ("Si no lo ves, cerrá FLACo! del todo y abrilo de nuevo." if running
             else "Va a estar la próxima vez que abras FLACo!."), question=False)
    except Exception as e:
        ask("No se pudo instalar", str(e), question=False)


def associate(script):
    """Hace que los .flacpl y .flacth se abran con FLACo!."""
    try:
        if WIN:
            import winreg
            exe = Path(sys.executable).with_name("pythonw.exe")
            for key, value in ((r".flacpl", "FLACoLocal.plugin"), (r".flacth", "FLACoLocal.plugin"),
                               (r"FLACoLocal.plugin\shell\open\command", f'"{exe}" -X utf8 "{script}" "%1"')):
                winreg.SetValue(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + key, winreg.REG_SZ, value)
            return
        import os
        import subprocess
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        files = {
            data / "mime/packages/flaco-plugin.xml":
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
                '<mime-type type="application/x-flaco-plugin"><comment>Plugin o tema de FLACo!</comment>\n'
                '<glob pattern="*.flacpl" weight="80"/><glob pattern="*.flacth" weight="80"/></mime-type></mime-info>\n',
            data / "applications/flaco-local-plugin.desktop":
                "[Desktop Entry]\nType=Application\nName=FLACo! Local (instalar plugin o tema)\nNoDisplay=true\n"
                f'Exec=/usr/bin/python3 "{script}" %f\nIcon={Path(script).parent / "local/icon.svg"}\n'
                "MimeType=application/x-flaco-plugin;\nTerminal=false\n"}
        changed = False
        for file, text in files.items():
            if not file.exists() or file.read_text("utf-8") != text:
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(text, "utf-8")
                changed = True
        if changed:
            for cmd in (["update-mime-database", str(data / "mime")],
                        ["update-desktop-database", str(data / "applications")],
                        ["xdg-mime", "default", "flaco-local-plugin.desktop", "application/x-flaco-plugin"],
                        ["kbuildsycoca6"]):
                if shutil.which(cmd[0]):
                    subprocess.run(cmd, capture_output=True, timeout=30)
    except Exception as e:
        print(f"No pude asociar los paquetes ({e})")
