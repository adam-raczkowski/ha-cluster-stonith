# Plan serii testów przełączania z usługą OT

Plan z 18.10.2026. **Przygotowanie wykonane 18.10.2026** (próba P0 przeszła). **Sesja A wstrzymana po A3-1** (18.10.2026): T1 z QoS 1 i buforem stracił 369 potwierdzonych pomiarów — broker nie dostarcza wiadomości do przywróconej sesji kolektora przed jego ponownym połączeniem; analiza w wynikach kampanii. Poprawka (VIP po grupie OT — README usługi, sekcja „Poprawka po A3-1”) wdrożona 18.10.2026; powtórka A3 (A3b-1…3): RPO 0, przerwa usługi 7,0–7,2 s. Sesja A zakończona 18.10.2026 (A4: QoS 0 traci 757; A5, A6: RPO 0; przerwa usługi ok. 7 s przy 10–1000 urządzeń). **Sesja B zakończona 19.10.2026** (12 przebiegów: awaria węzła 24–29 s, RPO = jedna partia kolektora 0–34, QoS 0: 890, bez bufora: 1327 odrzuconych) — wyniki i wnioski w katalogu wyników. **Kampania zakończona.** Wyniki: [`../cluster/perf/wyniki/ot-kampania-20261018/`](../cluster/perf/wyniki/ot-kampania-20261018/). Zadanie 4 karty: testy odporności na awarie
z usługą i analiza obciążenia przy przełączaniu. Opis scenariuszy T1, T4, T8 i T9:
[`plan-testow-przelaczania.md`](plan-testow-przelaczania.md). Osie eksperymentów i oczekiwania:
[`../cluster/services/ot/README.md`](../cluster/services/ot/README.md), sekcja „Eksperymenty”.
Punkt odniesienia (dysk, łącze): [`../cluster/perf/README.md`](../cluster/perf/README.md).

## W skrócie

| Blok | Zawartość | Czas | Autor przy klastrze |
|---|---|---|---|
| Przygotowanie | archiwum i czyszczenie historiana, limit plików brokera, zegary, okno serwisowe, próba 1000 urządzeń bez zdarzeń | ok. 35 min | zgoda na czyszczenie i zmianę na węzłach |
| Sesja A | T9a, T9b, T1 (×3), T1 z QoS 0, T1 przy 10 i 1000 urządzeń | ok. 70 min | nie (tylko start) |
| Sesja B | T4 (×3), T8 (×3), cztery warianty konfiguracji z T4, T4 przy 10 i 1000 urządzeń | ok. 2 h 30 min | tak: logowanie po restarcie węzła, kable w T8 |

Razem ok. 4 h 15 min aktywnych testów. Sesja A nie wyłącza węzłów, sesja B wyłącza je w każdym
przebiegu. Sesje można zrobić w różne dni.

## Konfiguracja bazowa i co zmieniamy

Pełne skrzyżowanie osi z README usługi (QoS × bufor × sesja kolektora × autozapis × liczba
urządzeń × scenariusz) to 192 przebiegi. Plan zmienia **jeden czynnik naraz** względem
konfiguracji bazowej, a powtarza trzy razy tylko scenariusze główne.

| Czynnik | Bazowo | Warianty w planie |
|---|---|---|
| liczba urządzeń | 100 | 10, 1000 |
| QoS urządzeń | 1 | 0 |
| bufor w urządzeniu | 600 pomiarów (10 min) | brak |
| sesja kolektora (`OT_CLEAN_SESSION`) | trwała (0) | czysta (1) |
| autozapis brokera | co 1800 s | `autosave_on_changes true`, `autosave_interval 1000` (zapis co 1000 zmian, przy 100 urządzeniach ok. co 10 s) |
| interwał pomiaru | 1 s | bez zmian |

