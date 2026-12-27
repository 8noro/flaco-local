"""DVD con menús en Windows: libVLC dibujando dentro de la ventana de FLACo! (VLC no se abre)."""

import faulthandler
import os
import threading
import time

from urllib.parse import quote

from . import plugins
from .osd import Osd

LOGS = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "flaco-local")

ACTIVATE, UP, DOWN, LEFT, RIGHT = range(5)   # libvlc_navigate_mode_t

def note(text):
    """Anota los cambios de cámara en dvd-angulo.log, para poder diagnosticarlos."""
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(os.path.join(LOGS, "dvd-angulo.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + text + "\n")
    except OSError:
        pass

def cell_angles(cells):
    """Cámaras según el video: el bloque de ángulos más largo del título."""
    best = run = 0
    for c in cells:
        if c["btype"] == 1:
            run = 1 if c["bmode"] == 1 else run + 1
            best = max(best, run)
    return best

def count_angles(device, title):
    """Cámaras de un título: lo que declara el índice o lo que hay en el video, lo mayor. 1 si no se puede saber."""
    from flaco_core.dvd_import import parse_vmg, parse_vts
    for folder in (os.path.join(device, "VIDEO_TS"), device):
        try:
            with open(os.path.join(folder, "VIDEO_TS.IFO"), "rb") as f:
                titles = parse_vmg(f.read())["titles"]
        except Exception:
            continue
        if not 1 <= title <= len(titles):
            return 1
        info, found = titles[title - 1], 0
        try:
            with open(os.path.join(folder, "VTS_%02d_0.IFO" % info["vts"]), "rb") as f:
                vts = parse_vts(f.read())
            found = cell_angles(vts["pgcs"][vts["ptts"][info["ttn"] - 1][0][0] - 1]["cells"])
        except Exception as e:
            note(f"no pude leer las celdas del título {title}: {e!r}")
        note(f"título {title}: el índice declara {info['angles']}, el video tiene {found}")
        return max(1, min(9, max(info["angles"], found)))
    return 1

class Player:
    """La parte de libVLC, sin nada de Windows."""

    def __init__(self, vlc, *options):
        self.vlc = vlc
        self.instance = vlc.Instance("--no-video-title-show", *options)
        if not self.instance:
            raise OSError("libVLC no arrancó")
        self.mp = self.instance.media_player_new()
        self.mp.video_set_key_input(False)       # las teclas las maneja FLACo!
        self.mp.video_set_mouse_input(True)      # el mouse va al menú del disco

    device = ""
    angle = 0            # 0: con menús (dvdnav); 1..9: cámara elegida (dvdread, sin menús)
    switching = False

    def open(self, device):
        self.device, self.angle = device, 0
        return "" if self._play("dvd") else "No pude abrir el DVD"

    def _play(self, scheme, *options):
        path = quote(self.device.replace("\\", "/").lstrip("/"), safe="/:")
        media = self.instance.media_new(scheme + ":///" + path)
        for option in options:
            media.add_option(option)
        self.mp.set_media(media)
        return self.mp.play() == 0

    def title(self):
        """Número de título del disco; 0 es el menú. dvdread cuenta desde 0 y no tiene menú."""
        t = self.mp.get_title()
        return t + 1 if self.angle else t

    def seek(self, ms):
        length = self.mp.get_length()
        if self.angle and length > 0:            # dvdread salta por posición, no por tiempo
            self.mp.set_position(ms / length)
        else:
            self.mp.set_time(int(ms))

    def _wait(self, ready, seconds=6):
        end = time.monotonic() + seconds
        while not ready() and time.monotonic() < end:
            time.sleep(0.05)
        return ready()

    def _playing(self):
        return self.mp.get_state() == self.vlc.State.Playing and self.mp.get_length() > 0

    def _background(self, job):
        if self.switching:
            return
        self.switching = True

        def go():
            try:
                job()
            finally:
                self.switching = False
        threading.Thread(target=go, daemon=True).start()

    def on(self, event, callback):
        self.mp.event_manager().event_attach(getattr(self.vlc.EventType, event), lambda _e: callback())

    def navigate(self, mode):
        self.mp.navigate(mode)

    def menu(self):
        if not self.angle:
            self.mp.set_title(0)                 # en los DVD, el título 0 de VLC es el menú
            return

        def job():                               # volver al modo con menús
            self.mp.stop()
            self.angle = 0
            if self._play("dvd") and self._wait(lambda: self.mp.get_state() == self.vlc.State.Playing):
                time.sleep(0.5)
                self.mp.set_title(0)
        self._background(job)

    def next_angle(self, count):
        """Reabre el mismo título con la cámara siguiente, en el mismo punto."""
        title = self.title()
        if count < 2 or title < 1:
            return

        def job():
            angle = max(self.angle, 1) % count + 1
            note(f"título {title}: paso a la cámara {angle} de {count}")
            position = self.mp.get_position()
            audio, sub = self.mp.audio_get_track(), self.mp.video_get_spu()
            self.mp.stop()
            self.angle = angle
            if not (self._play("dvdread", f":dvdread-angle={angle}") and self._wait(self._playing)):
                return
            self.mp.set_title(title - 1)
            if not (self._wait(lambda: self.mp.get_title() == title - 1) and self._wait(self._playing)):
                return
            time.sleep(0.3)
            self.mp.set_position(position)
            self.mp.audio_set_track(audio)
            self.mp.video_set_spu(sub)
        self._background(job)

    def chapter(self, step):
        self.mp.next_chapter() if step > 0 else self.mp.previous_chapter()

    def pause(self):
        self.mp.pause()

    def volume(self, percent):
        self.mp.audio_set_volume(int(percent))

    def stop(self):
        self.mp.stop()

class Screen:
    """Panel de WinForms que tapa la interfaz web mientras se ve el DVD."""

    def __init__(self, form):
        import clr
        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        import System.Windows.Forms as F
        from System import Action
        from System.Drawing import Color, Point, Size
        import vlc                               # falla si no está VLC instalado
        self.F, self.Action, self.form = F, Action, form
        os.makedirs(LOGS, exist_ok=True)
        self.crash = open(os.path.join(LOGS, "dvd-crash.log"), "a", encoding="utf-8")
        faulthandler.enable(self.crash)          # si se cae, anota en qué línea
        self.player = Player(vlc, "--avcodec-hw=none", "--no-osd", "--file-logging", "--verbose=2",
                             "--logfile=" + os.path.join(LOGS, "dvd-vlc.log"))
        self.active, self.full, self.hidden = False, None, []

        self.root = F.Panel()
        self.root.Dock = F.DockStyle.Fill
        self.root.BackColor = Color.FromArgb(26, 20, 38)     # morado del brand kit (#1a1426)
        self.root.Resize += lambda *_: self.layout()
        self.ratio = None
        self.video = F.Panel()                   # toma la forma del video: lo que sobra queda morado
        self.keys = F.Button()                   # invisible: recibe las flechas
        self.keys.Size = Size(1, 1)
        self.keys.Location = Point(-10, -10)
        self.keys.PreviewKeyDown += self._preview
        self.keys.KeyDown += self._key
        self.level, self.muted = 100, False
        self.osd = Osd(self)
        self.root.Controls.Add(self.video)
        self.root.Controls.Add(self.keys)
        self.player.on("MediaPlayerEndReached", lambda: self.later(self.close))
        self.player.on("MediaPlayerEncounteredError", lambda: self.later(self.failed))

    def layout(self):
        """El panel toma la proporción del video, así VLC no pinta franjas negras."""
        w, h = self.root.ClientSize.Width, self.root.ClientSize.Height
        if w <= 0 or h <= 0:
            return
        vw, vh = w, h
        if self.ratio:
            vw, vh = (round(h * self.ratio), h) if w / h > self.ratio else (w, round(w / self.ratio))
        self.video.SetBounds((w - vw) // 2, (h - vh) // 2, vw, vh)

    def fit(self):
        """Lee la proporción del título que suena (4:3 o 16:9, cambia entre menú y película)."""
        ratio = None
        try:
            media = self.player.mp.get_media()
            current = self.player.mp.video_get_track()
            for t in (media.tracks_get() or []):
                if t.type == self.player.vlc.TrackType.video and (current < 0 or t.id == current):
                    v = t.video.contents
                    if v.width and v.height and v.sar_num and v.sar_den:
                        ratio = v.width * v.sar_num / (v.height * v.sar_den)
        except Exception:
            pass
        if ratio and 1 < ratio < 2.6 and (not self.ratio or abs(ratio - self.ratio) > 0.01):
            self.ratio = ratio
            self.layout()

    def later(self, f):
        self.form.BeginInvoke(self.Action(f))    # los avisos de VLC llegan desde otro hilo

    def focus(self):
        if self.active:
            self.keys.Focus()

    def set_volume(self, percent):
        self.level, self.muted = max(0, min(100, round(percent))), False
        self.player.volume(self.level)

    def mute(self):
        self.muted = not self.muted
        self.player.volume(0 if self.muted else self.level)

    def open(self, device):
        """Se llama desde otro hilo. Devuelve "" o el motivo."""
        out = [""]

        def go():
            try:
                if not self.active:
                    self.hidden = [c for c in self.form.Controls if c.Visible]
                    for c in self.hidden:
                        c.Visible = False
                    self.form.Controls.Add(self.root)
                    self.active = True
                self.ratio = None
                self.layout()
                self.player.mp.set_hwnd(self.video.Handle.ToInt64())
                out[0] = self.player.open(device)
                if out[0]:
                    self.close()
                else:
                    self.osd.start()
                    plugins.emit("dvd_open", device=device)
                self.focus()
            except Exception as e:
                out[0] = f"No pude abrir el DVD ({e})"
                self.close()
        self.form.Invoke(self.Action(go))
        return out[0]

    def failed(self):
        if not self.active:
            return
        self.osd.fail("No se pudo reproducir este DVD.")
        threading.Thread(target=self.player.stop, daemon=True).start()
        self.focus()

    def close(self):
        if not self.active:
            return
        self.active = False
        self.osd.stop()
        plugins.emit("dvd_close")
        # stop() en el hilo de la ventana puede trabar a libVLC mientras dibuja en ella
        threading.Thread(target=self.player.stop, daemon=True).start()
        if self.full:
            self.fullscreen()
        self.form.Controls.Remove(self.root)
        for c in self.hidden:
            c.Visible = True

    def fullscreen(self):
        F, form = self.F, self.form
        if self.full:
            form.FormBorderStyle, form.WindowState = self.full
            self.full = None
        else:
            self.full = (form.FormBorderStyle, form.WindowState)
            form.WindowState = F.FormWindowState.Normal
            form.FormBorderStyle = getattr(F.FormBorderStyle, "None")
            form.WindowState = F.FormWindowState.Maximized

    def _preview(self, _sender, e):
        e.IsInputKey = True                      # si no, Windows usa las flechas para mover el foco

    def _key(self, _sender, e):
        key, p = str(e.KeyCode), self.player
        if plugins.key(key, self):
            e.Handled = e.SuppressKeyPress = True
            return
        moves = {"Up": UP, "Down": DOWN, "Left": LEFT, "Right": RIGHT, "Return": ACTIVATE, "Enter": ACTIVATE}
        if key in moves:
            p.navigate(moves[key])
        elif key == "M":
            p.menu()
        elif key == "Space":
            p.pause()
        elif key in ("PageUp", "Prior"):
            p.chapter(-1)
        elif key in ("PageDown", "Next"):
            p.chapter(1)
        elif key in ("F", "F11"):
            self.fullscreen()
        elif key == "Escape":
            self.fullscreen() if self.full else self.close()
        e.Handled = e.SuppressKeyPress = True
