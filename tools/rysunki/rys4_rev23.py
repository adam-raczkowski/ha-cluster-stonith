#!/usr/bin/env python3
"""RYS. 4 rev. 2.3 — podłączenie węzła przewodami ż-m na PWR_SW.
Poprawka po pomiarze na node1: pin 2 = masa (ciągłość z obudową), pin 1 = sygnał, zwarcie 1–2 = start."""
from kit import *

d = Doc(1700, 1060)
d.rect(-600, -600, 2900, 2260, WHITE, None, 0)
d.frame("RYS. 4", "STONITH ESP32 — podłączenie węzła",
        "Przewody ż-m na PWR_SW + zacisk ARK · rev. 2.3")
d.header("PODŁĄCZENIE WĘZŁA — PRZEWODY ŻEŃSKO-MĘSKIE NA PWR_SW",
         "Bez lutowania, bez cięcia, bez zakupów · wtyczka Della odpięta i odłożona · "
         "urządzenie STONITH bez zmian · zastępuje rev. 1.0–2.2", 1000.0)

PCB, PCB_D = "#2E8B57", "#1F6B3A"
J1, J2 = "#7B1FA2", "#2E7D32"     # przewód ż-m z pinu 1 (sygnał), z pinu 2 (masa)


def pair_line(pts, col, white=False, w=3.2):
    d.poly(pts, col, w)
    if white:
        d.poly(pts, WHITE, w * 0.45, dash="4 5")


def ark(x, y, w, h):
    d.rect(x + 3, y + 3, w, h, "#00000022", None, 0, r=3)
    d.rect(x, y, w, h, "#2F6FB3", "#174A80", 1.6, r=3)
    cx = (x + w * 0.27, x + w * 0.73)
    for c in cx:
        d.circ(c, y + h * 0.36, h * 0.2, "#C9C9C9", "#555555", 1.3)
        d.line(c - h * 0.13, y + h * 0.36, c + h * 0.13, y + h * 0.36, "#555555", 2)
        d.rect(c - h * 0.17, y + h - h * 0.3, h * 0.34, h * 0.22, "#111111", "#000000", 1.0, r=2)
    return cx, y + h - h * 0.08


POS = {5: (1, 0), 3: (1, 1), 1: (1, 2), 6: (0, 0), 4: (0, 1), 2: (0, 2)}


def header(cx, cy, cell, used):
    """PWR_SW jak na płycie: prawa kolumna 5/3/1 od góry, lewa 6/4/2."""
    w, h = 2 * cell + 14, 3 * cell + 14
    d.rect(cx - w / 2 + 3, cy - h / 2 + 3, w, h, "#00000025", None, 0, r=4)
    d.rect(cx - w / 2, cy - h / 2, w, h, "#2B2B2B", "#111111", 1.6, r=4)
    out = {}
    for n, (col, row) in POS.items():
        x, y = cx - cell / 2 + col * cell, cy - cell + row * cell
        out[n] = (x, y)
        if n == 5:
            d.line(x - 7, y - 7, x + 7, y + 7, RED, 2.6); d.line(x - 7, y + 7, x + 7, y - 7, RED, 2.6)
            continue
        if n in used:
            d.circ(x, y, cell * 0.3, "#FFD24D", "#C9A227", 2.2)
        else:
            d.circ(x, y, cell * 0.22, "#6A6A6A", "#8A8A8A", 1.4)
        d.txt(x, y + 4.5, str(n), 11 if n in used else 9.5, INK if n in used else "#CFCFCF", "middle", "bold")
    return out