```
               ┌──────────── scenariusz ────────────┐
               T9a   T9b   T1    T4    T8
 bazowa (100)   1     1     3     3     3     ◀── powtórzenia: rozrzut RTO
 QoS 0                      1     1           ◀── straty bez potwierdzeń
 bez bufora                       1           ◀── straty z czasu przerwy
 sesja czysta                     1           ◀── wiadomości bez subskrypcji
 autozapis często                 1           ◀── okno ryzyka brokera
 10 urządzeń                1     1           ◀── skala: zaległości,
 1000 urządzeń              1     1               obciążenie, odtwarzanie bazy
```

## Lista przebiegów

Identyfikator przebiegu = nazwa dziennika symulatora (`~/ot-kampania/<id>.log`).

| Id | Sesja | Scenariusz | Urządzeń | Zmiana względem bazowej | Powt. | Czas [min] | Hipoteza |
|---|---|---|---|---|---|---|---|
| P0 | przyg. | brak zdarzeń, 5 min | 1000 | — | 1 | 10 | stałe 60 000 pomiarów/min, opóźnienie < 0,5 s, broker < 1100 deskryptorów |
| A1 | A | T9a padnięcie brokera | 100 | — | 1 | 7 | restart w miejscu, przerwa MQTT ≤ ok. 20 s, RPO 0 lub pojedyncze, możliwe powtórzenia |
| A2 | A | T9b nieudany start | 100 | — | 1 | 9 | cały stos na drugim węźle bez ogradzania, RPO 0 |
| A3 | A | T1 standby | 100 | — | 3 | 3 × 8 | przerwa VIP 1–3 s, RPO 0, bez powtórzeń lub pojedyncze |
| A4 | A | T1 standby | 100 | QoS 0 | 1 | 8 | straty nawet przy kontrolowanym przełączeniu (do wykrycia zerwania przez urządzenie) |
| A5 | A | T1 standby | 10 | — | 1 | 8 | jak A3 |
| A6 | A | T1 standby | 1000 | — | 1 | 11 | RPO 0, dłuższe opróżnianie zaległości |
| B1 | B | T4 awaria jądra | 100 | — | 3 | 3 × 11 | przerwa VIP ok. 25 s, straty tylko z okna ryzyka, zaległości dosłane w kilka sekund |
| B2 | B | T8 izolacja | 100 | — | 3 | 3 × 13 | jak B1, RPO bloków 0, bez split-brain |
| B3 | B | T4 | 100 | QoS 0 | 1 | 11 | straty ≈ (ogrodzenie + przejęcie + wykrycie) × 100/s |
| B4 | B | T4 | 100 | bez bufora | 1 | 11 | straty ≈ czas przerwy × 100/s, odrzucone przez urządzenia |
| B5 | B | T4 | 100 | sesja czysta kolektora | 1 | 11 + 5 | straty pomiarów wysłanych przed subskrypcją kolektora |
| B6 | B | T4 | 100 | autozapis co 1000 zmian | 1 | 11 + 5 | mniej strat z okna ryzyka niż B1, kosztem zapisów na DRBD |
| B7 | B | T4 | 10 | — | 1 | 11 | jak B1 |
| B8 | B | T4 | 1000 | — | 1 | 14 | odtwarzanie PostgreSQL po awarii wydłuża RTO, fala połączeń |

„+ 5” to zmiana konfiguracji na obu węzłach i jej wycofanie (zasada 1 z README usługi: przy
`pcs resource unmanage g_ot`). Kolejność w sesji B: najpierw B1 i B2 (konfiguracja bazowa),
potem warianty, na końcu skala. Po każdej awarii usługa jest na drugim węźle — kolejny przebieg
dotyczy tego węzła, więc awarie rozkładają się na oba komputery. Węzeł, który uległ awarii,
trafia do tabeli wyników.

## Przebieg jednego testu

**Przed** (klaster w pełni sprawny — inaczej nie zaczynamy):

