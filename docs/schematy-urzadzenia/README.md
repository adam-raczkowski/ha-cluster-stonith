# Schematy urządzenia STONITH (rys. 1–6, format A3)

Rysunki techniczne urządzenia ESP32 + W5500 + moduł przekaźników, wygenerowane w Pythonie
(svgkit.py, cairosvg, pypdf). Wersja z archiwum `stonith.zip` z 31.08.2026, wszystkie w **rev. 1.0**.

| Plik | Treść |
|---|---|
| `stonith_esp32_rysunki.pdf` | wszystkie sześć rysunków, 6 stron A3 |
| `rys1_schemat_ideowy.svg` | RYS. 1 — schemat ideowy: ESP32, W5500 (SPI), moduł przekaźników, zasilanie |
| `rys2_widok_z_gory.svg` | RYS. 2 — płytka uniwersalna 100 × 100 mm, raster 2,54 mm, rozmieszczenie elementów i przewodów |
| `rys3_pinouty.svg` | RYS. 3 — widok od strony elementów, pinouty modułów (tabela weryfikacyjna W5500 do uzupełnienia) |
| `rys4_podlaczenie_wezla.svg` | RYS. 4 — podłączenie do złącza PWR_SW węzła Dell OptiPlex SFF |
| `rys5_diagram_czasowy.svg` | RYS. 5 — przebiegi GPIO25/GPIO26 dla akcji `off`, `on`, `reboot` |
| `rys6_topologia.svg` | RYS. 6 — topologia sieci 192.168.0.0/24 z urządzeniem STONITH |
| `rys4_podlaczenie_wezla_rev2.0.pdf` | RYS. 4 **rev. 2.0** (2.10.2026) — zastępuje rev. 1.0: adapter przelotowy 2×3 i dwa transoptory PC817 na węzeł (odczyt diody zasilania), Dell OptiPlex 990 i 9010 SFF |
| `stonith_esp32_podlaczenie_rev2.0.pdf` | RYS. 2 **rev. 2.0** (2.10.2026), 3 strony — dodana sekcja odczytu diody zasilania węzłów (U3–U6, X1, X2; przewody 19–35), widoki powiększone, kroki montażu; jedna skrętka na węzeł (para niebieska — przycisk, pomarańczowa — dioda) |

| `rys4_podlaczenie_wezla_rev2.3.svg` / `.pdf` | RYS. 4 **rev. 2.3** (2.10.2026) — przewody żeńsko-męskie na pinach 1 i 2 PWR_SW, zacisk ARK i skrętka do przekaźnika; pierwsza wersja z numeracją potwierdzoną pomiarem na node1 (pin 2 = masa, pin 1 = sygnał, zwarcie 1–2 włącza komputer). Zastąpiona przez rev. 2.4 |
| `rys4_podlaczenie_wezla_rev2.4.svg` / `.pdf` | RYS. 4 **rev. 2.4** (2.10.2026) — **wersja wykonana**: przewody ż-m z pinów 1 i 2 PWR_SW prosto do zacisków COM i NO przekaźnika (node1: COM1/NO1, node2: COM2/NO2), bez skrętki, zacisku ARK, lutowania i zakupów; NC pusty. Zastępuje rev. 1.0–2.3 |
| `errata-rev1.0-do-1.1.md` | **Errata** do rys. 1–6 rev. 1.0 z przeglądu 4.09.2026: trasa przewodu 1 (VIN) poza c14,r2 (pin 3V3 ESP32), weryfikacja W5500 z zasilaniem + wariant B, uwagi do RYS. 1, blok konfiguracji OS/klastra do RYS. 5, ograniczenia do RYS. 6, mutex w firmware |

Generatory rysunków (`svgkit.py`, `kit.py`, skrypty RYS. 4) są w `tools/rysunki/`.

Uwagi:

- Rysunki rev. 1.0 pozostają bez naniesionej erraty; w pracy (dodatek A) cytować je razem z erratą
  albo wygenerować rev. 1.1 po odtworzeniu skryptów `fig1`–`fig6` (patrz `tools/rysunki/README.md`).
- Dla RYS. 4 obowiązuje rev. 2.4; rev. 1.0 (lutowanie do mikroprzełącznika), 2.0 (adapter
  i transoptory) i 2.3 (ARK + skrętka) to historia projektu, przydatna w rozdziale o decyzjach.
- RYS. 6 pokazuje sieć sprzed przebudowy (bez kabla 2,5 GbE, OVS i VLAN 100); aktualną topologię
  opisuje rozdział „Mapa sieci laboratorium” dokumentacji LaTeX.
