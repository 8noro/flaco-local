"""El mismo OSD de Windows (local/osd.py) dibujado con cairo, para que el DVD se vea y se use igual en Linux."""
import time
from types import SimpleNamespace

import cairo

from . import dvdguia
from .dvdicons import FILLED, ICONS, figures
from .dvdlayer import Canvas as WinCanvas
from .osd import BG, FADE_IN, FADE_OUT, Osd

FONT = "Inter"


class Canvas:
    """La misma interfaz que el lienzo GDI+ de dvdlayer."""
    opacity = 1.0
    vinyl = WinCanvas.vinyl          # solo usa circle()

    def __init__(self, cr, k=1.0):
        self.cr, self.k = cr, k
        self.base = cr.get_matrix()

    def _color(self, c):
        a = (c[3] if len(c) > 3 else 255) / 255
        self.cr.set_source_rgba(c[0] / 255, c[1] / 255, c[2] / 255, a * self.opacity)

    def shift(self, dx=0, dy=0):
        self.cr.set_matrix(self.base)
        self.cr.translate(dx, dy)

    def rect(self, x, y, w, h, color):
        self._color(color)
        self.cr.rectangle(x, y, w, h)
        self.cr.fill()

    def gradient(self, x, y, w, h, top, bottom):
        g = cairo.LinearGradient(0, y, 0, y + h)
        for at, c in ((0, top), (1, bottom)):
            g.add_color_stop_rgba(at, c[0] / 255, c[1] / 255, c[2] / 255, c[3] / 255 * self.opacity)
        self.cr.set_source(g)
        self.cr.rectangle(x, y, w, h)
        self.cr.fill()

    def _stroke(self, color, width):
        self._color(color)
        self.cr.set_line_width(width)
        self.cr.set_line_cap(cairo.LINE_CAP_ROUND)
        self.cr.set_line_join(cairo.LINE_JOIN_ROUND)
        self.cr.stroke()

    def line(self, x1, y1, x2, y2, color, width):
        self.cr.move_to(x1, y1)
        self.cr.line_to(x2, y2)
        self._stroke(color, width)

    def circle(self, x, y, r, color):
        self._color(color)
        self.cr.new_sub_path()
        self.cr.arc(x, y, max(0, r), 0, 6.2832)
        self.cr.fill()

    def pill(self, x, y, w, h, color, radius=None):
        r = min(h, w, 2 * radius if radius else h) / 2
        self._color(color)
        self.cr.new_sub_path()
        for cx, cy, a in ((x + r, y + r, 2), (x + w - r, y + r, 3), (x + w - r, y + h - r, 0), (x + r, y + h - r, 1)):
            self.cr.arc(cx, cy, r, a * 1.5708, (a + 1) * 1.5708)
        self.cr.close_path()
        self.cr.fill()

    def icon(self, name, cx, cy, size, color):
        s = size / 24

        def pt(p):
            return cx + (p[0] - 12) * s, cy + (p[1] - 12) * s
        for start, segments, closed in figures(ICONS[name]):
            self.cr.new_sub_path()
            self.cr.move_to(*pt(start))
            for seg in segments:
                if len(seg) == 1:
                    self.cr.line_to(*pt(seg[0]))
                else:
                    self.cr.curve_to(*pt(seg[0]), *pt(seg[1]), *pt(seg[2]))
            if closed:
                self.cr.close_path()
        if name in FILLED:
            self._color(color)
            self.cr.fill()
        else:
            self._stroke(color, 1.8 * s)

    def _font(self, size, bold):
        self.cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        self.cr.set_font_size(size * self.k)

    def text(self, text, x, cy, color=(255, 255, 255), size=13, bold=False, align="left"):
        self._font(size, bold)
        width = self.cr.text_extents(text).x_advance
        x -= width / 2 if align == "center" else width if align == "right" else 0
        y = cy + size * self.k * 0.36
        if sum(color[:3]) > 300:
            self._color((0, 0, 0, 170))
            self.cr.move_to(x + self.k, y + self.k)
            self.cr.show_text(text)
        self._color(color)
        self.cr.move_to(x, y)
        self.cr.show_text(text)

    def wordmark(self, x, cy, size):
        for part, color in (("FLAC", (245, 241, 249)), ("o", (143, 139, 255)), ("!", (245, 241, 249))):
            self.text(part, x, cy, color, size, True)
            x += self.cr.text_extents(part).x_advance
        return x


