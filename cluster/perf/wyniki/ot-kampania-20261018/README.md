# Kampania testów z usługą OT — wyniki

Plan: [`../../../../docs/plan-serii-ot.md`](../../../../docs/plan-serii-ot.md). Jeden wiersz
`przebiegi.csv` = jeden przebieg; pliki `<id>.sonda.txt` (bilans `ot_probe.py`), `<id>.sim.txt`
(przebieg symulatora), `vmstat-<id>-<węzeł>.txt` (CPU i I/O co 1 s), `fd-<id>.txt` (deskryptory
i RSS brokera co 5 s). Dzienniki symulatora (`<id>.log`, setki tysięcy wierszy) zostają na stacji
w `~/ot-kampania/`.

## Przygotowanie 18.10.2026

| Krok | Wynik |
|---|---|
| seria ciągła 18.10 13:46–14:06 (10 urządzeń) | 11 580 pomiarów, RPO 0, bez powtórzeń; w trakcie restart brokera przy `unmanage g_ot` (limit plików, 14:01:19): przerwa zapisu 1,28 s, 10 ponownych połączeń, nic nie zginęło (`seria-ciagla-20261018.sonda.txt`) |
| archiwum przed czyszczeniem | `~/ot-archiwum-20261018-przed-truncate.dump` na stacji (34 MB): 1 914 479 wierszy, pięć serii zgodnych co do sztuki z `ot_serie` (`serie-przed.txt`) |
| `TRUNCATE pomiary`, `VACUUM (ANALYZE)` | tabela pusta (40 kB), `/mnt/drbd` zajęte 82 MB |

## P0 — 1000 urządzeń, 5 min bez zdarzeń (18.10.2026 14:07:17–14:12:18)

QoS 1, bufor 600, interwał 1 s, sesja kolektora trwała; usługa na node1. Ciągły symulator
zatrzymany (te same identyfikatory klientów MQTT `plc0001`…).

| Wielkość | Wynik | Źródło |
|---|---|---|
| pomiary wygenerowane / potwierdzone / w bazie | 300 012 / 300 012 / 300 012 | `P0.sonda.txt` |
| utracone potwierdzone, odrzucone, powtórzenia | 0, 0, 0 | `P0.sonda.txt` |
| połączenia, zerwania | 1000, 0 | `P0.sim.txt` |
| tempo zapisu | ok. 60 000 pomiarów/min (kolektor: 59 989–60 039/min) | Zabbix, dziennik kolektora |
| opóźnienie zapisu: największe / średnie | 0,27 s / ok. 0,08 s | `P0.sonda.txt`, Zabbix |
| najdłuższa przerwa zapisu w bazie | 0,25 s | `P0.sonda.txt` |
| CPU node1 (usługa): średnio / szczyt | 14,2% (us 8,0, sy 6,2) / 26% | `vmstat-P0-node1.txt` |
| iowait node1: średnio / szczyt | 4,2% / 8% | `vmstat-P0-node1.txt` |
| CPU node2 (zapasowy) | średnio 1,3%, szczyt 6% | `vmstat-P0-node2.txt` |
| replikacja DRBD node1 → node2 | średnio 1,13 MB/s, szczyt 1,47 MB/s (ok. 1,1 KB na pomiar: WAL, wiersz, 3 indeksy) | Zabbix `drbd.ns`/`drbd.nr` (średnie 30 s) |
| deskryptory brokera / pamięć | 1009 przez całą próbę / 11 MB RSS | `fd-P0.txt` |
| symulator na stacji | 1002 wątki, ok. 27% jednego rdzenia, 70 MB RSS | `ps` w trakcie |

**Wnioski.** 1000 urządzeń mieści się w zasobach z dużym zapasem: węzeł z usługą zajęty
w kilkunastu procentach, replikacja to ok. 0,4% przepustowości kabla. Broker potrzebował 1009
deskryptorów — bez podniesionego 18.10.2026 limitu (było 1024) zabrakłoby zapasu na falę
połączeń po przełączeniu. Przebiegi A6 i B8 (1000 urządzeń) mogą się odbyć.

## Sesja A — wstrzymana po A3-1 (18.10.2026 14:30–14:52)

