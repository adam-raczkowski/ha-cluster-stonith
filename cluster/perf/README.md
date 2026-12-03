# Testy wydajnościowe — bazowe (bez przełączania)

Zadanie 4 karty (testy wydajnościowe), część bazowa: ile kosztuje synchroniczna replikacja DRBD
(protokół C) w porównaniu z tym samym dyskiem bez replikacji i co daje łącze 2,5 GbE. Wyniki są
punktem odniesienia dla testów przełączania z usługą OT (`../services/ot/README.md`) i wyjaśniają
opóźnienie zapisu historiana (COMMIT PostgreSQL = zapis WAL + `fdatasync`).

## Co jest porównywane

Oba węzły: Kingston A400 SATA 240 GB (SSD bez pamięci DRAM). Na tym samym dysku leżą `/`
(ext4) i wolumin `vg_cluster/lv_drbd` pod DRBD (ext4 na `/dev/drbd0`). Profil „lokalny” pisze do
`/var/tmp` (bez replikacji), profil „DRBD” do `/mnt/drbd` — różnica wyników to narzut replikacji.

```
 zapis na /mnt/drbd w protokole C — aplikacja dostaje potwierdzenie, gdy OBA dyski mają dane:

 aplikacja ─▶ DRBD node1 ─┬─▶ dysk node1 (zapis, flush)                        ─┐
                          └─▶ kabel 2,5G ─▶ DRBD node2 ─▶ dysk node2 ─▶ ACK ─▶ ─┴─▶ potwierdzenie
 czas zapisu ≈ max(dysk lokalny, RTT kabla + dysk partnera)
 odczyt: zawsze z dysku lokalnego (DRBD nie czyta przez sieć, gdy dysk lokalny jest UpToDate)
```

| Profil fio | Parametry | Co odwzorowuje |
|---|---|---|
| `zapis-sekw` | zapis sekwencyjny 1 MiB, kolejka 8, `direct` | duże pliki, resynchronizacja, kopie |
| `wal-fdatasync` | zapis 8 KiB + `fdatasync` po każdym, kolejka 1, 60 s | COMMIT bazy (WAL PostgreSQL) — opóźnienie zapisu historiana |
| `zapis-los-4k` | zapis losowy 4 KiB, kolejka 32, `direct`, 60 s | wiele małych zapisów naraz (strony bazy, pliki trwałości) |
| `odczyt-los-4k` | odczyt losowy 4 KiB, kolejka 32, `direct`, 60 s | odczyty — oczekiwane bez różnicy |

Łącze: `ping` (RTT, 100 pakietów co 0,2 s) na kablu i w LAN, `iperf3` TCP 20 s w obie strony
na kablu 10.10.10.1 ⇄ 10.10.10.2 (MTU 9000).

## Procedura (zmiany na węzłach — tylko na prośbę autora)

```bash
# 1. serwer Zabbix: okno serwisowe (alarm „brak pomiarów” przy zatrzymanym symulatorze bez e-maili)
python3 /root/maintenance.py --minutes 40 --reason "testy bazowe"
# 2. stacja: zatrzymać ciągły symulator OT (czyste pomiary dysku)
pkill -f ot_sim.py
# 3. oba węzły (root): narzędzia
DEBIAN_FRONTEND=noninteractive apt-get install -y fio iperf3
# 4. węzeł z DRBD Primary (root): dysk, ok. 10 min; 2 × 4 GiB plików testowych, usuwane na końcu
cluster/perf/bazowe.sh /root/perf-RRRRMMDD
# 5. łącze: na node2 tymczasowa reguła zapory i serwer iperf3, na node1 klient
nft insert rule inet klaster input iifname "enp1s0" ip saddr 10.10.10.1 tcp dport 5201 accept comment '"iperf3-tymczasowo"'
iperf3 -s -B 10.10.10.2 -D --pidfile /run/iperf3-test.pid                    # node2
iperf3 -c 10.10.10.2 -B 10.10.10.1 -t 20 -J > kabel.json; iperf3 ... -R      # node1, obie strony
ping -c 100 -i 0.2 -q 10.10.10.2; ping -c 100 -i 0.2 -q 192.168.0.11          # node1, RTT
kill $(cat /run/iperf3-test.pid)                                              # node2, sprzątanie:
nft delete rule inet klaster input handle $(nft -a list chain inet klaster input | awk '/iperf3-tymczasowo/{print $NF}')
# 6. stacja: wznowić symulator; serwer Zabbix: maintenance.py --end (gdy alarmy się zamkną)
```

Uwagi: zapis sekwencyjny na DRBD obciąża kabel 2,5G, którym idzie też łącze 1 Corosync; łącze 0
(LAN) zostaje wolne, więc kworum nie jest zagrożone. Na wykresach Zabbixa („Klaster”: replikacja
DRBD, „Węzły”: zapis DRBD, CPU) widać przebieg testu — zrzuty nadają się do pracy.

## Wyniki 18.10.2026

node1 (DRBD Primary), jądro 7.0.0-38, DRBD 8.4.11, fio 3.41, plik 4 GiB, profile czasowe po 60 s,
pojedynczy przebieg (rozrzut nie mierzony). Symulator OT zatrzymany, usługa OT działała.
Surowe wyniki: `wyniki/perf-20261018/` (JSON fio i iperf3, `kontekst.txt`, RTT).

