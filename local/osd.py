"""OSD del DVD en Windows: capas transparentes sobre el video, sin controles del sistema."""
import time

from . import dvdguia, plugins
from .dvdlayer import Layer, button_state, double_click_time, in_front

HIDE_AFTER = 3.0
FADE_IN, FADE_OUT = 0.28, 0.50      # segundos
# brand kit: acento, texto, apagado, secundario, fondo, superficies y tinta sobre acento
ACCENT, WHITE, OFF, SOFT = (143, 139, 255), (245, 241, 249), (245, 241, 249, 70), (166, 156, 179)
BG, S1, S3, INK = (26, 20, 38), (27, 23, 34), (52, 44, 64), (20, 16, 28)
TIPS = {"back": "Volver (Esc)", "menu": "Menú del disco (M)", "audio": "Pista de audio", "subs": "Subtítulos",
        "angle": "Cambiar de cámara", "mute": "Silenciar", "full": "Pantalla completa (F)", "prev": "Capítulo anterior",
        "next": "Capítulo siguiente", "play": "Reproducir / pausar"}

def count_angles(device, title):
    from .dvdwin import count_angles as count        # dvdwin ya importa este módulo
    return count(device, title)

def mix(a, b, t):
    """Color intermedio entre a y b (t de 0 a 1)."""
    a, b = (tuple(a) + (255,))[:4], (tuple(b) + (255,))[:4]
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))

