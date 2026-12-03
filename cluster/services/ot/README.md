# Usługa OT — symulowana instalacja przemysłowa z historianem

Główna usługa do pracy (decyzja autora z 15.10.2026): klaster w scenariuszu IT/OT z praktyki
zawodowej. Sterowniki (symulowane na stacji) wysyłają pomiary z numerami sekwencyjnymi do
brokera MQTT na adresie VIP; kolektor zapisuje je w PostgreSQL na DRBD (historian); Zabbix
rysuje wykresy. Świadomie łamie kryterium „realny użytek w domu” z [`../README.md`](../README.md):
zamiast tego daje mierzalny, przemysłowy przypadek użycia klastra. Tylko pakiety Ubuntu.

```
 stacja administratora (192.168.0.4)             węzeł aktywny (VIP 192.168.0.50, DRBD Primary)
 ┌──────────────────────────────┐    MQTT 1883   ┌──────────────────────────────────────────┐
 │ tools/ot_sim.py              │ ─────────────▶ │ Mosquitto ── localhost ──▶ ot-collector   │
 │  plc0001 … plcNNNN           │  QoS 0/1,      │  trwałość:                  │ partie,    │
 │  każdy: połączenie, bufor    │  N połączeń    │  /mnt/drbd/mosquitto        │ PUBACK po  │
 │  store-and-forward, seq      │                │                             ▼ COMMIT      │
 │                              │                │ PostgreSQL 18 (/mnt/drbd/postgresql)      │
 │ tools/ot_probe.py            │ ◀───────────── │  tabela pomiary, widoki ot_*              │
 │  dziennik ↔ tabela: straty,  │  PostgreSQL    └──────────────────────────────────────────┘
 │  powtórzenia, RTO, zaległości│  5432                     ▲ zapytania ODBC (serwer)
 └──────────────────────────────┘                   Zabbix ─┘
```

| Element | Gdzie | Rola |
|---|---|---|
| `tools/ot_sim.py` | stacja | N sterowników: pomiar co `--interval` s, QoS 0/1, bufor `--buffer`; dziennik potwierdzeń |
| Mosquitto 2.0 | węzeł, zasób `ot_mosquitto` | broker na VIP; sesje i kolejki w `/mnt/drbd/mosquitto` |
| `ot_collector.py` | węzeł, zasób `ot_collector` | subskrypcja `zaklad/+/pomiar`, zapis partiami, PUBACK po COMMIT |
| PostgreSQL 18 | węzeł, zasób `ot_pgsql` | baza `historian`, tabela `pomiary`, widoki dla Zabbixa |
| `tools/ot_probe.py` | stacja | bilans serii po numerach sekwencyjnych |

## Dlaczego tak

- **Numery sekwencyjne w urządzeniu.** Każdy pomiar niesie `(urzadzenie, seq)`, a symulator
  zapisuje na dysku stacji, co broker potwierdził. Porównanie z tabelą daje dokładny bilans:
  straty potwierdzonych (RPO aplikacji), powtórzenia, przerwę zapisu (RTO), opóźnienie.
  To ten sam pomysł co `write_probe.py` i `db_probe.py`, tylko dla strumienia zdarzeń.
- **Własny klient MQTT w symulatorze** (biblioteka standardowa, jak protokół `zabbix_sender`
  w `failover_probe.py`): liczy się dokładne odwzorowanie urządzenia — co leży w buforze,
  co potwierdzono, co po wznowieniu idzie ponownie z flagą DUP. Gotowa biblioteka ukrywa to
  w swojej kolejce; na stacji (Arch) i tak jej nie ma.
- **Kolektor potwierdza po COMMIT** (manual ack, partie do 500 wiadomości lub 100 ms).
  Z `synchronous_commit` i DRBD w protokole C wiadomość uznana przez brokera za dostarczoną
  jest na dyskach obu węzłów. Pojedyncze COMMIT na wiadomość (1000/s przy 1000 urządzeń)
  nie zmieściłyby się w czasie fsync przez DRBD; partie to też praktyka historianów.