def plug(cx, cy, cell):
    """Wtyczka Della od strony otworów — numeracja liczona tak samo od zaślepionego otworu."""
    w, h = 2 * cell + 12, 3 * cell + 12
    d.rect(cx - w / 2 + 2, cy - h / 2 + 2, w, h, "#00000022", None, 0, r=4)
    d.rect(cx - w / 2, cy - h / 2, w, h, "#ECECEC", "#555555", 1.5, r=4)
    mirror = {5: (0, 0), 3: (0, 1), 1: (0, 2), 6: (1, 0), 4: (1, 1), 2: (1, 2)}   # lustro widoku płyty
    for n, (col, row) in mirror.items():
        x, y = cx - cell / 2 + col * cell, cy - cell + row * cell
        s = cell * 0.62
        if n == 5:
            d.rect(x - s / 2, y - s / 2, s, s, "#9E9E9E", RED, 1.6, r=2)
            d.line(x - 5, y - 5, x + 5, y + 5, RED, 2.2); d.line(x - 5, y + 5, x + 5, y - 5, RED, 2.2)
            continue
        d.rect(x - s / 2, y - s / 2, s, s, "#1A1A1A", "#000000", 1.0, r=2)
        d.txt(x, y + 4, str(n), 9.5, WHITE, "middle", "bold")


# ============================ A: trasa =================================================
d.section(50.0, 140.0, 900.0, "A   TRASA (node1; node2 identycznie z K2)")
d.rect(60, 172, 170, 104, "#FBEBD2", "#8A5200", 1.8, r=4)
d.txt(145, 190, "URZĄDZENIE STONITH", 9.5, "#8A5200", "middle", "bold")
d.txt(145, 203, "bez zmian", 8.5, "#8A5200", "middle")
for i, (lab, use) in enumerate((("NC", False), ("COM", True), ("NO", True))):
    d.txt(96 + i * 34, 220, lab, 8, "#8A5200" if use else "#B0A090", "middle", "bold")
d.rect(78, 226, 104, 28, "#3A4E86", INK, 1.4, r=2)
for i, use in enumerate((False, True, True)):
    d.circ(96 + i * 34, 240, 6, "#7E90C4" if use else "#B9C1D9", "#1E2C52", 1.2)
d.txt(190, 244, "K1", 10, "#8A5200", weight="bold")
pair_line([(130, 240), (130, 320), (560, 320), (560, 286)], P_BLUE, True)
pair_line([(164, 240), (164, 306), (602, 306), (602, 286)], P_BLUE)
d.rect(250, 298, 150, 30, "#ECEFF1", "#90A4AE", 1.2, r=15, op=0.6)
d.txt(325, 292, "skrętka — tylko para niebieska", 9, INK, "middle", "bold")
d.txt(325, 344, "pozostałe 3 pary nieużywane", 8.5, GREY, "middle")
d.line(450, 172, 450, 352, GREY, 1.6, dash="6 4")
d.txt(450, 166, "obudowa węzła · przepust", 8.5, GREY, "middle")
cxA, yA = ark(540, 236, 84, 44)
d.txt(582, 230, "ARK", 9, "#174A80", "middle", "bold")
d.txt(668, 194, "2 przewody żeńsko-męskie", 8.5, INK, "middle", "bold")
d.rect(690, 238, 200, 112, PCB, PCB_D, 1.6, r=4)
d.txt(790, 340, "PŁYTA — złącze PWR_SW", 8.5, WHITE, "middle", "bold")
hp = header(734, 290, 22, used=(1, 2))
(p1x, p1y), (p2x, p2y) = hp[1], hp[2]
d.poly([(cxA[0] + 4, 238), (cxA[0] + 4, 204), (776, 204), (776, p1y), (p1x + 8, p1y)], J1, 2.8)
d.poly([(cxA[1] + 4, 238), (cxA[1] + 4, 218), (700, 218), (700, p2y), (p2x - 8, p2y)], J2, 2.8)
for (px_, py_), col in (((p1x, p1y), J1), ((p2x, p2y), J2)):
    d.rect(px_ - 8, py_ - 8, 16, 16, "#111111", col, 2.0, r=2)
