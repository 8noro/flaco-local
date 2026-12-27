"""Ventana con transparencia por píxel (Windows) y el lienzo GDI+ con el que se dibuja."""
import ctypes
from ctypes import wintypes as W

from .dvdicons import FILLED, ICONS, figures

class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]

def double_click_time():
    return ctypes.windll.user32.GetDoubleClickTime() / 1000

def button_state():
    """Botón principal del mouse, aunque VLC se quede con los eventos."""
    u = ctypes.windll.user32
    return u.GetAsyncKeyState(2 if u.GetSystemMetrics(23) else 1) & 0xFFFF

def in_front(*handles):
    get = ctypes.windll.user32.GetForegroundWindow
    get.restype = W.HWND
    return get() in handles

class Layer:
    """Se muestra una vez y queda con alfa 0 cuando no se ve (así tampoco recibe el mouse)."""

    def __init__(self, F, owner, through=False):
        import clr
        clr.AddReference("System.Drawing")
        self.F, self.owner = F, owner
        self.form = f = F.Form()
        f.FormBorderStyle = getattr(F.FormBorderStyle, "None")
        f.ShowInTaskbar = False
        f.StartPosition = F.FormStartPosition.Manual
        self.hwnd = W.HWND(f.Handle.ToInt64())
        self.u, self.g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        P = ctypes.POINTER
        get = getattr(self.u, "GetWindowLongPtrW", self.u.GetWindowLongW)
        put = getattr(self.u, "SetWindowLongPtrW", self.u.SetWindowLongW)
        get.argtypes, get.restype = [W.HWND, ctypes.c_int], ctypes.c_ssize_t
        put.argtypes, put.restype = [W.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        ex = 0x00080000 | 0x08000000 | 0x80          # LAYERED, NOACTIVATE, TOOLWINDOW
        if through:
            ex |= 0x20                               # TRANSPARENT: el mouse pasa de largo
        put(self.hwnd, -20, get(self.hwnd, -20) | ex)
        self.u.GetDC.argtypes, self.u.GetDC.restype = [W.HWND], W.HDC
        self.u.ReleaseDC.argtypes = [W.HWND, W.HDC]
        self.u.UpdateLayeredWindow.argtypes = [W.HWND, W.HDC, P(W.POINT), P(W.SIZE), W.HDC, P(W.POINT),
                                               W.COLORREF, P(_Blend), W.DWORD]
        self.g.CreateCompatibleDC.argtypes, self.g.CreateCompatibleDC.restype = [W.HDC], W.HDC
        self.g.SelectObject.argtypes, self.g.SelectObject.restype = [W.HDC, W.HGDIOBJ], W.HGDIOBJ
        self.g.DeleteObject.argtypes = [W.HGDIOBJ]
        self.g.DeleteDC.argtypes = [W.HDC]
        self.shown, self.level = False, 0

    def show(self):
        if not self.shown:
            self.alpha(0)
            self.form.Show(self.owner)
            self.shown = True

    def hide(self):
        if self.shown:
            self.form.Hide()
            self.shown = False

    def alpha(self, value):
        self.level = value
        blend = _Blend(0, 0, value, 1)
        self.u.UpdateLayeredWindow(self.hwnd, None, None, None, None, None, 0, ctypes.byref(blend), 2)

    def paint(self, x, y, w, h, draw, k):
        from System.Drawing import Bitmap, Color, Graphics
        from System.Drawing.Imaging import PixelFormat
        bmp = Bitmap(w, h, PixelFormat.Format32bppArgb)
        graphics = Graphics.FromImage(bmp)
        draw(Canvas(graphics, k))
        graphics.Dispose()
        hbmp = W.HGDIOBJ(bmp.GetHbitmap(Color.FromArgb(0)).ToInt64())
        screen = self.u.GetDC(None)
        memory = self.g.CreateCompatibleDC(screen)
        old = self.g.SelectObject(memory, hbmp)
        blend = _Blend(0, 0, self.level, 1)
        self.u.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(W.POINT(x, y)), ctypes.byref(W.SIZE(w, h)),
                                   memory, ctypes.byref(W.POINT(0, 0)), 0, ctypes.byref(blend), 2)
        self.g.SelectObject(memory, old)
        self.g.DeleteObject(hbmp)
        self.g.DeleteDC(memory)
        self.u.ReleaseDC(None, screen)
        bmp.Dispose()

