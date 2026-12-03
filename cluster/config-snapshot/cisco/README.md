# Kopia konfiguracji przełącznika S1 — Cisco Catalyst C1000-24T-4G-L (20.10.2026, 21:15)

Zrzut zrobiony przed oddaniem przełącznika na PWr, przez SSH ze stacji administratora
(`ssh adam@192.168.0.3`; IOS 15.2(7)E6 oferuje tylko `diffie-hellman-group14-sha1` i klucz
`ssh-rsa`, więc klient OpenSSH potrzebuje `KexAlgorithms +diffie-hellman-group14-sha1`,
`HostKeyAlgorithms +ssh-rsa`, `PubkeyAcceptedAlgorithms +ssh-rsa`).

| Plik | Polecenie |
|---|---|
| `running-config.txt` | `show running-config` — bez `enable secret`, bez hasła użytkownika (w oryginale jawne, `password 0`, bo `no service password-encryption`), bez treści certyfikatu self-signed HTTPS |
| `show-version.txt` | `show version` (bez komunikatu eksportowego) |
| `show-spanning-tree.txt` | `show spanning-tree` i `show spanning-tree detail` |
| `show-vlan-interfaces-mac.txt` | `show vlan brief`, `show interfaces status`, `show interfaces trunk` (puste), `show mac address-table` |
| `show-logging.txt` | `show logging` — bufor 4096 B, więc tylko zdarzenia od 19.10.2026 22:28 |

## Mapa portów (z tablicy MAC i netplana węzłów w `../node1`, `../node2`)

| Port | Urządzenie | MAC | Uwagi |
|---|---|---|---|
| Gi1/0/1 | router TP-Link ER605 (jedyny uplink do reszty sieci; do potwierdzenia) | b8fb.b32c.cf3a | 1 Gb/s |
| Gi1/0/3 | node2 `eno1` | 90b1.1c73.7d62 | 1 Gb/s, port RSTP Desg; węzeł odbiera BPDU, sam wysyła tylko przy zmianach (11 odebranych) |
| Gi1/0/4 | node1 `eno1` | 1803.73ba.1617 | jw. (5 odebranych) |
| Gi1/0/5 | Raspberry Pi — QDevice 192.168.0.12 | d83a.dd0f.6f10 | 1 Gb/s |
| Gi1/0/6 | ESP32 + W5500 — STONITH 192.168.0.20 | 6a09.4777.1007 | **100 Mb/s** (koszt RSTP 19) |
| Gi1/0/8 | stacja administratora `enp6s0` (192.168.0.4) i VM Zabbix 192.168.0.30 | 345a.60ee.0ce8, 5254.0014.f280 | most `br0` stacji |
| Gi1/0/25 | — | — | `switchport mode trunk`, SFP nieobecny; pozostałość, bez znaczenia |

## Co wynika ze zrzutu (do rozdziałów 4, 6 i 9 pracy)

- **Przełącznik pracuje niemal na ustawieniach domyślnych.** Własne: nazwa `S1`, adres
  192.168.0.3/24 na VLAN 1, brama, domena `homelab.lan`, użytkownik z uprawnieniem 15,
  SSH na liniach vty, HTTP/HTTPS (GUI), `vtp mode transparent`, `lldp run`. Reszta to domyślne
  IOS 15.2 dla C1000.
- **RSTP:** `spanning-tree mode rapid-pvst` (domyślny tryb), priorytet domyślny 32768 + sys-id 1 =
  32769; przełącznik jest korzeniem tylko dlatego, że węzły mają `rstp-priority 61440` w OVS.
  Wszystkie 6 używanych portów to `Desg FWD`. 48 zmian topologii od startu (4.10.2026),
  ostatnia 21 h 46 min przed zrzutem z Gi1/0/3 (sesja B kampanii OT, 19.10).
- **Na portach nie ma `spanning-tree portfast`, `bpduguard` ani `guard root`** — zalecenie
  z README (sekcja „Sieć klastra”, uwaga 2) nie zostało wdrożone. Dlatego urządzenia końcowe
  (router, Pi, ESP32) po przebudowie drzewa czekały 2 × forward-delay = 30 s (incydent 4.10.2026).
  W pracy: ograniczenie / kierunek rozwoju, nie stan wdrożony.
- **VLAN 100 nie istnieje na przełączniku** — i nie musi: żyje tylko na kablu 2,5 GbE między
  węzłami (`enp1s0.100` jako port mostka OVS). Z punktu widzenia S1 węzły są zwykłymi portami
  dostępowymi w VLAN 1, a ruch przez sąsiada wchodzi na S1 jego portem bez znacznika. Trunków brak.
- **Brak NTP i strefy czasowej.** Znaczniki w dzienniku są podpisane „UTC”, ale zgadzają się z czasem
  lokalnym (próba SSH z 20:56 CEST ma wpis `Oct 20 20:57`) — zegar ustawiono ręcznie na czas lokalny.
  Dziennik czytać jako CEST. Uptime 2 tyg. 2 dni 6 h 15 min = start ok. 4.10.2026 15:00 (po
  drugiej powtórce T7).
- **Dziennik z 19.10 22:28–23:13 to niezależny zapis sesji B kampanii OT** (T4/T8): zdarzenia
  link down/up na Gi1/0/3 (node2) i Gi1/0/4 (node1) — wyjęcie `eno1`, ogrodzenie, powrót węzła
  (dwa krótkie zrywy przy starcie: BIOS i inicjalizacja karty). Do porównania z `przebiegi.csv`
  w `../../perf/wyniki/ot-kampania-20261018/`.
- **SSH:** tylko stare algorytmy (kex sha1, `ssh-rsa`), bez `ip ssh version 2` w konfiguracji
  (domyślne 1.99/2), bez `login block-for`. Materiał do rozdziału o zabezpieczeniach.
- Dane identyfikacyjne (numery seryjne) w `show-version.txt` — w dodatku pracy pominąć.

Przed oddaniem przełącznika (po odpięciu labu): `write erase`, `delete flash:vlan.dat`, `reload`
— konfiguracja z nazwą, hasłem i adresami nie powinna wyjechać z labu.
