# Plan testów przełączania i awarii

Scenariusze do rozdziału „Testy” pracy. Oczekiwane wyniki wynikają z obecnej konfiguracji
(stan 4.10.2026): Corosync z dwoma łączami (LAN i kabel 2,5G) i QDevice ffsplit, DRBD 8.4
w protokole C z `fencing resource-and-stonith`, STONITH przez ESP32 (`off`, ok. 11 s),
most OVS z RSTP i zapasowym uplinkiem przez sąsiada (VLAN 100), `ping_lan` z regułą `pingd`.

Seria z usługą OT (T1, T4, T8, T9 z symulatorem sterowników, 21 przebiegów): plan
w [`plan-serii-ot.md`](plan-serii-ot.md).

Testy zmieniają stan klastra, a część wyłącza węzły — wykonuje je administrator, przy
klastrze w pełni sprawnym (`cluster/rolling-restart.sh --check` na obu węzłach).

## Pomiar — to samo w każdym teście

```bash
# serwer Zabbix: okno serwisowe na czas testów — problemy się rejestrują, e-maile nie idą
python3 /root/maintenance.py --minutes 90 --reason "testy T1-T8"     # na koniec: --end
# stacja administratora, przed testem (osobne terminale)
python3 tools/failover_probe.py                     # przerwy pingu VIP i węzłów co 0,2 s (-> Zabbix)
#   po wdrożeniu usług: --tcp nfs=192.168.0.50:2049,smb=192.168.0.50:445
#   usługa OT: --tcp mqtt=192.168.0.50:1883,pgsql=192.168.0.50:5432 (seria ot_sim.py + ot_probe.py — T9)
python3 tools/write_probe.py write /mnt/nas/probe.log ~/probe-ack.log   # po wdrożeniu NAS (RPO)

# po teście
python3 tools/zabbix_report.py --password-file … --from "RRRR-MM-DD GG:MM"   # problemy, statystyki, zmiany
cluster/timeline.sh "RRRR-MM-DD GG:MM" "RRRR-MM-DD GG:MM"   # na każdym węźle: oś czasu zdarzeń
```

Do tabeli wyników: czas zdarzenia, najdłuższa przerwa VIP (RTO usługi), utracone
potwierdzone zapisy (RPO), czy wystąpiło ogrodzenie, czas resynchronizacji DRBD, alarmy.

## T1. Kontrolowane przełączenie (restart węzła aktywnego)

Cel: zmierzyć przerwę przy planowym przeniesieniu usługi; przy okazji wyrównać jądro node2.

1. Na node2 (dziś aktywny): `cluster/rolling-restart.sh` — kontrole, `standby`, przeniesienie, reboot.
2. Po starcie node2: `cluster/rolling-restart.sh --finish`.

Oczekiwane: VIP przechodzi na node1 bez ogradzania (kolejno: stop VIP, umount, demote
na node2, promote na node1, mount, VIP); przerwa VIP rzędu kilku sekund. Po restarcie node2
działa na jądrze 7.0.0-34, DRBD synchronizuje tylko zmiany z czasu restartu, alarm „różne
wersje jądra” znika. Usługa zostaje na node1.

## T2. Zerwanie kabla 2,5G (enp1s0)

Cel: pokazać, że utrata łącza replikacji nie przerywa usługi i nie dopuszcza do promocji
nieaktualnej kopii.

1. Wyjąć kabel 2,5G na ok. 2 min, potem wpiąć.

Oczekiwane: Corosync traci łącze 1, działa przez LAN (bez zmiany kworum). DRBD przechodzi
w WFConnection; Primary wstrzymuje zapisy na czas handlera `fence-peer` (ok. 0,07 s), który
zakłada w CIB zakaz promocji drugiego węzła. Usługa działa dalej. Po wpięciu: resynchronizacja
(oos maleje do 0), `crm-unfence-peer.sh` usuwa zakaz. Alarmy: łącze Corosync 1, replikacja
niespójna, rozwiązane po synchronizacji. Brak ogrodzenia.

