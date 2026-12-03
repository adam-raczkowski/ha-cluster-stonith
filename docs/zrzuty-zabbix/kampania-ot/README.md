# Wykresy Zabbixa z sesji B kampanii testów OT (19.10.2026)

Wykresy z historii Zabbixa 7.4 (VM 192.168.0.30) dla sesji B kampanii testów przełączania
z usługą OT: 12 przebiegów T4 (awaria jądra) i T8 (izolacja węzła) między **21:27 a 23:30
19.10.2026** (czas lokalny CEST). Wyniki liczbowe przebiegów i wnioski są w
[`cluster/perf/wyniki/ot-kampania-20261018/`](../../../cluster/perf/wyniki/ot-kampania-20261018/README.md)
(`przebiegi.csv`, `B*.czasy.txt`); materiał do rozdziału 8 pracy.

Pobrane 20.10.2026 narzędziem [`tools/zabbix_charts.py`](../../../tools/zabbix_charts.py) (wykresy
`chart.php` serwera, konto tylko do odczytu `podglad`):

```bash
python3 tools/zabbix_charts.py --password-file ~/.config/lab-stonith/zabbix-viewer-password \
    --from "2026-10-19 21:27:00" --to "2026-10-19 23:30:00" \
    --out docs/zrzuty-zabbix/kampania-ot --prefix sesja-b-
```

Historia Zabbixa trzyma surowe próbki 31 dni (węzły) i 90 dni (pozycje OT), więc wykresy da się
odtworzyć do ok. 19.11.2026; później zostają tylko trendy godzinowe.

## Pliki

| Plik | Zakres | Co pokazuje |
|---|---|---|
| `sesja-b-cpu-oba-wezly.png` | 21:27–23:30 | obciążenie CPU i iowait obu węzłów na jednym wykresie |
| `sesja-b-cpu-iowait-node1.png` | 21:27–23:30 | CPU i iowait node1 |
| `sesja-b-cpu-iowait-node2.png` | 21:27–23:30 | CPU i iowait node2 |
| `sesja-b-replikacja-drbd.png` | 21:27–23:30 | ruch replikacji DRBD wysyłany przez każdy węzeł (kabel 2,5 GbE) |
| `sesja-b-kabel-2-5gbe.png` | 21:27–23:30 | ruch wysyłany przez interfejs kabla `enp1s0` (licznik interfejsu, próbki co 3 min) |
| `sesja-b-opoznienie-zapisu-ot.png` | 21:27–23:30 | największe i średnie opóźnienie zapisu w historianie (widok `ot_tempo`) |
| `b5-b8-opoznienie-zapisu-ot.png` | 22:38–23:30 | to samo dla B5–B8, w skali sekund (bez artefaktu opisanego niżej) |
| `b8-cpu-oba-wezly.png` | 23:23–23:33 | B8 (1000 urządzeń): CPU i iowait obu węzłów |
| `b8-replikacja-drbd.png` | 23:23–23:33 | B8: replikacja przed awarią node2 i resynchronizacja po jego powrocie |
| `b8-opoznienie-zapisu-ot.png` | 23:23–23:33 | B8: opóźnienie zapisu przy przejęciu 1000 urządzeń |

## Pozycje Zabbixa

| Seria | Host | Klucz | Próbkowanie |
|---|---|---|---|
| obciążenie CPU | node1, node2 | `system.cpu.util` | średnia z 1 min |
| iowait | node1, node2 | `system.cpu.util[,iowait]` | średnia z 1 min |
| replikacja DRBD wysyłana | node1, node2 | `cluster.metric[drbd.ns]` (zbieracz `cluster-state`, B/s) | 30 s |
| ruch kabla 2,5 GbE | node1, node2 | `net.if.out["enp1s0"]` | 3 min |
| największe opóźnienie zapisu | vip | `ot.tempo.max_opoznienie` ← ODBC `db.odbc.get[ot.tempo,…]` (`SELECT * FROM ot_tempo`) | 30 s, okno ostatniej minuty |
| średnie opóźnienie zapisu | vip | `ot.tempo.srednie_opoznienie` (jak wyżej) | 30 s, okno ostatniej minuty |

