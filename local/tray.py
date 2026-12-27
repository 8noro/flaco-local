"""Ícono en la bandeja, hablando StatusNotifierItem + dbusmenu directo por D-Bus (sin librerías extra)."""
import os
import threading
from pathlib import Path

from gi.repository import GdkPixbuf, Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
XML = """<node>
<interface name="org.kde.StatusNotifierItem">
 <property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
 <property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
 <property name="WindowId" type="i" access="read"/><property name="IconName" type="s" access="read"/>
 <property name="IconPixmap" type="a(iiay)" access="read"/><property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
 <property name="ItemIsMenu" type="b" access="read"/><property name="Menu" type="o" access="read"/>
 <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
 <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
 <signal name="NewToolTip"/><signal name="NewIcon"/>
</interface>
<interface name="com.canonical.dbusmenu">
 <property name="Version" type="u" access="read"/><property name="Status" type="s" access="read"/>
 <property name="TextDirection" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
 <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
  <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
 <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
 <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
 <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
 <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
 <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
 <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
 <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface>
</node>"""
ITEM, MENU = "/StatusNotifierItem", "/MenuBar"


def _pixmaps():
    """El ícono en ARGB, en los tamaños que piden los paneles."""
    out = []
    icon = str(Path(__file__).resolve().parent / "icon.png")   # PNG: no depende del lector de SVG
    for size in (22, 32, 48, 64):
        try:
            p = GdkPixbuf.Pixbuf.new_from_file_at_size(icon, size, size)
        except GLib.Error as e:
            print("bandeja: no pude dibujar el ícono:", e)
            break
        raw, w, h, row, n = p.get_pixels(), p.get_width(), p.get_height(), p.get_rowstride(), p.get_n_channels()
        argb = bytearray()
        for y in range(h):
            for x in range(w):
                i = y * row + x * n
                argb += bytes((raw[i + 3] if n == 4 else 255, raw[i], raw[i + 1], raw[i + 2]))
        out.append((w, h, bytes(argb)))
    return out