- **Bez unikalności `(urzadzenie, seq)` w tabeli.** Historian zapisuje wiernie, co odebrał;
  powtórzenia liczy sonda. Ich usuwanie w kolektorze ukryłoby zjawisko, które ma być zmierzone.
- **Trwałość Mosquitto na DRBD** z sesją trwałą kolektora: broker kolejkuje wiadomości QoS 1,
  gdy kolektor jest odłączony (w trakcie przełączania), i wznawia po przeniesieniu.
- **Dwa nasłuchy brokera:** VIP z hasłem dla urządzeń, `localhost` bez hasła dla kolektora
  na tym samym węźle (dostęp ma tylko proces na węźle; hasło nie musi leżeć na obu węzłach).
- **Stałe UID/GID** jak w etapach 1–2: `postgres` 2300 (wspólne z etapem 2), `mosquitto` 2320,
  `historian` 2330 — pliki na DRBD należą do numerów.
- **Jeden PostgreSQL na klaster.** `ot_pgsql` prowadzi klaster baz z etapu 2 (ta sama
  konfiguracja `../app/postgresql-klaster.conf`); Radicale z etapu 2 dołącza wtedy do `g_ot`.

## Okno ryzyka (co mierzą eksperymenty)

Broker potwierdza urządzeniu (PUBACK) **po odebraniu**, nie po zapisie w historianie.
Między PUBACK a COMMIT wiadomość istnieje tylko w pamięci brokera i kolektora: przy
awarii węzła (T4, T8) te wiadomości giną — to RPO aplikacji, choć RPO bloków DRBD = 0.
Rozmiar okna: partia kolektora (≤ 100 ms) + kolejka brokera dla kolektora + wiadomości
między ostatnim autozapisem Mosquitto a awarią (gdy kolektor był odłączony). Przy
przełączeniu kontrolowanym (T1) okno się zamyka: Mosquitto zapisuje bazę przy stopie,
kolektor kończy partię.

Po stronie urządzeń: QoS 0 wysyła „w ciemno” — pomiary wysłane do nieistniejącego już VIP
przepadają, a urządzenie zauważa to po PINGREQ bez odpowiedzi (`--keepalive/2 + --ack-timeout`,
domyślnie do 10 s). QoS 1 bez bufora traci pomiary z czasu przerwy, z buforem dosyła je po
wznowieniu (z powtórzeniami dla tych, których PUBACK nie dotarł).

## Wdrożenie

```bash
# 1. oba węzły (root): konta o stałych numerach, pakiety, konfiguracja; usługi wyłączone
cluster/services/ot/install-node.sh
# 2. węzeł z DRBD Primary (root): initdb na DRBD, baza historian ze schematem, hasła
#    (rola historian dla stacji i konto MQTT „plc” dla urządzeń — interaktywnie)
cluster/services/ot/init-data.sh plc
# 3. jeden węzeł (root): podgląd zmian i symulacja, potem wypchnięcie po potwierdzeniu
cluster/services/ot/pcs-ot.sh --dry-run
cluster/services/ot/pcs-ot.sh
```

Zasoby tworzą grupę `g_ot`: `ot_pgsql` → `ot_mosquitto` → `ot_collector`. Od 18.10.2026 adres VIP
startuje PO grupie (poprawka po A3-1, `pcs-vip-po-ot.sh` uruchamiany po `pcs-ot.sh`):

```
promote DRBD_r0-clone → DRBD_FS → g_ot → ClusterVIP        (do 18.10.2026: … → DRBD_FS → ClusterVIP → g_ot)
```

Zapora węzłów: odkomentować w `cluster/security/nftables-klaster.nft` regułę dla VIP
z portami 1883 i 5432. Wycofanie: `pcs resource delete g_ot` (dane na DRBD zostają).

