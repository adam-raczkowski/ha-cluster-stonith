# Usługi na klastrze

Klaster ma 155 GB zreplikowanego miejsca (DRBD, protokół C), adres VIP i ogradzanie przez
ESP32. Dziś nic z tego nie korzysta: system plików `/mnt/drbd` zajmuje 2 MB, a replikacja
przesyła średnio 0 B/s. Ten katalog opisuje usługi, które nadają klastrowi sens poza samą
demonstracją, i przygotowuje ich wdrożenie.

## Kryteria wyboru

1. **Realny użytek w domu.** Usługa ma być potrzebna niezależnie od pracy dyplomowej.
2. **Stan na DRBD.** Usługa bez danych nie potrzebuje replikacji; tu każda trzyma dane
   na `/mnt/drbd`, więc awaria węzła sprawdza też spójność danych.
3. **Pakiety Ubuntu 26.04 i gotowe agenty zasobów.** Bez kontenerów i ręcznie
   pobieranych binariów: mniej ruchomych części, aktualizacje przez `apt`.
4. **Mierzalność.** Dla każdej usługi da się zmierzyć przerwę po awarii (RTO) i sprawdzić,
   czy giną potwierdzone zapisy (RPO), oraz monitorować ją w Zabbixie.

Wyjątek od kryterium 1: usługa OT (`ot/`, decyzja z 15.10.2026) nie służy domowi, lecz pokazuje
klaster w przemysłowym scenariuszu IT/OT z praktyki zawodowej autora; spełnia kryteria 2–4.

Dostępne w repozytorium Ubuntu 26.04 (sprawdzone 4.10.2026): `nfs-kernel-server` 2.8.5,
`samba` 4.23, `restic-rest-server` 0.14, `postgresql` 18, `radicale` 3.6, `unbound` 1.24,
`mosquitto` 2.0. Agenty zasobów: `nfsserver`, `exportfs`, `portblock`, `pgsql`, `nginx`.

## Etap 1 — NAS i kopie zapasowe (przygotowany: `nas/`)

| Usługa | Dla kogo | Zasób Pacemakera | Port na VIP |
|---|---|---|---|
| NFS 4.1/4.2, katalog `/mnt/drbd/dane` | stacja z Linuksem | `ocf:heartbeat:nfsserver` + `exportfs` | TCP 2049 |
| Samba (SMB3), udział `dane` | Windows, telefony, telewizor | `systemd:smbd` | TCP 445 |
| restic REST, tryb tylko-dopisywanie | kopie zapasowe stacji | `systemd:restic-rest` | TCP 8000 |

Dlaczego tak:

- **Kopie zapasowe to najmocniejszy argument za HA w domu.** Dysk stacji może paść;
  kopia na klastrze ma dwie fizyczne kopie (DRBD) i przetrwa awarię jednego węzła.
- **Tryb tylko-dopisywanie** (`--append-only`): klient może dodać kopię, ale nie usunie
  ani nie nadpisze starszych. Ransomware lub pomyłka na stacji nie zniszczy historii kopii.
  Stare kopie usuwa się na węźle (`restic forget --prune` z lokalnym dostępem).
- **Stan NFS na DRBD** (`nfs_shared_infodir=/mnt/drbd/.nfs`): po przełączeniu nowy serwer
  zna klientów i ich blokady. `fsid=1` daje te same uchwyty plików na obu węzłach.
- **Krótszy okres łaski NFS** (`grace-time=15`, plik `nfs-klaster.conf`): po przełączeniu
  serwer czeka, aż klienci odzyskają blokady; domyślne 90 s skrócone do 15 s.
- **Baza haseł Samby na DRBD** (`passdb backend = tdbsam:/mnt/drbd/.samba/passdb.tdb`):
  hasła są te same po przełączeniu.
- **Stałe UID/GID** (`nas` 2000, użytkownik 2001, `restic` 2100): pliki na DRBD należą do
  numerów, więc oba węzły muszą mieć te same konta pod tymi samymi numerami.

Zasoby tworzą grupę `g_nas`, kolejno: `nas_nfs` → `nas_export_dane` → `nas_samba` →
`nas_restic`. Grupa działa na węźle z adresem VIP i startuje po nim:

```
promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_nas
```

### Wdrożenie

