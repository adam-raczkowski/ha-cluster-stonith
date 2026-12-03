# Schematy do pracy w draw.io (UML + mapa sieci)

Rysunki, których nie ma w dokumentacji LaTeX (TikZ) ani w schematach urządzenia (`../schematy-urzadzenia/`),
a które są potrzebne w tekście pracy. Powstały 20.10.2026 w draw.io;
dane liczbowe wzięte z `README.md`, dokumentacji LaTeX
i `cluster/perf/wyniki/ot-kampania-20261018/README.md`. Trzy pierwsze są w notacji UML 2 (diagram sekwencji,
wdrożenia i czynności, kształty z biblioteki UML draw.io), czwarty to mapa sieci w stylu mapy Zabbixa
na ikonach z biblioteki Cisco (`cisco19`, ESP32 z `cisco_safe/IoT`).

| Plik | Typ | Treść | Do rozdziału |
|---|---|---|---|
| `01-przebieg-ogrodzenia-sekwencja.mmd` | UML — diagram sekwencji (Mermaid) | Linie życia: Corosync A/B, QDevice, Pacemaker B, `fence_esp32`, ESP32; od utraty tokenu (3 s, consensus 3,6 s) przez kworum 2/3, żądanie `off`, impuls 8 s i ping 3 × 1 s, do promote DRBD → DRBD_FS → g_ot → VIP; notatki ze zmierzonymi czasami T4/T8 i kampanii | 5, 7 |
| `02-wdrozenie-uml.drawio` | UML — diagram wdrożenia | Węzły «device»: stacja z VM Zabbix, urządzenie STONITH, QDevice, węzeł aktywny (środowisko «executionEnvironment» Pacemaker z ClusterVIP, g_ot = ot_pgsql → ot_mosquitto → ot_collector, artefakt DRBD_FS `/mnt/drbd`, DRBD r0 Primary, `fence_esp32`), węzeł pasywny (DRBD Secondary); ścieżki komunikacji z portami (Corosync 5405, QDevice 5403, DRBD 7788, API 80, MQTT 1883, PostgreSQL 5432, Zabbix) | 4, 6 |
| `03-przelaczenie-aktywnosc-uml.drawio` | UML — diagram czynności | Trzy partycje: Węzeł A, Klaster, Węzeł B; węzeł początkowy, decyzja „Zdarzenie?” [T1: `standby`] / [T4/T8: awaria A], przepływ stop zasobów ↔ ogrodzenie, złączenie, start na B w kolejności promote → FS → g_ot → VIP, węzeł końcowy; notatka: skąd 7 s przy T1 i 24–29 s przy T4/T8 oraz skutek poprawki „VIP po grupie g_ot” | 6, 7, 8 |
| `04-mapa-sieci-cisco.drawio` | mapa sieci (ikony Cisco) | Jak mapa w Zabbixie: przy urządzeniu tylko nazwa i adres, na łączu tylko port S1. Internet → ER605 → S1 → stacja/Zabbix, QDevice, ESP32, node1, node2 (+ AP przy routerze); kabel 2,5 GbE między węzłami, przewody K1/K2 z ESP32 do węzłów, adres pływający VIP. Zgodna ze zrzutem konfiguracji S1 z 20.10.2026 (`cluster/config-snapshot/cisco/`) | 4 |
| `05-schemat-logiczny-laboratorium.drawio` (+ `.pdf`, `.png`) | schemat logiczny | Stan na 22.10.2026, minimalistyczny, w stylu mapy sieci z plakatu (tryb ciemny draw.io, te same ikony). Przy każdym urządzeniu tylko nazwa, adres IP i usługi; porty usług w tabeli usługa - port. Gwiazda przez S1 (każdy host osobną linią), kabel 2,5 GbE node1-node2 z VLAN 100, przewody K1/K2 do przycisków zasilania, VIP 192.168.0.50 przy obu węzłach, legenda 7 stylów linii. Generator: `gen_05_schemat_logiczny.py`. Eksport: `drawio -x --theme dark -t -s 4 -b 20` i siatka `../plakat/zrodlo/siatka.py` (PNG), `drawio -x --theme dark --crop -b 20` (PDF) | 4 |

