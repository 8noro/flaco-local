"""Íconos de FLACo! (los mismos trazos que IC en modern.html) para el OSD del DVD."""
import math
import re

ICONS = {
    "back": "M15 6l-6 6 6 6",
    "home": "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
    "menu": "M4 6h16M4 12h16M4 18h9",
    "audio": "M4 20v-4M9 20v-8M14 20V8M19 20V4",
    "subs": "M4 5a1 1 0 011-1h14a1 1 0 011 1v10a1 1 0 01-1 1H9l-5 4zM8 8.5h8M8 12h5",
    "angle": "M4 6.5h16a1 1 0 011 1V17a1 1 0 01-1 1H4a1 1 0 01-1-1V7.5a1 1 0 011-1zM8 21h8M12 18v3M10.5 9.5l4 2.3-4 2.3z",
    "vol": "M11 5L6 9H3v6h3l5 4zM15.5 8.5a5 5 0 010 7M18.5 5.5a9 9 0 010 13",
    "mute": "M11 5L6 9H3v6h3l5 4zM22 9l-6 6M16 9l6 6",
    "full": "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
    "play": "M8 5v14l11-7z",
    "pause": "M6 5h4v14H6zM14 5h4v14h-4z",
    "next": "M6 18l8.5-6L6 6zM16 6h2v12h-2z",
    "prev": "M18 6l-8.5 6 8.5 6zM6 6h2v12H6z",
}
FILLED = {"play", "pause", "next", "prev"}

def _arc(x1, y1, rx, ry, large, sweep, x2, y2):
    """Arco SVG (sin rotación) convertido a curvas Bézier."""
    px, py = (x1 - x2) / 2, (y1 - y2) / 2
    grow = max(1.0, math.sqrt(px * px / (rx * rx) + py * py / (ry * ry)))
    rx, ry = rx * grow, ry * grow
    den = rx * rx * py * py + ry * ry * px * px
    k = math.sqrt(max(0.0, rx * rx * ry * ry - den) / den) * (-1 if large == sweep else 1)
    qx, qy = k * rx * py / ry, -k * ry * px / rx
    cx, cy = qx + (x1 + x2) / 2, qy + (y1 + y2) / 2
    a = math.atan2((py - qy) / ry, (px - qx) / rx)
    d = math.atan2((-py - qy) / ry, (-px - qx) / rx) - a
    if sweep and d < 0:
        d += 2 * math.pi
    if not sweep and d > 0:
        d -= 2 * math.pi
    n = max(1, math.ceil(abs(d) / (math.pi / 2) - 1e-6))
    step, t = d / n, 4 / 3 * math.tan(d / n / 4)
    for _ in range(n):
        c, s, c2, s2 = math.cos(a), math.sin(a), math.cos(a + step), math.sin(a + step)
        yield [(cx + rx * (c - t * s), cy + ry * (s + t * c)),
               (cx + rx * (c2 + t * s2), cy + ry * (s2 - t * c2)), (cx + rx * c2, cy + ry * s2)]
        a += step

def figures(d):
    """[(punto inicial, [tramos], cerrada)]; tramo = 1 punto (recta) o 3 (curva)."""
    tokens = re.findall(r"[A-Za-z]|-?(?:\d*\.\d+|\d+)", d)
    out, i, cmd, x, y = [], 0, "", 0.0, 0.0

    def num():
        nonlocal i
        i += 1
        return float(tokens[i - 1])

    def flag():                    # las banderas del arco pueden venir pegadas ("010")
        nonlocal i
        t = tokens[i]
        if len(t) > 1 and t[0] in "01" and t[1] != ".":
            tokens[i] = t[1:]
        else:
            i += 1
        return int(t[0])

    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        c, rel = cmd.upper(), cmd.islower()
        bx, by = (x, y) if rel else (0.0, 0.0)
        if c == "Z":
            out[-1][2] = True
            x, y = out[-1][0]
            cmd = ""
        elif c == "M":
            x, y = bx + num(), by + num()
            out.append([(x, y), [], False])
            cmd = "l" if rel else "L"
        elif c in "LHV":
            if c != "V":
                x = bx + num()
            if c != "H":
                y = by + num()
            out[-1][1].append([(x, y)])
        elif c == "C":
            pts = [(bx + num(), by + num()) for _ in range(3)]
            out[-1][1].append(pts)
            x, y = pts[-1]
        elif c == "A":
            rx, ry, _ = num(), num(), num()
            large, sweep = flag(), flag()
            ex, ey = bx + num(), by + num()
            out[-1][1].extend(_arc(x, y, rx, ry, large, sweep, ex, ey))
            x, y = ex, ey
        else:
            raise ValueError(f"comando SVG no soportado: {cmd}")
    return out
