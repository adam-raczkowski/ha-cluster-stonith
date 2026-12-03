#!/usr/bin/env python3
"""RYS. 4 rev. 2.4 — podłączenie węzła: przewody ż-m z PWR_SW prosto do zacisków przekaźnika (bez skrętki i ARK)."""
from kit import *

d = Doc(1700, 1060)
d.rect(-600, -600, 2900, 2260, WHITE, None, 0)
d.frame("RYS. 4", "STONITH ESP32 — podłączenie węzła",
        "Przewody ż-m z PWR_SW prosto do przekaźnika · rev. 2.4")
d.header("PODŁĄCZENIE WĘZŁA — PRZEWODY Ż-M PROSTO DO PRZEKAŹNIKA",
         "Bez skrętki, bez zacisku ARK, bez lutowania, bez cięcia, bez zakupów · wtyczka Della odpięta i odłożona · "
         "zastępuje rev. 1.0–2.3", 1000.0)

PCB, PCB_D = "#2E8B57", "#1F6B3A"
J1, J2 = "#7B1FA2", "#2E7D32"     # przewód z pinu 1 (sygnał), z pinu 2 (masa)
POS = {5: (1, 0), 3: (1, 1), 1: (1, 2), 6: (0, 0), 4: (0, 1), 2: (0, 2)}


def header(cx, cy, cell, used):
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
    """Wtyczka Della od strony otworów (lustro widoku płyty)."""
    w, h = 2 * cell + 12, 3 * cell + 12
    d.rect(cx - w / 2 + 2, cy - h / 2 + 2, w, h, "#00000022", None, 0, r=4)
    d.rect(cx - w / 2, cy - h / 2, w, h, "#ECECEC", "#555555", 1.5, r=4)
    mirror = {5: (0, 0), 3: (0, 1), 1: (0, 2), 6: (1, 0), 4: (1, 1), 2: (1, 2)}
    for n, (col, row) in mirror.items():
        x, y = cx - cell / 2 + col * cell, cy - cell + row * cell
        s = cell * 0.62
        if n == 5:
            d.rect(x - s / 2, y - s / 2, s, s, "#9E9E9E", RED, 1.6, r=2)
            d.line(x - 5, y - 5, x + 5, y + 5, RED, 2.2); d.line(x - 5, y + 5, x + 5, y - 5, RED, 2.2)
            continue
        d.rect(x - s / 2, y - s / 2, s, s, "#1A1A1A", "#000000", 1.0, r=2)
        d.txt(x, y + 4, str(n), 9.5, WHITE, "middle", "bold")


def block3(x, y, w, h, names, used=(True, True, True)):
    """Listwa śrubowa przekaźnika (3 zaciski), widok od strony otworów na przewody."""
    d.rect(x + 3, y + 3, w, h, "#00000022", None, 0, r=3)
    d.rect(x, y, w, h, "#3A4E86", INK, 1.5, r=3)
    xs = [x + w * k / 6 for k in (1, 3, 5)]
    for c, u in zip(xs, used):
        d.circ(c, y + h * 0.36, h * 0.2, "#7E90C4" if u else "#B9C1D9", "#1E2C52", 1.3)
        d.line(c - h * 0.13, y + h * 0.36, c + h * 0.13, y + h * 0.36, "#1E2C52", 2)
        d.rect(c - h * 0.17, y + h - h * 0.3, h * 0.34, h * 0.22, "#111111", "#000000", 1.0, r=2)
    return xs, y + h - h * 0.3, y + h - h * 0.08


# ============================ A: trasa =================================================
d.section(50.0, 140.0, 900.0, "A   TRASA (node1 → K1; node2 identycznie → K2)")
d.rect(60, 172, 250, 150, "#FBEBD2", "#8A5200", 1.8, r=4)
d.txt(185, 190, "URZĄDZENIE STONITH — bez zmian", 9.5, "#8A5200", "middle", "bold")
for bx0, k, act in ((76, "1", True), (200, "2", False)):
    d.rect(bx0, 228, 108, 30, "#3A4E86" if act else "#7F8DB5", INK, 1.4, r=2)
    for i, nm in enumerate(("NC", "COM", "NO")):
        x = bx0 + 18 + i * 36
        d.circ(x, 243, 7, "#7E90C4" if act else "#B9C1D9", "#1E2C52", 1.2)
        d.txt(x, 220, nm + k, 8, ("#8A5200" if act else "#B0A090"), "middle", "bold")
    d.txt(bx0 + 54, 206, f"K{k} → node{k}", 8.5, "#8A5200" if act else "#B0A090", "middle", "bold")
