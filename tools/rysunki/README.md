# Generatory rysunków technicznych urządzenia STONITH

Rysunki A3 z `docs/schematy-urzadzenia/` powstały w Pythonie: skrypt buduje SVG z własnej
mini-biblioteki, cairosvg zamienia go na PDF (i PNG do podglądu), pypdf składał arkusze rev. 1.0
w jeden dokument. Pliki w tym katalogu odtworzono 20.10.2026 z notatek projektowych z 31.08.2026 i 2.10.2026.

| Plik | Co to jest | Skąd |
|---|---|---|
| `svgkit.py` | biblioteka rev. 1.0 (`Doc`, `legend`, `stamp`) użyta do rys. 1–6 z 31.08.2026 | rozmowa „Prosty plan stonith z ESP32”, 31.08.2026 — odtworzona w całości |
| `kit.py` | biblioteka rev. 2.x (`Doc.frame/header/section`, zapis SVG+PDF+PNG w jednym `save`) użyta do RYS. 2 rev. 2.0, RYS. 2a i RYS. 4 rev. 2.0–2.4 | rozmowa „Wtyczka 5-pinowa Optiplex 990”, 2.10.2026 — odtworzona w całości, z późniejszą poprawką rozmiaru napisu w tabliczce |
| `rys4_rev23.py` | RYS. 4 rev. 2.3 — przewody ż-m na PWR_SW + zacisk ARK + skrętka; pierwsza wersja z poprawną numeracją pinów (pin 2 = masa, pin 1 = sygnał) | j.w., stan po poprawkach z sesji (lustrzany widok wtyczki w panelu E) |
| `rys4_rev24.py` | RYS. 4 **rev. 2.4** — wersja ostateczna i wykonana: pin 1 → COM1, pin 2 → NO1, bez skrętki i zacisku ARK | j.w., stan po poprawkach z sesji (przesunięte podpisy w panelu A) |

Uruchomienie (wymaga `pip install cairosvg`):

```bash
cd tools/rysunki
python3 rys4_rev24.py      # → rys4_podlaczenie_wezla_rev2.4.{svg,pdf,png} w bieżącym katalogu
```

Wyniki (SVG i PDF) leżą w `docs/schematy-urzadzenia/`; PNG nie trafia do repozytorium.

## Czego tu nie ma

- Skrypty `fig1.py`–`fig6.py` generujące rys. 1–6 rev. 1.0 na `svgkit.py` oraz skrypt składający
  je pypdf-em w `stonith_esp32_rysunki.pdf`. Są w tej samej rozmowie z 31.08.2026, ale w wielu
  kolejnych łatkach — nie odtworzone (same SVG rev. 1.0 są w `docs/schematy-urzadzenia/`).
  Potrzebne dopiero, gdyby errata (`docs/schematy-urzadzenia/errata-rev1.0-do-1.1.md`) miała być
  naniesiona na rysunki jako rev. 1.1.
- `layout.py`, `rys2.py`, `rys2a.py` z 2.10.2026 (RYS. 2 rev. 2.0 z transoptorami) — porzucony
  kierunek projektowy (odczyt diody zasilania), PDF-y rev. 2.0 są w `docs/schematy-urzadzenia/`
  jako ścieżka rozbudowy.