**Stan: wdrożona 15.10.2026** (node1 aktywny; PostgreSQL 18.6, Mosquitto 2.0.22, paho-mqtt 2.1.0,
psycopg2 2.9.11, apparmor 5.0.2). Próba 10 urządzeń × 60 s, QoS 1 bez bufora: 600 wygenerowanych,
600 potwierdzonych, 600 w bazie, RPO 0, bez powtórzeń, największe opóźnienie zapisu 0,13 s.
Kopia konfiguracji: `cluster/config-snapshot/`.
Seria ciągła 16.10.2026 08:59 – 18.10.2026 13:36 (52,6 h, 10 urządzeń, QoS 1, bufor 600):
1 893 931 pomiarów wygenerowanych i potwierdzonych, wszystkie w bazie, RPO 0, bez powtórzeń,
najdłuższa przerwa zapisu 0,46 s, największe opóźnienie zapisu 0,22 s (`ot_probe.py`).
Koszt COMMIT na DRBD i przepustowość łącza: `../../perf/README.md`.

Trzy pułapki Ubuntu 26.04 z wdrożenia — `install-node.sh` już je obsługuje:

| Objaw | Przyczyna | Poprawka w skrypcie |
|---|---|---|
| `postgresql@18-main` po `disable` nadal `enabled-runtime` | generator `postgresql-common` włącza instancję przy każdym starcie, gdy `start.conf` mówi `auto` | `start.conf` → `manual` |
| broker nie startuje: „Duplicate persistence_location” | `/etc/mosquitto/mosquitto.conf` z pakietu ustawia `persistence_location`, Mosquitto 2.0 odrzuca drugi wpis z `conf.d` | wpis pakietu zakomentowany |
| broker nie startuje: „Unable to open pwfile”, w dzienniku jądra `apparmor="DENIED"` | profil `/etc/apparmor.d/mosquitto` (pakiet `apparmor`) dopuszcza tylko `/var/lib/mosquitto` | `apparmor-mosquitto-local` → `/etc/apparmor.d/local/mosquitto`, `apparmor_parser -r` |

Uwaga z wdrożenia: nieudany start `ot_mosquitto` na node1 przeniósł przez kolokację cały stos
(DRBD, system plików, VIP) na node2, a kolejny błąd z powrotem. To zamierzone zachowanie —
decyzja, symulacja wariantów i zasady zmian: sekcja „Kolokacja z VIP” niżej. Po poprawce:
`pcs resource cleanup ot_mosquitto`.

Na stacji: hasła w plikach (`~/.mqtt-lab` dla konta `plc`, `~/.pg-historian` dla roli
`historian`; prawa 0600), do sondy pakiet `postgresql-libs` (program `psql`). Zegary stacji i węzłów
zsynchronizowane (NTP), inaczej opóźnienia w sondzie są przesunięte.

```bash
# sprawdzenie ręczne
mosquitto_sub -h 192.168.0.50 -u plc -P "$(cat ~/.mqtt-lab)" -t 'zaklad/#' -C 3
psql -h 192.168.0.50 -U historian -c 'SELECT * FROM ot_tempo'
```

## Poprawka po A3-1: VIP startuje po grupie OT (wdrożona 18.10.2026)

Przebieg A3-1 (T1, `docs/plan-serii-ot.md`) stracił 369 potwierdzonych pomiarów: urządzenia łączyły
się z brokerem na nowym węźle, zanim kolektor wznowił sesję, a broker potwierdzał im wiadomości, których
nie dostarczał do przywróconej sesji; zginęła też kolejka dla kolektora z ostatnich chwil starego brokera
(analiza: `../../perf/wyniki/ot-kampania-20261018/A3-1.analiza.txt`). Poprawka usuwa okno, w którym
urządzenia mają dostęp do brokera bez kolektora — niezależnie od tego, jak Mosquitto obchodzi się
z przywróconymi sesjami:

```
 było:   DRBD promote → DRBD_FS → ClusterVIP → ot_pgsql → ot_mosquitto → ot_collector
                                  ▲ urządzenia już mogą pisać       ▲ kolektor dopiero się łączy
 będzie: DRBD promote → DRBD_FS → ot_pgsql → ot_mosquitto → ot_collector → ClusterVIP
                                                             ▲ READY po SUBACK  ▲ dopiero teraz urządzenia
 stop (odwrotnie): ClusterVIP ✕ → kolektor zapisuje i potwierdza resztę → broker → baza → DRBD
```