```bash
pcs status --full | grep -E "Online|Failed|Stopped"; cat /proc/drbd   # 2 online, UpToDate/UpToDate
corosync-quorumtool -s | grep -E "Quorate|Total votes"                 # Yes, 3
stonith_admin --history '*' --verbose | tail -2                        # odnotować stan
# T4/T8: ESP32 odpowiada (GET /status), oba węzły pingują
```

**Przebieg** (stacja, dwa terminale):

```bash
python3 tools/ot_sim.py --devices 100 --qos 1 --buffer 600 --password-file ~/.mqtt-lab ~/ot-kampania/B1-1.log
python3 tools/failover_probe.py --tcp mqtt=192.168.0.50:1883,pgsql=192.168.0.50:5432
# rozgrzewka 2 min (przy 1000 urządzeń: do pełnego tempa w ot_tempo, potem 2 min)
# przebiegi z 1000 urządzeń: na obu węzłach `vmstat 1 > /root/vmstat-<id>.txt` (CPU i I/O co 1 s)
# ZDARZENIE — według plan-testow-przelaczania.md (T1: pcs node standby <aktywny>; T4: echo c >
#   /proc/sysrq-trigger; T8: eno1, potem kabel 2,5G; T9a/T9b: opis T9); zanotować godzinę
# czekać, aż usługa wróci i zaległości znikną: max_opoznienie_s < 1 przez 1 min
psql -h 192.168.0.50 -U historian -Atc 'SELECT * FROM ot_tempo'
# Ctrl+C w symulatorze (opróżnia bufory, wypisuje bilans), Ctrl+C w failover_probe
python3 tools/ot_probe.py --password-file ~/.pg-historian ~/ot-kampania/B1-1.log > ~/ot-kampania/B1-1.sonda.txt
```

**Po:** `cluster/timeline.sh "<od>" "<do>"` na obu węzłach (oś czasu: utrata łączy, ogrodzenie,
promocja, start zasobów), przy T4/T8 dziennik PostgreSQL z czasem odtwarzania (`redo done …
elapsed`), powrót węzła (T1: `pcs node unstandby`; T4/T8: włączenie panelem, logowanie autora,
resynchronizacja DRBD; T9: wycofanie według opisu T9, `pcs resource cleanup`), przerwa 1 min.

## Co mierzymy

| Wielkość | Źródło | Uwagi |
|---|---|---|
| przerwa VIP, portu MQTT i portu PostgreSQL | `failover_probe.py` (co 0,2 s) | przerwa usługi = przerwa portów, nie pingu |
| RTO zapisu (najdłuższa przerwa w zapisie do bazy) | `ot_probe.py` | to, co widzi historian |
| RPO aplikacji (utracone potwierdzone) | `ot_probe.py` | potwierdzone przez broker, nieobecne w bazie |
| odrzucone przez urządzenia | `ot_probe.py` | QoS 0 i brak bufora |
| powtórzenia | `ot_probe.py` | ponowne wysłanie po zerwaniu |
| największe opóźnienie zapisu, czas opróżniania zaległości | `ot_probe.py` | po przełączeniu rośnie, potem wraca do zera |
| czas ogrodzenia, przejęcia, startu zasobów | `timeline.sh`, `stonith_admin --history` | rozbicie RTO na etapy |
| odtwarzanie PostgreSQL po awarii | dziennik `postgresql@18-main` | T4/T8, zwłaszcza B8 |
| szczyt CPU i I/O węzła przejmującego | `vmstat 1` (1000 urządzeń), Zabbix | Zabbix uśrednia co 30–60 s — krótkich szczytów nie pokaże (wniosek z testów bazowych) |
| ruch DRBD, tempo pomiarów, opóźnienie | Zabbix (strony „Klaster”, „Usługa OT”) | tło i zrzuty do pracy |

Wyniki trafiają do `cluster/perf/wyniki/ot-kampania-RRRRMMDD/`: dzienniki sondy, `vmstat`,
osie czasu i plik `przebiegi.csv` z kolumnami:

```
id,data,godzina_zdarzenia,scenariusz,wezel_awarii,urzadzen,qos,bufor,sesja_kolektora,autozapis,
seria,przerwa_vip_s,przerwa_mqtt_s,przerwa_pgsql_s,ogrodzenie_s,rto_zapisu_s,rpo_utracone,
odrzucone,powtorzenia,max_opoznienie_s,oproznianie_s,odtwarzanie_pg_s,cpu_szczyt_proc,uwagi
```

## Historian: miejsce i sprzątanie

Stan 18.10.2026: 1 908 077 wierszy w 5 seriach, 526 MB z indeksami, czyli ok. 276 B na pomiar;
na `/mnt/drbd` wolne 147 GB.

| Obciążenie | Przyrost |
|---|---|
| 10 urządzeń, praca ciągła | ok. 240 MB na dobę |
| 100 urządzeń, przebieg 10 min | ok. 17 MB |
| 1000 urządzeń, przebieg 15 min | ok. 250 MB (ok. 1 GB na godzinę) |
| cała kampania | poniżej 1 GB |

**Miejsce nie jest problemem.** Sprzątanie przed kampanią ma inny cel: równe warunki dla 10,
100 i 1000 urządzeń, brak autovacuum dużej tabeli w trakcie pomiaru (tabela tylko z dopisywaniem
też jest odkurzana po przyroście o 20%) i czytelna lista serii. Kroki:

1. Zatrzymać ciągły symulator łagodnie: `pkill -INT -f ot_sim.py`; jego bilans sondą (jak 18.10).
2. Zapisać podsumowanie serii do katalogu wyników kampanii:
   `psql -h 192.168.0.50 -U historian -c 'SELECT * FROM ot_serie' > ~/ot-kampania/serie-przed.txt`.
3. Archiwum tabeli na stacji (format własny, skompresowany):
   `PGPASSWORD="$(cat ~/.pg-historian)" pg_dump -h 192.168.0.50 -U historian -Fc -t pomiary historian > ~/ot-archiwum-RRRRMMDD.dump`,
   sprawdzenie: `pg_restore --list ~/ot-archiwum-RRRRMMDD.dump | grep -c 'TABLE DATA'`.
4. **Wyczyszczenie tabeli — nieodwracalne, tylko po zgodzie autora w danej chwili:**
   `psql -h 192.168.0.50 -U historian -c 'TRUNCATE pomiary'`.
5. Przed przebiegami z 1000 urządzeń: `VACUUM (ANALYZE) pomiary`, żeby autovacuum nie ruszył
   w trakcie pomiaru; kontrola miejsca `df -h /mnt/drbd`.
6. Po kampanii: archiwum danych kampanii jak w kroku 3, decyzja o retencji (np. usuwanie serii
   starszych niż N dni), wznowienie ciągłego symulatora.

## Przygotowanie (przed sesją A)

- **Limit plików brokera.** Miękki limit Mosquitto to 1024 (sprawdzone 18.10.2026), a 1000
  urządzeń zajmuje ok. 1010 deskryptorów. Plik `cluster/services/ot/mosquitto-limity.conf`
  (`LimitNOFILE=65536`) na obu węzłach, przy `pcs resource unmanage g_ot`: kopia do
  `/etc/systemd/system/mosquitto.service.d/limity.conf`, `systemctl daemon-reload`, na węźle
  aktywnym `systemctl restart mosquitto`, sprawdzenie `grep 'open files' /proc/$(pidof mosquitto)/limits`,
  `pcs resource manage g_ot`. Restart brokera przerywa usługę na ok. sekundę.
- **Zegary.** `timedatectl` / `chronyc tracking` na stacji i obu węzłach: opóźnienie zapisu to
  różnica zegara stacji (pomiar) i węzła (zapis) — przesunięcie zegara fałszuje wynik.
- **Okno serwisowe** w Zabbixie na każdą sesję (`maintenance.py --minutes 180`), koniec dopiero
  po zamknięciu alarmów.
