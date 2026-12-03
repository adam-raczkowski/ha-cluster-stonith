"""Podkłada siatkę jak w trybie ciemnym draw.io (tło #1D1D1D, co 24 px, co czwarta linia jaśniejsza)
pod przezroczysty eksport mapy sieci.

Użycie: python3 siatka.py ../mapa-sieci-plakat.png mapa-sieci.png
Eksport wejściowy: drawio -x --theme dark -t -s 4 -b 20 -o mapa-sieci-plakat.png mapa-sieci-plakat.drawio
"""
import sys
from PIL import Image, ImageDraw

m = Image.open(sys.argv[1]).convert("RGBA")
W, H = m.size
bg = Image.new("RGBA", (W, H), (29, 29, 29, 255))
d = ImageDraw.Draw(bg)
for axis, n in ((0, W), (1, H)):
    i, v = 0, 0
    while v < n:
        major = i % 4 == 0
        c, w = ((46, 46, 46), 2) if major else ((35, 35, 35), 1)
        d.line([(v, 0), (v, H)] if axis == 0 else [(0, v), (W, v)], fill=c, width=w)
        v += 24
        i += 1
bg.alpha_composite(m)
bg.convert("RGB").save(sys.argv[2], optimize=True)
