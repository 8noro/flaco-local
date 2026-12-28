#!/usr/bin/env python3
"""FLACo! Local en tu PC: arranque y ventana."""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import actualizador

def register():
    """Para que la barra de tareas muestre el ícono: el escritorio lo saca de flaco-local.desktop.
    Si no está (se abrió sin instalar), se crea. No pisa uno que ya exista."""
    here = Path(__file__).resolve()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    desk = data / "applications" / "flaco-local.desktop"
    if desk.exists():
        return
    try:
        desk.parent.mkdir(parents=True, exist_ok=True)
        desk.write_text("[Desktop Entry]\nType=Application\nName=FLACo! Local\nComment=Tu música, en tu PC\n"
                        f'Exec=/usr/bin/python3 "{here}"\nIcon={here.parent / "local" / "icon.svg"}\n'
                        "Categories=AudioVideo;Audio;Player;\nStartupWMClass=flaco-local\nTerminal=false\n", "utf-8")
    except OSError as e:
        print(f"No pude crear el lanzador ({e})")
        return
    if shutil.which("kbuildsycoca6"):      # KDE: que lo vea sin cerrar sesión
        subprocess.Popen(["kbuildsycoca6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def gtk_window(url, hidden=False):
    """Ventana propia con WebKitGTK. Devuelve False si no se puede."""
    try:
        # el video del DVD (VLC) va en una ventana X11: en Wayland se usa XWayland
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            os.environ["GDK_BACKEND"] = "x11"
            try:
                import ctypes
                ctypes.CDLL("libX11.so.6").XInitThreads()
            except OSError:
                pass
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")        # con GTK4 instalado, si no se pide, carga el 4 y falla todo
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gdk, GLib, Gtk, WebKit2
    except (ImportError, ValueError) as e:
        print(f"Sin ventana propia ({e}). Corré ./install.sh para instalar lo que falta.")
        return False
    GLib.set_prgname("flaco-local")
    GLib.set_application_name("FLACo! Local")
    if not Gtk.init_check()[0]:
        print("No hay entorno gráfico.")
        return False
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    win = Gtk.Window(title="FLACo! Local")
    win.set_default_size(1280, 800)
    try:
        win.set_icon_from_file(str(Path(__file__).resolve().parent / "local" / "icon.svg"))
    except GLib.Error:
        win.set_icon_name("flaco-local")
    try:      # que la API y la bandeja puedan darle play sin un clic en la ventana
        view = WebKit2.WebView(website_policies=WebKit2.WebsitePolicies(autoplay=WebKit2.AutoplayPolicy.ALLOW))
    except (AttributeError, TypeError):
        view = WebKit2.WebView()
    s = view.get_settings()
    s.set_media_playback_requires_user_gesture(False)
    s.set_enable_smooth_scrolling(True)
    bg = Gdk.RGBA()
    bg.parse("#131018")
    view.set_background_color(bg)
    view.connect("context-menu", lambda *a: True)

    def policy(_v, decision, kind):
        # la ventana nunca navega fuera de la app
        if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            target = decision.get_navigation_action().get_request().get_uri()
            if not target.startswith(url.split("/?")[0] + "/"):
                decision.ignore()
                return True
        return False
    view.connect("decide-policy", policy)
    from local import plugins
    full = {"on": False}

    stack = Gtk.Stack()
    movie = {"screen": None, "on": False}

    def fullscreen(on=None):
        full["on"] = not full["on"] if on is None else on
        win.fullscreen() if full["on"] else win.unfullscreen()
        if movie["screen"]:
            movie["screen"].chrome(not (full["on"] and movie["on"]))

    def dvd_close():
        if not movie["on"]:
            return
        movie["on"] = False
        movie["screen"].stop()
        plugins.emit("dvd_close")
        fullscreen(False)
        stack.set_visible_child(view)
        view.grab_focus()

    def dvd_open(device):
        try:
            if not movie["screen"]:
                movie["screen"] = dvdmod.Screen(dvd_close, fullscreen)
                stack.add(movie["screen"].box)
                movie["screen"].box.show_all()
            screen = movie["screen"]
            err = screen.open(device)
        except (ImportError, ValueError) as e:
            err = f"No se pudo usar el DVD ({e}). Corré ./install.sh"
        if not err:
            movie["on"] = True
            screen.chrome(not full["on"])
            stack.set_visible_child(screen.box)
            screen.say("")
            plugins.emit("dvd_open", device=device)
        return err

    def dvd_key(ev):
        screen = movie["screen"]
        nav = screen.Video.NavigationCommand
        moves = {Gdk.KEY_Up: nav.UP, Gdk.KEY_Down: nav.DOWN, Gdk.KEY_Left: nav.LEFT, Gdk.KEY_Right: nav.RIGHT,
                 Gdk.KEY_Return: nav.ACTIVATE, Gdk.KEY_KP_Enter: nav.ACTIVATE, Gdk.KEY_m: nav.MENU3}
        if ev.keyval in moves:
            screen.command(moves[ev.keyval])
        elif ev.keyval == Gdk.KEY_space:
            screen.pause()
        elif ev.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_p):
            screen.chapter(-1)
        elif ev.keyval in (Gdk.KEY_Page_Down, Gdk.KEY_n):
            screen.chapter(1)
        elif ev.keyval == Gdk.KEY_f:
            fullscreen()
        elif ev.keyval == Gdk.KEY_Escape:
            fullscreen(False) if full["on"] else dvd_close()
        else:
            return False
        return True

    def key(_w, ev):
        if ev.keyval == Gdk.KEY_F11:
            fullscreen()
            return True
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_q, Gdk.KEY_w):
            win.close()
            return True
        return dvd_key(ev) if movie["on"] else False
    win.connect("key-press-event", key)

    def show():
        win.show_all()
        win.present()

    def toggle():
        win.hide() if win.get_visible() else show()

    tray = None

    def close(*_):
        dvd_close()                      # que no siga sonando en la bandeja
        if tray and config.load()["close_to_tray"]:
            win.hide()
            return True
        Gtk.main_quit()
        return False
    win.connect("delete-event", close)

    def settings():
        show()
        js = "location.hash='#/settings'"
        view.run_javascript(js, None, None, None)

    api = servidor.API

    def window_action(action):
        done = threading.Event()

        def run():
            {"show": show, "hide": win.hide, "toggle": toggle}[action]()
            done.set()
        GLib.idle_add(lambda: run() and False)
        done.wait(3)
        return win.get_visible()

    api.window, api.visible = window_action, win.get_visible

    def dvd_play(device):
        done, out = threading.Event(), [""]

        def run():
            try:
                out[0] = dvd_open(device)
                if not out[0]:
                    show()
            finally:
                done.set()
            return False
        GLib.idle_add(run)
        return out[0] if done.wait(15) else "El DVD tarda demasiado en abrir"

    api.dvd = dvd_play

    def pick(folder):
        """El selector de archivos, para agregar contenido extra. Se llama desde otro hilo."""
        done, out = threading.Event(), [None]

        def run():
            try:
                action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
                dialog = Gtk.FileChooserNative.new("Elegir carpeta" if folder else "Elegir archivos",
                                                   win, action, "_Elegir", "_Cancelar")
                dialog.set_modal(True)
                dialog.set_select_multiple(not folder)
                if dialog.run() == Gtk.ResponseType.ACCEPT:
                    out[0] = dialog.get_filenames()
                dialog.destroy()
            finally:
                done.set()
            return False
        GLib.idle_add(run)
        done.wait()
        return out[0]

    api.pick = pick
    plugins.quit_app = lambda: GLib.idle_add(Gtk.main_quit)
    try:
        from local import mpris
        mpris.start(api, plugins.quit_app)
    except Exception as e:
        print(f"Sin MPRIS ({e})")
    def message(msg):
        if msg.startswith("plugin:"):
            ident = msg[7:]
            if plugins.reload and plugins.reload(ident) != "app" and plugins.LOADED.get(ident, {}).get("web"):
                view.reload()
        show()
        return False
    single.listen(lambda msg: GLib.idle_add(message, msg))
    stack.add(view)
    win.add(stack)
    view.load_uri(url)
    try:
        tray = traymod.build(api, toggle, settings, Gtk.main_quit, win.get_visible)
    except Exception as e:
        print(f"Sin bandeja ({e})")
    view.show()
    stack.show()
    if not (hidden and tray and tray.hosted):
        show()
    signal_add = getattr(GLib, "unix_signal_add", None)
    if signal_add:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal_add(GLib.PRIORITY_DEFAULT, sig, lambda *a: Gtk.main_quit())
    Gtk.main()
    dvd_close()
    return True