- **Katalog wyników** `~/ot-kampania/` na stacji.
- **Próba P0** (1000 urządzeń, 5 min bez zdarzeń): tempo, opóźnienie, deskryptory brokera
  (`ls /proc/$(pidof mosquitto)/fd | wc -l`), CPU stacji i węzła. Jeśli P0 nie przejdzie,
  przebiegi A6 i B8 odpadają do czasu wyjaśnienia.
- Do rozważenia: skrypt prowadzący przebieg (start symulatora i sondy portów, czekanie na
  opróżnienie zaległości, zatrzymanie, `ot_probe.py`, wiersz w `przebiegi.csv`) — mniej pomyłek
  przy 20 przebiegach.

## Stan przygotowania (18.10.2026, 14:00–14:10, za zgodą autora)

| Krok | Stan | Szczegóły |
|---|---|---|
| limit plików brokera | **zrobione** | `limity.conf` na obu węzłach (suma zgodna z repozytorium), przy `unmanage g_ot`; restart brokera na node1 trwał 0,1 s, kolektor wznowił trwałą sesję; `Max open files 65536`; po `manage` brak liczników błędów |
| zegary | **sprawdzone** | stacja: timesyncd, serwer GUM (stratum 1), odchyłka 1,7 ms; węzły: chrony, odchyłka 0,06 ms (node1) i 0,3 ms (node2) — błąd rzędu milisekund wobec opóźnień zapisu 60–200 ms |
| archiwum historiana | **zrobione** | `~/ot-archiwum-20261018.dump` na stacji (34 MB, 0600), 1 912 999 wierszy; cztery zamknięte serie zgodne co do sztuki z `ot_serie` (`~/ot-kampania/serie-przed.txt`) |
| `TRUNCATE pomiary` | **zrobione** (zgoda autora) | ciągły symulator zatrzymany łagodnie, zrzut ponowiony: `~/ot-archiwum-20261018-przed-truncate.dump`, 1 914 479 wierszy = `count(*)` w bazie, pięć serii zgodnych; potem `TRUNCATE` i `VACUUM (ANALYZE)` — tabela 40 kB |
| próba P0 | **przeszła** | 1000 urządzeń × 5 min: 300 012 pomiarów, RPO 0, bez powtórzeń, opóźnienie ≤ 0,27 s, CPU node1 średnio 14%, broker 1009 deskryptorów, replikacja 1,13 MB/s |
| ciągły symulator | wznowiony po P0 | nie przed P0: oba symulatory używają identyfikatorów `plc0001`… i broker rozłączałby je nawzajem — w każdym przebiegu kampanii ciągły symulator musi stać |

Sprawdzone przy okazji: poprawka AppArmor brokera jest wczytana na obu węzłach od 15.10.2026
21:10:33 i od tamtej chwili nie było odmów — przejęcie usługi przez node2 w T4/T8 nie zatrzyma
się na profilu (plik na węzłach różni się od repozytorium tylko komentarzem w nagłówku).
Jednostka `mosquitto` na node2 ma stan `failed` z nieudanego startu przy wdrożeniu (15.10.2026
21:06, przed poprawką AppArmor); Pacemaker traktuje to jak „nie działa”, start nie jest
blokowany. Kosmetycznie: `systemctl reset-failed mosquitto` na node2.

## Sesja B — co robi autor fizycznie

Wszystko inne (okno serwisowe, symulator, zdarzenie T4 przez `/proc/sysrq-trigger`, zmiany
konfiguracji w B5/B6, sondy, zapis wyników) prowadzę zdalnie. Autor jest potrzebny przy klastrze
przez ok. 2,5 h; interwencje co 11–13 min, każda zajmuje 1–3 min.

**Przed startem (raz):**

