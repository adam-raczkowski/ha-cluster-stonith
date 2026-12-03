# Audyt bezpieczeństwa i odporności — 4.10.2026

**Stan wdrożenia (4.10.2026, 10:50–11:05):** wdrożone na obu węzłach — `needrestart-klaster.conf`,
`51unattended-upgrades-klaster`, rozsunięte zegary aktualizacji, zapora (`nftables-klaster.nft`
+ `nftables-klaster.service`), wyłączone Cockpit (node2) i TFTP (node1). Niewdrożone: wyłączenie
logowania SSH hasłem (konto `adam` nie ma klucza — najpierw `ssh-copy-id`), restart node2
z aktualizacją (`rolling-restart --upgrade`, uruchamia administrator).

Zakres: oba węzły, maszyna z Zabbixem, urządzenia w LAN labu. Wyłącznie odczyt: porty
nasłuchujące, zapora, SSH, konta, aktualizacje, synchronizacja czasu, uprawnienia plików
z sekretami, dzienniki z ostatnich dni. Niczego nie zmieniono — pliki w tym katalogu to
gotowe poprawki do wdrożenia po decyzji administratora (składnia sprawdzona na node2
w trybie bez stosowania: `nft -c`, `perl -c`, `apt-config`, `systemd-analyze`).

## Ustalenia

| Ważność | Ustalenie | Zalecenie | Plik |
|---|---|---|---|
| **wysoka** | Automatyczne aktualizacje restartują usługi klastra. 3.10.2026 o 06:22 `unattended-upgrade` zaktualizował `libc6`, a `needrestart` zrestartował na node2 m.in. corosync, pacemaker, pcsd i corosync-qdevice. node2 był wtedy zapasowy, więc usługa się nie przeniosła, ale DRBD na node2 rozłączył się i odłączył dysk (oś czasu z `cluster/timeline.sh`), a po starcie musiał się zsynchronizować. Na węźle aktywnym byłoby to przełączenie usługi o przypadkowej porze. Oba węzły aktualizują się między 6:00 a 7:00 (losowe opóźnienie), więc mogą to robić jednocześnie. | Wyłączyć automatyczny restart usług klastra, pakiety klastra aktualizować ręcznie węzeł po węźle, rozsunąć godziny aktualizacji | `needrestart-klaster.conf`, `51unattended-upgrades-klaster`, `apt-daily-upgrade-node{1,2}.conf` |
| średnia | Brak zapory na węzłach (`ufw` nieaktywny, brak reguł nftables na node1). Z całego LAN dostępne są: pcsd (2224, logowanie hasłem `hacluster`), SSH, agent Zabbix (przyjmuje tylko 10.20.0.2), Cockpit na node2 (9090), TFTP na node1 (69). | Zapora z listą dozwolonych źródeł; włączenie z automatycznym wycofaniem po 3 min | `nftables-klaster.nft` |
| średnia | node2 czeka na restart (`/var/run/reboot-required`: `linux-image-7.0.0-34`, `libc6`). Stąd różne jądra: node1 7.0.0-34, node2 7.0.0-29 (alarm „różne wersje jądra” w Zabbixie). | Kontrolowany restart node2: `cluster/rolling-restart.sh` na node2 (kontrole, standby, reboot), po starcie `cluster/rolling-restart.sh --finish`. To zarazem test przełączenia z węzła aktywnego (sprawa otwarta nr 1). | — |
| niska | SSH przyjmuje hasła (`PasswordAuthentication yes`) dla kont z hasłem (`adam`). Root loguje się tylko kluczem (`prohibit-password`), a klucz panelu ma `restrict,command=…`. | Klucz dla `adam`, potem `PasswordAuthentication no` | — |
| niska | node1: działa serwer TFTP (`tftpd-hpa`, katalog `/srv/tftp` z plikiem `vtyfix.cfg` z 4.08.2026 — pozostałość po konfiguracji przełącznika). | `systemctl disable --now tftpd-hpa`, gdy nie jest potrzebny | — |
| niska | node2: zainstalowane Cockpit (port 9090) oraz libvirt z QEMU bez maszyn wirtualnych. Mostek `virbr0` ma podsieć 192.168.122.0/24 — tę samą co sieć NAT Zabbixa na stacji (od 14.10.2026 nieaktualne: Zabbix jest w LAN labu). | Wyłączyć `cockpit.socket`; jeśli libvirt niepotrzebny — `virsh net-autostart default --disable` albo usunięcie pakietów | — |
| informacja | Na węzłach czekają zwykłe aktualizacje (4.10.2026 03:50: node1 49, node2 75 pakietów, wszystkie z `resolute-updates`). `unattended-upgrades` instaluje tylko wydanie główne i poprawki bezpieczeństwa, więc tych nie zainstaluje sam. | Aktualizować ręcznie, węzeł po węźle: `cluster/rolling-restart.sh --upgrade` (standby, aktualizacja, restart), po starcie `--finish` | — |
| informacja | Token ESP32 płynie HTTP jawnym tekstem (znane ograniczenie, README „Ograniczenia”). QDevice (Raspberry Pi) bez znanych danych logowania — nikt go nie aktualizuje. | Wydzielona sieć zarządzania; reset hasła Pi przez kartę SD i włączenie aktualizacji | — |
| informacja | Replikacja DRBD bez uwierzytelniania (`cram-hmac-alg` nieustawione). Ruch idzie wyłącznie kablem bezpośrednim między węzłami. | Akceptowalne przy fizycznie odizolowanym łączu | — |

