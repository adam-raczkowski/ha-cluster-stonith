"""Renderuje plakat do PDF (A3) i PNG (2x). Użycie: python3 render.py plakat.html ../plakat-poziomy-RRRR-MM-DD
albo: python3 render.py plakat-pionowy.html ../plakat-pionowy-RRRR-MM-DD (nazwa z "pion" = A3 pionowo)
Wymaga: pip install playwright (Chromium), czcionka Inter w systemie."""
import sys, pathlib
from playwright.sync_api import sync_playwright

src = pathlib.Path(sys.argv[1]).resolve()
out = pathlib.Path(sys.argv[2])
pion = "pion" in out.name  # plakat-pionowy-* -> A3 pionowo
W, H = (1123, 1587) if pion else (1587, 1123)
PW, PH = ("297mm", "420mm") if pion else ("420mm", "297mm")
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
    pg.goto(src.as_uri())
    pg.wait_for_load_state("networkidle")
    pg.evaluate("document.fonts.ready")
    # kontrola przepełnień: elementy, których treść wystaje poza ramkę
    over = pg.evaluate("""() => [...document.querySelectorAll('section, .card, .chart, main, .right, .col')]
      .filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1)
      .map(e => (e.className || e.tagName) + ' ' + e.scrollHeight + '/' + e.clientHeight)""")
    print("przepełnienia:", over)
    print("body:", pg.evaluate("[document.body.scrollWidth, document.body.scrollHeight]"))
    pg.screenshot(path=str(out.with_suffix(".png")))
    pg.pdf(path=str(out.with_suffix(".pdf")), width=PW, height=PH, print_background=True,
           prefer_css_page_size=True)
    b.close()