| Id | Scenariusz | Przerwa VIP / MQTT / PostgreSQL [s] | RTO zapisu [s] | Utracone potwierdzone | Powtórzenia | Wynik |
|---|---|---|---|---|---|---|
| A1 | T9a: `kill -9` brokera na node1 | 0 / 12,00 / 0 | 12,48 | 0 | 3 | zgodny: restart w miejscu, VIP i baza bez zmian |
| A2 | T9b: nieudany start brokera na node1 | 0,83 / 18,01 / 1,60 | 18,33 | 0 | 11 | zgodny: cały stos na node2 bez ogradzania |
| A3-1 | T1: `pcs node standby node2` | 1,04 / 5,20 / 2,00 | 6,11 | **369** | 0 | **niezgodny** — hipoteza RPO 0; seria wstrzymana (kryterium przerwania z planu) |

Analiza A3-1 (`A3-1.analiza.txt`): wszystkie 311 pomiarów, które broker na node1 potwierdził w ciągu
0,54 s między swoim startem a wznowieniem sesji kolektora, zginęło; zginęło też 49 z 108 potwierdzonych
przez stary broker po zatrzymaniu kolektora i 9 tuż po wznowieniu sesji (razem 369, `przebiegi.csv`). Broker przywraca sesję kolektora z pliku trwałości, ale nie
dostarcza do niej wiadomości, dopóki kolektor nie połączy się ponownie, a kolejka z chwili zatrzymania
nie przetrwała przeniesienia. A1 i A2 nie straciły nic tylko dzięki kolejności powrotu (urządzenia po
kolektorze). To właśnie różnica między RPO bloków (DRBD: 0) a RPO aplikacji, którą seria miała zmierzyć.

## Poprawka i powtórka A3 (18.10.2026 15:36–15:49)

Poprawka „VIP startuje po grupie OT” (README usługi, sekcja „Poprawka po A3-1”) wdrożona 15:36–15:38:
pliki na obu węzłach przy `unmanage g_ot`, restart kolektora na node1, `pcs-vip-po-ot.sh` z wypchnięciem
(`wdrozenie-vip-po-ot.txt`; wypchnięcie bez żadnej akcji na zasobach). Ciągła seria 10 urządzeń
(`seria-ciagla-20261018c.sonda.txt`) straciła przy restarcie kolektora **1 pomiar** (`plc0003:2516`,
15:36:45): kolektor w starej wersji odebrał go i rozłączył się bez potwierdzenia, a broker nie dostarczył
go ponownie po wznowieniu sesji — dokładnie przypadek, który nowa wersja zamyka (zapis i potwierdzenie
odebranego przed rozłączeniem).

| Id | Węzeł w standby | Przerwa VIP / MQTT / PostgreSQL [s] | RTO zapisu [s] | Utracone | Powtórzenia | Opróżnianie [s] |
|---|---|---|---|---|---|---|
| A3-1 (przed) | node2 | 1,04 / 5,20 / 2,00 | 6,11 | **369** | 0 | 0,83 |
| A3b-1 | node1 | 7,07 / 7,01 / 7,01 | 6,98 | 0 | 0 | 1,09 |
| A3b-2 | node2 | 7,07 / 7,01 / 7,01 | 6,94 | 0 | 0 | 1,44 |
| A3b-3 | node1 | 7,28 / 7,21 / 7,21 | 7,07 | 0 | 0 | 1,41 |

**Wniosek.** Po poprawce kontrolowane przełączenie nie traci pomiarów (3 × RPO 0, bez powtórzeń),
a przerwa usługi jest powtarzalna: ok. 7,0–7,2 s. Przerwa pingu VIP wydłużyła się z ok. 1 s do ok. 7 s,
bo adres czeka na całą usługę — ping VIP mierzy teraz dostępność usługi, a nie samego adresu.
Przerwa zapisu do bazy jest podobna jak przed poprawką (6,1 s wobec 6,9–7,1 s).

## Sesja A — dokończenie (18.10.2026 16:02–16:24)

| Id | Scenariusz | Urządzeń, QoS | Przerwa VIP / MQTT / PostgreSQL [s] | RTO zapisu [s] | Utracone | Powt. | Opróżnianie [s] | Wynik |
|---|---|---|---|---|---|---|---|---|
| A4 | T1, standby node2 | 100, QoS 0 | 7,07 / 7,01 / 7,01 | 7,11 | **757** | 0 | 0 | zgodny z hipotezą: QoS 0 traci wszystko wysłane w czasie przerwy (ok. 7,6 s × 100/s) |
| A5 | T1, standby node1 | 10, QoS 1 | 6,86 / 7,01 / 7,01 | 7,01 | 0 | 0 | 1,11 | zgodny |
| A6 | T1, standby node2 | 1000, QoS 1 | 7,28 / 7,21 / 7,21 | 7,18 | 0 | 0 | 1,22 | zgodny: 761 671 pomiarów, zaległość ok. 7 tys. opróżniona w 1,2 s |

