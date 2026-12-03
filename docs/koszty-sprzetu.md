# Koszty sprzętu — stan faktyczny (20.10.2026)

Zestawienie na podstawie dowodów zakupu (`docs/koszty/`) oraz notatek projektowych
(lipiec–październik 2026) dla pozycji bez paragonu.

Status: **F** — faktura/paragon/zamówienie w `docs/koszty/`; **S** — szacunek z rozmowy;
**0** — bez kosztu dla projektu; **?** — do uzupełnienia.

## Węzły i arbiter

| Pozycja | Źródło | Cena [zł] | Status | Uwagi |
|---|---|---:|---|---|
| node1 — Dell OptiPlex 990 SFF, 12 GB RAM, SSD 240 GB | otrzymany nieodpłatnie | 0 | 0 | |
| node2 — Dell OptiPlex 9010 SFF, 12 GB RAM, SSD 240 GB | otrzymany nieodpłatnie | 0 | 0 | |
| Raspberry Pi 4 (QDevice) + karta microSD | Politechnika Wrocławska (wypożyczony) | 0 | 0 | otrzymany 5.08.2026 razem z przełącznikiem |
| 2 × TP-Link TX201, PCIe 2,5 GbE (Realtek RTL8125), low profile | zamówienie internetowe, 2 × 99,99 | **199,98** | F | `zamowienie-tx201-2szt.png`; dostawa 0 zł |
| kabel bezpośredni 2,5 GbE node1–node2 | Lanberg UTP Cat 6 1,5 m (paragon Botland) | 3,90 | F | |

## Sieć

| Pozycja | Źródło | Cena [zł] | Status | Uwagi |
|---|---|---:|---|---|
| Cisco Catalyst C1000-24T-4G-L | Politechnika Wrocławska (wypożyczony) | 0 | 0 | zastąpił planowany TP-Link TL-SG2008 (~350 zł, niekupiony) |
| Router TP-Link ER605 v2 | własny (sieć domowa) | 0 | 0 | sprzed projektu |
| AP TP-Link Archer C6 | własny (sieć domowa) | 0 | 0 | sprzed projektu, poza szafą |
| Pozostałe patchcordy | własne / zapas | 0 | 0 | |
| VPS Hetzner (hub WireGuard) | abonament | ok. 20–25 zł/mies. | S | dostęp zdalny do labu, nie jest częścią klastra |

## Urządzenie STONITH (ESP32)

**Paragon Botland 10.08.2026** (`paragon-botland-2026-08-10.pdf`, razem 448,19 zł) i
**Allegro 9.08.2026** (`allegro-w5500-2026-08-09.png`, 33,98 zł).

| Pozycja | Sklep | Cena [zł] | Status | Uwagi |
|---|---|---:|---|---|
| ESP32 WiFi + BT 4.2, ESP-WROOM-32, zgodny z ESP32-DevKit | Botland | 49,90 | F | |
| Moduł sieciowy W5500 Ethernet SPI (pełnowymiarowy, ze stabilizatorem 5 V) | Allegro, Robogeek | 23,49 + 10,49 dostawa = 33,98 | F | |
| Moduł przekaźników 2 kanały H/L z optoizolacją, 10 A/250 VAC, cewka 5 V (HW-279) | Botland | 9,90 | F | |
| Zestaw kondensatorów elektrolitycznych THT justPi, 107 szt. | Botland | 29,90 | F | użyte 470 µF |
| Zestaw rezystorów CF THT 1/4 W, 600 szt. | Botland | 25,90 | F | użyte 2 × 10 kΩ |
| Przewody żeńsko-męskie justPi 10 cm, 40 szt. | Botland | 5,40 | F | podłączenie do PWR_SW (RYS. 4 rev. 2.4) |
| Przewody męsko-męskie 10 cm, 50 szt. | Botland | 9,90 | F | prototyp na płytce stykowej |
| Przewód micro USB 1,8 m | Botland | 3,90 | F | zasilanie ESP32 |
| Złącze ARK KF301 2 pin, 10 szt. | Botland | 4,90 | F | ostatecznie **nieużyte** (rev. 2.4) |
| **Razem części STONITH** | | **173,68** | F | |

Narzędzia kupione przy tym zamówieniu (nie wchodzą w koszt urządzenia, ale w koszt projektu):

| Pozycja | Sklep | Cena [zł] | Status |
|---|---|---:|---|
| Stacja lutownicza Zhaoxin 936DH 75 W | Botland | 189,90 | F |
| Cyna Cynel LC99.3 100 g / 0,5 mm, bezołowiowa | Botland | 59,90 | F |
| Zestaw rurek termokurczliwych 170 szt. | Botland | 34,90 | F |
| Plecionka do odsysania cyny 2 mm | Botland | 5,90 | F |
| Dostawa Botland | | 13,99 | F |
| **Razem narzędzia i dostawa** | | **304,59** | F |

Pozycje z rozmów, bez paragonu: płytka stykowa 830 (prototyp), płytka uniwersalna 100 × 100 mm,
kondensatory 100 nF, listwy gniazd — jeśli kupione osobno, dopisać.

## Zasilanie i zabudowa

Bez szafy rack i bez UPS-a: węzły, przełącznik i urządzenie STONITH leżą na półce i na biurku
autora, zasilane wprost z sieci. Szafa (lipiec–sierpień 2026) i UPS PowerWalker VI 650 LCD z NUT
(rozważany w lipcu 2026) nie zostały kupione — UPS zostaje w rozdziale 9 jako kierunek rozwoju
(test T7 pokazał, że zanik zasilania przełącznika nie przerywa usługi; zanik zasilania węzła
jest przedmiotem testu T4/T8 i ogradzania).

## Podsumowanie

| | Kwota [zł] | Status |
|---|---:|---|
| Urządzenie STONITH — części | 173,68 | F |
| Karty 2,5 GbE + kabel | 203,88 | F |
| Narzędzia lutownicze i dostawa Botland | 304,59 | F |
| **Razem wydatki własne na projekt** | **682,15** | F |
| Sprzęt otrzymany bez kosztu: 2 × OptiPlex SFF, Cisco C1000 (ok. 1 500–2 000 zł nowy), Raspberry Pi 4 (ok. 300 zł) | — | 0 |

Dla porównania: kosztorys z kwietnia 2026 zakładał 1 600 zł (scenariusz C) do 2 990 zł (scenariusz A);
samo urządzenie STONITH (173,68 zł) zmieściło się poniżej założonych 210 zł na „ESP32 × 2 + relays”,
a prawie połowę wydatków stanowią narzędzia lutownicze, nie elektronika.

## Do uzupełnienia

Data zamówienia kart TX201 (na zrzucie brak).
