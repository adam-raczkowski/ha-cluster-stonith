# Plakat naukowy

## Wersja z 22.10.2026 (aktualna)

Plakat A3 w dwóch układach, poziomym i pionowym, z tytułem z karty tematu (Projekt i wdrożenie
dwuwęzłowego klastra wysokiej dostępności) i podtytułem o autorskim STONITH na ESP32. Składany
w HTML i renderowany Chromium (Playwright) do PDF. Źródła są w `zrodlo/`, więc kolejną wersję
da się zbudować bez Canvy. Na plakacie są tylko znaki z klawiatury (bez strzałek, kropek
środkowych, znaku mnożenia i półpauz).

| Plik | Zawartość |
|---|---|
| `plakat-poziomy-2026-10-22.pdf` | do druku, A3 poziomo (420 x 297 mm), tekst wektorowy, czcionka Inter osadzona |
| `plakat-poziomy-2026-10-22.png` | podgląd, 3174 x 2246 px |
| `plakat-pionowy-2026-10-22.pdf` | do druku, A3 pionowo (297 x 420 mm), ta sama treść w układzie pionowym |
| `plakat-pionowy-2026-10-22.png` | podgląd, 2246 x 3174 px |
| `schemat-logiczny-plakat.drawio`, `schemat-logiczny-plakat.png` | od 22.10.2026 (wieczór) schemat na plakacie: wariant `docs/schematy-drawio/05-schemat-logiczny-laboratorium.drawio` z legendą i tabelą usługa - port po prawej stronie, bez tytułu; generator `../schematy-drawio/gen_05_schemat_logiczny.py ... plakat` |
| `zrodlo/schemat-logiczny.png` | ten schemat z siatką trybu ciemnego (`siatka.py`), wstawiony na plakat; na obu plakatach schemat zajmuje całą szerokość, a panel STONITH stoi obok wyników testów |
| `mapa-sieci-plakat.drawio` | wcześniejszy schemat sieci na plakat (do 22.10.2026, nieużywany) w draw.io: kopia rysunku z wersji z 14.10 (te same kształty i układ: `aws3d.dataServer`, `cisco19` router i przełącznik, `vvd.cpu`, `veeam` VM) |
| `mapa-sieci-plakat.png`, `mapa-sieci-plakat.svg` | eksport draw.io Desktop 31.7: `drawio -x --theme dark -t -s 4 -b 20` (PNG 3628 x 1778 px, przezroczyste tło) |
| `zrodlo/plakat.html`, `zrodlo/plakat-pionowy.html` | źródła plakatu poziomego i pionowego (pionowy ma te same sekcje, inny układ i dodatkowy akapit o zakresie pracy) |
| `zrodlo/mapa-sieci.png` | wcześniejsza mapa z siatką (nieużywana) |
| `zrodlo/06-cpu-przejecie-w-czasie.png`, `zrodlo/09-po-co-stonith.png` | wykresy do części Wyniki testów (te same co na slajdach 06 i 09 prezentacji) |
| `zrodlo/gen_mapa.py` | generator `mapa-sieci-plakat.drawio` |
| `zrodlo/siatka.py`, `zrodlo/render.py` | siatka pod mapą; render HTML do PDF i PNG |

Zmiany względem 14.10: tytuł z karty; nowa część Wyniki testów (przerwa usługi z STONITH i bez
niego: T8 22,9 s, T6 251,2 s; CPU węzła przejmującego przy 1000 urządzeń OT; test ciągły 52,6 h:
1 893 931 pomiarów, 0 utraconych) zamiast zrzutu pulpitu Zabbixa; Zabbix 7.4 zamiast 7.0 LTS;
założenie 3 opisane jako alarmy Zabbixa; ze stosu usunięty
`VirtualDomain` (niewdrożony), dodana usługa OT; panel Urządzenie STONITH narysowany na nowo
(HTML/SVG) z czasami impulsów z `include/config.h`.

Odtworzenie:

```bash
cd docs/plakat
python3 ../schematy-drawio/gen_05_schemat_logiczny.py schemat-logiczny-plakat.drawio plakat
drawio -x --theme dark -t -s 4 -b 20 -o schemat-logiczny-plakat.png schemat-logiczny-plakat.drawio
python3 zrodlo/siatka.py schemat-logiczny-plakat.png zrodlo/schemat-logiczny.png
python3 zrodlo/render.py zrodlo/plakat.html plakat-poziomy-RRRR-MM-DD
python3 zrodlo/render.py zrodlo/plakat-pionowy.html plakat-pionowy-RRRR-MM-DD   # "pion" w nazwie = A3 pionowo
```

Na stacji (KDE Wayland) draw.io uruchamiane z terminala bez sesji graficznej wymaga
`XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-1 drawio --ozone-platform=wayland ...`.

## Wersje z 12-14.10.2026 (Canva)

Plakat zrobiony w Canvie (A3), tytuł roboczy: Dwuwęzłowy klaster wysokiej dostępności z autorskim
sprzętowym mechanizmem STONITH.

| Plik | Wersja |
|---|---|
| `plakat-pionowy-2026-10-14.pdf` | pionowy, eksport z 14.10.2026 (tekst taki sam jak w wersji z 12.10) |
| `plakat-poziomy-2026-10-14.pdf` | poziomy, eksport z 14.10.2026 |
| `plakat-poziomy-2026-10-14.png` | podgląd wersji poziomej, 1587 x 1123 px |

Źródłem są projekty w Canvie; w repozytorium są tylko eksporty.

Grafiki na plakacie z 14.10 (mapa sieci w stylu Zabbixa, makieta pulpitu, schemat impulsów STONITH,
tło z kartami) narysowano w Pythonie (SVG do PNG) i wstawiono do Canvy ręcznie.
Zrzut dashboardu użyty na plakacie: `docs/zrzuty-zabbix/dashboard-2100x1100.png`.