1. ESP32 STONITH zasilony i w sieci (dioda, `GET /status` sprawdzę zdalnie); oba węzły włączone.
2. Karta terminala aplikacji z sesją tmux `lab` otwarta — tam wpisujesz hasła.
3. Rozpoznane kable aktywnego i zapasowego węzła (do T8): **`eno1`** — kabel do przełącznika Cisco
   (node1 → port Gi1/0/4, node2 → Gi1/0/3); **kabel 2,5 GbE** — bezpośredni kabel między kartami
   PCIe (Realtek, `enp1s0`) obu węzłów.

**Po każdym T4 (9 razy: B1 ×3, B3, B4, B5, B6, B7, B8):**

1. Nic przy zdarzeniu — awarię jądra wywołuję zdalnie, ESP32 sam wyłącza węzeł (ok. 11–14 s).
2. Włączenie ogrodzonego węzła: domyślnie ja impulsem `on` przez agenta z drugiego węzła
   (zgoda na impulsy ESP32 w ramach sesji B); awaryjnie Ty — panel STONITH („Włącz”) albo przycisk
   zasilania na obudowie.
3. Gdy węzeł wstanie (ok. 2 min): **zalogowanie w jego panelu tmux** — `ssh` i `sudo -i`, dwa hasła.
   Panel tego węzła zginął razem z jądrem; bez logowania nie wywołam na nim kolejnej awarii.

**Przy każdym T8 (3 razy: B2 ×3) — na mój sygnał „ZDARZENIE”:**

1. W węźle **aktywnym** wyjąć **najpierw `eno1`**, odczekać ok. 5 s, potem wyjąć **kabel 2,5 GbE**.
   Kolejność ma znaczenie (odwrotna = podwójna awaria T2 + T3, usługa poprawnie czeka na węzeł).
2. Poczekać, aż ESP32 wyłączy węzeł (ok. 11 s; powiem, gdy klaster go ogrodzi).
3. **Wpiąć oba kable z powrotem, ZANIM węzeł zostanie włączony.**
4. Włączenie i logowanie jak po T4 (kroki 2–3).

**Przewidywana kolejność** (zaczyna node1 jako aktywny; usługa przechodzi na drugi węzeł po każdej
awarii, więc węzły się zmieniają):

| Przebieg | Zdarzenie | Węzeł, który pada | Twoja czynność |
|---|---|---|---|
| B1-1 | T4 | node1 | logowanie node1 |
| B1-2 | T4 | node2 | logowanie node2 |
| B1-3 | T4 | node1 | logowanie node1 |
| B2-1 | T8 | node2 | kable node2: `eno1`, potem 2,5 GbE; wpiąć; logowanie node2 |
| B2-2 | T8 | node1 | kable node1; wpiąć; logowanie node1 |
| B2-3 | T8 | node2 | kable node2; wpiąć; logowanie node2 |
| B3 | T4, QoS 0 | node1 | logowanie node1 |
| B4 | T4, bez bufora | node2 | logowanie node2 |
| B5 | T4, sesja czysta kolektora | node1 | logowanie node1 |
| B6 | T4, częsty autozapis brokera | node2 | logowanie node2 |
| B7 | T4, 10 urządzeń | node1 | logowanie node1 |
| B8 | T4, 1000 urządzeń | node2 | logowanie node2 |

Po każdym powrocie węzła czekam na koniec resynchronizacji DRBD przed następnym przebiegiem
(przy 1000 urządzeń do ok. 2 min).

## Kryteria przerwania

Kampanię przerywamy i najpierw szukamy przyczyny, gdy: DRBD przechodzi w StandAlone albo
pojawia się split-brain, ogrodzenie się nie udaje, węzeł po włączeniu nie wraca do klastra,
usługa OT nie startuje po przejęciu (to też wynik — przy przyjętej kolokacji stos wróci na
ogrodzony węzeł po jego powrocie i resynchronizacji), sonda pokazuje straty przy QoS 1
z buforem w T1 (sprzeczne z oczekiwaniem).