d.txt(p1x, p1y + 3.5, "1", 8, WHITE, "middle", "bold"); d.txt(p2x, p2y + 3.5, "2", 8, WHITE, "middle", "bold")
d.rect(810, 256, 70, 60, "#1A1A1A", "#000000", 1.2, r=3, dash="4 3")
d.txt(845, 280, "wtyczka", 8, "#BBBBBB", "middle")
d.txt(845, 292, "Della", 8, "#BBBBBB", "middle")
d.txt(845, 304, "odłożona", 8, "#BBBBBB", "middle")

ty = 382
cols = (60, 230, 360, 640, 720)
for x, h in zip(cols, ("ŻYŁA SKRĘTKI", "W STONITH", "W ZACISKU ARK (węzeł)", "PIN", "FUNKCJA")):
    d.txt(x, ty, h, 8.5, GREY, weight="bold", ls="0.4")
d.line(60, ty + 6, 900, ty + 6, GREY, 0.9)
rows = [(True, "biało-niebieski", "K1  COM", "zacisk 1 + przewód ż-m z pinu 1", "1", "sygnał przycisku"),
        (False, "niebieski", "K1  NO", "zacisk 2 + przewód ż-m z pinu 2", "2", "masa (ciągłość z obudową)")]
for i, (wh, a, b, c, p, f_) in enumerate(rows):
    y = ty + 24 + i * 22
    if i % 2 == 0:
        d.rect(60, y - 14, 840, 22, "#F3F3F3", None, 0)
    pair_line([(62, y - 4), (86, y - 4)], P_BLUE, wh, 4)
    d.txt(92, y, a, 9.4, INK, weight="bold")
    d.txt(cols[1], y, b, 9.4, INK, mono=True)
    d.txt(cols[2], y, c, 9.4, INK)
    d.txt(cols[3], y, p, 9.4, INK, weight="bold")
    d.txt(cols[4], y, f_, 9.4, INK)
d.txt(60, ty + 72, "Polaryzacja pary dowolna — przekaźnik tylko zwiera pin 1 z pinem 2, tak jak przycisk.", 9, GREY)
d.txt(60, ty + 86, "Kolory przewodów ż-m dowolne — oznacz je taśmą: „1”, „2”.", 9, GREY)

# ============================ B: które piny ==========================================
bx = 940.0
d.section(bx, 140.0, 1650.0, "B   KTÓRE PINY (PWR_SW, widok z góry jak na płycie)")
hb = header(bx + 150, 300, 56, used=(1, 2))
d.txt(bx + 150, 196, "↑ zworka PSWD", 9, GREY, "middle")
d.txt(bx + 150, 410, "↓ gniazda RAM", 9, GREY, "middle")
d.txt(bx + 52, 304, "← FAN_CPU", 9, GREY, "end")
d.txt(bx + 250, 304, "krawędź płyty →", 9, GREY)
d.arrow(bx + 248, 218, hb[5][0] + 18, hb[5][1] - 14, RED, 1.6)
d.txt(bx + 252, 216, "KLUCZ — brak pinu (5)", 9.5, RED, weight="bold")
d.txt(bx + 80, 360, "2 = masa", 10.5, J2, "end", "bold")
d.txt(bx + 80, 373, "ciągłość z obudową", 8.2, GREY, "end")
d.txt(bx + 222, 360, "1 = sygnał", 10.5, J1, weight="bold")
d.txt(bx + 222, 373, "zwarcie z 2 = start", 8.2, GREY)
tx = bx + 380
for i, (s, c, b) in enumerate((
        ("Licz od klucza:", INK, True),
        ("róg bez pinu = 5,", INK, False),
        ("w tym samym rzędzie dalej 3, na końcu 1,", INK, False),
        ("drugi rząd naprzeciwko: 6, 4, 2.", INK, False),
        ("", INK, False),
        ("Żółte = wpinasz: 1 = sygnał, 2 = masa.", INK, True),
        ("Szare = nie ruszasz.", GREY, False),
        ("", INK, False),
        ("node1 (990) — POTWIERDZONE pomiarem:", GREEN, True),
        ("pin 2 — ciągłość z obudową (masa),", GREEN, False),
        ("zwarcie 1–2 — komputer startuje.", GREEN, False),
        ("node2 (9010): te same 2 sprawdzenia", RED, True),
        ("przed podłączeniem.", RED, False),
        ("", INK, False),
        ("Przycisk na froncie nie działa, dopóki wtyczka", GREY, False),
        ("Della leży odpięta — węzeł włączasz akcją on.", GREY, False))):
    d.txt(tx, 200 + i * 16.5, s, 9.6, c, weight="bold" if b else "normal")