Przed 4.10.2026 13:13 wynik byłby inny: systemd-networkd zdejmował adres 10.10.10.x przy
utracie linku, a DRBD przy próbie połączenia dostawał `bind before connect failed, err = -99`
i przechodził w StandAlone po obu stronach — replikacja nie wróciłaby po wpięciu kabla.
Od 13:13 `enp1s0` ma `ignore-carrier: true`. Sprawdzić: po wyjęciu kabla `ip -br addr show
enp1s0` nadal pokazuje adres, `/proc/drbd` — WFConnection, nie StandAlone.

**Wynik 4.10.2026 (13:20:00–13:20:49, usługa na node2):** zgodny z oczekiwaniem. Corosync na
LAN po 0,67 s; DRBD wykrył zerwanie po 8,2 s (`PingAck did not arrive in time`), `fence-peer`
0,09 s, dalej WFConnection z zachowanym adresem. Po wpięciu: łącze 1 po 0,78 s, DRBD połączony
i zsynchronizowany (0 KB) po 0,94 s, zakaz promocji zdjęty. VIP bez przerwy, bez ogradzania.
Uwaga: zapis wysłany w ciągu tych 8,2 s czeka na potwierdzenie partnera (protokół C) aż do
wykrycia zerwania — skrócenie wymaga mniejszego `ping-int` w `net {}` DRBD. Decyzja 4.10.2026:
8 s akceptowalne, `ping-int` zostaje domyślny.

## T3. Awaria uplinku węzła aktywnego (eno1)

Cel: powtórzyć test z 3.10.2026 z pomiarem co 0,2 s (wtedy sonda jeszcze nie działała).

1. Wyjąć kabel eno1 z węzła aktywnego na ok. 2 min, potem wpiąć.

Oczekiwane: RSTP przełącza ruch węzła na zapasowy uplink przez sąsiada (VLAN 100 na kablu
2,5G); Corosync i Pacemaker bez reakcji, usługa zostaje na miejscu (`pingd` bez zmian, bo
ping przechodzi przez sąsiada). Przerwa VIP poniżej 1,5 s (3.10: niezauważalna dla klastra).
Przy wpięciu możliwa krótka przerwa łącza 0 Corosync (przebudowa drzewa RSTP; 3.10: 1,6 s),
bez skutków dla klastra. Alarm: ruch przez sąsiada.

**Wynik 4.10.2026 (13:25:39–13:26:31, usługa na node2):** zgodny z oczekiwaniem. Przerwa VIP
0,62 s (2 pingi co 0,2 s), `enp1s0.100` na node2 od razu Root/Forwarding. Łącze 0 Corosync
rozłączone na 1,6 s (13:25:39,7–41,3), ruch klastra kablem 2,5G; `pingd` 2000 na obu węzłach,
nic się nie przeniosło. Po wpięciu role RSTP wróciły w ≤ 0,26 s, bez przerwy VIP i bez
zdarzeń Corosync.

## T4. Awaria węzła aktywnego (zawieszenie jądra)

Cel: zmierzyć pełne przełączenie z ogrodzeniem — główny test urządzenia STONITH.

1. Na węźle aktywnym: `echo c > /proc/sysrq-trigger` (natychmiastowa awaria jądra; wcześniej
   `sysctl kernel.sysrq=1`).
2. Po teście: włączyć ogrodzony węzeł panelem (`on`), poczekać na resynchronizację.

Oczekiwane: drugi węzeł po kilku sekundach (token Corosync 3 s i uzgodnienie nowego składu)
traci partnera, ma kworum (głos QDevice), zleca ogrodzenie; ESP32 trzyma przycisk 8 s, agent
potwierdza pingiem — razem ok. 11 s. Potem promocja DRBD, montowanie, VIP. Oczekiwana
przerwa VIP ok. 20 s, RPO = 0 (protokół C).
Alarmy: ogrodzono węzeł, węzły online 1 z 2, problemy węzła ogrodzonego.