d.line(87, 236, 101, 250, RED, 2.2); d.line(87, 250, 101, 236, RED, 2.2)
d.txt(94, 296, "NC1 pusty", 8.5, RED, "middle", "bold")
d.txt(254, 296, "node2: tak samo", 8.5, GREY, "middle")
d.txt(254, 308, "(COM2, NO2)", 8.5, GREY, "middle")
d.line(560, 172, 560, 372, GREY, 1.6, dash="6 4")
d.txt(560, 166, "obudowa węzła", 8.5, GREY, "middle")
d.rect(600, 200, 290, 130, PCB, PCB_D, 1.6, r=4)
d.txt(800, 322, "PŁYTA node1 — złącze PWR_SW", 8.5, WHITE, "middle", "bold")
hp = header(660, 262, 22, used=(1, 2))
(p1x, p1y), (p2x, p2y) = hp[1], hp[2]
d.rect(780, 230, 80, 60, "#1A1A1A", "#000000", 1.2, r=3, dash="4 3")
d.txt(820, 256, "wtyczka", 8, "#BBBBBB", "middle")
d.txt(820, 268, "Della", 8, "#BBBBBB", "middle")
d.txt(820, 280, "odłożona", 8, "#BBBBBB", "middle")
d.poly([(p1x, p1y + 8), (p1x, 350), (130, 350), (130, 258)], J1, 3.0)
d.poly([(p2x, p2y + 8), (p2x, 338), (166, 338), (166, 258)], J2, 3.0)
for (px_, py_), col, lab in (((p1x, p1y), J1, "1"), ((p2x, p2y), J2, "2")):
    d.rect(px_ - 8, py_ - 8, 16, 16, "#111111", col, 2.0, r=2)
    d.txt(px_, py_ + 3.5, lab, 8, WHITE, "middle", "bold")
for yy, col in ((350, J1), (338, J2)):
    d.rect(491, yy - 4.5, 18, 9, "#111111", col, 1.2, r=1)
d.txt(380, 332, "pin 2 (masa) → NO1", 9, J2, weight="bold")
d.txt(380, 366, "pin 1 (sygnał) → COM1", 9, J1, weight="bold")
d.txt(500, 384, "▲ złącze — tylko gdy 10 cm nie starcza (męski w żeński + taśma)", 8.2, GREY, "middle")

ty = 410
cols = (60, 150, 400, 520, 640)
for x, h in zip(cols, ("PIN PŁYTY", "SYGNAŁ", "node1", "node2", "UWAGA")):
    d.txt(x, ty, h, 8.5, GREY, weight="bold", ls="0.4")
d.line(60, ty + 6, 900, ty + 6, GREY, 0.9)
rows = [("1", "sygnał przycisku", "COM1", "COM2", "", INK),
        ("2", "masa (ciągłość z obudową)", "NO1", "NO2", "", INK),
        ("—", "—", "NC1 pusty", "NC2 pusty", "przewód w NC = przycisk wciśnięty na stałe", RED)]
for i, (p, sgn, n1, n2, uw, c) in enumerate(rows):
    y = ty + 22 + i * 20
    if i % 2 == 0:
        d.rect(60, y - 13.5, 840, 20, "#F3F3F3", None, 0)
    d.txt(cols[0] + 8, y, p, 9.4, INK, "middle", "bold")
    d.txt(cols[1], y, sgn, 9.4, INK)
    d.txt(cols[2], y, n1, 9.4, c, weight="bold", mono=True)
    d.txt(cols[3], y, n2, 9.4, c, weight="bold", mono=True)
    d.txt(cols[4], y, uw, 9.0, c, weight="bold")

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

# ============================ C: zaciski przekaźnika ==================================
cy0 = 500.0
d.section(50.0, cy0, 1650.0, "C   DETAL — ZACISKI PRZEKAŹNIKA K1 (widok od strony otworów na przewody)")
xs, ot, ob = block3(110, cy0 + 60, 330, 120, ("NC1", "COM1", "NO1"), used=(False, True, True))
for x, nm, c in zip(xs, ("NC1", "COM1", "NO1"), (RED, INK, INK)):
    d.txt(x, cy0 + 50, nm, 11, c, "middle", "bold")
d.txt(xs[0], cy0 + 36, "PUSTY", 9, RED, "middle", "bold")
x0 = xs[0]
d.line(x0 - 14, ot - 4, x0 + 14, ob + 4, RED, 2.6); d.line(x0 - 14, ob + 4, x0 + 14, ot - 4, RED, 2.6)
# męskie końce w zaciskach COM i NO
for x, col, yb in ((xs[1], J1, cy0 + 240), (xs[2], J2, cy0 + 262)):
    d.rect(x - 3, ot - 8, 6, 22, "#B0B0B0", "#707070", 0.8)
    d.rect(x - 7, ob + 6, 14, 26, "#111111", col, 1.6, r=1)
    d.poly([(x, ob + 32), (x, yb), (90, yb)], col, 3.0)
d.txt(96, cy0 + 234, "z pinu 1 (sygnał) → COM1", 9.2, J1, weight="bold")
d.txt(96, cy0 + 256, "z pinu 2 (masa) → NO1", 9.2, J2, weight="bold")
d.txt(275, cy0 + 286, "Kolejność NC / COM / NO sprawdź na napisach płytki przekaźnika.", 8.6, GREY, "middle")

