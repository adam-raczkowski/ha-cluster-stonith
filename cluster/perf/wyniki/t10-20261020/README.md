# T10 — awaria zasilania węzła i ogradzanie węzła wyłączonego (20.10.2026)

Wykonane 20.10.2026 wieczorem; cel i oczekiwania w [`docs/plan-testow-przelaczania.md`](../../../../docs/plan-testow-przelaczania.md), sekcja T10.
Konfiguracja przebiegu: 100 urządzeń, 1 pomiar/s, QoS 1, bufor 600 (`tools/ot_przebieg.sh C1 100 1 600`).
W chwili startu AKTYWNY = **node1**, ocalały = **node2**.

## Pliki

| Plik | Zawartość |
|---|---|
| `C1.sonda.txt` | `ot_probe.py`: RPO aplikacji, powtórzenia, opóźnienia zapisu (T10a) |
| `C1.porty.txt` | `failover_probe.py --tcp`: przerwy mqtt/pgsql/VIP (T10a) |
| `C1.czasy.txt` | oś czasu przebiegu (start, pełne tempo, zdarzenie, koniec) |
| `C1.sim.txt` | dziennik symulatora (połączenia, potwierdzenia, zerwania) |
| `odczyty-na-zywo.txt` | odczyty stanu klastra w trakcie testu (`pcs`, `/proc/drbd`, kworum, ESP32) — źródło dla split-brain, resynchronizacji i Failed actions |
| `dziennik-agenta-fence_esp32.txt` | dziennik agenta z node2: T10a off, T10b off, on + historia STONITH |

Surowy dziennik symulatora (`C1.log`: nagłówek serii i 33 043 pomiary) zostaje na stacji
w `~/ot-kampania/`, jak dzienniki kampanii — `.gitignore` wyklucza `*.log` i `*.log.*`.

## T10a — wyciągnięcie przewodu zasilającego node1 (awaria zasilania)

Dosłowna „symulacja awarii zasilania” z karty tematu. Przewód wyjęty z zasilacza node1 ≈ 21:57:59
(początek przerw sondy portów). Impuls 8 s trafia na płytę bez AC — przycisk nie działa; agent
potwierdza martwotę pingiem obu adresów.

Oś czasu (od wyciągnięcia przewodu):

| Zdarzenie | Czas | Δ |
|---|---|---|
| wyciągnięcie przewodu (początek przerw) | 21:57:59.49 | 0 |
| agent: START off (kanał 1) | 21:58:08.01 | ~8,5 s |
| agent: PRZYJĘTO seq=15, impuls 8000 ms | 21:58:08.07 | ~8,6 s |
| agent: KONIEC IMPULSU | 21:58:16.19 | ~16,7 s |
| agent: PING 192.168.0.10 / 10.10.10.1 → brak → **Powered OFF** | 21:58:19.26 | ~19,8 s |
| Pacemaker: ogrodzenie node1 potwierdzone | 21:58:19.29 | ~19,8 s |
| usługa z powrotem (koniec przerw portów mqtt i pgsql; ping VIP o 21:58:24,67) | 21:58:24.75 | **~25,3 s** |

| Miara | Wynik | Oczekiwane |
|---|---|---|
| przerwa usługi (porty mqtt i pgsql 25,26 s; ping VIP 25,17 s) | **25,3 s** | 24–29 s ✓ |
| RPO aplikacji (ot_probe) | **2 pomiary** (`plc0040:159`, `plc0092:159`) | 1–12 (kampania, 100 urządzeń) ✓ |
| RPO bloków DRBD | 0 (node2 `UpToDate`, `odczyty-na-zywo.txt`) | 0 ✓ |
| split-brain | brak (`WFConnection Primary/Unknown UpToDate/Outdated`, nie StandAlone) | brak ✓ |
| powtórzenia / RTO zapisu | 10 / 25,20 s | — |
| seq ESP32 kanał 1 | 14 → 15 (+1) | +1 ✓ |