## Co jest w porządku

- Corosync szyfrowany (`crypto_cipher aes256`, `crypto_hash sha256`); `authkey` 0400 root.
- Token ESP32 tylko w `/etc/fence_esp32/token` (0600 root); w CIB jest wyłącznie polecenie
  `password_script="cat /etc/fence_esp32/token"`.
- Agent Zabbix przyjmuje połączenia tylko od serwera Zabbix (192.168.0.30; do 14.10.2026
  10.20.0.2), bez zdalnych poleceń
  (`system.run` niedozwolony domyślnie w agent2), parametry `UserParameter` bez znaków
  specjalnych (`UnsafeUserParameters=0`).
- Czas zsynchronizowany przez NTS (serwery Canonical), odchyłka poniżej 1 ms.
- Maszyna z Zabbixem: SELinux Enforcing, firewalld przepuszcza tylko 8080, 10051, SSH
  i Cockpit; pliki z hasłami i tokenami 0600 root; konto `guest` w grupie wyłączonych.

## Wdrożenie poprawek (wykonane 4.10.2026; instrukcja do odtworzenia)

```bash
# oba węzły (root); kolejność nie ma znaczenia, żadna z tych zmian nie restartuje usług
install -m 644 needrestart-klaster.conf /etc/needrestart/conf.d/klaster.conf
install -m 644 51unattended-upgrades-klaster /etc/apt/apt.conf.d/51unattended-upgrades-klaster
install -D -m 644 apt-daily-upgrade-node1.conf /etc/systemd/system/apt-daily-upgrade.timer.d/klaster.conf  # node1
install -D -m 644 apt-daily-upgrade-node2.conf /etc/systemd/system/apt-daily-upgrade.timer.d/klaster.conf  # node2
systemctl daemon-reload && systemctl list-timers apt-daily-upgrade.timer

# zapora — najpierw jeden węzeł, z automatycznym wycofaniem (instrukcja w pliku)
install -m 644 nftables-klaster.nft /etc/nftables-klaster.nft
install -m 644 nftables-klaster.service /etc/systemd/system/nftables-klaster.service
nft -c -f /etc/nftables-klaster.nft
systemd-run --on-active=3min --unit=zapora-wycofaj nft delete table inet klaster
nft -f /etc/nftables-klaster.nft
# kontrola: corosync-cfgtool -s, cat /proc/drbd, crm_mon -1, journalctl -k | grep klaster-odrzucono
systemctl stop zapora-wycofaj.timer
systemctl daemon-reload && systemctl enable --now nftables-klaster.service

# zbędne usługi
systemctl disable --now cockpit.socket      # node2; powrót: systemctl enable --now cockpit.socket
systemctl disable --now tftpd-hpa           # node1; powrót: systemctl enable --now tftpd-hpa
```

Unit `nftables-klaster.service` wczytuje tylko tabelę `inet klaster` (bez `flush ruleset`),
więc nie usuwa reguł libvirt. Zbieracz stanu zgłasza do Zabbixa `fw.active`; alarm „zapora
węzła nie jest wczytana” po 5 minutach bez tabeli.

Przy wdrożeniu (4.10.2026) zapora odrzuciła tylko rozgłoszenia routera TP-Link (UDP 29810,
teraz odrzucane bez logowania) i jeden pakiet DRBD z połączenia nawiązanego przed wczytaniem
reguł; łącza Corosync, DRBD, kworum i VIP działały bez przerwy.