| Element | Plik | Zmiana |
|---|---|---|
| kolejność i kolokacja | `pcs-vip-po-ot.sh` | usuwa 4 ograniczenia (VIP z DRBD_FS, DRBD_FS→VIP, g_ot z VIP, VIP→g_ot), dodaje 4 (g_ot z DRBD_FS, DRBD_FS→g_ot, VIP z g_ot, g_ot→VIP); kopia CIB, różnice, `crm_verify`, symulacje, wypchnięcie po potwierdzeniu |
| nasłuch na VIP przed VIP | `sysctl-vip.conf` → `/etc/sysctl.d/60-klaster-vip.conf` | `net.ipv4.ip_nonlocal_bind = 1` (broker i PostgreSQL wiążą gniazda z 192.168.0.50, zanim węzeł ma ten adres) |
| gotowość kolektora | `ot-collector.service`, `ot_collector.py` | `Type=notify`: `READY=1` dopiero po SUBACK; przy zatrzymaniu najpierw zapis i potwierdzenie odebranego (do 5 s), potem rozłączenie; testy 9 → 14 |

**Symulacja 18.10.2026** (`pcs-vip-po-ot.sh --simulate` na node1, kopia CIB, żywy klaster bez zmian;
pełny zapis: `../../perf/wyniki/ot-kampania-20261018/symulacja-vip-po-ot.txt`):

| Sytuacja | Wynik |
|---|---|
| wypchnięcie zmiany przy działającej usłudze | brak akcji — usługa bez przerwy |
| T1 przed zmianą | stop: kolektor (krok 3) … VIP (krok 7) — urządzenia piszą do brokera bez kolektora |
| T1 po zmianie | stop: VIP pierwszy (krok 2); start: VIP ostatni (krok 16), po kolektorze |
| T4 po zmianie | ogrodzenie, promote, FS, baza, broker, kolektor, VIP |
| T9a po zmianie | stop VIP, kolektora, brokera; start brokera, kolektora, VIP — wszystko na tym samym węźle |
| T9b po zmianie | cały stos na drugi węzeł (decyzja o kolokacji bez zmian) |

**Wdrożenie 18.10.2026 15:36–15:38 (za zgodą autora):** na obu węzłach `sysctl-vip.conf`, nowy
`ot_collector.py` i `ot-collector.service` przy `pcs resource unmanage g_ot` (kopie poprzednich plików:
`/root/ot-collector*.bak-20261018-1536`); restart kolektora na node1 — systemd zgłosił start 3 µs po
„subskrypcja potwierdzona”; `pcs resource manage g_ot`; `pcs-vip-po-ot.sh --dry-run`, potem wypchnięcie —
bez żadnej akcji na zasobach. **Weryfikacja — powtórka A3 (T1 × 3): RPO 0 i bez powtórzeń w każdym
przebiegu, przerwa usługi 7,0–7,2 s** (wcześniej A3-1: 369 utraconych). Przerwa pingu VIP wynosi teraz
tyle co przerwa usługi (ok. 7 s zamiast ok. 1 s), bo adres czeka na kolektor. Szczegóły:
`../../perf/wyniki/ot-kampania-20261018/README.md`. Kolejne usługi przy VIP (NAS, RADIUS) też ustawiać
PRZED adresem VIP.

## Kolokacja z VIP (decyzja 18.10.2026)