class Tray:
    def __init__(self, api, toggle, show_settings, quit_app, visible):
        self.api, self.toggle, self.visible = api, toggle, visible
        self.actions = {2: lambda: self.control("toggle"), 3: lambda: self.control("prev"), 4: lambda: self.control("next"),
                        6: toggle, 7: show_settings, 9: quit_app}
        self.state, self.revision, self.hosted = {}, 1, False
        self.pixmaps = _pixmaps()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        item, menu = Gio.DBusNodeInfo.new_for_xml(XML).interfaces
        self.bus.register_object(ITEM, item, self.on_call, self.on_get, None)
        self.bus.register_object(MENU, menu, self.on_call, self.on_get, None)
        self.name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                           GLib.Variant("(su)", (self.name, 4)), None, Gio.DBusCallFlags.NONE, 3000, None)
        try:          # ¿hay bandeja ya mismo? (para --oculta)
            self.hosted = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                             "NameHasOwner", GLib.Variant("(s)", (WATCHER,)), None,
                                             Gio.DBusCallFlags.NONE, 3000, None)[0]
        except GLib.Error:
            pass
        # si el panel arranca después que la app (o se reinicia), se registra de nuevo
        Gio.bus_watch_name_on_connection(self.bus, WATCHER, Gio.BusNameWatcherFlags.NONE, self.register, self.gone)
        threading.Thread(target=self.loop, daemon=True).start()

    def register(self, *_):
        self.hosted = True

        def done(bus, res):
            try:
                bus.call_finish(res)
            except GLib.Error as e:
                print("bandeja: el panel no aceptó el ícono:", e.message)
        self.bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (self.name,)), None, Gio.DBusCallFlags.NONE, 3000, None, done)

    def gone(self, *_):
        self.hosted = False
        print("bandeja: no hay panel con bandeja; la app sigue igual (abrirla de nuevo muestra la ventana)")

    # ---- menú ----
    def items(self):
        st = self.state
        now = f"{'▶' if st.get('playing') else '⏸'} {st.get('title')} — {st.get('artist')}" if st.get("id") else "Nada sonando"
        rows = [(1, now[:80], False), (2, "Pausar" if st.get("playing") else "Reproducir", True), (3, "Anterior", True),
                (4, "Siguiente", True), (5, None, True), (6, "Ocultar ventana" if self.visible() else "Mostrar FLACo!", True),
                (7, "Ajustes…", True), (8, None, True), (9, "Salir", True)]
        out = {}
        for i, label, enabled in rows:
            if label is None:
                out[i] = {"type": GLib.Variant("s", "separator")}
            else:                                  # en dbusmenu "_" marca el atajo: se duplica
                out[i] = {"label": GLib.Variant("s", label.replace("_", "__")), "enabled": GLib.Variant("b", enabled)}
        return out

    def control(self, op):
        def run():
            try:
                self.api.run(op, {})
            except Exception as e:
                print("bandeja:", e)
            self.refresh()
        threading.Thread(target=run, daemon=True).start()

    def click(self, ident, event):
        if event == "clicked" and ident in self.actions:
            GLib.idle_add(lambda: self.actions[ident]() and False)

    def on_call(self, _bus, _sender, path, _iface, method, params, call):
        args = params.unpack()
        reply = None
        if path == ITEM:
            if method in ("Activate", "SecondaryActivate"):
                GLib.idle_add(lambda: self.toggle() and False)
        elif method == "GetLayout":
            items = self.items()
            if args[0] == 0:
                kids = [GLib.Variant("(ia{sv}av)", (i, p, [])) for i, p in items.items()] if args[1] != 0 else []
                root = (0, {"children-display": GLib.Variant("s", "submenu")}, kids)
            else:
                root = (args[0], items.get(args[0], {}), [])
            reply = GLib.Variant("(u(ia{sv}av))", (self.revision, root))
        elif method == "GetGroupProperties":
            items = self.items()
            reply = GLib.Variant("(a(ia{sv}))", ([(i, items[i]) for i in (args[0] or items) if i in items],))
        elif method == "GetProperty":
            value = self.items().get(args[0], {}).get(args[1], GLib.Variant("s", ""))
            reply = GLib.Variant("(v)", (value,))
        elif method == "Event":
            self.click(args[0], args[1])
        elif method == "EventGroup":
            for ident, event, *_ in args[0]:
                self.click(ident, event)
            reply = GLib.Variant("(ai)", ([],))
        elif method == "AboutToShow":
            reply = GLib.Variant("(b)", (True,))
        elif method == "AboutToShowGroup":
            reply = GLib.Variant("(aiai)", (list(args[0]), []))
        call.return_value(reply)

    def on_get(self, _bus, _sender, path, _iface, prop):
        if path == MENU:
            return {"Version": GLib.Variant("u", 3), "Status": GLib.Variant("s", "normal"),
                    "TextDirection": GLib.Variant("s", "ltr"), "IconThemePath": GLib.Variant("as", [])}.get(prop)
        st = self.state
        tip = f"{st.get('title')} — {st.get('artist')}" if st.get("id") else ""
        values = {"Category": ("s", "ApplicationStatus"), "Id": ("s", "flaco-local"), "Title": ("s", "FLACo! Local"),
                  "Status": ("s", "Active"), "WindowId": ("i", 0), "IconName": ("s", "" if self.pixmaps else "flaco-local"),
                  "IconPixmap": ("a(iiay)", self.pixmaps), "ToolTip": ("(sa(iiay)ss)", ("", [], "FLACo! Local", tip)),
                  "ItemIsMenu": ("b", False), "Menu": ("o", MENU)}
        return GLib.Variant(*values[prop]) if prop in values else None

    # ---- lo que suena ----
    def refresh(self):
        st = self.api.state()

        def apply():
            seen = [self.state.get(k) for k in ("id", "title", "artist", "playing")] + [self.state.get("window")]
            self.state = st
            if seen != [st.get(k) for k in ("id", "title", "artist", "playing")] + [st.get("window")]:
                self.revision += 1
                self.bus.emit_signal(None, MENU, "com.canonical.dbusmenu", "LayoutUpdated", GLib.Variant("(ui)", (self.revision, 0)))
                self.bus.emit_signal(None, ITEM, "org.kde.StatusNotifierItem", "NewToolTip", None)
            return False
        GLib.idle_add(apply)

    def loop(self):
        wait = threading.Event()
        while not wait.wait(2):
            try:
                self.refresh()
            except Exception as e:
                print("bandeja:", e)


def build(*args):
    """Devuelve la bandeja, o None si no hay D-Bus."""
    return Tray(*args)