```bash
# 1. oba węzły (root): pakiety, konta o stałych numerach, konfiguracja; usługi wyłączone
cluster/services/nas/install-node.sh adam
# 2. węzeł z DRBD Primary (root): katalogi na DRBD, hasła Samby i restic (interaktywnie)
cluster/services/nas/init-data.sh adam
# 3. jeden węzeł (root): podgląd zmian i symulacja, potem wypchnięcie po potwierdzeniu
cluster/services/nas/pcs-nas.sh --dry-run
cluster/services/nas/pcs-nas.sh
```

Wycofanie: `pcs resource delete g_nas` (zatrzymuje usługi, dane na DRBD zostają).

Na stacji (Arch): `mount -t nfs4 192.168.0.50:/mnt/drbd/dane /mnt/nas` i kopia
`restic -r rest:http://adam:HASŁO@192.168.0.50:8000/adam/ backup ~` (najlepiej z timera
systemd, z hasłem w pliku `RESTIC_PASSWORD_FILE`).

### Symulacja (wykonana 4.10.2026, bez zmian w klastrze)

`pcs-nas.sh --simulate` na node2 zbudował kopię CIB z zasobami NAS. `crm_verify` uznał ją za
poprawną. Symulacja przejścia (`crm_simulate`) pokazała start czterech zasobów na node2,
obok adresu VIP. Symulacja awarii node2 pokazała pełną ścieżkę przełączenia:

```
* Fence (off) node2 'peer is no longer part of the cluster'
* Promote    DRBD_r0:1           ( Unpromoted -> Promoted node1 )
* Move       DRBD_FS             (               node2 -> node1 )
* Move       ClusterVIP          (               node2 -> node1 )
* Start      nas_nfs             (                        node1 )
* Start      nas_export_dane     (                        node1 )
* Start      nas_samba           (                        node1 )
* Start      nas_restic          (                        node1 )
```

### Test do pracy: RTO i RPO dla NFS

Narzędzia są gotowe i przetestowane (`python3 -m unittest discover -s tools/tests`):

```bash
# 1. zapis z fsync co 0,1 s na udziale NFS; dziennik potwierdzeń na dysku stacji
python3 tools/write_probe.py write /mnt/nas/probe.log ~/probe-ack.log
# 2. równolegle: przerwy pingu VIP i gotowość portów usług (wyniki także w Zabbixie)
python3 tools/failover_probe.py --tcp nfs=192.168.0.50:2049,smb=192.168.0.50:445,restic=192.168.0.50:8000
# 3. przełączenie: pcs node standby node2 (kontrolowane), osobno awaria (ogrodzenie node2)
# 4. Ctrl+C w obu, potem weryfikacja
python3 tools/write_probe.py verify /mnt/nas/probe.log ~/probe-ack.log
```

Wynik: RPO — liczba potwierdzonych zapisów, których brak w pliku (oczekiwane 0); RTO —
najdłuższa przerwa między zapisami. Oczekiwane RTO: przeniesienie VIP + start nfsd + okres
łaski (ok. 15 s), przy awarii dodatkowo ogrodzenie (ok. 11 s).

### Monitoring

`provision.py` ma przygotowane sprawdzenia usług NAS na hoście `vip` (TCP 2049, TCP 445,
HTTP 8000) i wyzwalacze z tagiem `service=usluga`, więc wejdą do SLA części „Usługa”.
Są wyłączone (`NAS_ENABLED = False`), bo usług jeszcze nie ma; po wdrożeniu wystarczy
zmienić stałą i uruchomić `provision.py`.

### Ryzyka

- `netplan apply` na węźle z VIP usuwa adres VIP (patrz README, sekcja 4) — po zmianie
  sieci `pcs resource cleanup ClusterVIP`; usługi z grupy `g_nas` przestaną odpowiadać
  do czasu przywrócenia VIP.
- Klienci Samby z otwartymi plikami mogą zobaczyć błąd w chwili przełączenia (zwykłe
  udziały SMB3 nie mają trwałych uchwytów); Windows ponawia połączenie sam.
- Miejsce: 155 GB na wszystko. Kopie restic deduplikują dane, ale warto ustawić alarm
  zajętości `/mnt/drbd` (w szablonie Linux jest wykrywanie systemów plików — działa po
  zamontowaniu na Primary).

## Etap 2 — baza danych i aplikacja (przygotowany: `app/`)