**Powrót node1:** po wpięciu przewodu OptiPlex 990 **wystartował sam** (AC Recovery = włącz;
plan zakładał, że nie). Usługa została na node2 (`resource-stickiness=100`). Resynchronizacja
DRBD node2→node1: 1 186 824 KiB (ok. 1,13 GiB) w bitmapie, zakończona ok. 70 s po odczycie przy
2,8% (co najmniej ok. 16 MiB/s; bez obciążenia usługą — przebieg C1 już się skończył) →
`UpToDate/UpToDate`. Brak Failed actions (`odczyty-na-zywo.txt`).

## T10b — `off` na node1 wyłączonym programowo (S5), z zasilaniem

node1 (zsynchronizowany) zamknięty łagodnie: `pcs cluster stop` + `systemctl poweroff` → S5 z AC,
bez ogradzania. node2 sam, kworum 2 głosy (node2 + QDevice), usługa nietknięta
(`odczyty-na-zywo.txt`, T10b-2). Następnie ręczny
impuls `off` z node2 (kanał 1):

| Zdarzenie | Czas | Δ |
|---|---|---|
| START off | 22:11:48.14 | 0 |
| PRZYJĘTO seq=16, impuls 8000 ms | 22:11:48.19 | +53 ms |
| KONIEC IMPULSU | 22:11:56.31 | +8,17 s |
| PING obu adresów → brak → **Powered OFF** | 22:11:59.38 | +11,24 s |

Δ liczone od START z czasów bezwzględnych (znaczniki `+N ms` w dzienniku agenta liczą od startu
procesu, w którym START wypada na +6 ms).

**Obserwacja autora przy node1 (rozstrzygająca):**
1. wciśnięcie przycisku **włączyło** wyłączony komputer (ruszył wentylator/dioda),
2. po 8 s przytrzymania node1 **twardo się wyłączył** i pozostał ciemny.

Przez 3 min 53 s (od „Powered OFF” 22:11:59 do impulsu `on` 22:15:52) node1 pozostał wyłączony
(AC nie było tracone → AC Recovery go nie wskrzesił). Obserwację skrócono z planowanych 5 min na
polecenie autora, więc samoczynny start po dłuższym czasie (np. Wake-on-LAN) nie jest wykluczony; wrócił dopiero po ręcznym impulsie `on` (22:15:52, seq=17, impuls 400 ms, ping po ~46 s
→ „Powered ON”). node1 dołączył do klastra sam przy starcie; DRBD szybko `UpToDate/UpToDate`,
brak Failed actions. seq ESP32 kanał 1: 14 → 15 (T10a off) → 16 (T10b off) → 17 (on).

**Wniosek T10b:** impuls `off` na węźle w S5 z zasilaniem działa zgodnie z projektem (wciśnięcie
włącza, 8 s przytrzymania wyłącza). Tym razem orzeczenie agenta „Powered OFF” było **prawdziwe**
(node1 skończył wyłączony) — obawiany „fałszywy sukces” się nie zjawił. Pozostaje ograniczenie
„weryfikacja tylko pingiem”: ping 3 s po impulsie nie odróżniłby „wyłączony” od „startuje”; kierunek
do rozdziału 9 — dłuższa weryfikacja pingiem po `off` (np. 30 s).

## Uwagi

- Znacznik `C1.zdarzenie` nie powstał z terminala autora (Enter nie trafił w terminal 2) — utworzony
  ręcznie; nie wpływa na pomiary (przerwa i RPO z sondy portów i `ot_probe`, czasy z dziennika agenta).
- 22:03:25 jeden cykliczny monitor ESP32 z node2 przekroczył 5 s (`timed out`), kolejne OK, bez Failed
  action — przejściowe.
- `HandlePowerKey=ignore`: **T10 tego nie testuje** — w T10a płyta node1 była bez AC (przycisk nie
  działał), a w T10b node1 był wyłączony/startujący (logind nie działa). Potwierdzenie twardego
  wyłączenia przyciskiem przez logind daje ogradzanie węzła **pod napięciem i uruchomionego**
  (kampania T4/T8, 19.10.2026), nie T10.