**Wynik 4.10.2026 (awaria jądra node2 o 14:00:35, usługa na node2):** przerwa VIP **24,4 s**.
Corosync stracił oba łącza po 1,1 s, nowy skład bez node2 po 6,4 s, kworum z QDevice po 8,1 s,
zlecenie ogrodzenia po 9,4 s; ESP32: impuls 8 s, potem ping 192.168.0.11 i 10.10.10.2 po kolei
(po ok. 3 s każdy) — ogrodzenie 14,3 s zamiast ok. 11 s (drugi cel pingu od 4.10). Promocja
DRBD, system plików i VIP w 0,6 s; `fence-peer` założył blokadę promocji node2. Po włączeniu
(impuls `on` 14:02:09) node2 dołączył dopiero o 14:04:20 — `systemd-networkd-wait-online`
czekał 2 min na DNS na `enp1s0` (warunek z netplana); resynchronizacja 3,4 s, blokada zdjęta,
usługa została na node1. Alarmy: e-maile o łączach, DRBD i węźle offline; „ogrodzono węzeł”
nie zadziałał (zbieracz liczył historię bez `--verbose` — poprawione); przy starcie node2
chwilowy fałszywy alarm „brak kworum” (Corosync jeszcze nie działał).

## T5. Awaria QDevice (Raspberry Pi)

1. Odłączyć zasilanie Pi na ok. 5 min.

Oczekiwane: kworum zostaje (2 z 3 głosów), usługa bez zmian. Alarmy: QDevice rozłączony
(po minucie), port QNetd niedostępny. Po włączeniu Pi QDevice łączy się sam. Uwaga: w tym
czasie klaster nie przetrwałby utraty łączności między węzłami (brak rozstrzygającego głosu).

**Wynik 4.10.2026 (ok. 13:30–13:32, kabel sieciowy Pi zamiast zasilania — bez ryzyka dla karty
SD):** zgodny z oczekiwaniem. Utrata QNetd wykryta o 13:30:07,6 (node1) i 13:30:14,5 (node2),
kworum stale „Yes” z 2 głosami z 3, usługa bez przerwy. Alarmy Zabbixa: port QNetd 13:30:33,
QDevice rozłączony na node2 13:31:08 i node1 13:31:28 (e-maile). Po wpięciu oba węzły
połączone o 13:32:30, 3 głosy, alarmy zamknięte.

## T6. Awaria węzła przy niedziałającym ESP32

Cel: pokazać, że bez skutecznego ogrodzenia klaster nie przejmuje usługi (bezpieczeństwo
danych ponad dostępność).

1. Odłączyć zasilanie ESP32. 2. Zawiesić węzeł aktywny jak w T4. 3. Po ok. 2 min włączyć ESP32.

Oczekiwane: ogrodzenie się nie udaje, Pacemaker ponawia je, usługa NIE startuje na drugim
węźle (dane się nie rozjeżdżają). Po włączeniu ESP32 kolejna próba ogrodzenia się udaje
i usługa startuje. Alarmy: brak odpowiedzi API ESP32, potem ogrodzono węzeł.

**Wynik 4.10.2026 (ESP32 bez zasilania od ok. 14:22:50, awaria jądra node1 ok. 14:24:00, usługa
na node1):** zgodny z oczekiwaniem. Próby ogrodzenia co ok. 4 s (`No route to host`), po 10
nieudanych operacjach (14:25:25) Pacemaker przerwał przejście (`Too many failures`), ale każde
nowe przejście znów zleca ogrodzenie. Usługa nie wystartowała na node2 (DRBD Secondary). ESP32
wrócił o 14:26:19, 13 s po ostatniej nieudanej próbie; następne przejście wywołało dopiero
wygaśnięcie błędu `fence_node1` (`failure-timeout=2min`) o 14:28:01 — ogrodzenie 14:28:12,6,
VIP na node2 14:28:13,2. Przerwa VIP 251,2 s. Po włączeniu node1 dołączył do klastra 0,4 s po
pierwszej odpowiedzi na ping (poprawka `wait-online`), DRBD zsynchronizowany po 5,6 s.
Alarmy: zasoby ogradzające, ESP32 bez odpowiedzi od 2 min, węzeł offline, restart ESP32, impuls.

