# Kopia konfiguracji klastra — 4.10.2026 (00:50, odświeżona 11:10 po wdrożeniu poprawek)

Stan odczytany z węzłów (tylko odczyt) do porównania z dokumentacją i jako dodatek do pracy.
Pliki nie zawierają sekretów: token ESP32 jest w CIB tylko jako polecenie
`password_script="cat /etc/fence_esp32/token"`, a klucz Corosync (`authkey`) nie był kopiowany.

| Plik | Źródło |
|---|---|
| `klaster/cib-configuration.xml` | `pcs cluster cib scope=configuration` (bez sekcji stanu) |
| `klaster/pcs-config.txt` | `pcs config` |
| `klaster/corosync.conf` | `/etc/corosync/corosync.conf` (jednakowy na obu węzłach) |
| `klaster/r0.res`, `klaster/global_common.conf` | `/etc/drbd.d/` (jednakowe na obu węzłach) |
| `nodeN/netplan.txt` | wszystkie pliki `/etc/netplan/*.yaml` |
| `nodeN/ovs-vsctl-show.txt` | `ovs-vsctl show` |
| `nodeN/nftables-klaster.txt` | `nft list table inet klaster` (zapora, od 4.10.2026) |
| `nodeN/zabbix_agent2.txt` | `/etc/zabbix/zabbix_agent2.conf` i `zabbix_agent2.d/` bez komentarzy |
| `nodeN/fakty.txt` | wersje pakietów, właściwości klastra, zasoby, ograniczenia, adresy, stan QDevice |
| `cisco/` | przełącznik S1 (20.10.2026, przed oddaniem na PWr): `running-config`, `show version`, spanning-tree, VLAN/porty/MAC, dziennik; mapa portów i wnioski w `cisco/README.md` |
| `qdevice/` | Raspberry Pi z `corosync-qnetd` (20.10.2026, przed oddaniem na PWr): stan arbitra i klientów, pakiety, system, agent Zabbix; fakty i odtworzenie arbitra w `qdevice/README.md` |

**Zmiany po kopii (4.10.2026, 11:20–11:35):** oba węzły zaktualizowane do jądra 7.0.0-38
(`rolling-restart --upgrade`); na node1 `rstp-priority` usunięte z `01-br0.yaml` i wpisane
bezpośrednio do bazy OVS (`cluster/network/rstp-priority.sh`, incydent w README, sekcja 4) —
node1 11:25, node2 13:10; `enp1s0` z `ignore-carrier: true` (13:13, oba węzły). Pliki
`nodeN/netplan.txt` pokazują stan sprzed tych zmian. Klaster (13:45): `ping_lan dampen=30s`,
`failure-timeout=2min` na `fence_node1/2` — `klaster/` pokazuje stan sprzed tej zmiany.
14.10.2026: serwer Zabbix przeniesiony do LAN labu (192.168.0.30) — na obu węzłach
`Server=192.168.0.30` i reguła `ip saddr 192.168.0.30 tcp dport 10050 accept` (plik
`/etc/nftables-klaster.nft` identyczny z `cluster/security/nftables-klaster.nft`, kopie
poprzednich plików w `/root/przed-migracja-zabbix/`). Pliki `nodeN/zabbix_agent2.txt`
i `nodeN/nftables-klaster.txt` pokazują stan sprzed tej zmiany (`10.20.0.2`).
18.10.2026: `klaster/pcs-config.txt` i `klaster/cib-configuration.xml` odświeżone po poprawce „VIP po
grupie OT” (ograniczenia: `g_ot` z `DRBD_FS`, `DRBD_FS`→`g_ot`, `ClusterVIP` z `g_ot`, `g_ot`→`ClusterVIP`).
Na obu węzłach od 18.10.2026 także `/etc/sysctl.d/60-klaster-vip.conf` (`ip_nonlocal_bind=1`)
i `/etc/systemd/system/mosquitto.service.d/limity.conf` (`LimitNOFILE=65536`).

**15.10.2026:** odświeżone `klaster/pcs-config.txt`, `klaster/cib-configuration.xml` (grupa `g_ot`
usługi OT z kolokacją i kolejnością po `ClusterVIP`; zawierają też `resource-stickiness`, `dampen`
i `failure-timeout` z 4.10) oraz `nodeN/nftables-klaster.txt` (Zabbix 192.168.0.30, VIP 1883/5432).
Pozostałe pliki bez zmian od 4.10.

Różnice między węzłami (poza adresami i MAC): jądro 7.0.0-34 (node1) i 7.0.0-29 (node2);
plik `99-iphone.yaml` tylko na node1; na node2 jest mostek libvirt `virbr0` 192.168.122.1/24
w stanie DOWN.

Uwagi z porównania z dokumentacją (4.10.2026):

- Dokumentacja zgadza się z konfiguracją: parametry STONITH, `ping_lan`, ograniczenia,
  Corosync (dwa łącza, `knet_link_priority: 2`, QDevice ffsplit), DRBD (`resource-and-stonith`),
  OVS (RSTP 61440, `hwaddr`, `rstp-port-admin-edge=false` na VLAN 100), poprawki przez
  `dpkg-divert`.
- (Rozwiązane 4.10.2026: `resource-stickiness=100`.) Brak `resource-stickiness` (domyślnie 0). Zasoby nie wracają dziś same, bo wyniki obu
  węzłów są równe, ale zwyczajowo ustawia się np. 100, by po powrocie węzła nie było
  zbędnego przełączenia. Do decyzji.
- (Nieaktualne od 14.10.2026: Zabbix jest w LAN labu pod 192.168.0.30.)
  `virbr0` na node2 ma tę samą podsieć 192.168.122.0/24 co sieć NAT maszyny z Zabbixem na
  stacji administratora. Dziś nie przeszkadza (mostek DOWN, węzły łączą się z Zabbixem przez
  10.20.0.2), ale gdyby mostek wstał, node2 kierowałby ruch do 192.168.122.0/24 lokalnie.