class Canvas:
    """Colores (r, g, b) o (r, g, b, a)."""

    def __init__(self, graphics, k):
        import System.Drawing as D
        import System.Drawing.Drawing2D as D2
        from System.Drawing.Text import TextRenderingHint
        self.D, self.D2, self.G, self.k = D, D2, graphics, k
        graphics.SmoothingMode = D2.SmoothingMode.AntiAlias
        graphics.TextRenderingHint = TextRenderingHint.AntiAliasGridFit

    opacity = 1.0        # para fundir un grupo de elementos

    def _color(self, c):
        a = c[3] if len(c) > 3 else 255
        if a:                                    # nunca a 0: perdería el mouse
            a = max(1, round(a * self.opacity))
        return self.D.Color.FromArgb(a, c[0], c[1], c[2])

    def shift(self, dx=0, dy=0):
        """Corre lo que se dibuje después; sin argumentos vuelve a su lugar."""
        self.G.ResetTransform()
        self.G.TranslateTransform(float(dx), float(dy))

    def _pen(self, color, width):
        pen = self.D.Pen(self._color(color), float(width))
        pen.StartCap = pen.EndCap = self.D2.LineCap.Round
        pen.LineJoin = self.D2.LineJoin.Round
        return pen

    def rect(self, x, y, w, h, color):
        self.G.FillRectangle(self.D.SolidBrush(self._color(color)), float(x), float(y), float(w), float(h))

    def gradient(self, x, y, w, h, top, bottom):
        area = self.D.RectangleF(float(x), float(y - 1), float(w), float(h + 2))
        brush = self.D2.LinearGradientBrush(area, self._color(top), self._color(bottom), 90.0)
        self.G.FillRectangle(brush, float(x), float(y), float(w), float(h))

    def line(self, x1, y1, x2, y2, color, width):
        self.G.DrawLine(self._pen(color, width), float(x1), float(y1), float(x2), float(y2))

    def circle(self, x, y, r, color):
        self.G.FillEllipse(self.D.SolidBrush(self._color(color)), float(x - r), float(y - r), float(2 * r), float(2 * r))

    def pill(self, x, y, w, h, color, radius=None):
        """Rectángulo redondeado; sin radio, píldora."""
        d = float(min(h, w, 2 * radius if radius else h))
        path = self.D2.GraphicsPath()
        for ax, ay, start in ((x, y, 180), (x + w - d, y, 270), (x + w - d, y + h - d, 0), (x, y + h - d, 90)):
            path.AddArc(float(ax), float(ay), d, d, float(start), 90.0)
        path.CloseFigure()
        self.G.FillPath(self.D.SolidBrush(self._color(color)), path)

    def vinyl(self, x, y, r, accent=(143, 139, 255)):
        """El disco de la marca (logo-mark, medidas sobre radio 23)."""
        s = r / 23
        self.circle(x, y, r, (255, 255, 255, 80))
        self.circle(x, y, r - max(1.0, s), (11, 10, 14))
        self.circle(x, y, 15 * s, (45, 43, 49))
        self.circle(x, y, 13.8 * s, (11, 10, 14))
        self.circle(x, y, 8.5 * s, accent)
        self.circle(x, y, max(1.0, 1.8 * s), (19, 16, 24))

    def wordmark(self, x, cy, size):
        """FLACo! con la «o» en el color de acento. Devuelve dónde termina."""
        font = self.D.Font("Segoe UI Black", float(size * self.k), self.D.FontStyle.Regular, self.D.GraphicsUnit.Pixel)
        fmt = self.D.StringFormat.GenericTypographic
        for part, color in (("FLAC", (245, 241, 249)), ("o", (143, 139, 255)), ("!", (245, 241, 249))):
            box = self.G.MeasureString(part, font, 10000, fmt)
            self.G.DrawString(part, font, self.D.SolidBrush(self._color(color)), float(x), float(cy - box.Height / 2), fmt)
            x += box.Width
        font.Dispose()
        return x

    def icon(self, name, cx, cy, size, color):
        s = size / 24

        def pt(p):
            return self.D.PointF(float(cx + (p[0] - 12) * s), float(cy + (p[1] - 12) * s))
        path = self.D2.GraphicsPath()
        for start, segments, closed in figures(ICONS[name]):
            path.StartFigure()
            last = start
            for seg in segments:
                if len(seg) == 1:
                    path.AddLine(pt(last), pt(seg[0]))
                else:
                    path.AddBezier(pt(last), pt(seg[0]), pt(seg[1]), pt(seg[2]))
                last = seg[-1]
            if closed:
                path.CloseFigure()
        if name in FILLED:
            self.G.FillPath(self.D.SolidBrush(self._color(color)), path)
        else:
            self.G.DrawPath(self._pen(color, 1.8 * s), path)

    def text(self, text, x, cy, color=(255, 255, 255), size=13, bold=False, align="left"):
        style = self.D.FontStyle.Bold if bold else self.D.FontStyle.Regular
        font = self.D.Font("Segoe UI", float(size * self.k), style, self.D.GraphicsUnit.Pixel)
        box = self.G.MeasureString(text, font)
        x -= box.Width / 2 if align == "center" else box.Width if align == "right" else 0
        if sum(color[:3]) > 300:
            self.G.DrawString(text, font, self.D.SolidBrush(self._color((0, 0, 0, 170))), float(x + self.k), float(cy - box.Height / 2 + self.k))
        self.G.DrawString(text, font, self.D.SolidBrush(self._color(color)), float(x), float(cy - box.Height / 2))
        font.Dispose()