class GtkOsd(Osd):
    plugin_buttons = False      # los botones de plugins abren ventanas de Windows

    def __init__(self, screen):
        self.screen, self.F, self.k = screen, None, 1.0
        self._reset()
        self.pointer = None

    def start(self):
        self._reset()
        self.pointer = None
        self.guide = dvdguia.pending()

    def stop(self):
        self.popup = self.drag = None
        self.fade = 0.0

    def active_at(self, x, y):
        """El control del OSD que está bajo el mouse, o None (entonces el mouse es del menú del disco)."""
        return self._at(x, y) if self.fade else None

    def mouse(self, kind, x, y):
        getattr(self, kind)(None, SimpleNamespace(X=x, Y=y))

    def double_click(self):
        if time.monotonic() < self.until and not (self.guide or self.error):
            self.until = 0.0
        else:
            self.show()

    def tick(self, width, height):
        now = time.monotonic()
        step, self.tick_at = min(0.1, now - self.tick_at), now
        self.rect = (0, 0, width, height)
        if self.drag or self.popup or self.error or self.guide or self.hover:
            self.show()
        self.fade = min(1.0, self.fade + step / FADE_IN) if now < self.until else max(0.0, self.fade - step / FADE_OUT)
        if not self.fade:
            self.popup = self.hover = None
        if now - self.read_at > 0.25 and not self.error:
            self.read_at = now
            self._read()
        self._animate(step)
        state = (self.rect, self.hover, self.drag, self.error, int(self.now / 500), self.total, self.chapter,
                 len(self.marks), self.paused, self.in_menu, self.screen.level, self.screen.muted, self.angles,
                 self.guide, self.popup, self.sound, self.sub, len(self.audio), len(self.subs), self.target, self.mouse_x if self.hover == "seek" else 0, round(self.fade, 2),
                 tuple(round(v, 2) for v in self.anim.values()))
        changed, self.drawn = state != self.drawn, state
        return changed

    def paint(self, cr):
        """Sin transparencias: detrás de una ventana translúcida, el desenfoque del escritorio empaña el video."""
        if not self.fade or not self.rect:
            return
        canvas = Canvas(cr, self.k)
        if not (self.guide or self.error):               # franja lisa detrás de la barra de abajo
            _, _, w, h = self.rect
            canvas.rect(0, h - 112 * self.k, w, 112 * self.k, BG + (255,))
        fade, self.fade = self.fade, 1.0                 # sin deslizamiento: las ventanas no se mueven
        self.draw(canvas)
        self.fade = fade