## T7. Awaria przełącznika

1. Wyłączyć przełącznik na ok. 2 min.

Oczekiwane: oba uplinki i QDevice niedostępne, ale węzły widzą się kablem 2,5G (Corosync
łącze 1) — 2 z 3 głosów, kworum zostaje, DRBD replikuje dalej. `pingd` spada do 0 na obu
węzłach jednocześnie, więc usługa się nie przenosi. VIP niedostępny z LAN do powrotu
przełącznika. Klaster pozostaje spójny — to cel projektu kabla bezpośredniego.

**Wynik 4.10.2026 (13:35:55 – start Cisco):** kworum (2 z 3), DRBD i Corosync przez kabel bez
przerwy, brak ogradzania; VIP niedostępny z LAN 166,9 s (wyłączenie i start przełącznika).
Niezgodne z oczekiwaniem: `pingd` nie spadł jednocześnie — node2 zgłosił 1000 o 13:35:59,
node1 0 dopiero o 13:36:06; przy `dampen=5s` usługa przeszła na node1 (13:36:04) i wróciła
(13:36:10). Zasoby ogradzające: monitor bez ESP32 zawiódł, ponowny start też, Pacemaker
zablokował je na stałe (wymagany `pcs resource cleanup`). Poprawki (13:45): `dampen=30s`
na `ping_lan`, `failure-timeout=2min` na `fence_node1/2`.

Powtórka po poprawkach (13:48:32–13:51:32, VIP 180,1 s): usługa została na node2, zasoby
ogradzające wróciły same po wygaśnięciu błędu (13:53:07 i 13:53:17; pierwsze próby o 13:50:59
i 13:51:08 jeszcze bez ESP32). `pingd` spadł na obu węzłach w odstępie 11 ms, bo przeładowanie
`ping_lan` o 13:43:32 zsynchronizowało monitory — ta powtórka nie sprawdza więc `dampen=30s`
przy przesunięciu monitorów (przesuną się po restarcie `ping_lan` na jednym węźle).

Druga powtórka (14:54:58–15:00:05, monitory przesunięte po restartach węzłów w T6 i T8):
`pingd` spadł na node2 o 14:55:07,27, na node1 o 14:55:12,24 (odstęp 5,0 s) — przy
`dampen=30s` brak jakiejkolwiek akcji na zasobach usługi; **`dampen` sprawdzony**. VIP 306,8 s
(dłuższe wyłączenie przełącznika), zasoby ogradzające wróciły same (ponawianie co ok. 2 min).

## T8. Podział sieci (izolacja węzła aktywnego)

Cel: pokazać rozstrzygnięcie przez QDevice i brak split-brain.

1. Na węźle aktywnym uruchomić sondę zapisów na DRBD z dziennikiem potwierdzeń na dysku
   systemowym: `python3 write_probe.py write /mnt/drbd/probe.log /root/probe-ack.log`.
2. Wyjąć **najpierw `eno1`**, potem kabel 2,5G węzła aktywnego (węzeł traci oba łącza
   Corosync i dostęp do QDevice). Kolejność ma znaczenie: po wyjęciu `eno1` ruch węzła idzie
   przez sąsiada po kablu (RSTP), więc wyjęcie kabla odcina wszystko naraz. Przy odwrotnej
   kolejności węzeł aktywny przez kilka sekund ma jeszcze klaster przez LAN, zakłada
   blokadę „nie promuj partnera” (`fence-peer`, partner osiągalny) i przyjmuje zapisy, których
   partner nie ma — to podwójna awaria T2 + T3: usługa poprawnie czeka na powrót węzła.