# złącze przewodów (gdy za krótko)
jx, jy = 500, cy0 + 112
d.txt(jx, cy0 + 60, "GDY 10 cm NIE STARCZA", 9.5, INK, weight="bold", ls="0.3")
d.line(jx, jy, jx + 50, jy, J1, 3.0)
d.rect(jx + 44, jy - 13, 86, 26, "#CFCFCF", "#9E9E9E", 1.0, r=4, op=0.75)
d.rect(jx + 50, jy - 6, 36, 12, "#111111", J1, 1.4, r=1)
d.rect(jx + 86, jy - 5, 34, 10, "#3A3A3A", J1, 1.4, r=1)
d.line(jx + 120, jy, jx + 190, jy, J1, 3.0)
d.txt(jx + 68, jy + 26, "żeński", 8.2, GREY, "middle")
d.txt(jx + 103, jy + 26, "męski", 8.2, GREY, "middle")
d.txt(jx + 87, jy - 18, "taśma", 8.2, GREY, "middle")
d.txt(jx, jy + 46, "Męski koniec jednego w żeński następnego,", 9, INK)
d.txt(jx, jy + 60, "każde połączenie owiń taśmą.", 9, INK)

kx = 760.0
d.txt(kx, cy0 + 38, "JAK TO ZROBIĆ", 10, INK, weight="bold", ls="0.4")
d.line(kx, cy0 + 44, 1650, cy0 + 44, GREY, 0.9)
ks = [
    ("Wtyczkę Della zdejmij z PWR_SW, odłóż w obudowie.", INK),
    ("Żeński koniec przewodu ż-m na pin 1, drugiego na pin 2. Pociągnij lekko — nie może zejść.", INK),
    ("Za krótko? Dokładaj przewody szeregowo (męski w żeński), każde połączenie owiń taśmą.", INK),
    ("Wyprowadź przewody z obudowy węzła i przywiąż opaską — szarpnięcie nie może ich zdjąć z pinów.", INK),
    ("Najpierw test D (kroki 1–5), dopiero potem wkręcasz do przekaźnika.", INK),
    ("Poluzuj śruby. Męski koniec z pinu 1 → COM1, z pinu 2 → NO1. Dokręć, pociągnij każdy.", INK),
    ("NC1 zostaje PUSTY.", RED),
    ("Goły metal przewodu z pinu 1 nie może dotknąć blachy — to wciśnięty przycisk.", RED),
    ("node2: to samo, COM2 i NO2.", INK),
]
y = cy0 + 64
for i, (s, c) in enumerate(ks):
    d.txt(kx, y, f"{i + 1}.", 9.4, c, weight="bold")
    d.txt(kx + 18, y, s, 9.3, c, weight="bold" if c == RED else "normal")
    y += 21

# ============================ D: test ================================================
dy = 840.0
d.section(50.0, dy, 860.0, "D   TEST (jeden węzeł)")
es = [
    ("pcs node standby nodeX. Węzeł wyłączony, 230 V wpięte.", INK),
    ("Zanim wkręcisz do przekaźnika: zetknij na chwilę męskie końce obu przewodów → węzeł startuje.", INK),
    ("Odczekaj 2 minuty, zrób ping węzła.", INK),
    ("Ping odpowiada → gotowe, nic więcej nie dokładasz.", GREEN),
    ("Brak pingu → BIOS czeka na F1, bo nie widzi panelu przedniego → panel E.", RED),
    ("Wkręć do COM1 / NO1 (node2: COM2 / NO2). Akcje on i off z API STONITH. pcs node unstandby nodeX.", INK),
]
y = dy + 30
for i, (s, c) in enumerate(es):
    d.txt(50, y, f"{i + 1}.", 9.4, c, weight="bold")
    d.txt(68, y, s, 9.2, c, weight="bold" if c in (RED, GREEN) else "normal")
    y += 20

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
    ("Puszczony: sonda na 2, drugą dotykaj 3, 4, 6. Piszczy → przewód z tego pinu płyty do NO1 (razem z pinem 2).", INK),
    ("Nic? Sonda na 1, dotykaj 3, 4, 6. Piszczy → przewód z tego pinu płyty do COM1 (razem z pinem 1).", INK),
    ("Nic nie piszczy → w kablu nie ma mostka, napisz.", RED),
    ("Trzeci przewód podłączony → powtórz test D (kroki 2–4).", INK),
]
for i, (s, c) in enumerate(st):
    yy = 902 + i * 16
    d.txt(sx, yy, f"{i + 1}.", 9.2, c, weight="bold")
    d.txt(sx + 16, yy, s, 9.2, c, weight="bold" if c == RED else "normal")

d.save("rys4_podlaczenie_wezla_rev2.4")
print("ok")