Wcześniejszy, prostszy schemat logiczny sieci z 8.10.2026 jest w `../notatki/schemat-logiczny-sieci-2026-10-08.drawio`;
`04-mapa-sieci-cisco.drawio` go zastępuje w tekście pracy, a `05-schemat-logiczny-laboratorium.drawio` (22.10.2026) zastępuje go jako schemat logiczny z interfejsami, adresacją i okablowaniem fencingu.

### Do podpisu i tekstu rozdziału 4 (zdjęte z mapy, żeby jej nie zaśmiecać)

- Linia ciągła: Ethernet 1 Gb/s do S1, VLAN 1 (192.168.0.0/24). ESP32 (W5500) łączy się z prędkością 100 Mb/s, koszt RSTP 19; pozostałe porty 1 Gb/s, koszt 4.
- Linia gruba zielona: kabel bezpośredni 2,5 GbE (RTL8125), 10.10.10.0/30, MTU 9000 — DRBD i łącze 1 Corosync; na nim także VLAN 100 jako zapasowy uplink między mostkami OVS. S1 tego VLAN-u nie zna.
- Linia przerywana pomarańczowa: przewody przekaźników K1/K2 (styk NO) do złączy przycisku zasilania PWR_SW węzłów.
- Linia przerywana zielona: adres usługi 192.168.0.50 (ClusterVIP) na węźle aktywnym.
- S1: Rapid-PVST z domyślnym priorytetem 32769 — korzeń tylko dlatego, że mostki OVS węzłów mają `rstp-priority 61440`; bez `portfast`/`bpduguard` (ograniczenie do rozdziału 9). ER605 na Gi1/0/1 to jedyny uplink. Stacja: `enp6s0` w moście `br0`, za nim VM Zabbix 192.168.0.30.
- Węzły: `eno1` jako port mostka OVS `br0` (adres na `br0`), `enp1s0` — kabel 2,5 GbE. Internet przez CGNAT, dostęp z zewnątrz tunelem WireGuard do VPS.

## Otwieranie i eksport

- `.drawio` — draw.io Desktop albo app.diagrams.net. Eksport do pracy: „Plik → Eksportuj jako → PDF”
  (z wiersza poleceń `drawio --export --format pdf --crop plik.drawio`), PDF do `praca/rysunki/`, w LaTeX
  `\includegraphics`. Nie eksportować PNG — w druku wektor jest konieczny.
- `.mmd` (diagram sekwencji) — w draw.io „Rozmieść → Wstaw → Zaawansowane → Mermaid”, wkleić treść pliku,
  potem eksport jak wyżej; albo bezpośrednio `mmdc -i 01-przebieg-ogrodzenia-sekwencja.mmd -o 01.pdf`
  (pakiet `@mermaid-js/mermaid-cli`). Diagram sekwencji został w Mermaidzie, bo draw.io renderuje go
  z tego źródła wprost, a ręczny układ linii życia i komunikatów w XML-u nie jest wart utrzymania.
- Czcionki i kolory są domyślne draw.io; przed wstawieniem do pracy ujednolicić (szary tekst na biało,
  bez cienia) według wymogów edytorskich wydziału.

## Do narysowania w drugiej kolejności (nieblokujące)

Porównanie klas fencingu (rozdział 3), ścieżka pomiaru i rozmieszczenie sond (rozdział 7),
kierunki rozwoju (rozdział 9); ewentualnie RYS. 1 i RYS. 6 schematów urządzenia w rev. 1.1
(dziś SVG rev. 1.0 + errata w `../schematy-urzadzenia/`).