| Profil | Miara | Lokalny | DRBD | DRBD / lokalny |
|---|---|---|---|---|
| zapis-sekw | przepustowość [MB/s] | 482 | 306 | 0,64 |
| wal-fdatasync | zapisów 8 KiB z fdatasync na sekundę | 968 | 622 | 0,64 |
| wal-fdatasync | fdatasync, mediana [ms] | 0,73 | 1,20 | 1,64 |
| wal-fdatasync | fdatasync, 99. percentyl [ms] | 1,99 | 3,16 | 1,59 |
| zapis-los-4k | IOPS (kolejka 32) | 76795 | 12339 | 0,16 |
| zapis-los-4k | opóźnienie, 99. percentyl [ms] | 0,49 | 3,49 | 7,07 |
| odczyt-los-4k | IOPS (kolejka 32) | 59023 | 63771 | 1,08 |
| odczyt-los-4k | opóźnienie, 99. percentyl [ms] | 0,99 | 0,86 | 0,87 |

| Łącze | Wynik |
|---|---|
| iperf3 TCP, kabel, node1 do node2 | 2475 Mb/s, 0 retransmisji |
| iperf3 TCP, kabel, node2 do node1 | 2477 Mb/s, 0 retransmisji |
| RTT kabel 10.10.10.2 (100 pakietów) | średnio 0,266 ms (0,187–0,326) |
| RTT LAN 192.168.0.11 (100 pakietów) | średnio 0,331 ms (0,257–0,444) |

```
 zapis sekwencyjny [MB/s]     0        100       200       300       400       500
 lokalny                      ████████████████████████████████████████████████▏ 482
 DRBD                         ██████████████████████████████▋                    306
 kabel 2,5 GbE (iperf3)       ██████████████████████████████▉                    309  (2475 Mb/s)

 COMMIT: zapis 8 KiB + fdatasync, mediana [ms]
 lokalny                      0,73  ███████▎
 DRBD                         1,20  ████████████          +0,47 ms ≈ RTT kabla 0,27 + flush na node2
```

**Wnioski:**

- **Zapis sekwencyjny na DRBD ogranicza kabel, nie dysk.** 306 MB/s to 2,45 Gb/s, czyli pełne
  łącze (iperf3: 2,48 Gb/s); lokalnie ten sam dysk daje 482 MB/s. Szybsze łącze replikacji
  podniosłoby wynik do granicy dysku. Protokół C nie dokłada tu nic ponad przepustowość łącza.
- **COMMIT bazy kosztuje na DRBD 1,2 ms zamiast 0,7 ms** (mediana; 99. percentyl 3,2 ms zamiast
  2,0 ms). Dodatek ok. 0,5 ms to czas podróży przez kabel i zapis z opróżnieniem bufora na dysku
  partnera. DRBD wykonuje 622 takie zapisy na sekundę. Kolektor OT robi najwyżej 10 COMMIT/s
  (partia co 100 ms, niezależnie od liczby urządzeń), więc zapas jest ponad 60-krotny. Średnie
  opóźnienie zapisu widoczne w Zabbixie (0,07–0,08 s) to głównie okno partii kolektora (do 100 ms),
  nie dysk.
- **Losowe małe zapisy z kolejką 32 spadają najmocniej**, do 16% (12,3 tys. IOPS, 99. percentyl
  3,5 ms zamiast 0,5 ms). Prawdopodobne przyczyny, niesprawdzone osobno: każdy zapis czeka na
  potwierdzenie partnera; DRBD 8.4 porządkuje zapisy opróżnianiem bufora dysku (`wo:f`
  w `/proc/drbd`), które na SSD bez pamięci DRAM jest kosztowne; aktualizacje dziennika
  aktywności DRBD. Dla usługi OT bez znaczenia (WAL pisany sekwencyjnie, partiami); dla maszyny
  wirtualnej (`VirtualDomain`) z losowymi zapisami gościa — istotne, do zmierzenia w gościu.
- **Odczyt bez różnicy** (iloraz 1,08 i 0,87 — w granicach rozrzutu pojedynczego przebiegu):
  DRBD czyta z dysku lokalnego.
- **Monitoring nie zastąpi pomiaru krótkich zdarzeń.** Zabbix odczytuje liczniki DRBD co 30 s
  i podaje średnią z okna, więc 13-sekundowy zapis z prędkością 306 MB/s wygląda na wykresie
  „DRBD: replikacja przez kabel 2,5G” jak szczyt ok. 105 MB/s. Ta sama zasada co przy przerwach
  usługi: krótkie zjawiska mierzy narzędzie (fio, `failover_probe.py`), Zabbix je przechowuje
  i pokazuje tło.

Na węzłach zostają pakiety `fio` i `iperf3` (demon `iperf3` wyłączony; pakiet założył konto
systemowe `iperf3` — stąd informacyjny alarm Zabbixa „/etc/passwd has been changed” 18.10.2026).
Tymczasowa reguła zapory dla iperf3 usunięta po teście.