3. Po ogrodzeniu: najpierw wpiąć oba kable, dopiero potem włączyć węzeł.
4. `write_probe.py verify` na pliku z DRBD (z nowego węzła aktywnego) i dzienniku potwierdzeń
   z węzła odciętego.

Oczekiwane: węzeł odcięty traci kworum, zatrzymuje zasoby; przy `resource-and-stonith`
jego zapisy stoją (nie przyjmuje zapisów, których nie ma partner). Drugi węzeł ma kworum
(głos QDevice), ogradza odcięty węzeł przez ESP32 (ESP32 jest w LAN, dostępny dla
ocalałego węzła) i przejmuje usługę. Po przywróceniu kabli i włączeniu węzła: resynchronizacja
bez split-brain (RPO = 0). Handler `crm-fence-peer.sh` na odciętym węźle widzi partnera
poza klastrem bez potwierdzonego ogrodzenia (`will_fence`), więc czeka do 90 s (`--timeout`)
z wstrzymanymi zapisami — ogrodzenie przez partnera (ok. 20 s) przychodzi wcześniej.

**Wynik 4.10.2026 (usługa na node2; `eno1` wyjęty 14:39:14,9, kabel 2,5G 14:39:20,3):** zgodny
z oczekiwaniem. Po wyjęciu `eno1` ruch node2 przez node1 (przerwa node2 0,61 s, VIP bez
przerwy). Po wyjęciu kabla: node1 stracił łącza po 1,2 s, nowy skład 6,4 s, kworum z QDevice
9,2 s, zlecenie ogrodzenia 10,4 s, ogrodzenie **11,2 s** (pingi LAN i kabla jednocześnie),
VIP na node1 po 22,9 s przerwy. Sonda zapisów: 731 potwierdzonych zapisów na node2, wszystkie
w danych node1 — **RPO = 0**; po odcięciu node2 nie potwierdził żadnego zapisu. Po powrocie
node2: `uuid_compare()=1 by rule 70` (node1 źródłem), resynchronizacja 32 MB w 9 s, bez
split-brain, blokada zdjęta. Impuls ESP32 najpierw uruchomił łagodne zamykanie node2
(`HandlePowerKey=poweroff`), po 4 s twarde wyłączenie.

## T9. Awaria aplikacji na węźle aktywnym (usługa OT)

Cel: pokazać reakcję klastra na awarię samej usługi, bez awarii węzła, i przyjęty wariant
kolokacji `g_ot` z VIP (decyzja 18.10.2026, `cluster/services/ot/README.md`, sekcja „Kolokacja
z VIP”): padnięcie procesu — restart w miejscu; nieudany start — przeniesienie całego stosu.

```
 T9a  kill -9 brokera ──▶ monitor (≤ 15 s) ──▶ stop kolektora, start brokera i kolektora
                                                 na TYM SAMYM węźle; VIP i DRBD bez zmian
 T9b  maska + stop brokera ──▶ monitor ──▶ start nieudany ──▶ zakaz węzła
                                 ──▶ cały stos na drugi węzeł (jak T1, bez ogradzania)
```

Pomiar: jak wyżej, okno serwisowe Zabbixa i `failover_probe.py --tcp mqtt=…,pgsql=…`, a do tego
seria usługi OT na każdą część (ciągły symulator ze stacji zatrzymać przed serią, wznowić po):

```bash
python3 tools/ot_sim.py --devices 100 --qos 1 --buffer 600 --password-file ~/.mqtt-lab ~/ot-t9a.log
# zdarzenie; po powrocie usługi i opróżnieniu zaległości: Ctrl+C w symulatorze
python3 tools/ot_probe.py --password-file ~/.pg-historian ~/ot-t9a.log
```

**T9a. Padnięcie brokera.**

1. Na węźle aktywnym: `kill -9 $(pidof mosquitto)`.
2. Po teście: `pcs resource cleanup ot_mosquitto`.