Kolokacje `g_ot` są obowiązkowe, z domyślnym wpływem na położenie (`influence` nieustawione =
`true`): gdy OT nie może działać na węźle, Pacemaker przenosi na drugi węzeł cały stos. Do
18.10.2026 stos ciągnęła kolokacja `g_ot` z `ClusterVIP`; od poprawki „VIP po grupie OT” (sekcja
wyżej) ograniczenia są odwrócone — VIP jest kolokowany z `g_ot`, a `g_ot` z `DRBD_FS` — i stos
ciągnie kolokacja `g_ot` z `DRBD_FS`. Skutek nieudanego startu jest ten sam (symulacja „T9b po
zmianie” wyżej); symulacje wariantów niżej wykonano na konfiguracji sprzed poprawki.
**Zostaje tak.** OT jest główną usługą klastra, a DRBD i VIP istnieją po
to, żeby działała; błąd dotyczący jednego węzła (np. aktualizacja pakietu, która przyszła tylko
na jeden węzeł — aktualizacje są rozłożone w czasie) klaster naprawia sam, przenosząc usługę.

```
 awaria startu OT na węźle aktywnym ─▶ zakaz węzła dla zasobu (start-failure-is-fatal)
                                          │
              ┌───────────────────────────┴──────────────────────────┐
   influence = true (przyjęte)                          influence = false / critical = false
   g_ot „ciągnie” VIP, VIP ciągnie DRBD_FS,             VIP i DRBD zostają; zasób i następne
   DRBD_FS ciągnie promocję DRBD ─▶ cały stos            w grupie stoją do pcs resource cleanup
   na drugim węźle, OT działa
```

**Symulacja 18.10.2026** (`crm_simulate` na kopii CIB z node1, żywy klaster bez zmian — wersja
konfiguracji `epoch=62` przed i po). Nieudany start odwzorowany zakazem węzła (`avoids node1`),
bo tak działa domyślne `start-failure-is-fatal=true`:

| Wariant | Zakaz | Reakcja klastra |
|---|---|---|
| obecny | `ot_mosquitto` na node1 | demote DRBD na node1, promote na node2, przeniesienie `DRBD_FS`, `ClusterVIP`, `ot_pgsql`, `ot_mosquitto`, `ot_collector` |
| `influence="false"` na `colocation-g_ot-ClusterVIP-INFINITY` | `ot_mosquitto` na node1 | stop `ot_mosquitto` i `ot_collector` na node1; `ot_pgsql`, VIP i DRBD zostają |
| `critical=false` na `g_ot` | `ot_mosquitto` na node1 | jak wyżej — członkowie grupy dziedziczą meta, więc wpływ znika też w kolokacjach wewnątrz grupy |
| `critical=false` tylko na `ot_collector` | `ot_collector` na node1 | stop samego kolektora |
| `critical=false` tylko na `ot_collector` | `ot_mosquitto` na node1 | jak w obecnym: przeniesienie całego stosu |

Skąd taki przebieg (konfiguracja: `../../config-snapshot/klaster/pcs-config.txt`):

- Zasoby `g_ot` nie mają `migration-threshold` (domyślnie INFINITY) ani `failure-timeout`.
  Padnięcie procesu w trakcie pracy kończy się restartem **na tym samym węźle** we wszystkich
  wariantach. Wykrywa je monitor Pacemakera (co 15 s): jednostki mają `Restart=no` z nakładki
  `/run/systemd/system/<jednostka>.service.d/50-pacemaker.conf`, więc systemd sam ich nie podnosi.
- Stos przenosi dopiero **nieudany start**: `start-failure-is-fatal=true` (domyślne) od razu
  ustawia licznik błędów na INFINITY i wyklucza węzeł.
- Wykluczenie trwa do `pcs resource cleanup`. Błąd obecny na obu węzłach daje najwyżej dwa
  przeniesienia, potem grupa stoi (przebieg z 15.10.2026).

**Wpływ na testy.** T1: standby wyklucza węzeł dla wszystkich zasobów — wynik ten sam w każdym
wariancie. T4 i T8: ogrodzenie i przejęcie na drugim węźle w każdym wariancie; różnica tylko,
gdy OT nie wystartuje po przejęciu (np. odtwarzanie PostgreSQL po awarii dłuższe niż `start`
120 s przy 1000 urządzeń) — w przyjętym wariancie po powrocie ogrodzonego węzła i resynchronizacji
DRBD stos sam wraca na niego (druga przerwa VIP), w pozostałych OT czekałaby na cleanup.
Przyjęte zachowanie pokazuje test **T9** (`../../../docs/plan-testow-przelaczania.md`).

