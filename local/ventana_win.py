"""Ventana y bandeja en Windows: pywebview (WebView2) + pystray."""
import os
import threading
from pathlib import Path

from . import config, plugins

HERE = Path(__file__).resolve().parent

def run(url, servidor, single, hidden=False):
    """Devuelve False si faltan las librerías (se usa el navegador)."""
    try:
        import pystray
        import webview
        from PIL import Image
    except ImportError as e:
        print(f"Sin ventana propia ({e}). Corré instalar-windows.bat.")
        return False
    # que la bandeja y la API puedan darle play sin un clic en la ventana
    os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
    win = webview.create_window("FLACo! Local", url, width=1280, height=800, hidden=hidden,
                                background_color="#131018")
    state = {"visible": not hidden, "quit": False}
    api = servidor.API

    def show():
        state["visible"] = True
        win.show()
        win.restore()

    def hide():
        dvd_stop()
        state["visible"] = False
        win.hide()

    def toggle():
        hide() if state["visible"] else show()

    def quit_app():
        state["quit"] = True
        if movie["screen"]:
            movie["screen"].player.stop()
        tray.stop()
        win.destroy()

    plugins.quit_app = quit_app

    def closing():
        if not state["quit"] and config.load()["close_to_tray"]:
            threading.Thread(target=hide, daemon=True).start()
            return False
        state["quit"] = True
        if movie["screen"]:
            movie["screen"].close()      # frena en otro hilo: acá stop() puede trabar a libVLC
        tray.stop()
    win.events.closing += closing

    def control(op):
        def go():
            try:
                api.run(op, {})
            except Exception as e:
                print("bandeja:", e)
        threading.Thread(target=go, daemon=True).start()

    item = pystray.MenuItem
    tray = pystray.Icon("flaco-local", Image.open(HERE / "icon.png"), "FLACo! Local", pystray.Menu(
        item("Mostrar u ocultar", lambda: toggle(), default=True),
        item("Reproducir / pausar", lambda: control("toggle")),
        item("Anterior", lambda: control("prev")),
        item("Siguiente", lambda: control("next")),
        pystray.Menu.SEPARATOR,
        item("Salir", lambda: quit_app())))

    def window_action(action):
        {"show": show, "hide": hide, "toggle": toggle}[action]()
        return state["visible"]

    api.window, api.visible = window_action, lambda: state["visible"]
    movie = {"screen": None}

    def dvd_play(device):
        try:
            if not movie["screen"]:
                from System import Action
                from . import dvdwin
                out = []

                def build():          # los controles se crean en el hilo de la ventana
                    try:
                        out.append(dvdwin.Screen(win.native))
                    except Exception as e:
                        out.append(e)
                win.native.Invoke(Action(build))
                if isinstance(out[0], Exception):
                    raise out[0]
                movie["screen"] = out[0]
        except Exception as e:
            return f"No pude usar el DVD: instalá VLC de 64 bits y volvé a correr el instalador ({e})"
        show()
        return movie["screen"].open(device)

    api.dvd = dvd_play

    def dvd_stop():                      # al esconder o salir, que no siga sonando
        screen = movie["screen"]
        if screen and screen.active:
            screen.later(screen.close)
    single.listen(lambda msg: show())
    tray.run_detached()
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(config.DATA_DIR / "webview"))
    return True