Oczekiwane: jednostki zarządzane przez Pacemakera mają `Restart=no` (nakładka
`/run/systemd/system/mosquitto.service.d/50-pacemaker.conf`, sprawdzone 18.10.2026), więc systemd
nie podnosi brokera sam. Pacemaker wykrywa awarię przy najbliższym monitorze (co 15 s), zatrzymuje
`ot_collector` (następny w grupie), startuje `ot_mosquitto` i `ot_collector` na tym samym węźle.
DRBD i `ot_pgsql` bez zmian, bez ogradzania. Od 18.10.2026 (VIP po grupie OT) Pacemaker zatrzymuje
na ten czas także VIP i podnosi go po kolektorze (symulacja: `cluster/services/ot/README.md`). Przerwa portu 1883: do ok. 15 s plus start
brokera. Urządzenia z buforem dosyłają pomiary po wznowieniu. Utracone potwierdzone tylko z okna
ryzyka (przyjęte przez broker, niezapisane przez kolektor); broker wraca ze stanem z ostatniego
autozapisu, więc możliwe powtórzenia. Alarmy: nieudane akcje w Pacemakerze; alarm portu 1883
dopiero przy przerwie ponad minutę (nie powinien wystąpić).

**T9b. Nieudany start brokera tylko na węźle aktywnym.**

1. Na węźle aktywnym: `systemctl mask --runtime mosquitto` (maska w `/run`, znika przy restarcie
   węzła), potem `systemctl stop mosquitto` — łagodne zatrzymanie: broker zapisuje plik trwałości,
   więc test mierzy reakcję klastra, a nie utratę stanu brokera (tę mierzy T9a).
2. Po przeniesieniu, na dawnym węźle aktywnym: `systemctl unmask --runtime mosquitto`,
   potem `pcs resource cleanup ot_mosquitto`.

Oczekiwane: monitor wykrywa zatrzymany broker, Pacemaker próbuje go uruchomić na tym samym węźle,
start się nie udaje (jednostka zamaskowana), węzeł zostaje wykluczony dla `ot_mosquitto`.
Przez kolokację z wpływem (`influence` domyślne) Pacemaker przenosi cały stos jak w symulacji
z 18.10.2026. Od 18.10.2026 (VIP po grupie OT): stop VIP, `ot_collector`, `ot_pgsql`,
odmontowanie, demote; promote na drugim węźle, montowanie, `ot_pgsql`, `ot_mosquitto`,
`ot_collector`, VIP. Bez ogradzania. Przerwa VIP
jak w T1; przerwa usługi OT = wykrycie (≤ 15 s) + nieudany start + przeniesienie. RPO 0 przy
QoS 1 z buforem (zatrzymanie łagodne, kolektor kończy partię). Po cleanup usługa zostaje na
nowym węźle (`resource-stickiness=100`). W odrzuconych wariantach (`influence=false`,
`critical=false`) broker i kolektor stałyby do cleanup, a VIP zostałby na miejscu.
Alarmy: nieudane akcje, zmiana położenia VIP; port 1883 przy przerwie ponad minutę.

**Wynik 18.10.2026 (sesja A kampanii, 100 urządzeń, QoS 1, bufor 600; kolejność jeszcze
`ClusterVIP → g_ot`):** T9a (`kill -9` brokera na node1 14:32:35) — Pacemaker wykrył awarię
monitorem, zatrzymał kolektor, uruchomił broker i kolektor na tym samym węźle; port MQTT niedostępny
12,0 s, VIP i baza bez przerwy, RPO 0, 3 powtórzenia. T9b (maska i stop brokera na node1 14:46:37) —
nieudany start wykluczył node1, cały stos przeszedł na node2 bez ogradzania, zgodnie z symulacją:
port MQTT 18,0 s, VIP 0,8 s, PostgreSQL 1,6 s, RPO 0, 11 powtórzeń. Oba zgodne z oczekiwaniem.
Szczegóły i wyniki T1/T4/T8 z usługą OT: `../cluster/perf/wyniki/ot-kampania-20261018/README.md`.