**Zasady:**

1. **Zmiany konfiguracji OT na działającym klastrze** w trybie niezarządzanym — błąd w zasobie
   niezarządzanym nie przenosi stosu:
   ```bash
   pcs resource unmanage g_ot
   # zmiana na OBU węzłach, potem na węźle aktywnym: systemctl restart <jednostka>, dziennik, ot_tempo
   pcs resource manage g_ot
   pcs resource cleanup g_ot     # gdy po drodze zapisały się błędy
   ```
2. **Bez `failure-timeout` na `g_ot` i jej zasobach.** Po wygaśnięciu błędu węzeł znów byłby
   dopuszczony, więc błąd obecny na obu węzłach przerzucałby cały stos cyklicznie.
3. **Usługi dodatkowe przy VIP** (NAS, maszyna wirtualna `VirtualDomain`, RADIUS) dostają
   `critical=false` (`pcs resource meta <zasób lub grupa> critical=false`), żeby ich awaria nie
   przenosiła OT. Domyślne `critical=true` zostaje tylko na usłudze, dla której warto przenieść
   cały stos. pcs 0.12.1 nie opisuje opcji `influence` przy `constraint colocation add`;
   `critical` daje ten sam skutek (symulacja wyżej).

## Eksperymenty do pracy (zadanie 4, założenie 4)

Jedna seria = jedno uruchomienie symulatora; sonda liczy bilans tej serii po identyfikatorze
z nagłówka dziennika. Kolejność: symulator → `failover_probe.py --tcp` równolegle →
zdarzenie (T1: `pcs node standby`; T4: `echo c > /proc/sysrq-trigger`; T8: izolacja;
T9: awaria aplikacji) →
odczekać powrót usługi i opróżnienie zaległości → Ctrl+C w symulatorze → sonda.

```bash
python3 tools/ot_sim.py --devices 100 --qos 1 --buffer 600 --password-file ~/.mqtt-lab ~/ot-journal.log
python3 tools/failover_probe.py --tcp mqtt=192.168.0.50:1883,pgsql=192.168.0.50:5432
python3 tools/ot_probe.py --password-file ~/.pg-historian ~/ot-journal.log
```

| Oś | Wartości | Parametr |
|---|---|---|
| QoS urządzeń | 0, 1 | `ot_sim.py --qos` |
| bufor w urządzeniach | brak, 600 pomiarów (10 min przy 1 Hz) | `ot_sim.py --buffer` |
| sesja kolektora | trwała, czysta | `/etc/default/ot-collector`: `OT_CLEAN_SESSION` |
| autozapis brokera | domyślny (1800 s), `autosave_on_changes true` z małym `autosave_interval` | `/etc/mosquitto/conf.d/klaster.conf` |
| liczba urządzeń | 10, 100, 1000 | `ot_sim.py --devices` |
| scenariusz | T1 (kontrolowany), T4 (awaria jądra), T8 (izolacja), T9 (awaria aplikacji: padnięcie brokera, nieudany start) | plan testów |

Plan kampanii (kolejność, przebiegi, czasy, sprzątanie historiana): `../../../docs/plan-serii-ot.md`.

Wyniki z sondy: RPO aplikacji (utracone potwierdzone), odrzucone przez urządzenia,
powtórzenia, RTO (przerwa zapisu w bazie), największe opóźnienie i czas opróżniania
zaległości. Obciążenie przy przełączaniu (szczyt CPU, I/O, ruch DRBD) — z Zabbixa
(szablon Linux i pozycje klastra) dla 10, 100 i 1000 urządzeń.