# ============================ C: detal ===============================================
cy0 = 500.0
d.section(50.0, cy0, 1650.0, "C   DETAL — PRZEWODY NA PINACH I ZACISK ARK")
hc = header(250, cy0 + 150, 50, used=(1, 2))
for n, col in ((1, J1), (2, J2)):
    x, y = hc[n]
    d.rect(x - 14, y - 14, 28, 28, "#111111", col, 2.4, r=3)
    d.txt(x, y + 5, str(n), 12, WHITE, "middle", "bold")
d.txt(250, cy0 + 40, "1 i 2 — naprzeciwko siebie, nie obok w rzędzie", 9, INK, "middle", "bold")
d.txt(250, cy0 + 56, "PWR_SW z wpiętymi przewodami", 9.5, INK, "middle", "bold")
cxC, yC = ark(620, cy0 + 70, 220, 110)
d.txt(cxC[0], cy0 + 46, "sygnał · pin 1", 8.8, J1, "middle", "bold")
d.txt(cxC[1], cy0 + 46, "masa · pin 2", 8.8, J2, "middle", "bold")
d.txt(cxC[0], cy0 + 62, "ZACISK 1", 10, INK, "middle", "bold")
d.txt(cxC[1], cy0 + 62, "ZACISK 2", 10, INK, "middle", "bold")
x1, y1 = hc[1]; x2, y2 = hc[2]
d.poly([(x1 + 14, y1), (420, y1), (420, cy0 + 236), (cxC[0] - 6, cy0 + 236), (cxC[0] - 6, yC - 8)], J1, 3.2)
d.poly([(x2, y2 + 14), (x2, cy0 + 262), (cxC[1] - 6, cy0 + 262), (cxC[1] - 6, yC - 8)], J2, 3.2)
d.rect(cxC[1] - 10, cy0 + 211, 8, 14, WHITE, None, 0)            # przeskok zielonego pod b-niebieskim
pair_line([(cxC[0] + 6, yC - 8), (cxC[0] + 6, cy0 + 218), (960, cy0 + 218)], P_BLUE, True)
pair_line([(cxC[1] + 8, yC - 8), (cxC[1] + 8, cy0 + 204), (960, cy0 + 204)], P_BLUE)
d.txt(966, cy0 + 208, "niebieski → K1 NO", 9.5, P_BLUE, weight="bold")
d.txt(966, cy0 + 222, "biało-niebieski → K1 COM", 9.5, P_BLUE, weight="bold")
d.txt(430, cy0 + 230, "przewód ż-m z pinu 1 — sygnał", 8.8, J1, weight="bold")
d.txt(430, cy0 + 256, "przewód ż-m z pinu 2 — masa", 8.8, J2, weight="bold")
d.txt(852, cy0 + 110, "w każdym zacisku oba końce", 8.8, GREY)
d.txt(852, cy0 + 123, "razem, śruba dokręcona", 8.8, GREY)