## T10. Awaria zasilania węzła aktywnego i ogradzanie węzła, który już nie działa (plan 20.10.2026)

Cel: wykonać dosłownie „symulację awarii zasilania” z karty tematu (T4 to awaria jądra przy włączonym
zasilaniu) i sprawdzić dwa przypadki działania urządzenia STONITH na węźle, który już nie działa —
otwarty punkt z README (sekcja „Ograniczenia”, „Impuls 8 s”; procedura pierwszego uruchomienia,
etap 2 pkt 4). Ostatni test wymagający QDevice i przełącznika przed ich oddaniem na PWr.

Pomiar: jak w serii OT — `tools/ot_przebieg.sh C1 100 1 600` (ciągły symulator zatrzymany, okno
serwisowe Zabbixa); po teście `cluster/timeline.sh` na obu węzłach i `journalctl -t fence_esp32
-o short-precise` na węźle ocalałym; dziennik S1 (`show logging`) jako niezależny znacznik utraty
i powrotu łącza węzła.

**T10a. Wyciągnięcie przewodu zasilającego węzła aktywnego** (brak AC — przycisk nie robi nic).

1. Kontrole: `rolling-restart --check` na obu węzłach, `GET /status` ESP32, `pcs status` (gdzie VIP).
2. `tools/ot_przebieg.sh C1 100 1 600`; po komunikacie ZDARZENIE wyjąć przewód z zasilacza węzła
   aktywnego i natychmiast `touch ~/ot-kampania/C1.zdarzenie`.
3. Obserwować węzeł (ma pozostać ciemny) i `journalctl -t fence_esp32 -f` na ocalałym.
4. Po powrocie usługi i końcu skryptu: wpiąć przewód, zanotować zachowanie BIOS (AC Recovery: start
   samoczynny czy nie); jeśli nie startuje — `on` z panelu; poczekać na resynchronizację.

Oczekiwane: jak T4 — ocalały traci oba łącza po ok. 1 s, nowy skład ok. 6 s, kworum z QDevice ok. 8 s,
zlecenie ogrodzenia ok. 9–10 s; impuls 8 s na płycie bez zasilania nie robi nic, agent potwierdza
pingiem (oba adresy milczą) — „Powered OFF” po ok. 11–14 s; promocja, montowanie, VIP. Przerwa usługi
OT 24–29 s, RPO = jedna partia kolektora (5–12 pomiarów przy 100 urządzeniach; po korekcie danych kampanii 1–12), RPO bloków 0.
Różnica względem T4: węzeł w żaden sposób nie reaguje na impuls, a weryfikacja pingiem nie odróżnia
„wyłączony impulsem” od „bez zasilania” — potwierdzenie ograniczenia „weryfikacja tylko pingiem”.
Po wpięciu przewodu OptiPlex z AC Recovery = Power Off nie startuje sam (do sprawdzenia).

**T10b. `off` na węźle wyłączonym programowo przy obecnym zasilaniu (S5)** — przypadek każdego
powtórnego ogradzania (T6: ponawianie co 4 s, także po powrocie ESP32).

1. Węzeł z T10a po resynchronizacji: panel „Zamknij system” (`pcs cluster stop`, `poweroff`) — węzeł
   w S5 z zasilaniem, bez ogradzania. Odczekać ok. 1 min, sprawdzić brak odpowiedzi na ping.
2. Z węzła ocalałego (uwaga na numer kanału: node1 = 1, node2 = 2):
   `sudo fence_esp32 -o off -a 192.168.0.20 -n <kanał> -S 'cat /etc/fence_esp32/token'
   --ping-target <adres LAN>,<adres na kablu> -v`.
3. Obserwować węzeł: wciśnięcie powinno go włączyć (wentylator, dioda), przytrzymanie po ok. 4 s
   wymusić wyłączenie; po 8 s węzeł ma być wyłączony. Agent: „Success: Powered OFF”.
