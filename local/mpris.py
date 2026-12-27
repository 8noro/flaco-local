"""MPRIS: teclas multimedia y el control de reproducción de Plasma/GNOME."""
import threading
import urllib.parse

from gi.repository import Gio, GLib

from . import eventos

XML = """<node>
<interface name="org.mpris.MediaPlayer2">
<method name="Raise"/><method name="Quit"/>
<property name="CanQuit" type="b" access="read"/><property name="CanRaise" type="b" access="read"/>
<property name="HasTrackList" type="b" access="read"/><property name="Identity" type="s" access="read"/>
<property name="DesktopEntry" type="s" access="read"/>
<property name="SupportedUriSchemes" type="as" access="read"/><property name="SupportedMimeTypes" type="as" access="read"/>
</interface>
<interface name="org.mpris.MediaPlayer2.Player">
<method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/><method name="Stop"/><method name="Play"/>
<method name="Seek"><arg type="x" direction="in"/></method>
<method name="SetPosition"><arg type="o" direction="in"/><arg type="x" direction="in"/></method>
<property name="PlaybackStatus" type="s" access="read"/><property name="Metadata" type="a{sv}" access="read"/>
<property name="Position" type="x" access="read"/><property name="Rate" type="d" access="read"/>
<property name="MinimumRate" type="d" access="read"/><property name="MaximumRate" type="d" access="read"/>
<property name="CanGoNext" type="b" access="read"/><property name="CanGoPrevious" type="b" access="read"/>
<property name="CanPlay" type="b" access="read"/><property name="CanPause" type="b" access="read"/>
<property name="CanSeek" type="b" access="read"/><property name="CanControl" type="b" access="read"/>
</interface></node>"""
NAME, PATH = "org.mpris.MediaPlayer2.flaco_local", "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"


def start(api, quit_app):
    st, conn = {}, []

    def values(iface):
        if iface != PLAYER:
            v = {k: ("b", k in ("CanQuit", "CanRaise")) for k in ("CanQuit", "CanRaise", "HasTrackList")}
            v.update(Identity=("s", "FLACo! Local"), DesktopEntry=("s", "flaco-local"),
                     SupportedUriSchemes=("as", []), SupportedMimeTypes=("as", []))
        else:
            meta = {}
            if st.get("id"):
                meta = {"mpris:trackid": GLib.Variant("o", f"/flaco/t{abs(st['id'])}"),
                        "mpris:length": GLib.Variant("x", int(st.get("dur", 0) * 1e6)),
                        "xesam:title": GLib.Variant("s", st.get("title", "")),
                        "xesam:artist": GLib.Variant("as", [st.get("artist", "")]),
                        "xesam:album": GLib.Variant("s", st.get("album", "")),
                        # la tapa de la API pide token: el widget/barra de tareas no manda cabeceras
                        "mpris:artUrl": GLib.Variant("s", f"{st.get('cover', '')}?token={urllib.parse.quote(api.token, safe='')}"
                                                     if st.get("cover") else "")}
            v = {k: ("b", True) for k in ("CanGoNext", "CanGoPrevious", "CanPlay", "CanPause", "CanSeek", "CanControl")}
            v.update(PlaybackStatus=("s", "Playing" if st.get("playing") else "Paused" if st.get("id") else "Stopped"),
                     Metadata=("a{sv}", meta), Position=("x", int(st.get("pos", 0) * 1e6)),
                     Rate=("d", 1.0), MinimumRate=("d", 1.0), MaximumRate=("d", 1.0))
        return {k: GLib.Variant(*x) for k, x in v.items()}

    def command(op, args=None):
        def run():
            try:
                api.run(op, args or {})
            except Exception as e:
                print(f"mpris: {e}")
        threading.Thread(target=run, daemon=True).start()

    def call(c, sender, path, iface, method, params, inv):
        ops = {"Next": "next", "Previous": "prev", "Pause": "pause", "Stop": "pause", "Play": "play", "PlayPause": "toggle"}
        if method in ops:
            command(ops[method])
        elif method == "Seek":
            command("seek", {"delta": params[0] / 1e6})
        elif method == "SetPosition":
            command("seek", {"position": params[1] / 1e6})
        elif method == "Raise":
            api.window("show") if api.window else None
        elif method == "Quit":
            quit_app()
        # Raise espera al hilo de la ventana (este): se contesta igual
        inv.return_value(None)

    def raise_safe(*a):
        if a[4] == "Raise":
            threading.Thread(target=lambda: api.window("show"), daemon=True).start()
            a[6].return_value(None)
        else:
            call(*a)

    def acquired(c, name):
        conn.append(c)
        for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
            c.register_object(PATH, i, raise_safe, lambda c, s, p, iface, key: values(iface)[key], None)

    def changed(state):
        st.clear()
        st.update(state)
        if conn:
            v = values(PLAYER)
            v.pop("Position")
            conn[0].emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                GLib.Variant("(sa{sv}as)", (PLAYER, v, [])))

    def update(events, state):
        if events:
            GLib.idle_add(lambda s=dict(state): changed(s))     # idle_add: changed devuelve None, corre una vez
        else:
            st.update(state)

    eventos.listeners.append(update)
    Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, acquired, None, None)