Oczekiwania: T1 — RPO 0 w każdej konfiguracji z QoS 1 i buforem, powtórzenia tylko przy
zerwaniu z pomiarami w locie; T4/T8 z QoS 0 — straty rzędu (czas ogrodzenia + przeniesienia
+ wykrycia przez urządzenie) × tempo; T4/T8 z QoS 1 i buforem — straty tylko z okna ryzyka
(partia kolektora + kolejka brokera), zaległości dosłane w kilka sekund.

## Monitoring (Zabbix, `cluster/zabbix/`; wdrożony 16.10.2026)

```
 Zabbix (VM 192.168.0.30)                              VIP 192.168.0.50 (węzeł aktywny)
 ┌────────────────────────────────────────┐  TCP 1883 ┌──────────────────────────┐
 │ sprawdzenia proste: porty 1883, 5432   │ ────────▶ │ Mosquitto                │
 │   tag service=ot → SLA część „Usługa”  │  TCP 5432 │ PostgreSQL: ot_tempo,    │
 │ db.odbc.get[ot.tempo|ot.ostatnie|baza] │ ────────▶ │   ot_ostatnie, pg_class  │
 │   psqlODBC, rola historian, co 30 s    │           └──────────────────────────┘
 │   → pozycje zależne (JSONPath)         │
 │ strona dashboardu „Usługa OT”          │
 └────────────────────────────────────────┘
```

| Element | Gdzie | Co |
|---|---|---|
| porty 1883 i 5432 na hoście `vip` | `provision.py`, `OT_CHECKS` | sprawdzenia proste z serwera, tag `service=ot`; wyzwalacze „niedostępny od minuty” (wysoki) wchodzą do SLA części „Usługa: VIP i usługa OT” (`services.py`) |
| zapytania SQL | `provision.py`, `ot_checks()` | typ „Database monitor” (ODBC) na hoście `vip`: `SELECT * FROM ot_tempo` i wybrane urządzenia z `ot_ostatnie` co 30 s, rozmiar tabeli (`pg_class`) co minutę; pozycje zależne wyciągają kolumny JSONPath: pomiarów/min, urządzeń, największe i średnie opóźnienie zapisu, temperatura/ciśnienie/przepływ `plc0001`–`plc0003` (`OT_DEVICES`) |
| hasło roli `historian` | VM: `/root/ot-historian-password` (0600) | `provision.py` wpisuje je do ukrytego makra `{$OT.PGSQL.PASSWORD}` hosta `vip`; brak pliku = skrypt odmawia |
| sterownik | VM: `install-odbc.sh` | `unixODBC` + `postgresql-odbc`, wpis `[PostgreSQL]` w `odbcinst.ini`, `zabbix_can_network`, próba połączenia |
| wyzwalacze danych | tag `component=ot` | „brak nowych pomiarów od 2 minut” (średni; `nodata` lub `max(…,2m)=0`) i „opóźnienie zapisu powyżej 30 s” (ostrzeżenie); instrukcje w `runbook.py` |
| dashboard | `dashboards.py`, `page_ot()` | strona „Usługa OT”: kafelki portów i tempa, wykresy napływu i opóźnienia (zaległości po przełączeniu), wielkości procesowe trzech urządzeń, porty w czasie, rozmiar tabeli, problemy, przerwy portów z `failover_probe.py --tcp mqtt=…,pgsql=…` (pozycje `failover.gap[mqtt|pgsql]`) |

**Dlaczego zapytania z serwera przez VIP, a nie wtyczka PostgreSQL agenta 2 na węzłach.** Baza
działa tylko na węźle aktywnym: pozycja agenta na węźle pasywnym byłaby stale nieobsługiwana,
każda metryka istniałaby w dwóch pozycjach, a wykres i wyzwalacz „brak pomiarów” wymagałyby
sklejania widoku obu węzłów (jak `klaster.*` w `provision.py`). Zapytanie z serwera na VIP daje
jedną ciągłą pozycję przez przełączenia, mierzy usługę od strony klienta tą samą drogą co
urządzenia i sonda (VIP, zapora, `pg_hba` dla 192.168.0.0/24), a hasło roli `historian` leży
tylko na serwerze Zabbix. Koszt: sterownik psqlODBC na VM i dwa krótkie zapytania co 30 s
(widok `ot_tempo` czyta minutę po indeksie `pomiary_odebrano`).

