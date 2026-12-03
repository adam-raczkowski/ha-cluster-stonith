# -*- coding: utf-8 -*-
"""Minimalna biblioteka do rysunkow technicznych w SVG."""

INK   = "#1A1A1A"
GREY  = "#7A7A7A"
LGREY = "#C9C9C9"
XLGREY= "#E8E8E8"
RED   = "#C62828"
BLK   = "#1A1A1A"
BLUE  = "#1565C0"
ORNG  = "#E07B00"
GRN   = "#2E7D32"
PURP  = "#6A1B9A"
YEL   = "#F9A825"
PAPER = "#FFFFFF"
TINT  = "#F4F6F8"

FONT  = "Helvetica, Arial, 'DejaVu Sans', sans-serif"
MONO  = "'DejaVu Sans Mono', 'Courier New', monospace"


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


class Doc:
    def __init__(self, w, h, bg=PAPER):
        self.w, self.h = w, h
        self.parts = []
        self.defs = []
        self.parts.append(
            f'<rect x="0" y="0" width="{w}" height="{h}" fill="{bg}"/>')

    # ---------- prymitywy ----------
    def line(self, x1, y1, x2, y2, c=INK, w=1.2, dash=None, cap="round", op=1.0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op != 1.0 else ""
        self.parts.append(
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
            f'stroke="{c}" stroke-width="{w}" stroke-linecap="{cap}"{d}{o}/>')

    def poly(self, pts, c=INK, w=1.2, dash=None, fill="none", cap="round", join="round", op=1.0):
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op != 1.0 else ""
        self.parts.append(
            f'<polyline points="{p}" fill="{fill}" stroke="{c}" stroke-width="{w}" '
            f'stroke-linecap="{cap}" stroke-linejoin="{join}"{d}{o}/>')

    def rect(self, x, y, w, h, c=INK, sw=1.2, fill="none", r=0, dash=None, op=1.0):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op != 1.0 else ""
        self.parts.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" '
            f'fill="{fill}" stroke="{c}" stroke-width="{sw}"{d}{o}/>')

    def circ(self, x, y, r, c=INK, sw=1.2, fill="none", op=1.0):
        o = f' opacity="{op}"' if op != 1.0 else ""
        self.parts.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" '
            f'stroke="{c}" stroke-width="{sw}"{o}/>')

    def dot(self, x, y, r=2.6, c=INK):
        self.parts.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{c}"/>')

    def txt(self, x, y, s, size=11, c=INK, anchor="start", font=FONT,
            weight="normal", rot=None, style="normal", ls=None):
        tr = f' transform="rotate({rot},{x:.2f},{y:.2f})"' if rot is not None else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.parts.append(
            f'<text x="{x:.2f}" y="{y:.2f}" font-family="{font}" font-size="{size}" '
            f'fill="{c}" text-anchor="{anchor}" font-weight="{weight}" '
            f'font-style="{style}"{l}{tr}>{esc(s)}</text>')

    def mono(self, x, y, s, size=10, c=INK, anchor="start", weight="normal", rot=None):
        self.txt(x, y, s, size, c, anchor, MONO, weight, rot)

    # ---------- zlozone ----------
    def arrow(self, x1, y1, x2, y2, c=INK, w=1.2, head=6, dash=None):
        import math
        self.line(x1, y1, x2, y2, c, w, dash)
        a = math.atan2(y2 - y1, x2 - x1)
        for s in (+1, -1):
            self.line(x2, y2,
                      x2 - head * math.cos(a - s * 0.42),
                      y2 - head * math.sin(a - s * 0.42), c, w)

    def dim_h(self, x1, x2, y, label, c=GREY, size=9, tick=4):
        self.line(x1, y - tick, x1, y + tick, c, 0.8)
        self.line(x2, y - tick, x2, y + tick, c, 0.8)
        self.arrow(x1, y, x2, y, c, 0.8, 5)
        self.arrow(x2, y, x1, y, c, 0.8, 5)
        self.rect((x1 + x2) / 2 - 20, y - 7, 40, 14, "none", 0, PAPER)
        self.txt((x1 + x2) / 2, y + 3.5, label, size, c, "middle")

    def dim_v(self, y1, y2, x, label, c=GREY, size=9, tick=4):
        self.line(x - tick, y1, x + tick, y1, c, 0.8)
        self.line(x - tick, y2, x + tick, y2, c, 0.8)
        self.arrow(x, y1, x, y2, c, 0.8, 5)
        self.arrow(x, y2, x, y1, c, 0.8, 5)
        self.rect(x - 8, (y1 + y2) / 2 - 20, 16, 40, "none", 0, PAPER)
        self.txt(x + 3.5, (y1 + y2) / 2, label, size, c, "middle", rot=-90)

    def callout(self, x, y, tx, ty, text, c=RED, size=9.5, anchor="start", w=1.0):
        self.line(x, y, tx, ty, c, w, dash="3 3")
        self.circ(x, y, 2.4, c, w, c)
        self.txt(tx, ty, text, size, c, anchor, weight="bold")

    def frame_title(self, x, y, w, title, sub=None):
        self.line(x, y, x + w, y, INK, 2.0)
        self.txt(x, y - 9, title, 15, INK, weight="bold", ls="0.4")
        if sub:
            self.txt(x + w, y - 9, sub, 10, GREY, anchor="end")

    def save(self, path):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" '
                f'height="{self.h}" viewBox="0 0 {self.w} {self.h}">')
        defs = ("<defs>" + "".join(self.defs) + "</defs>") if self.defs else ""
        with open(path, "w", encoding="utf-8") as f:
            f.write(head + defs + "".join(self.parts) + "</svg>")
        return path


def legend(d, x, y, items, size=9.5, gap=15, swatch=22, title=None):
    """items: list of (color, label, dash|None)"""
    yy = y
    if title:
        d.txt(x, yy, title, 10, GREY, weight="bold", ls="0.5")
        yy += 14
    for col, lab, dash in items:
        d.line(x, yy - 3.5, x + swatch, yy - 3.5, col, 2.4, dash)
        d.txt(x + swatch + 8, yy, lab, size, INK)
        yy += gap
    return yy


def stamp(d, nr, title, sub=""):
    """Ramka rysunku + tabliczka."""
    m = 18
    d.rect(m, m, d.w - 2 * m, d.h - 2 * m, INK, 1.4)
    bh, bw = 46, 430
    bx, by = d.w - m - bw, d.h - m - bh
    d.rect(bx, by, bw, bh, INK, 1.4, PAPER)
    d.line(bx + 62, by, bx + 62, by + bh, INK, 1.4)
    d.txt(bx + 31, by + 30, nr, 19, INK, "middle", weight="bold")
    d.txt(bx + 74, by + 20, title, 11.5, INK, weight="bold")
    d.txt(bx + 74, by + 35, sub, 9, GREY)
    return m