**Obciążenie przy przełączeniu z 1000 urządzeń (A6, `vmstat-A6-*.txt`, co 1 s):**

| Węzeł | Przed zdarzeniem | 16:10:50–16:12:10 (przełączenie i opróżnianie) | Po przełączeniu |
|---|---|---|---|
| node1 (przejmuje) | CPU średnio 1,5% | średnio 19,5%, szczyt **54%** o 16:11:00 (10 s po zdarzeniu: start usług i zaległości) | średnio 19,8%, szczyt 25% |
| node2 (oddaje) | CPU średnio 12,6% | szczyt 34% o 16:10:54 (zatrzymanie) | średnio 1,2% |

Broker na node2 przed przełączeniem: 1009 deskryptorów (`fd-A6-node2.txt`).

**Resynchronizacja po powrocie węzła ze standby (A6):** node2 po ok. 10 min w standby przy 1000
urządzeń nadrabiał 520 MB zmian przez **98 s (ok. 5,3 MB/s)** — w tym czasie ma dysk `Inconsistent`,
więc awaria węzła aktywnego zatrzymałaby usługę. Szybkość resynchronizacji ogranicza konfiguracja DRBD
(domyślny regulator), nie łącze (306 MB/s) — do rozważenia, bez zmian 18.10.2026.

**Wniosek z sesji A.** Po poprawce „VIP po grupie OT” kontrolowane przełączenie z QoS 1 i buforem nie
traci danych przy 10, 100 i 1000 urządzeń; przerwa usługi ok. 7 s niezależnie od skali, opróżnianie
zaległości ok. 1–1,4 s. QoS 0 traci pomiary z całej przerwy nawet przy przełączeniu kontrolowanym.
Narzędzia: A5 miał krótszą rozgrzewkę (skrypt brał tempo z poprzedniego przebiegu — poprawione:
70 s przed pierwszym sprawdzeniem), A6 zakończony SIGTERM-em (proces w tle dziedziczył ignorowany
SIGINT — `ot_sim.py` i `failover_probe.py` przywracają teraz obsługę SIGINT); żadne nie wpływa na
zmierzone zdarzenie.

## Sesja B — awarie węzła (19.10.2026 21:27–23:30)

Autor przy klastrze (kable w T8, logowanie po restartach). Awaria jądra przez `echo c > /proc/sysrq-trigger`
z panelu tmux, izolacja przez wyjęcie `eno1` i kabla 2,5 GbE, włączanie węzła impulsem `on` przez
agenta (`stonith_admin --unfence`) lub przyciskiem (B2-2, B2-3). Każdy przebieg: 100 urządzeń, QoS 1,
bufor 600, sesja trwała, autozapis 1800 s — o ile w tabeli nie podano inaczej. Czas „usługa po” = od
zdarzenia do pierwszej odpowiedzi portu 1883 (`failover_probe.py`), „ogrodzenie po” = z historii
`stonith_admin` (gdzie zapisano). Kolejne awarie dotyczą na przemian node1 i node2.

| Id | Zdarzenie | Zmiana wzgl. bazowej | Usługa po [s] | Ogrodzenie po [s] | Utracone | Odrzucone | Powt. | Opróżnianie [s] |
|---|---|---|---|---|---|---|---|---|
| B1-1 | T4 node1 | — | 27,4 | ok. 14 (historia) | 9 | 0 | 0 | 1,01 |
| B1-2 | T4 node2 | — | 26,4 | — | 10 | 0 | 0 | 0,19 |
| B1-3 | T4 node1 | — | 25,5 | — | 9 | 0 | 0 | 0,96 |
| B2-1 | T8 node2 | — | 24,3 | — | 1 | 0 | 0 | 0,92 |
| B2-2 | T8 node1 | — | 27,3 | — | 6 | 0 | 0 | 0,88 |
| B2-3 | T8 node2 | — | 24,2 | 19,6 | 12 | 0 | 0 | 0,93 |
| B3 | T4 node1 | QoS 0 | 28,1 | 23,4 | **890** | 0 | 0 | 0,87 |
| B4 | T4 node2 | bez bufora | 25,7 | 20,9 | 9 | **1327** | 0 | 0 |
| B5 | T4 node1 | sesja czysta kolektora | 25,2 | 20,6 | 5 | 0 | 0 | 1,00 |
| B6 | T4 node2 | autozapis co 1000 zmian | 25,6 | 21,0 | 12 | 0 | 1 | 1,00 |
| B7 | T4 node1 | 10 urządzeń | 29,1 | 24,6 | 0 | 0 | 0 | 0,67 |
| B8 | T4 node2 | 1000 urządzeń | 28,0 | 22,4 | 34 | 0 | 0 | 1,31 |

