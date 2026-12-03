# Kopia stanu QDevice — Raspberry Pi 4 `qdevice` (192.168.0.12), 20.10.2026 ok. 21:20

Zrzut zrobiony przed oddaniem Raspberry Pi na PWr (konto SSH `adam`). Pliki nie zawierają
sekretów: baza NSS z certyfikatami (`/etc/corosync/qnetd/nssdb`) nie była kopiowana.

| Plik | Źródło |
|---|---|
| `qnetd-status.txt` | `corosync-qnetd-tool -s -v` |
| `qnetd-clients.txt` | `corosync-qnetd-tool -l -v` — stan obu węzłów widziany przez arbitra |
| `default-corosync-qnetd.txt` | `/etc/default/corosync-qnetd` (domyślny, bez opcji) |
| `packages.txt` | `dpkg -l corosync-qnetd pcs zabbix-agent2` |
| `os-release.txt`, `uname.txt` | system i jądro |
| `zabbix_agent2.txt` | `/etc/zabbix/zabbix_agent2.conf` bez komentarzy |

## Fakty do pracy

- **Platforma:** Ubuntu 26.04 LTS arm64, jądro `7.0.0-1016-raspi`, hostname `qdevice`.
  Pakiety: `corosync-qnetd 3.0.4-1`, `pcs 0.12.1-2ubuntu3` (pcs jest potrzebny do wymiany
  certyfikatów przy `pcs quorum device add`), `zabbix-agent2 7.0.22`.
- **Arbiter:** nasłuch `*:5403`, TLS wymagany, certyfikat klienta weryfikowany (oba węzły:
  `TLS active: Yes (client certificate verified)`). Konfiguracja demona domyślna — cała logika
  jest po stronie węzłów w `corosync.conf` (`../klaster/corosync.conf`).
- **Algorytm:** `ffsplit` („Fifty-Fifty split”), tie-breaker = węzeł o najniższym ID (node1).
  Heurystyka: `Pass (membership: Pass, regular: Undefined)` — sprawdzana tylko przy zmianie
  składu klastra (tryb `sync`), nie okresowo. W ffsplit heurystyka ma pierwszeństwo przed
  tie-breakerem: partycja, która nie pinguje routera, przegrywa niezależnie od ID.
- **Łączność:** oba węzły łączą się z arbitrem z adresów LAN (192.168.0.10, .11), czyli przez
  przełącznik — kabel 2,5 GbE nie bierze udziału w kworum z QDevice. HB interval 8000 ms,
  Ring ID `1.26b`, lista składu 1, 2, głos `No change (ACK)` dla obu — stan zdrowy w chwili zrzutu.
- **Zabbix:** agent 2 z `Server`/`ServerActive` na 192.168.0.30 (VM Zabbixa w LAN labu),
  hostname `qdevice`.

## Po oddaniu Pi

Zastępczy arbiter 1:1 to dowolna maszyna z Ubuntu 26.04 i tymi samymi pakietami
(`apt install corosync-qnetd pcs`), np. mała VM na stacji administratora pod tym samym
adresem 192.168.0.12. Nowy qnetd ma nową bazę certyfikatów, więc na węzłach:
`pcs quorum device remove`, potem `pcs quorum device add model net host=192.168.0.12
algorithm=ffsplit` (heurystykę i `tie_breaker` odtworzyć z `../klaster/corosync.conf`).