**Brak pomiarów a SLA.** Gdy symulator nie działa, historian nie dostaje danych, ale klaster
jest sprawny — dlatego alarm o braku pomiarów ma tag `component=ot` i nie obniża SLA; do SLA
wchodzą tylko porty usługi (jak ping VIP).

## Pliki

| Plik | Przeznaczenie |
|---|---|
| `install-node.sh` | oba węzły: konta, pakiety (`postgresql-18`, `mosquitto`, `python3-paho-mqtt`, `python3-psycopg2`), konfiguracja, unit kolektora |
| `init-data.sh` | węzeł Primary: initdb, baza i rola `historian`, `schema.sql`, trwałość i hasła Mosquitto na DRBD |
| `pcs-ot.sh` | grupa `g_ot` w Pacemakerze (kopia CIB, różnice, symulacja, wypchnięcie) |
| `mosquitto-klaster.conf` | `/etc/mosquitto/conf.d/klaster.conf`: nasłuchy, trwałość, kolejki |
| `apparmor-mosquitto-local` | `/etc/apparmor.d/local/mosquitto`: dostęp brokera do `/mnt/drbd/mosquitto` |
| `pcs-vip-po-ot.sh` | poprawka po A3-1: VIP po grupie `g_ot` (wdrożona 18.10.2026; przy nowej instalacji uruchomić po `pcs-ot.sh`) |
| `sysctl-vip.conf` | `/etc/sysctl.d/60-klaster-vip.conf`: `net.ipv4.ip_nonlocal_bind = 1` (do poprawki VIP po grupie) |
| `mosquitto-limity.conf` | `/etc/systemd/system/mosquitto.service.d/limity.conf`: `LimitNOFILE=65536` dla 1000+ urządzeń (wdrożone na obu węzłach 18.10.2026) |
| `schema.sql` | tabela `pomiary`, indeksy, widoki `ot_tempo`, `ot_ostatnie`, `ot_serie` |
| `ot_collector.py` | `/usr/local/bin/ot-collector`: MQTT → PostgreSQL partiami, PUBACK po COMMIT |
| `ot-collector.service`, `ot-collector.default` | unit (bez `[Install]`) i `/etc/default/ot-collector` z parametrami eksperymentów |
| `tests/test_collector.py` | 14 testów kolektora (parsowanie, partie, ponawianie, potwierdzenia, opróżnianie przy zatrzymaniu, sd_notify) |
| `../../../tools/ot_sim.py`, `ot_probe.py`, `tests/test_ot.py` | symulator, sonda i 12 testów z udawanym brokerem MQTT (przerwa, zawieszenie, gubienie PUBACK) |

## Ryzyka

- **Pamięć brokera przy długiej przerwie kolektora:** `max_queued_messages 1000000` to przy
  1000 urządzeń ok. 17 min pracy; dłuższa przerwa = utrata najstarszych wiadomości z kolejki.
- **1000 połączeń z jednej stacji:** symulator ma wątek na urządzenie (stos 512 kB);
  `ulimit -n` na stacji musi przekraczać liczbę urządzeń (stacja: 524 288).
- **1000 połączeń do brokera:** miękki limit plików Mosquitto z systemd to 1024 — na styk dla
  1000 urządzeń; od 18.10.2026 `mosquitto-limity.conf` podnosi go do 65 536 (plan: `docs/plan-serii-ot.md`).
- **Plik trwałości Mosquitto** rośnie z kolejkami; przy awarii węzła zostaje stan z ostatniego
  autozapisu (z definicji — to element pomiaru, nie błąd).
- **Dwa zasoby PostgreSQL** (`app_pgsql` z etapu 2 i `ot_pgsql`) nie mogą istnieć równolegle;
  `pcs-ot.sh` odmawia, gdy `app_pgsql` istnieje.