kx = 1150.0
d.txt(kx, cy0 + 38, "JAK TO ZROBIĆ", 10, INK, weight="bold", ls="0.4")
d.line(kx, cy0 + 44, 1650, cy0 + 44, GREY, 0.9)
ks = [
    ("Wtyczkę Della zdejmij z PWR_SW, odłóż w obudowie.", INK),
    ("Przewód ż-m na pin 1, drugi na pin 2.", INK),
    ("Pociągnij lekko każdy — nie może zejść.", INK),
    ("ZACISK 1: męski koniec z pinu 1 + b-niebieski.", INK),
    ("ZACISK 2: męski koniec z pinu 2 + niebieski.", INK),
    ("Nóżki ARK obetnij albo owiń taśmą.", RED),
    ("  Nóżka zacisku 1 na blasze = wciśnięty przycisk.", RED),
    ("ARK przywiąż opaską, żeby nie latał.", INK),
    ("Skrętkę przez przepust, odciąż opaską.", INK),
]
y = cy0 + 64
n = 0
for s, c in ks:
    if not s.startswith("  "):
        n += 1
        d.txt(kx, y, f"{n}.", 9.4, c, weight="bold")
    d.txt(kx + 18, y, s.strip(), 9.3, c, weight="bold" if c == RED else "normal")
    y += 19

# ============================ D: test ================================================
dy = 840.0
d.section(50.0, dy, 860.0, "D   TEST (jeden węzeł)")
es = [
    ("pcs node standby nodeX. Węzeł wyłączony, 230 V wpięte.", INK),
    ("Zetknij na chwilę wolne końce pary niebieskiej (przed wkręceniem do K1) → węzeł startuje.", INK),
    ("Odczekaj 2 minuty, zrób ping węzła.", INK),
    ("Ping odpowiada → gotowe, nic więcej nie podłączasz.", GREEN),
    ("Brak pingu → BIOS czeka na F1, bo nie widzi panelu przedniego → panel E.", RED),
    ("W STONITH: biało-niebieski → K1 COM, niebieski → K1 NO (node2: K2). Akcje on i off z API. "
     "pcs node unstandby nodeX.", INK),
]
y = dy + 30
for i, (s, c) in enumerate(es):
    words, line, lines = s.split(), "", []
    for w_ in words:
        if len(line) + len(w_) + 1 > 118:
            lines.append(line); line = w_
        else:
            line = (line + " " + w_).strip()
    lines.append(line)
    d.txt(50, y, f"{i + 1}.", 9.4, c, weight="bold")
    for j, ln in enumerate(lines):
        d.txt(68, y + j * 14, ln, 9.2, c, weight="bold" if c in (RED, GREEN) else "normal")
    y += 14 * len(lines) + 6

# ============================ E: tylko gdy brak pingu ================================
ex = 890.0
d.section(ex, dy, 1650.0, "E   TYLKO GDY BRAK PINGU — KTÓRY PIN DOŁOŻYĆ")
plug(950, 924, 25)
d.txt(950, 868, "wtyczka Della", 8.5, INK, "middle", "bold")
d.txt(950, 980, "od strony otworów", 8, GREY, "middle")
sx = 1030
d.txt(sx, 868, "Bez prądu, wtyczka Della w ręku, otworami do siebie. Zaślepiony otwór w lewym górnym rogu → numery jak na rysunku.",
      9.2, INK, weight="bold")
d.txt(sx, 882, "Multimetr na ciągłość — sondy tylko przykładaj do otworów, nie wciskaj.", 9.2, GREY)
st = [
    ("Kontrola: przycisk wciśnięty, sondy na 1 i 2 → piszczy.", INK),
    ("Przycisk puszczony: sonda na 2, drugą dotykaj 3, 4, 6. Piszczy → ten pin na płycie → ZACISK 2.", INK),
    ("Nic? Sonda na 1, dotykaj 3, 4, 6. Piszczy → ten pin na płycie → ZACISK 1.", INK),
    ("Nic nie piszczy → w kablu nie ma mostka, napisz.", RED),
    ("Trzeci przewód ż-m wpięty → powtórz test D (kroki 2–4).", INK),
]
for i, (s, c) in enumerate(st):
    yy = 902 + i * 16
    d.txt(sx, yy, f"{i + 1}.", 9.2, c, weight="bold")
    d.txt(sx + 16, yy, s, 9.2, c, weight="bold" if c == RED else "normal")

d.save("rys4_podlaczenie_wezla_rev2.3")
print("ok")
