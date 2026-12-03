"""Mini-biblioteka SVG odwzorowująca styl rysunków STONITH ESP32 rev. 1.0 (svgkit)."""
import cairosvg

SANS = "Helvetica, Arial, 'DejaVu Sans', sans-serif"
MONO = "'DejaVu Sans Mono', 'Courier New', monospace"

INK, GREY, LGREY = "#1A1A1A", "#7A7A7A", "#D9D9D9"
RED, BLUE, ORANGE, GREEN, PURPLE = "#C62828", "#1565C0", "#E07B00", "#2E7D32", "#6A1B9A"
BROWN_T = "#8A5200"            # tekst modułu przekaźników
PANEL, WARN = "#F4F6F8", "#FFF6F6"
WHITE = "#FFFFFF"

# kolory nowe w rev. 2.0
C33 = "#AD1457"                # szyna / przewód 3V3
TEAL = "#00838F"               # wyjścia transoptorów -> GPIO
LOOP = "#6D4C41"               # obwód diody węzła (strona izolowana)
NEWHL = "#FFF3B0"              # podświetlenie nowych elementów
P_BLUE, P_ORNG = "#1F5FBF", "#E07B00"   # pary skrętki
DELL = {"czarny": "#222222", "żółty": "#E6C200", "niebieski": "#2E6FD8",
        "czerwony": "#D23A2A", "pomarańczowy": "#F08A24"}


def f(v):
    return f"{v:.2f}" if isinstance(v, float) else str(v)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Doc:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.e = []

    # --- prymitywy -------------------------------------------------------
    def raw(self, s):
        self.e.append(s)

    def line(self, x1, y1, x2, y2, c=INK, w=1.4, dash=None, cap="round"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.e.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{c}" '
                      f'stroke-width="{w}" stroke-linecap="{cap}"{d}/>')

    def poly(self, pts, c=INK, w=1.6, dash=None, fill="none", cap="round", op=None):
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op else ""
        self.e.append(f'<polyline points="{p}" fill="{fill}" stroke="{c}" stroke-width="{w}" '
                      f'stroke-linecap="{cap}" stroke-linejoin="round"{d}{o}/>')

    def path(self, d_, c=INK, w=1.6, fill="none", dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.e.append(f'<path d="{d_}" fill="{fill}" stroke="{c}" stroke-width="{w}" '
                      f'stroke-linejoin="round" stroke-linecap="round"{d}/>')

    def rect(self, x, y, w, h, fill=WHITE, c=INK, sw=1.4, r=0, dash=None, op=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        o = f' opacity="{op}"' if op else ""
        st = "none" if c is None else c
        self.e.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" '
                      f'fill="{fill}" stroke="{st}" stroke-width="{sw}"{d}{o}/>')

    def circ(self, x, y, r, fill=WHITE, c=INK, sw=1.4):
        st = "none" if c is None else c
        self.e.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" stroke="{st}" stroke-width="{sw}"/>')

    def dot(self, x, y, c=INK, r=3.6):
        self.circ(x, y, r, c, c, 0)

    def txt(self, x, y, s, size=9.5, c=INK, anchor="start", weight="normal", italic=False,
            ls=None, mono=False, rot=None):
        l = f' letter-spacing="{ls}"' if ls else ""
        t = f' transform="rotate({rot},{x:.2f},{y:.2f})"' if rot is not None else ""
        self.e.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="{MONO if mono else SANS}" '
                      f'font-size="{size}" fill="{c}" text-anchor="{anchor}" font-weight="{weight}" '
                      f'font-style="{"italic" if italic else "normal"}"{l}{t}>{esc(s)}</text>')

    def arrow(self, x1, y1, x2, y2, c=INK, w=1.4, head=7):
        import math
        self.line(x1, y1, x2, y2, c, w)
        a = math.atan2(y2 - y1, x2 - x1)
        for s in (0.42, -0.42):
            self.line(x2, y2, x2 - head * math.cos(a + s), y2 - head * math.sin(a + s), c, w)

    def gnd(self, x, y, c=INK):
        self.line(x, y, x, y + 10, c, 1.4)
        self.line(x - 13, y + 10, x + 13, y + 10, c, 2.2)
        self.line(x - 8.5, y + 15, x + 8.5, y + 15, c, 1.8)
        self.line(x - 4, y + 20, x + 4, y + 20, c, 1.8)

    def pwr(self, x, y, label, c=RED):
        self.line(x, y, x, y - 13, c, 1.4)
        self.poly([(x - 9, y - 13), (x, y - 22), (x + 9, y - 13)], c, 1.8)
        self.txt(x, y - 30, label, 9.5, c, "middle", "bold")

    # --- elementy arkusza ------------------------------------------------
    def frame(self, rys, title, sub):
        W, H = self.w, self.h
        self.rect(18.0, 18.0, W - 36.0, H - 36.0, "none", INK, 1.4)
        tx, ty = W - 448.0, H - 64.0
        self.rect(tx, ty, 430.0, 46.0, WHITE, INK, 1.4)
        self.line(tx + 62, ty, tx + 62, ty + 46, INK, 1.4)
        self.txt(tx + 31, ty + 30, rys, 19 if len(rys) <= 6 else 15.5, INK, "middle", "bold")
        self.txt(tx + 74, ty + 20, title, 11.5, INK, weight="bold")
        self.txt(tx + 74, ty + 35, sub, 9, GREY)

    def header(self, title, sub, x2=1000.0):
        self.txt(50.0, 62.0, title, 22, INK, weight="bold", ls="1.0")
        self.txt(50.0, 84.0, sub, 11.5, GREY)
        self.line(50.0, 96.0, x2, 96.0, INK, 1.6)

    def section(self, x, y, x2, s, c=INK):
        self.txt(x, y, s, 12.5, c, weight="bold", ls="0.5")
        self.line(x, y + 8, x2, y + 8, c, 1.4)

    def svg(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" '
                f'viewBox="0 0 {self.w} {self.h}"><rect x="0" y="0" width="{self.w}" height="{self.h}" fill="#FFFFFF"/>'
                + "".join(self.e) + "</svg>")

    def save(self, base):
        s = self.svg()
        open(base + ".svg", "w", encoding="utf-8").write(s)
        cairosvg.svg2pdf(bytestring=s.encode(), write_to=base + ".pdf")
        cairosvg.svg2png(bytestring=s.encode(), write_to=base + ".png", output_width=2600)