def clock(ms):
    s = max(0, int(ms // 1000))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"

class Osd:
    plugin_buttons = True

    def __init__(self, screen):
        F = screen.F
        self.screen, self.F = screen, F
        try:
            self.k = screen.form.DeviceDpi / 96.0
        except AttributeError:
            self.k = 1.0
        self.shade = Layer(F, screen.form, through=True)   # viñetas: no tapan el mouse del menú
        self.top = Layer(F, screen.form)                   # botones y barra
        form = self.top.form
        form.MouseDown += self._down
        form.MouseMove += self._move
        form.MouseUp += self._up
        form.MouseLeave += self._leave
        self.timer = F.Timer()
        self.timer.Interval = 16
        self.timer.Tick += self._tick
        self._reset()

    def _reset(self):
        self.zones, self.hover, self.drag, self.popup = {}, None, None, None
        self.mouse_x, self.target, self.until, self.fade, self.last = 0, 0.0, 0.0, 0.0, None
        self.rect, self.drawn, self.error, self.read_at, self.tick_at = None, None, None, 0.0, time.monotonic()
        self.now = self.total = self.chapter = 0
        self.title_no, self.angles = 0, 1
        self.fit_at = 0.0
        self.marks, self.marks_key, self.audio, self.subs = [], None, [], []
        self.paused = self.in_menu = False
        self.sound = self.sub = -1
        self.guide, self.was_down, self.click = False, False, None
        self.anim, self.menu_name, self.tip_name = {}, None, None

    # ---- ciclo de vida
    def start(self):
        self._reset()
        self.last = self.F.Cursor.Position
        self.shade.show()
        self.top.show()
        self.screen.form.Activate()
        self.guide = dvdguia.pending()
        self.timer.Start()

    def stop(self):
        self.timer.Stop()
        self.shade.hide()
        self.top.hide()

    def fail(self, message):
        self.error, self.popup, self.drag, self.drawn = message, None, None, None

    def show(self):
        self.until = time.monotonic() + HIDE_AFTER

    def _double_click(self, pos, inside, now):
        """VLC se queda con el mouse sobre el video: el doble clic se detecta consultando el botón."""
        state = button_state()
        down = bool(state & 0x8000)
        pressed = not self.was_down and (down or bool(state & 1))
        self.was_down = down
        if not pressed or not inside or not in_front(self.screen.form.Handle.ToInt64(), self.top.hwnd.value):
            return False
        first, self.click = self.click, (now, pos.X, pos.Y)
        near = 6 * self.k
        if first and now - first[0] <= double_click_time() and abs(pos.X - first[1]) <= near and abs(pos.Y - first[2]) <= near:
            self.click = None
            return True
        return False

    # ---- estado del disco
    def _read(self):
        mp = self.screen.player.mp
        player = self.screen.player
        if player.switching:                      # cambiando de cámara: no leer a medias
            return
        title = player.title()
        self.in_menu = title == 0                 # en VLC el título 0 del DVD es el menú
        if title != self.title_no:
            self.title_no, self.angles = title, count_angles(player.device, title)
        self.now, self.total = max(0, mp.get_time()), max(0, mp.get_length())
        self.chapter = mp.get_chapter()
        self.paused = str(mp.get_state()).endswith("Paused")

        def tracks(items):
            return [(i, n.decode("utf-8", "replace") if isinstance(n, bytes) else str(n))
                    for i, n in (items or []) if i >= 0]
        self.audio, self.subs = tracks(mp.audio_get_track_description()), tracks(mp.video_get_spu_description())
        self.sound, self.sub = mp.audio_get_track(), mp.video_get_spu()
        if (title, self.total) != self.marks_key:
            self.marks_key = (title, self.total)
            try:
                self.marks = [c.time_offset for c in (mp.get_full_chapter_descriptions(-1) or [])]
            except Exception:
                self.marks = []

    def enabled(self, name):
        if name in ("seek", "audio", "subs", "prev", "next") and self.in_menu:
            return False
        if name == "seek":
            return self.total > 0
        if name == "audio":
            return len(self.audio) > 1
        if name == "subs":
            return bool(self.subs)
        if name == "angle":
            return self.angles > 1 and not self.in_menu
        if name == "prev":
            return self.chapter > 0
        if name == "next":
            return self.chapter < len(self.marks) - 1 if self.marks else True
        return True

    # ---- animación
    def _tick(self, *_):
        now = time.monotonic()
        step, self.tick_at = min(0.1, now - self.tick_at), now
        video = self.screen.root                 # los controles usan toda la pantalla, márgenes incluidos
        origin = video.PointToScreen(video.ClientRectangle.Location)
        rect = (origin.X, origin.Y, video.ClientSize.Width, video.ClientSize.Height)
        if not self.error and now - self.fit_at > 0.5:
            self.fit_at = now
            self.screen.fit()
        if rect[2] <= 0 or rect[3] <= 0:
            return
        pos = self.F.Cursor.Position
        inside = rect[0] <= pos.X < rect[0] + rect[2] and rect[1] <= pos.Y < rect[1] + rect[3]
        is_open = now < self.until
        double = self._double_click(pos, inside, now)
        if double and is_open and not self.hover and not self.guide and not self.error:
            self.until, self.popup = 0.0, None           # otro doble clic lo cierra
        elif double or (is_open and inside and pos != self.last):
            self.show()                  # se abre con doble clic; después el movimiento lo mantiene
        self.last = pos
        if self.drag or self.popup or self.error or self.guide or (inside and self.hover):
            self.show()
        visible = now < self.until
        self.fade = min(1.0, self.fade + step / FADE_IN) if visible else max(0.0, self.fade - step / FADE_OUT)
        if not self.fade:
            self.popup = self.hover = None
        elif now - self.read_at > 0.25 and not self.error:
            self.read_at = now
            self._read()
        self._animate(step)
        moved = rect != self.rect
        self.rect = rect
        alpha = int(self.fade * self.fade * (3 - 2 * self.fade) * 255)     # entrada y salida suaves
        if moved:
            self.shade.paint(*rect, self.draw_shade, self.k)
        if moved or alpha != self.shade.level:
            self.shade.alpha(alpha)
        if alpha != self.top.level:
            self.top.alpha(alpha)
        state = (rect, self.hover, self.drag, self.popup, self.error, int(self.now / 500), self.total, self.chapter,
                 len(self.marks), self.paused, self.in_menu, self.screen.level, self.screen.muted, self.sound,
                 self.sub, self.angles, len(self.audio), len(self.subs), self.guide, self.target, self.mouse_x if self.hover == "seek" else 0,
                 round(self.fade, 2), tuple(round(v, 2) for v in self.anim.values()))
        if self.fade and state != self.drawn:
            self.drawn = state
            self.top.paint(*rect, self.draw, self.k)

    def _animate(self, step):
        """Acerca cada valor animado a su destino, rápido al principio y suave al final."""
        if self.popup and self.popup != self.menu_name:
            self.menu_name, self.anim["popup"] = self.popup, 0.0
        if self.hover != self.tip_name:
            self.tip_name, self.anim["tip"] = self.hover, 0.0
        goals = {"popup": bool(self.popup), "tip": self.hover in TIPS,
                 "modal": bool(self.guide or self.error)}
        for name in ("back", "mute", "prev", "play", "next", "full", "angle", "subs", "audio", "menu"):
            goals["hot:" + name] = self.enabled(name) and name in (self.hover, self.popup)
        for name in ("seek", "volume"):
            goals["big:" + name] = name in (self.hover, self.drag)
        for key, goal in goals.items():
            value = self.anim.get(key, 0.0)
            value += (goal - value) * min(1.0, step * 16)
            self.anim[key] = float(goal) if abs(goal - value) < 0.01 else value

    # ---- mouse
    def _at(self, x, y):
        for name, (zx, zy, w, h) in reversed(list(self.zones.items())):    # el menú va encima
            if zx <= x < zx + w and zy <= y < zy + h:
                return name
        return None

    def _fraction(self, name, x):
        zx, _, w, _ = self.zones[name]
        return min(1.0, max(0.0, (x - zx) / max(1, w)))

    def _down(self, _s, e):
        name = self._at(e.X, e.Y)
        if not name or not self.enabled(name):
            return
        self.drag = name
        if name == "seek":
            self.target = self._fraction(name, e.X)
        elif name == "volume":
            self.screen.set_volume(self._fraction(name, e.X) * 100)

    def _move(self, _s, e):
        self.mouse_x, self.hover = e.X, self._at(e.X, e.Y)
        if time.monotonic() < self.until:
            self.show()
        if self.drag == "seek":
            self.target = self._fraction("seek", e.X)
        elif self.drag == "volume":
            self.screen.set_volume(self._fraction("volume", e.X) * 100)

    def _up(self, _s, e):
        drag, self.drag = self.drag, None
        s, mp = self.screen, self.screen.player.mp
        if drag in ("ok", "later") and self._at(e.X, e.Y) == drag:
            if drag == "ok":
                dvdguia.done()                  # no vuelve a aparecer
            self.guide, self.until = False, 0.0
        elif drag == "seek":
            self.now = int(self.target * self.total)
            s.player.seek(self.now)
        elif drag and drag != "volume" and drag == self._at(e.X, e.Y):
            if drag.startswith("pick:"):
                track = int(drag[5:])
                mp.audio_set_track(track) if self.popup == "audio" else mp.video_set_spu(track)
                self.popup, self.read_at = None, 0.0
            elif drag.startswith("plug:"):
                ident, _label, click = plugins.BUTTONS[int(drag[5:])]
                plugins.safe(ident, click, self)
                self.drawn = None
            elif drag == "angle":
                s.player.next_angle(self.angles)
                self.popup = None
            elif drag in ("audio", "subs"):
                self.popup = None if self.popup == drag else drag
            else:
                self.popup = None
                {"back": s.close, "menu": s.player.menu, "prev": lambda: s.player.chapter(-1),
                 "play": s.player.pause, "next": lambda: s.player.chapter(1), "mute": s.mute,
                 "full": s.fullscreen}[drag]()
                self.read_at = 0.0
        if s.active:
            s.form.Activate()
            s.focus()

    def _leave(self, *_):
        self.hover = None

    # ---- dibujo
    def draw_shade(self, c):
        _, _, w, h = self.rect
        top = min(h * 0.25, 150 * self.k)
        c.gradient(0, 0, w, top, BG + (225,), BG + (0,))
        c.gradient(0, 0, w, top, ACCENT + (70,), ACCENT + (0,))     # cabecera teñida de acento

    def _hit(self, c, name, x, y, w, h):
        self.zones[name] = (x, y, w, h)
        c.rect(x, y, w, h, (0, 0, 0, 1))          # casi invisible, pero recibe el mouse

    def _button(self, c, name, icon, x, y, size=20):
        k, on = self.k, self.enabled(name)
        hot = self.anim.get("hot:" + name, 0.0) if on else 0.0
        if name == "play":                                  # píldora violeta lisa, más ancha que el resto
            w, h = 68 * k, 44 * k
            self._hit(c, name, x - w / 2, y - h / 2, w, h)
            if hot:
                g = 4 * k * hot                              # el halo crece
                c.pill(x - w / 2 - g, y - h / 2 - g, w + 2 * g, h + 2 * g, ACCENT + (round(85 * hot),))
            c.pill(x - w / 2, y - h / 2, w, h, ACCENT)
            c.icon(icon, x, y, 22 * k, INK)
            return
        r = 19 * k                                          # el resto: cuadrados redondeados con borde fino
        self._hit(c, name, x - r, y - r, 2 * r, 2 * r)
        r += 1.5 * k * hot
        c.pill(x - r, y - r, 2 * r, 2 * r, mix((255, 255, 255, 55 if on else 25), ACCENT, hot), 12 * k)
        edge = 1.5 * k
        c.pill(x - r + edge, y - r + edge, 2 * (r - edge), 2 * (r - edge), mix((11, 10, 14, 170), ACCENT, hot), 11 * k)
        c.icon(icon, x, y, size * k, mix(WHITE, INK, hot) if on else OFF)

    def _bar(self, c, name, x, y, w, value, thick, marks=()):
        k, on = self.k, self.enabled(name)
        self._hit(c, name, x, y - 11 * k, w, 22 * k)
        c.line(x, y, x + w, y, (255, 255, 255, 70), thick * k)
        if on:
            end = x + w * min(1.0, max(0.0, value))
            c.line(x, y, end, y, ACCENT, thick * k)
            for part in marks:                               # marcadores de capítulo
                mx = x + w * part
                c.line(mx, y - 4 * k, mx, y + 4 * k, BG + (230,), 3 * k)
            big = self.anim.get("big:" + name, 0.0)
            if name == "seek":                               # la posición es un vinilo
                c.vinyl(end, y, (10 + 3 * big) * k)
            else:
                c.circle(end, y, (5 + 2 * big) * k, WHITE)

    def _draw_guide(self, c, w, h):
        self._hit(c, "none", 0, 0, w, h)
        rows = dvdguia.ROWS
        k = min(self.k, h / (len(rows) * 30 + 195))         # entra aun en ventanas bajas
        row, pw = 30 * k, min(w, 440 * k)
        ph = len(rows) * row + 175 * k
        px, py = (w - pw) / 2, (h - ph) / 2
        c.rect(0, 0, w, h, (0, 0, 0, 150))
        c.pill(px, py, pw, ph, S1 + (248,), 18 * k)
        c.vinyl(px + 36 * k, py + 34 * k, 16 * k)
        c.text(dvdguia.TITLE, px + 62 * k, py + 34 * k, WHITE, 18, True)
        for i, (keys, what) in enumerate(rows):
            y = py + 70 * k + row * i
            c.pill(px + 20 * k, y - 12 * k, 142 * k, 24 * k, S3)
            c.text(keys, px + 91 * k, y, WHITE, 12, True, "center")
            c.text(what, px + 180 * k, y, SOFT)
        y = py + ph - 68 * k
        self._hit(c, "ok", w / 2 - 130 * k, y - 20 * k, 260 * k, 40 * k)
        c.pill(w / 2 - 130 * k, y - 20 * k, 260 * k, 40 * k, ACCENT)
        c.text("Entiendo, no mostrar más.", w / 2, y, INK, 14, True, "center")
        y += 42 * k
        self._hit(c, "later", w / 2 - 60 * k, y - 15 * k, 120 * k, 30 * k)
        c.text("Cerrar", w / 2, y, SOFT, 13, True, "center")

    def draw(self, c):
        _, _, w, h = self.rect
        k = self.k
        self.zones = {}
        c.shift()
        c.opacity = 1.0
        if self.error or self.guide:                 # entran fundiendo y subiendo
            c.opacity = self.anim.get("modal", 1.0)
            c.shift(0, (1 - c.opacity) * 18 * k)
        if self.error:
            self._hit(c, "none", 0, 0, w, h)
            c.rect(0, 0, w, h, BG + (245,))
            if h > 260 * k:
                c.vinyl(w / 2, h / 2 - 80 * k, 36 * k)
            c.text(self.error, w / 2, h / 2 - 24 * k, WHITE, 16, True, "center")
            self._hit(c, "back", w / 2 - 70 * k, h / 2 + 6 * k, 140 * k, 40 * k)
            c.pill(w / 2 - 70 * k, h / 2 + 6 * k, 140 * k, 40 * k, ACCENT)
            c.text("Volver", w / 2, h / 2 + 26 * k, INK, 15, True, "center")
            return
        if self.guide:
            self._draw_guide(c, w, h)
            return
        away = (1 - self.fade) ** 2 * 22 * k          # arriba baja y abajo sube al aparecer
        c.shift(0, -away)
        c.pill(10 * k, 10 * k, 236 * k, 52 * k, S1 + (240,))                    # isla del logo
        self._button(c, "back", "back", 36 * k, 36 * k, 26)
        c.vinyl(78 * k, 36 * k, 15 * k)
        end = c.wordmark(100 * k, 36 * k, 19)
        c.pill(end + 10 * k, 26 * k, 46 * k, 20 * k, S3)
        c.text("DVD", end + 33 * k, 36 * k, SOFT, 11, True, "center")

        c.shift(0, away)
        y = h - 92 * k
        x, bw = 34 * k, w - 68 * k
        value = self.target if self.drag == "seek" else (self.now / self.total if self.total else 0)
        marks = [min(1.0, t / self.total) for t in self.marks[1:]] if self.total else []
        self._bar(c, "seek", x, y, bw, value, 5, marks)
        if self.hover == "seek" and self.enabled("seek"):
            tx = min(x + bw, max(x, self.mouse_x))
            at = self._fraction("seek", tx) * self.total
            number = sum(1 for offset in self.marks if offset <= at)
            label = f"Capítulo {number} · {clock(at)}" if number else clock(at)
            label = plugins.apply("dvd_seek_label", label, self, number)
            lx, lw = min(w - 90 * k, max(90 * k, tx)), (len(label) * 7.5 + 24) * k
            c.pill(lx - lw / 2, y - 38 * k, lw, 24 * k, S3 + (245,))
            c.text(label, lx, y - 26 * k, WHITE, 12, True, "center")
        shown = value * self.total if self.drag == "seek" else self.now
        text = f"{clock(shown)} / {clock(self.total)}"
        if self.marks and not self.in_menu and 0 <= self.chapter < len(self.marks):
            text += f"   ·   Capítulo {self.chapter + 1} de {len(self.marks)}"
        text = plugins.apply("dvd_time_text", text, self)
        tw, ty = (len(text) * 6.6 + 12) * k, y + 20 * k
        for i in range(7, 0, -1):                       # viñeta morada de borde suave, solo detrás del texto
            gx, gy = i * 5 * k, i * 2.2 * k
            c.pill(x - gx, ty - 9 * k - gy, tw + 2 * gx, 18 * k + 2 * gy, (45, 32, 80, 48))
        c.text(text, x, ty, WHITE)

        cy, mid = h - 38 * k, w / 2
        muted = self.screen.muted or not self.screen.level
        self._button(c, "mute", "mute" if muted else "vol", 44 * k, cy)
        self._bar(c, "volume", 74 * k, cy, 84 * k, 0 if muted else self.screen.level / 100, 4)
        self._button(c, "prev", "prev", mid - 62 * k, cy)
        self._button(c, "play", "play" if self.paused else "pause", mid, cy)
        self._button(c, "next", "next", mid + 62 * k, cy)
        for i, name in enumerate(("full", "angle", "subs", "audio", "menu")):
            self._button(c, name, name, w - (44 + 44 * i) * k, cy)

        if self.hover in TIPS and not self.popup:
            c.opacity = self.anim.get("tip", 1.0)
            c.shift(0, (1 - c.opacity) * 6 * k * (-1 if self.hover == "back" else 1))
            tip = TIPS[self.hover]
            if not self.enabled(self.hover):
                tip += " (no disponible)"
            zx, zy, zw, _ = self.zones[self.hover]
            tx = min(w - 110 * k, max(110 * k, zx + zw / 2))
            ty = zy + 60 * k if self.hover == "back" else zy - 11 * k
            tw = (len(tip) * 6.8 + 24) * k
            c.pill(tx - tw / 2, ty - 12 * k, tw, 24 * k, S3 + (245,))
            c.text(tip, tx, ty, WHITE, 12, False, "center")

        c.opacity = 1.0
        c.shift(0, -away)
        x_end = w - 20 * k                                 # botones de plugins, arriba a la derecha
        for i, (ident, label, _click) in enumerate(plugins.BUTTONS if self.plugin_buttons else []):
            bw2 = (len(label) * 7.5 + 28) * k
            x_end -= bw2
            self._hit(c, f"plug:{i}", x_end, 20 * k, bw2, 32 * k)
            c.pill(x_end, 20 * k, bw2, 32 * k, ACCENT if self.hover == f"plug:{i}" else S3)
            c.text(label, x_end + bw2 / 2, 36 * k, WHITE, 12, True, "center")
            x_end -= 8 * k
        c.shift()
        for ident, painter in plugins.DRAW:
            plugins.safe(ident, painter, c, self)
        shown_menu = self.anim.get("popup", 0.0)
        if shown_menu:                               # el menú sube al abrir y baja al cerrar
            c.opacity = shown_menu
            c.shift(0, (1 - shown_menu) * 16 * k)
            items = self.audio if self.menu_name == "audio" else [(-1, "Desactivados")] + self.subs
            current = self.sound if self.menu_name == "audio" else self.sub
            row, pw = 30 * k, 250 * k
            px, py = w - pw - 20 * k, h - 140 * k - row * len(items)
            if self.popup:
                self._hit(c, "none", px, py - 8 * k, pw, row * len(items) + 16 * k)
            c.pill(px, py - 8 * k, pw, row * len(items) + 16 * k, S1 + (245,), 14 * k)
            for i, (track, label) in enumerate(items):
                key, ry = f"pick:{track}", py + row * i
                if self.popup:
                    self._hit(c, key, px, ry, pw, row)
                if self.hover == key:
                    c.pill(px + 6 * k, ry, pw - 12 * k, row, S3)
                if track == current:
                    c.circle(px + 16 * k, ry + row / 2, 4 * k, ACCENT)
                c.text(label[:32], px + 30 * k, ry + row / 2)