| Usługa | Dla kogo | Zasób Pacemakera | Port na VIP |
|---|---|---|---|
| PostgreSQL 18, dane w `/mnt/drbd/postgresql/18/main` | własne projekty, aplikacje | `systemd:postgresql@18-main` | TCP 5432 |
| Radicale (CalDAV/CardDAV), dane w `/mnt/drbd/radicale` | kalendarze i kontakty domowników | `systemd:radicale` | TCP 5232 |

- Grupa `g_app` (`app_pgsql` → `app_radicale`) działa z adresem VIP, niezależnie od `g_nas`.
- Konfiguracja PostgreSQL w `conf.d/klaster.conf`: `data_directory` na DRBD, `fsync` i
  `synchronous_commit` włączone — potwierdzona transakcja jest na dyskach obu węzłów.
- Konta `postgres` (2300) i `radicale` (2310) mają stałe numery; `install-node.sh` tworzy je
  przed instalacją pakietów, inaczej pakiety nadałyby różne numery na węzłach.
- Hasła użytkowników Radicale (bcrypt) leżą na DRBD.

```bash
cluster/services/app/install-node.sh          # oba węzły
cluster/services/app/init-data.sh adam        # węzeł Primary: initdb na DRBD, hasło Radicale
cluster/services/app/pcs-app.sh --dry-run     # podgląd i symulacja
cluster/services/app/pcs-app.sh
```

Symulacja (4.10.2026, `pcs-app.sh --simulate` na node2, bez zmian w klastrze): konfiguracja
poprawna; start obu zasobów na node2; przy awarii node2 — ogrodzenie, promocja DRBD na node1,
przeniesienie systemu plików i VIP, start `app_pgsql` i `app_radicale` na node1.

**Eksperyment RPO dla bazy** — `tools/db_probe.py` (wymaga `psql` na stacji):

```bash
python3 tools/db_probe.py write  --password-file ~/.pgpass-lab ~/db-ack.log   # Ctrl+C po teście
python3 tools/db_probe.py verify --password-file ~/.pgpass-lab ~/db-ack.log
```

Każda transakcja to osobne połączenie, więc po przełączeniu sonda sama trafia na nowy węzeł.
Przy protokole C i `fencing resource-and-stonith` oczekiwane RPO = 0.

## Usługa OT — symulowana instalacja przemysłowa (przygotowana: `ot/`)

Główna usługa do pracy: N sterowników symulowanych na stacji (`tools/ot_sim.py`, własny klient
MQTT, bufor store-and-forward, numery sekwencyjne) → Mosquitto na VIP z trwałością na DRBD →
kolektor (`ot_collector.py`, zapis partiami, PUBACK po COMMIT) → PostgreSQL 18 (ta sama
konfiguracja co w etapie 2) → wykresy w Zabbixie. Sonda `tools/ot_probe.py` liczy straty
potwierdzonych pomiarów (RPO aplikacji), powtórzenia, RTO i czas opróżniania zaległości.
Grupa `g_ot`: `ot_pgsql` → `ot_mosquitto` → `ot_collector`, z VIP i po nim. Porty na VIP:
TCP 1883 (MQTT) i 5432 (PostgreSQL). Projekt, wdrożenie, macierz eksperymentów i ryzyka:
[`ot/README.md`](ot/README.md). PostgreSQL z etapu 2 wchodzi do `g_ot` (jeden zasób bazy),
Radicale opcjonalnie.

## Etap 3 — DNS dla sieci domowej (opcjonalny)

**Unbound** jako resolver z adresem VIP podawanym przez DHCP routera. DNS to usługa, której
awarię odczuwa cały dom, więc HA ma tu oczywisty sens. Ryzyko: błąd klastra psuje dostęp
do Internetu wszystkim — drugim serwerem DNS w DHCP musi zostać router.

## Czego nie polecam

- **Nextcloud, Home Assistant, Vaultwarden** — brak pakietów Ubuntu; wymagałyby
  kontenerów (`ocf:heartbeat:podman`) i osobnej obsługi aktualizacji.
- **Przeniesienia Zabbixa na klaster** — kusi (stacja administratora nie musiałaby działać
  całą dobę), ale klaster monitorowałby sam siebie: przy jego awarii nikt nie wyśle
  alarmu. Ma sens dopiero z zewnętrznym strażnikiem (np. Raspberry Pi z QDevice).
- **DRBD dual-primary z GFS2/OCFS2** (active/active) — dużo większa złożoność i ryzyko
  split-brain przy niewielkim zysku dla dwóch węzłów.