Opóźnienie zapisu to `odebrano − czas` pomiaru (zegar historiana minus zegar urządzenia),
liczone z wierszy zapisanych w ostatniej minucie (`cluster/services/ot/schema.sql`).

## Przebiegi sesji B na wykresach

Godzina zdarzenia z `przebiegi.csv` (dla T8 z sondy portów); start i koniec z `B*.czasy.txt`.
Węzeł awarii to węzeł aktywny w chwili zdarzenia; drugi przejmuje usługę.

| Przebieg | Scenariusz | Węzeł awarii | Urządzeń / QoS / bufor | Start | Zdarzenie | Koniec | Przerwa VIP |
|---|---|---|---|---|---|---|---|
| B1-1 | T4 awaria jądra | node1 | 100 / 1 / 600 | 21:27:32 | 21:29:52 | 21:31:23 | 26,8 s |
| B1-2 | T4 awaria jądra | node2 | 100 / 1 / 600 | 21:45:53 | 21:48:05 | 21:49:37 | 26,6 s |
| B1-3 | T4 awaria jądra | node1 | 100 / 1 / 600 | 21:51:06 | 21:53:18 | 21:54:49 | 25,6 s |
| B2-1 | T8 izolacja | node2 | 100 / 1 / 600 | 21:56:23 | 21:59:18 | 22:00:46 | 24,3 s |
| B2-2 | T8 izolacja | node1 | 100 / 1 / 600 | 22:02:24 | 22:15:07 | 22:16:41 | 27,0 s |
| B2-3 | T8 izolacja | node2 | 100 / 1 / 600 | 22:22:25 | 22:25:25 | 22:26:53 | 24,3 s |
| B3 | T4, QoS 0 | node1 | 100 / 0 / 600 | 22:28:24 | 22:30:36 | 22:32:07 | 28,1 s |
| B4 | T4, bez bufora | node2 | 100 / 1 / 0 | 22:33:22 | 22:35:33 | 22:37:05 | 25,7 s |
| B5 | T4, czysta sesja kolektora | node1 | 100 / 1 / 600 | 22:39:59 | 22:42:11 | 22:43:42 | 25,2 s |
| B6 | T4, częsty autozapis brokera | node2 | 100 / 1 / 600 | 23:07:57 | 23:10:08 | 23:11:40 | 25,8 s |
| B7 | T4, 10 urządzeń | node1 | 10 / 1 / 600 | 23:18:58 | 23:21:10 | 23:22:41 | 28,6 s |
| B8 | T4, 1000 urządzeń | node2 | 1000 / 1 / 600 | 23:23:59 | 23:26:11 | 23:27:44 | 28,1 s |

Przerwy między przebiegami (np. 21:32–21:45, 22:44–23:07) to powrót ogrodzonego węzła,
resynchronizacja DRBD i przygotowanie kolejnego przebiegu.

Oś czasu zdarzeń (1 znak = 1 min; n1/n2 — węzeł awarii):

```
   21:30          21:45          22:00          22:15          22:30          22:45          23:00          23:15          23:30
-----|--------------|--------------|--------------|--------------|--------------|--------------|--------------|--------------|
     ▼                 ▼    ▼     ▼               ▼         ▼     ▼    ▼     ▼                           ▼          ▼    ▼
     B1-1 n1                B1-3 n1               B2-2 n1         B3 n1      B5 n1                                  B7 n1
                       B1-2 n2    B2-1 n2                   B2-3 n2    B4 n2                             B6 n2           B8 n2
```

## Jak czytać wykresy

- **Luki w liniach** to czas, gdy węzeł był ogrodzony i uruchamiał się ponownie (agent Zabbixa
  nie odpowiada), a dla pozycji OT — przerwa usługi (zapytanie ODBC przez VIP nie dochodzi).
  Zabbix łączy linią próbki po obu stronach krótkiej luki, więc odcinek po awarii węzła
  (np. node2 23:26–23:29 na `b8-cpu-oba-wezly.png`) to interpolacja, nie pomiar.