class Screen:
    """DVD en Linux con libVLC, como en Windows. Todo se usa desde el hilo de GTK."""

    def __init__(self, on_close, on_full):
        import gi
        gi.require_version("GdkX11", "3.0")
        from gi.repository import Gdk, GdkX11, GLib, Gtk  # noqa: F401 (GdkX11 agrega get_xid)
        try:
            from . import vlclib
            from .dvdwin import ACTIVATE, DOWN, LEFT, RIGHT, UP, Player
            self.player = Player(vlclib, "--avcodec-hw=none", "--no-osd", "--quiet")
        except (OSError, NameError, AttributeError) as e:
            raise ImportError(f"no pude cargar libVLC: {e}")
        if "X11" not in type(Gdk.Display.get_default()).__name__:
            raise ImportError("VLC necesita X11 o XWayland")
        self.Gdk, self.GLib, self.Gtk = Gdk, GLib, Gtk
        self.close, self.fullscreen = on_close, on_full
        self.level, self.muted, self.active = 100, False, False
        self.timer, self.place, self.was_down, self.click, self.pointer = None, None, False, None, None
        # flaco.py manda las teclas con estos nombres
        self.Video = SimpleNamespace(NavigationCommand=SimpleNamespace(
            UP=UP, DOWN=DOWN, LEFT=LEFT, RIGHT=RIGHT, ACTIVATE=ACTIVATE, MENU3="menu"))
        self.box = Gtk.Box()
        self.area = Gtk.DrawingArea()        # sin eventos de botón: así VLC recibe el mouse del menú
        self.area.connect("draw", lambda _w, cr: (cr.set_source_rgb(0, 0, 0), cr.paint(), True)[-1])
        self.box.pack_start(self.area, True, True, 0)
        self.osd = GtkOsd(self)

        # una ventana chica y opaca por zona (barra, logo y menús): sobre el resto del video no hay nada
        self.wins = [self._window(Gtk, i) for i in range(3)]
        self.spots = [None] * 3
        self.player.on("MediaPlayerEndReached", lambda: GLib.idle_add(lambda: self.close() and False))
        self.player.on("MediaPlayerEncounteredError",
                       lambda: GLib.idle_add(lambda: self.osd.fail("No se pudo reproducir este DVD.") and False))

    def chrome(self, visible):
        pass

    def say(self, text):
        if text:
            self.osd.fail(text)

    def focus(self):
        pass

    def open(self, device):
        self.stop()
        self.box.show_all()
        self.active_disc, self.device = True, device
        top = self.box.get_toplevel()
        if isinstance(top, self.Gtk.Window):
            for win in self.wins:
                win.set_transient_for(top)
        self.osd.start()
        self.GLib.idle_add(self._start, device)     # la ventana del video tiene que estar ya en pantalla
        self.timer = self.GLib.timeout_add(16, self._tick)
        return ""

    def _start(self, device):
        gdk = self.area.get_window()
        if not gdk or not gdk.ensure_native():
            self.osd.fail("No pude preparar la ventana del video.")
            return False
        self.player.mp.set_xwindow(gdk.get_xid())
        self.player.volume(0 if self.muted else self.level)
        reason = self.player.open(device)
        if reason:
            self.osd.fail(reason)
        return False

    def _window(self, Gtk, i):
        Gdk = self.Gdk
        w = Gtk.Window(type=Gtk.WindowType.POPUP)
        w.set_app_paintable(True)
        M = Gdk.EventMask
        w.add_events(M.POINTER_MOTION_MASK | M.BUTTON_PRESS_MASK | M.BUTTON_RELEASE_MASK | M.LEAVE_NOTIFY_MASK)

        def mouse(kind, e):     # el OSD trabaja en coordenadas del video
            spot = self.spots[i]
            if spot:
                self.osd.mouse(kind, spot[0] + e.x, spot[1] + e.y)
        w.connect("draw", lambda _w, cr: self._draw(i, cr))
        w.connect("motion-notify-event", lambda _w, e: mouse("_move", e))
        w.connect("button-press-event", lambda _w, e: e.button == 1 and e.type == Gdk.EventType.BUTTON_PRESS
                  and mouse("_down", e))
        w.connect("button-release-event", lambda _w, e: e.button == 1 and mouse("_up", e))
        w.connect("leave-notify-event", lambda *a: self.osd._leave())
        return w

    def _draw(self, i, cr):
        spot = self.spots[i]
        cr.set_source_rgb(0, 0, 0)
        cr.paint()
        if spot:
            cr.translate(-spot[0], -spot[1])
            self.osd.paint(cr)
        return True

    def _zones(self, width, height):
        """Dónde va cada ventana, según lo que el OSD dibuja en este momento."""
        import cairo
        mask = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, width), max(1, height))
        self.osd.paint(cairo.Context(mask))          # también actualiza las zonas del mouse
        drawn = self.Gdk.cairo_region_create_from_surface(mask)
        full = cairo.RectangleInt(0, 0, width, height)
        if self.osd.guide or self.osd.error:         # la guía y los errores ocupan todo
            return [full, None, None]
        k = self.osd.k
        bar = cairo.RectangleInt(0, max(0, height - int(112 * k)), width, min(height, int(112 * k)))
        logo = cairo.RectangleInt(int(10 * k), int(10 * k), int(236 * k), int(52 * k))
        rest = drawn.copy()                          # menús y globos de ayuda
        rest.subtract(bar)
        rest.subtract(logo)
        extra = rest.get_extents() if not rest.is_empty() else None
        return [bar, logo, extra]

    def _hide(self):
        for win in self.wins:
            win.hide()

    def _mouse(self, size):
        """VLC se queda con el mouse sobre el video: se consulta, como en Windows."""
        gdk = self.area.get_window()
        pointer = self.area.get_display().get_default_seat().get_pointer()
        _win, x, y, mask = gdk.get_device_position(pointer)
        inside = 0 <= x < size.width and 0 <= y < size.height
        down = bool(mask & self.Gdk.ModifierType.BUTTON1_MASK)
        pressed, self.was_down = down and not self.was_down, down
        if pressed and inside and not self.osd.active_at(x, y):
            now, first = time.monotonic(), self.click
            self.click = (now, x, y)
            if first and now - first[0] <= 0.4 and abs(x - first[1]) <= 6 and abs(y - first[2]) <= 6:
                self.click = None
                self.osd.double_click()
        if inside and self.pointer != (x, y) and time.monotonic() < self.osd.until:
            self.osd.show()
        self.pointer = (x, y)

    def _tick(self):
        gdk, top = self.area.get_window(), self.box.get_toplevel()
        if not gdk or not self.area.get_mapped() or not top.is_active():
            self._hide()
            return True
        size = self.area.get_allocation()
        self._mouse(size)
        changed = self.osd.tick(size.width, size.height)
        if not self.osd.fade:
            self._hide()
            return True
        origin = gdk.get_origin()
        place = (origin[1], origin[2], size.width, size.height)
        if place != self.place or not self.wins[0].get_visible():
            self.place, changed = place, True
        if not changed:
            return True
        for i, (win, zone) in enumerate(zip(self.wins, self._zones(size.width, size.height))):
            if not zone:
                self.spots[i] = None
                win.hide()
                continue
            self.spots[i] = (zone.x, zone.y, zone.width, zone.height)
            win.move(place[0] + zone.x, place[1] + zone.y)
            win.resize(zone.width, zone.height)
            win.show()
            win.queue_draw()
        return True

    # ---- lo que piden el OSD y el teclado
    def command(self, cmd):
        self.player.menu() if cmd == "menu" else self.player.navigate(cmd)

    def pause(self):
        self.player.pause()
        self.osd.read_at = 0.0
        self.osd.show()

    def chapter(self, step):
        self.player.chapter(step)

    def set_volume(self, percent):
        self.level, self.muted = max(0, min(100, round(percent))), False
        self.player.volume(self.level)

    def mute(self):
        self.muted = not self.muted
        self.player.volume(0 if self.muted else self.level)

    def stop(self):
        if self.timer:
            self.GLib.source_remove(self.timer)
            self.timer = None
        self.osd.stop()
        self._hide()
        if getattr(self, "active_disc", False):
            self.active_disc = False
            self.player.stop()