def app_window(url):
    """Plan B: Chromium en modo aplicación, o el navegador de siempre."""
    for exe in ("chromium", "google-chrome-stable", "brave", "vivaldi-stable", "microsoft-edge-stable"):
        if shutil.which(exe):
            subprocess.Popen([exe, f"--app={url}"])
            break
    else:
        webbrowser.open(url)
    print(f"FLACo! Local andando en {url}\nCtrl+C para cerrarlo.")

def quiet_children():
    """pythonw no tiene consola: sin esto, cada ffmpeg o ffprobe abre una ventana negra."""
    init = subprocess.Popen.__init__

    def hidden(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        init(self, *args, **kwargs)
    subprocess.Popen.__init__ = hidden

def main():
    if sys.platform == "win32":
        if not sys.flags.utf8_mode:      # sin esto, los acentos se rompen
            sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))
        if sys.stdout is None:           # pythonw: sin consola, los avisos van a un archivo
            quiet_children()
            log = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "flaco-local"
            log.mkdir(parents=True, exist_ok=True)
            sys.stdout = sys.stderr = open(log / "flaco.log", "w", encoding="utf-8", buffering=1)
    if os.environ.pop("FLACO_RECARGA", None):
        import time
        time.sleep(2)                    # que la anterior termine de cerrarse
    estado = actualizador.boot()         # había una actualización lista (o una que no arrancó)
    if estado == "reabrir":
        actualizador.unlock()
        actualizador.relaunch()
        return
    if estado == "ocupada":              # otra copia está estrenando versión: no tocar nada
        from local import single as otra
        otra.send("show")
        return
    ap = argparse.ArgumentParser(description="FLACo! Local")
    ap.add_argument("carpetas", nargs="*", help="carpetas de música para agregar")
    ap.add_argument("--navegador", action="store_true", help="usar el navegador en vez de la ventana propia")
    ap.add_argument("--port", type=int, default=47800)
    ap.add_argument("--oculta", action="store_true", help="arrancar solo en la bandeja")
    ap.add_argument("--importar", metavar="CARPETA", help="copiar los datos de tu servidor (~/.flaco) la primera vez")
    args = ap.parse_args()
    try:
        import flask, mutagen  # noqa: F401
        global config, servidor, single, traymod, dvdmod
        from local import config, servidor, single, dvd as dvdmod
        if sys.platform != "win32":
            from local import tray as traymod
    except ImportError as e:
        sys.exit(f"Falta una dependencia: {e}. Corré el instalador")
    if args.importar:
        config.ensure_dirs()
        servidor.import_data(args.importar)
    from local import instalar_plugin
    paquetes = [c for c in args.carpetas if c.lower().endswith((".flacpl", ".flacth"))]
    args.carpetas = [c for c in args.carpetas if c not in paquetes]
    instalar_plugin.associate(Path(__file__).resolve())
    if paquetes:
        actualizador.unlock()           # el instalador de plugins puede quedar esperando: no trabar la app
        for p in paquetes:
            instalar_plugin.run(p)
        return
    if args.carpetas:
        cfg = config.load()
        new = [str(Path(c).expanduser().resolve()) for c in args.carpetas]
        cfg["folders"] = list(dict.fromkeys(cfg["folders"] + new))
        config.save(cfg)
    cfg = config.load()
    music = next((d for d in (Path.home() / "Music", Path.home() / "Música") if d.is_dir()), None)
    if not cfg["folders"] and music and not args.importar:
        cfg["folders"] = [str(music)]
        config.save(cfg)
    if sys.platform != "win32":
        register()
    if single.send("show"):
        print("FLACo! Local ya está abierto: le pedí que se muestre."
              + (" Para que tome las carpetas nuevas, reescaneá en Ajustes." if args.carpetas else ""))
        return
    if actualizador.begin() and sys.platform != "win32":
        signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))     # apagar la PC no es una caída
    srv, url = servidor.start(args.port)
    def window():
        if sys.platform == "win32":
            from local import ventana_win
            return ventana_win.run(url, servidor, single, args.oculta)
        return gtk_window(url, args.oculta)
    if args.navegador or not window():
        single.listen(lambda msg: app_window(url))
        app_window(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    servidor.API.stop()
    srv.shutdown()
    from local import plugins
    if plugins.RESTART:
        actualizador.abandon()
        actualizador.unlock()
        opciones = [a for a in sys.argv[1:] if a != "--oculta"]
        subprocess.Popen([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), *opciones],
                         env={**os.environ, "FLACO_RECARGA": "1"})

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        actualizador.abandon()
        raise
    except BaseException as e:
        if isinstance(e, SystemExit) and e.code in (None, 0):
            actualizador.abandon()
            raise
        # si la versión recién instalada no llega a arrancar, volver a la anterior en el momento
        if not actualizador.rollback():
            raise
        import traceback
        traceback.print_exc()
        actualizador.unlock()
        actualizador.relaunch()
    else:
        actualizador.abandon()