**Obciążenie przy 1000 urządzeń (B8, `vmstat-B8-*.txt`):** node2 przed awarią CPU średnio 16,5%
(szczyt 27%), broker 1009 deskryptorów; node1 w minucie przejęcia CPU średnio 12,3%, **szczyt 69%**
o 23:26:40 (start usług i zaległości z 1000 buforów), iowait do 26%; po przejęciu średnio 14,7%.
PostgreSQL po awarii: `redo` 0,69 s (WAL od ostatniego punktu kontrolnego 23:21:35), baza gotowa
23:26:35,5; kolektor zasubskrybował 23:26:38,5; VIP 23:26:38,8.

**Wnioski z sesji B:**

- **Przerwa usługi przy awarii węzła: 24–29 s**, niezależnie od liczby urządzeń i wariantu
  (T1 kontrolowane: 7 s). Składowe: wykrycie przez Corosync i decyzja (ok. 6–10 s), impuls ESP32 8 s
  i potwierdzenie pingiem (razem ogrodzenie po 19,6–24,6 s od zdarzenia; w B1-1 ok. 14 s), potem promote DRBD,
  montowanie, odtwarzanie bazy, broker, kolektor, VIP (ok. 4–5 s).
- **RPO aplikacji przy QoS 1 z buforem: 0–34 pomiarów = jedna partia kolektora** (do 100 ms ×
  tempo): 0 przy 10 urządzeń, 1–12 przy 100 (B2-1: 1), 34 przy 1000. To wiadomości potwierdzone urządzeniom
  przez broker, których kolektor nie zdążył zapisać — okno ryzyka z README usługi. RPO bloków DRBD = 0
  w każdym przebiegu (bez split-brain, `fence-peer`: „peer was stonithed”).
- **QoS 0 (B3): 890 utraconych** — urządzenia pisały „w ciemno” przez ok. 14 s, aż brak odpowiedzi na
  PINGREQ ujawnił zerwanie (`--keepalive 10`, `--ack-timeout 5`); potem buforowały.
- **Bez bufora (B4): 1327 odrzuconych przez urządzenia** z ok. 13 s przerwy + 9 z partii w locie.
- **Sesja czysta kolektora (B5) i częsty autozapis brokera (B6) bez wpływu** — po poprawce „VIP po
  grupie OT” broker nie ma kolejki dla kolektora w chwili awarii, więc trwałość sesji i częstotliwość
  autozapisu nie mają czego chronić. B6 dał jedno powtórzenie (wiadomość z pliku trwałości dostarczona
  ponownie).
- **Opróżnianie zaległości: ok. 1 s** niezależnie od skali (0,2–1,3 s), bo bufory 100 urządzeń ×
  25 s = 2500 pomiarów, a 1000 × 28 s = 28 000 pomiarów kolektor zapisuje w kilku partiach.

Uwagi do pomiaru: w B2-1 wykrywacz odcięcia zadziałał na chwilowy zanik pingu przy wyjęciu `eno1`
(przebudowa RSTP 1,25 s), właściwy czas zdarzenia wzięto z sondy portów; od B2-2 wykrywacz wymaga
3 s bez odpowiedzi (`tools/ot_wykryj_odciecie.sh`). Okno tmux `zabbix` zniknęło w trakcie sesji —
alarmy Zabbixa z sesji B do przejrzenia później (okno serwisowe do 00:27).

Uwaga do pomiaru: `vmstat` na node2 nie pokazuje zapisów replikacji DRBD (moduł składa żądania
z pominięciem licznika, z którego korzysta `vmstat`), dlatego ruch replikacji pochodzi
z liczników DRBD.