4. Odczekać 5 min — węzeł ma pozostać wyłączony (AC Recovery, Wake-on-LAN).
5. `sudo fence_esp32 -o on …` z ocalałego (albo panel), start klastra na węźle, resynchronizacja.

Oczekiwane: węzeł wraca do stanu wyłączonego, agent zgłasza sukces zgodny z prawdą. Jeśli węzeł
wystartuje i zostanie włączony, agent i tak zgłosi sukces (ping w ciągu 3 s po impulsie nie odpowiada)
— fałszywy sukces, ograniczenie do rozdziału 9 (brak informacji zwrotnej o zasilaniu); do rozważenia
dłuższa weryfikacja pingiem po `off`.

**Wynik 20.10.2026 — T10a (usługa na node1; przewód wyjęty z zasilacza node1 ≈ 21:57:59,5):** zgodny
z oczekiwaniem. Ocalały node2 zlecił ogrodzenie, agent (kanał 1) START 21:58:08,0 → PRZYJĘTO seq=15,
impuls 8000 ms → KONIEC IMPULSU 21:58:16,2 → ping obu adresów node1 bez odpowiedzi → „Powered OFF”
21:58:19,3 (≈11,2 s od START, ≈19,8 s od wyjęcia przewodu); Pacemaker potwierdził ogrodzenie node1
21:58:19,29. Impuls 8 s na płycie bez AC nie zrobił nic — martwotę potwierdził tylko ping (różnica
względem T4). Przerwa usługi 25,3 s (porty mqtt i pgsql 25,26 s, ping VIP 25,17 s), **RPO = 2 pomiary**
(`plc0040:159`, `plc0092:159`, w zakresie kampanii 1–12 przy 100 urządzeniach), RPO bloków 0, powtórzenia 10, bez split-brain
(`WFConnection … UpToDate/Outdated`). Po wpięciu przewodu OptiPlex 990 **wystartował sam** (AC Recovery
= włącz), usługa została na node2 (`stickiness=100`), resynchronizacja DRBD (ok. 1,13 GiB) ok. 70 s. Surowe pliki:
`cluster/perf/wyniki/t10-20261020/`.

**Wynik 20.10.2026 — T10b (node1 wyłączony `pcs cluster stop` + `poweroff`, S5 z zasilaniem):** zgodny
z oczekiwaniem. Ręczny impuls `off` z node2 (kanał 1) 22:11:48: PRZYJĘTO seq=16, impuls 8000 ms,
KONIEC IMPULSU 22:11:56,3, ping bez odpowiedzi → „Powered OFF” 22:11:59,4. Obserwacja przy
node1: wciśnięcie przycisku **włączyło** komputer, a 8 s przytrzymania **twardo go wyłączyło** — węzeł
pozostał ciemny 3 min 53 s, do ręcznego włączenia (AC niestracone, AC Recovery go nie uruchomił;
obserwację skrócono z planowanych 5 min na polecenie autora, więc start po dłuższym czasie, np.
przez Wake-on-LAN, nie jest wykluczony). Tym razem orzeczenie „Powered
OFF” było **prawdziwe** (fałszywy sukces nie wystąpił). Punkt z README „Impuls 8 s” zamknięty; zostaje
ograniczenie „weryfikacja tylko pingiem” (kierunek: dłuższy ping po `off`). Włączenie impulsem `on`
22:15:52 (seq=17, impuls 400 ms, ping po ≈46 s → „Powered ON”), node1 dołączył do klastra sam,
DRBD `UpToDate/UpToDate`, bez Failed actions. seq ESP32 kanał 1: 14 → 15 → 16 → 17. Uwaga:
`HandlePowerKey=ignore` T10 **nie testuje** (w T10a płyta bez AC, w T10b węzeł wyłączony/startujący);
twarde wyłączenie przyciskiem przez logind potwierdza ogradzanie węzła pod napięciem (T4/T8).