- **Szczyty po każdej awarii na `sesja-b-replikacja-drbd.png`** (do 11 MB/s) to resynchronizacja
  DRBD po powrocie ogrodzonego węzła: wysyła węzeł, który przejął usługę.
- **Obciążenie CPU jest uśrednione do 1 min**, więc krótkie szczyty są spłaszczone: w B8 Zabbix
  pokazuje najwyżej 13,8% na node1, a `vmstat` co 1 s dał szczyt 69% CPU i 26% iowait o 23:26:40
  (`vmstat-B8-node1.txt`). Do opisu obciążenia przy przełączaniu liczby z `vmstat`, wykres
  Zabbixa jako tło.
- **Opóźnienie zapisu po przełączeniu** (B5–B8: 25–37 s) odpowiada przerwie usługi: pomiary
  zbuforowane w urządzeniach trafiają do bazy po powrocie usługi z opóźnieniem równym czasowi
  przerwy, a po minucie wartość wraca do zera.
- **Artefakt w B1–B4 (do 1 h 24 min na `sesja-b-opoznienie-zapisu-ot.png`).** Po każdym
  przełączeniu od 21:30 do 22:36 największe opóźnienie skacze do wartości rosnącej z czasem
  (1103 s o 21:30:38, 5043 s o 22:36:09) — zawsze odpowiada pomiarowi z czasem urządzenia
  ok. 21:12, czyli sprzed sesji B. To jedna wiadomość z serii ciągłej, dostarczana ponownie
  po każdym przełączeniu (wyjaśnienie niżej). Znika od B5, w którym kolektor połączył się
  z czystą sesją. Nie wpływa na wyniki przebiegów (`ot_probe.py` liczy tylko serię danego
  przebiegu), ale psuje skalę wykresu — do pracy lepszy `b5-b8-opoznienie-zapisu-ot.png`.

### Skąd artefakt w B1–B4 (sprawdzone w historianie 20.10.2026)

Zapytanie (tylko odczyt, rola `historian` przez VIP):

```sql
SELECT seria, urzadzenie, seq, czas, count(*), min(odebrano), max(odebrano)
FROM pomiary WHERE czas < '2026-10-19 21:27' AND odebrano > '2026-10-19 21:27'
GROUP BY 1, 2, 3, 4;
```

zwraca jeden pomiar: seria ciągła `20261018-162401`, **`plc0006`, seq 103676, czas urządzenia
21:11:56,168**, 8 wierszy po 21:27. Razem z pierwszym zapisem jest ich 9:

| Wiersz | Zapisany | Przełączenie (zdarzenie) | Opóźnienie [s] |
|---|---|---|---|
| oryginał | 21:11:56,269 | — | 0,10 |
| 1 | 21:30:19 | B1-1 (21:29:52) | 1103 |
| 2 | 21:48:31 | B1-2 (21:48:05) | 2196 |
| 3 | 21:53:43 | B1-3 (21:53:18) | 2507 |
| 4 | 21:59:42 | B2-1 (21:59:18) | 2866 |
| 5 | 22:15:34 | B2-2 (22:15:07) | 3818 |
| 6 | 22:25:48 | B2-3 (22:25:25) | 4433 |
| 7 | 22:31:03 | B3 (22:30:36) | 4747 |
| 8 | 22:35:59 | B4 (22:35:33) | 5043 |

Każde ponowne dostarczenie przypada 24–27 s po zdarzeniu, czyli w chwili wznowienia sesji
kolektora na nowym węźle — dokładnie raz na przełączenie. Innych powtórzeń w sesji B poza B6
(niżej) nie ma. Mechanizm:

```
 21:11:56,17  broker wysyła plc0006:103676 do kolektora (QoS 1, w locie, czeka na PUBACK)
 21:11:56,2   AUTOZAPIS bazy Mosquitto na DRBD — plik ma tę wiadomość jako niepotwierdzoną
 21:11:56,27  kolektor: COMMIT partii, PUBACK — broker usuwa ją tylko z pamięci
 21:29:52     B1-1: awaria jądra; od autozapisu 18 min < 30 min, pliku nikt nie nadpisał
 21:30:19     nowy broker czyta plik → wznowiona sesja kolektora ma wiadomość w locie
              → ponowne wysłanie (DUP) → nowy wiersz → PUBACK znów tylko w pamięci
 21:48 … 22:35  to samo przy B1-2 … B4: każdy broker żył 5–18 min, krócej niż okres autozapisu
 22:42        B5: kolektor z czystą sesją — broker kasuje starą sesję razem z wiadomością
```

- **Wiadomość była potwierdzona, ale tylko w pamięci brokera.** Kolektor zapisał ją po 0,1 s
  i wysłał PUBACK po COMMIT (manual ack). Mosquitto nie zapisuje pliku trwałości przy
  potwierdzeniu, tylko przy autozapisie (`autosave_interval 1800`) i przy zatrzymaniu. Autozapis
  trafił w ok. 0,1 s okna między wysłaniem wiadomości do kolektora a PUBACK: `plc0009:103676`
  (czas 21:11:56,256) zapisano w tej samej partii co `plc0006` (21:11:56,269), a w pliku go nie
  ma, więc autozapis nastąpił między 21:11:56,17 a 21:11:56,26.
- **Dlaczego autozapis akurat wtedy.** W serii ciągłej przed 21:26:58 nie ma żadnej przerwy
  zapisu, więc broker nie był restartowany: to zwykły autozapis. Broker wystartował po
  przełączeniu A6 (18.10, VIP z powrotem 16:10:59,5, a VIP startuje po grupie OT), ok. 16:10:58.
  Pętla Mosquitto zapisuje, gdy `ostatni_zapis + autosave_interval < teraz` w pełnych sekundach,
  czyli co 1801 s; 58. zapis od 16:10:58 wypada na 19.10 21:11:56. Zgadza się co do sekundy,
  ale dziennika brokera z tej chwili nie ma (`log_type` bez `information`), więc to rachunek,
  nie zapis z logu.
- **Dlaczego wracała 8 razy.** Awaria jądra (T4) i izolacja (T8) nie dają brokerowi zapisać
  stanu, więc nowy broker zaczyna od pliku z ostatniego autozapisu. Okres autozapisu liczy się od
  startu brokera, a przełączenia w B1–B4 szły co 5–18 min — żaden broker nie dożył pierwszego
  autozapisu i plik z 21:11:56 przetrwał wszystkie 8 przełączeń. B5 (czysta sesja) usunął sesję
  z wiadomością, a przygotowanie B6 (częsty autozapis na obu węzłach) nadpisało plik.
- **B6 (autozapis co 1000 zmian) to ten sam mechanizm w małej skali:** jedno powtórzenie
  z tabeli wyników to `plc0030:120` (czas 23:09:57,116, zapisany 23:09:57,120 i ponownie
  23:10:33,8 po awarii o 23:10:08). W B7 już nie wróciła — plik nadpisał częsty autozapis
  albo zapis przy wycofaniu konfiguracji B6.
- **Wniosek do pracy.** Po awarii węzła broker cofa się do stanu z ostatniego autozapisu
  (do 30 min). Dla wiadomości już zapisanych w bazie skutkiem są tylko powtórzenia — MQTT
  QoS 1 gwarantuje dostarczenie „co najmniej raz”, a historian je zlicza (`ot_serie.powtorzen`,
  świadomie bez unikalności `(seria, urzadzenie, seq)`). Gdyby powtórzenia miały nie trafiać
  do bazy, kolektor musiałby być idempotentny (np. indeks unikalny i `ON CONFLICT DO NOTHING`).
  Widok `ot_tempo` liczy opóźnienie z czasu urządzenia, więc pojedyncze stare powtórzenie
  wystarcza, by zawyżyć `max_opoznienie_s`; średnią podnosi najwyżej o ok. 1 s (jeden wiersz
  na kilka tysięcy w minucie).
