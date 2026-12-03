# Drugi poziom ogradzania — projekt (niewdrożony)

Dziś jedynym sposobem ogrodzenia węzła jest urządzenie ESP32: jeden zasilacz USB, jeden
kabel sieciowy, jedna płytka przekaźników. Gdy ESP32 nie działa, klaster nie ogrodzi węzła
i wstrzymuje przejęcie usług (bezpiecznie, ale bez dostępności), a przy
`fencing resource-and-stonith` odcięty węzeł aktywny wstrzymuje też zapisy. Pacemaker
pozwala ustawić kolejne poziomy (`pcs stonith level`): jeśli poziom 1 zawiedzie, próbuje 2.

## Sprzęt (odczyt 4.10.2026)

| | node1 | node2 |
|---|---|---|
| Model | Dell OptiPlex 990 (BIOS A17) | Dell OptiPlex 9010 (BIOS A30) |
| Procesor | Core i5-2400 (vPro) | Core i5-3570 (vPro) |
| Intel ME | MEI + KT (Serial-over-LAN), chipset 6 Series | MEI + KT, chipset 7 Series |
| Watchdog | `iTCO_wdt` w jądrze, zablokowany w `/lib/modprobe.d/blacklist_linux_*` | jak node1 |

Obecność kontrolera KT (Serial-over-LAN) oznacza, że Intel AMT jest sprzętowo dostępny.

## Warianty

| Wariant | Mechanizm | Niezależny od ESP32 | Koszt | Uwagi |
|---|---|---|---|---|
| **A. SBD bez dysku** (`sbd` + `iTCO_wdt`) | sprzętowy watchdog: węzeł bez kworum resetuje się sam; ocalały węzeł czeka `stonith-watchdog-timeout` i uznaje ogrodzenie | tak — nie potrzebuje sieci ani dodatkowego urządzenia | 0 zł | wymaga QDevice (jest), okna serwisowego (restart stosu klastra) i testu, czy BIOS Della pozwala uzbroić TCO |
| **B. Gniazdko Shelly** (`fence_shelly`) | odcięcie zasilania w gniazdku przez HTTP | tak — osobne urządzenie, może być w Wi-Fi | ok. 60–100 zł za węzeł | najsilniejsze ogrodzenie (zanik zasilania); w BIOS ustawić „AC Recovery: Off”, by węzeł nie wstawał sam |
| **C. Intel AMT** (`fence_amt`) | wyłączenie przez Management Engine | częściowo — ta sama sieć i przełącznik | 0 zł | ME 7/8 mają znane podatności (m.in. INTEL-SA-00075); włączać tylko z aktualnym firmware ME i w wydzielonej sieci; konfiguracja w MEBx (Ctrl+P przy starcie) |

**Rekomendacja:** poziom 2 = wariant A (SBD z watchdogiem). Nie wymaga zakupów ani nowej
usługi sieciowej i działa także przy awarii przełącznika. Jeśli test watchdoga na Dellach
się nie powiedzie (BIOS blokuje bit NO_REBOOT), wariant B.

## Wariant A — kroki (okno serwisowe, oba węzły)

1. Sprawdzenie watchdoga (bez skutków dla klastra, na każdym węźle):
   ```bash
   modprobe iTCO_wdt && wdctl /dev/watchdog0     # identity: iTCO_wdt, timeout, flagi
   ```
   Jeśli moduł zgłosi „unable to reset NO_REBOOT flag”, BIOS blokuje watchdog — wariant B.
2. Instalacja i stałe ładowanie modułu (`/lib/modprobe.d` blokuje tylko ładowanie
   automatyczne, jawne wskazanie działa):
   ```bash
   apt-get install -y sbd
   echo iTCO_wdt > /etc/modules-load.d/watchdog.conf
   ```
3. Włączenie SBD (pcs wymaga zatrzymanego klastra; składnia sprawdzona w `pcs stonith sbd
   enable --help`, pcs 0.12.1):
   ```bash
   pcs cluster stop --all
   pcs stonith sbd enable watchdog=/dev/watchdog0@node1 watchdog=/dev/watchdog0@node2 \
       SBD_WATCHDOG_TIMEOUT=5
   pcs cluster start --all
   pcs property set stonith-watchdog-timeout=10s      # 2 × SBD_WATCHDOG_TIMEOUT
   ```
4. Topologia: poziom 1 — ESP32, poziom 2 — watchdog (`pcs stonith level add`; składnię dla
   urządzenia watchdog w pcs 0.12 sprawdzić w `pcs stonith level --help` przed użyciem).
5. Testy: (a) ESP32 bez zasilania + `pcs stonith fence node1` — oczekiwane przejście na
   poziom 2 i reset node1 po ok. 10 s; (b) odcięcie node1 od sieci (oba łącza) —
   node1 traci kworum i resetuje się sam, node2 przejmuje usługi po `stonith-watchdog-timeout`.

## Ryzyka wariantu A

- SBD dodaje regułę „brak kworum albo zawieszony pacemaker = reset”. Błędna konfiguracja
  objawia się nieoczekiwanymi restartami, dlatego najpierw test na jednym węźle w trybie
  konserwacji.
- W klastrze dwuwęzłowym SBD bez dysku jest bezpieczne tylko z trzecim głosem (QDevice).
  Gdy QDevice nie działa, a węzły tracą łączność, oba mogą się zresetować — dostępność
  spada, ale dane są bezpieczne.
- Ogrodzenie przez watchdog trwa `stonith-watchdog-timeout` (10 s) zamiast potwierdzenia —
  podobnie jak dziś impuls 8 s + ping.

## Uzupełnienie: heurystyki QDevice (wdrożone 4.10.2026; „Heuristics result: Pass” na obu węzłach)

Dziś przy podziale 1:1, gdy oba węzły widzą QNetd, głos dostaje węzeł o niższym numerze
(`Tie-breaker: Node with lowest node ID`, odczyt 4.10.2026) — także wtedy, gdy to on stracił
dostęp do routera i klientów. Heurystyka sprawdzająca ping do routera daje głos partycji,
która ma łączność z siecią:

```bash
pcs quorum device update heuristics mode=sync exec_ping="/bin/ping -q -c 2 -w 2 192.168.0.1"
pcs quorum device status        # „Heuristics: Pass” na obu węzłach
```

`mode=sync` uruchamia heurystykę także w chwili zmiany składu klastra. Zmiana restartuje
`corosync-qdevice` na węzłach; kworum zostaje dzięki głosom samych węzłów.
