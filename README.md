# Urządzenie STONITH ESP32 + W5500 dla klastra Pacemaker

Repozytorium pracy inżynierskiej **„Projekt i wdrożenie dwuwęzłowego klastra wysokiej
dostępności”** (Politechnika Wrocławska).

Sprzętowe urządzenie ogradzające (STONITH) dla dwuwęzłowego klastra HA
(Pacemaker/Corosync + QDevice, DRBD 8.4, Ubuntu Server 26.04 LTS). ESP32 przez
przekaźniki zwiera styki przycisków zasilania węzłów (Dell OptiPlex 990 i 9010),
a agent `fence_esp32` udostępnia je Pacemakerowi zgodnie z Fence Agent API.

| Węzeł | Model | Adres | Kanał (`plug`) | Przekaźnik / GPIO |
|---|---|---|---|---|
| node1 | Dell OptiPlex 990 | 192.168.0.10 | 1 | K1 / GPIO25 |
| node2 | Dell OptiPlex 9010 | 192.168.0.11 | 2 | K2 / GPIO26 |
| STONITH | ESP32 DevKit V1 + W5500 | 192.168.0.20 (statyczny) | — | — |

## Spis treści

1. [Struktura repozytorium](#struktura-repozytorium)
2. [Decyzje techniczne](#decyzje-techniczne)
3. [Budowa i wgranie firmware](#budowa-i-wgranie-firmware)
4. [API HTTP](#api-http)
5. [Testy](#testy)
6. [Agent fence_esp32](#agent-fence_esp32)
7. [Konfiguracja klastra](#konfiguracja-klastra)
8. [Procedura pierwszego uruchomienia](#procedura-pierwszego-uruchomienia)
9. [Ograniczenia](#ograniczenia)

## Struktura repozytorium

```
platformio.ini              PlatformIO: env esp32dev (firmware) i native (testy na PC)
include/config.h            wszystkie stałe: piny, sieć, czasy impulsów, bezpiecznik, watchdog
include/secrets.example.h   szablon tokenu (include/secrets.h jest w .gitignore)
lib/stonith_core/           logika bez zależności od Arduino (testowana na PC):
    pulse_channel.*           maszyna stanów impulsów jednego kanału
    relay_fuse.*              bezpiecznik 10 s
    api_util.*                porównanie tokenu w stałym czasie, walidacja node, JSON
src/                        firmware zależny od Arduino:
    main.cpp                  setup/loop, watchdog, wyłączenie radia
    relays.*                  bezpieczny start, zadanie impulsów, bezpiecznik (esp_timer)
    net.*                     W5500 bez INT, adres statyczny, nadzór i odzyskiwanie
    http_api.*                API HTTP, uwierzytelnianie, log żądań
    log.*                     log na Serial ze znacznikiem czasu
    auth_token.h              dołączenie i kontrola tokenu podczas kompilacji
test/                       testy jednostkowe Unity (pio test -e native)
agent/fence_esp32           agent dla Pacemakera (Python 3, tylko biblioteka standardowa)
agent/tests/                testy agenta (unittest)
tools/fake_esp32.py         symulator API firmware
panel/stonith_panel/        panel GUI (PySide6): zasilanie, stan i sterowanie klastrem
panel/tests/                testy panelu (unittest, okno bez ekranu)
panel/packaging/            pakiet Arch Linux panelu: PKGBUILD, uruchamiacz, wpis menu, ikona
tools/stonith_gui.py        uruchomienie panelu prosto z repozytorium, bez instalacji
cluster/cluster-panel       polecenia panelu na węzłach: stan + zamknięta lista akcji pcs
cluster/logind-klaster.conf HandlePowerKey=ignore — impuls ESP32 nie uruchamia łagodnego zamykania
cluster/ipaddr2-altname.patch  poprawka agenta IPaddr2 (resource-agents 4.17, altname)
cluster/crm-fence-peer-pacemaker3.patch  poprawka handlera DRBD dla Pacemakera 3
cluster/network/node{1,2}/  netplan węzłów: kabel 2,5G (00-direct) i most OVS z RSTP (01-br0)
cluster/network/rstp-priority.sh  priorytet RSTP mostka br0 wpisany do bazy OVS poza netplanem (incydent 4.10.2026)
cluster/zabbix/             monitoring: instalacja serwera i agentów, zbieracz stanu, konfiguracja API
cluster/zabbix/modules/statustile/  moduł Zabbixa: widżet „Kafelek stanu”
cluster/zabbix/export/      eksport YAML szablonu, hostów i mapy (tools/zabbix_export.py)
cluster/zabbix/RUNBOOK.md   co robić przy każdym alarmie (generowane z runbook.py)
cluster/zabbix/install-odbc.sh  sterownik psqlODBC na VM Zabbixa (zapytania do historiana usługi OT)
cluster/perf/               testy wydajnościowe bazowe: fio lokalnie i na DRBD (bazowe.sh, podsumuj.py), iperf3 na kablu
cluster/perf/wyniki/        surowe wyniki: perf-20261018 (bazowe), ot-kampania-20261018 (kampania z usługą OT,
                              przebiegi.csv), testy-20261004 (T1–T8), t10-20261020 (T10)
tools/failover_probe.py     pomiar przerw w łączności podczas testów przełączania (-> Zabbix); --tcp: porty usług
tools/ot_sim.py             symulator N sterowników MQTT usługi OT: bufor, numery kolejne, dziennik potwierdzeń
tools/ot_probe.py           bilans serii OT: RPO aplikacji, odrzucone, powtórzenia, RTO zapisu, opóźnienia
tools/ot_przebieg.sh        jeden przebieg kampanii OT: symulator, sonda portów, zdarzenie, powrót usługi, sonda
tools/ot_wykryj_odciecie.sh znacznik zdarzenia przy izolacji węzła (ping milczy co najmniej 3 s)
tools/zabbix_charts.py      wykresy Zabbixa do PNG (chart.php, konto tylko do odczytu)
tools/zabbix_screenshots.py zrzuty ekranu stron dashboardu Zabbix (Playwright)
tools/zabbix_export.py      eksport konfiguracji Zabbixa kontem tylko do odczytu
tools/zabbix_report.py      raport Markdown z okna czasowego (problemy, statystyki, zmiany położenia usługi)
tools/write_probe.py        pomiar RPO/RTO usługi plikowej (zapis z fsync + weryfikacja)
tools/db_probe.py           pomiar RPO/RTO bazy PostgreSQL na klastrze (transakcje + weryfikacja)
tools/tests/                testy narzędzi pomiarowych
cluster/services/           usługi na klastrze: usługa OT (wdrożona) i przygotowane etapy domowe (NAS, PostgreSQL)
cluster/services/ot/        usługa OT: Mosquitto + historian PostgreSQL + kolektor, wdrożenie, poprawka „VIP po grupie OT”
cluster/security/           audyt bezpieczeństwa (4.10.2026) i gotowe poprawki: needrestart, aktualizacje, nftables
cluster/fencing-level2/     projekt drugiego poziomu ogradzania (SBD z watchdogiem, Shelly, Intel AMT)
cluster/config-snapshot/    kopia konfiguracji klastra (CIB, corosync, DRBD, netplan, OVS) do porównań
cluster/timeline.sh         oś czasu zdarzeń klastra z dziennika węzła (fencing, zasoby, Corosync, DRBD, link)
cluster/rolling-restart.sh  kontrolowany restart (opcjonalnie z aktualizacją) węzła: kontrole → standby → reboot → resynchronizacja → unstandby (--auto: standby do restartu, węzeł wraca sam)
docs/plan-testow-przelaczania.md  10 scenariuszy testów awarii (T1–T10) z oczekiwanymi wynikami i wynikami
docs/plan-serii-ot.md       plan kampanii testów przełączania z usługą OT (przebiegi, czasy, sprzątanie historiana)
docs/zrzuty-zabbix/         zrzuty stron dashboardu i mapy z końca testu stabilności; usluga-ot.png (16.10.2026, 10 urządzeń);
                              kampania-ot/ — wykresy z sesji B kampanii (CPU, replikacja, opóźnienie zapisu)
cluster/zabbix/tests/       testy zbieracza cluster-state-dump na prawdziwych wyjściach poleceń
cluster/install-agent.sh    instalacja agenta i tokenu na węzłach
cluster/stonith-setup.sh    konfiguracja STONITH (shadow CIB + atomowy cib-push)
```

## Decyzje techniczne

### Rdzeń, platforma i obsługa W5500 bez przerwania

**Wybór:** rdzeń **arduino-esp32 3.3.12** (ESP-IDF 5.5.5) z platformy PlatformIO
**pioarduino `55.03.312-1`**, wbudowana biblioteka **ETH** (`ETH_PHY_W5500`) i wbudowany
**WebServer**. Nie są potrzebne żadne biblioteki zewnętrzne, więc wersję całego stosu
wyznacza jedna przypięta wersja platformy.

**Uzasadnienie (sprawdzone w źródłach przed pisaniem kodu):**

- Oficjalna platforma `platformio/espressif32` zatrzymała się na rdzeniu 2.x. Rdzeń 3.x
  daje w PlatformIO społeczna platforma pioarduino. Wydanie `55.03.312-1`
  (`Arduino Release v3.3.12 based on ESP-IDF v5.5.5`) było najnowszym stabilnym w chwili
  pisania; wersja `61.04.00-RC1` (rdzeń 4.0) była dopiero kandydatem.
- `libraries/Ethernet/src/ETH.h` w 3.3.12 definiuje `ETH_SPI_SUPPORTS_NO_IRQ 1`. W
  `ETH::beginSPI()` przy `irq < 0` ustawiane jest `mac_config.poll_period_ms`, a sterownik
  ESP-IDF `esp_eth_mac_w5500.c` zamiast przerwania uruchamia okresowy timer odpytujący
  układ (warunek `int_gpio_num >= 0` XOR `poll_period_ms > 0`). Okres ustawia
  `ETH.setPollPeriod()` — u nas 10 ms.
- Transmisję SPI prowadzi Arduino `SPIClass` (oficjalna ścieżka „custom SPI” biblioteki
  ETH, przykład `ETH_W5500_Arduino_SPI`). Dzięki temu nadzór sieci może czytać rejestry
  W5500 — dostęp do magistrali serializuje blokada `SPIClass::beginTransaction()`.
  Zegar SPI: 10 MHz (zachowawczo dla płytki uniwersalnej).
- Reset sprzętowy W5500 wykonuje firmware (GPIO4: LOW 1 ms, potem 50 ms na start).
  Nota katalogowa wymaga ≥ 500 µs, a sterownik IDF podaje tylko 100 µs, dlatego do
  `ETH.begin()` przekazujemy `rst = -1`, a GPIO4 ma jednego właściciela.

### Architektura firmware

| Kontekst | Zadanie |
|---|---|
| `setup()` — pierwsze instrukcje | GPIO25/26: zatrzask wyjścia = 0, potem `OUTPUT`, `LOW` |
| zadanie FreeRTOS `relays` (prio 10, co 5 ms) | maszyny stanów impulsów, zapis pinów, log zmian |
| timer `esp_timer` `relay_fuse` (co 10 ms) | bezpiecznik: odczyt **fizycznego** stanu pinów, wymuszenie LOW |
| pętla Arduino `loop()` (prio 1) | HTTP (`WebServer`), nadzór sieci W5500 |
| task watchdog (8 s) | pilnuje `loop()` i zadania `relays`; przekroczenie → restart ESP32 |

- **Impulsy poza pętlą główną.** `WebServer::handleClient()` może blokować pętlę:
  nagłówki do 2 s (limit z `platformio.ini`), a treść POST do 5 s na fragment
  (stała biblioteki). Gdyby impulsy liczyła pętla, wolny klient wydłużałby impuls.
  Zadanie `relays` ma wyższy priorytet, więc impulsy nie zależą od obsługi HTTP.
  Każda faza trwa co najmniej nominalny czas (dokładność +5 ms), a przekaźnik
  załącza się w chwili przyjęcia żądania.
- **Bezpiecznik niezależny od logiki akcji.** Nie zna akcji ani faz. Co 10 ms czyta
  stan pada (w rdzeniu 3.x `OUTPUT` to tryb wejście+wyjście) i gdy pin jest HIGH
  ≥ 9 980 ms (10 s minus dwa okresy próbkowania), wymusza LOW. Zadanie `relays`
  przerywa wtedy akcję i loguje błąd. Działa także wtedy, gdy zadanie `relays`
  albo pętla stoją.
- **Restart nigdy nie wywołuje impulsu.** Po resecie piny ESP32 są wejściami, a
  pulldowny 10 kΩ trzymają wejścia modułu przekaźników w LOW. Restart w trakcie
  impulsu skraca go (kierunek bezpieczny); agent wykrywa to po spadku `uptime_ms`.
- **Nadzór sieci (co 5 s).**
  - `VERSIONR` musi wynosić `0x04`.
  - Przy aktywnym linku gniazdo 0 musi mieć `Sn_SR = 0x42` (MACRAW). W przeciwnym razie
    W5500 zrestartował się sam (np. zakłócenie zasilania) i nie przyjmuje ramek, choć
    link fizyczny działa.
  - Po 3 kolejnych błędach albo po 60 s bez linku: `ETH.end()`, reset przez GPIO4,
    `ETH.begin()`, ponowne otwarcie gniazda HTTP. Przekaźników to nie dotyczy.
  - Adresy rejestrów wzięto z WIZnet ioLibrary. W `w5500.h` ESP-IDF `Sn_SR` ma błędny
    adres 0x0004, ale IDF go nie używa.
- **Wi-Fi i Bluetooth.** Wi-Fi nie jest nigdy inicjalizowane (brak `WiFi.h`);
  `esp_wifi_stop()/deinit()` i `btStop()` jawnie to potwierdzają. Pamięć BT zwalnia rdzeń
  przy starcie.
- **Uwierzytelnianie.** Token z `include/secrets.h` jest porównywany w czasie zależnym
  tylko od długości oczekiwanego tokenu. Kompilacja przerywa się, jeśli token ma mniej
  niż 32 znaki, zawiera spacje lub znaki spoza ASCII albo pochodzi z szablonu.

### Wersje narzędzi

- PlatformIO Core 6.2.0 (testowane), platforma `native@1.2.1`, Unity 2.6.1.
- Pacemaker 3.0.1 i **pcs 0.12.1** — wersje pakietów w Ubuntu 26.04 („resolute”).
  pcs w wersji 3.0.1 nie istnieje (najnowsza w źródłach to 0.12.3.1). Wszystkie
  polecenia w `cluster/` sprawdzono ze stroną podręcznika pcs 0.12.1. Na węźle
  sprawdź wersję poleceniem `pcs --version`.

## Budowa i wgranie firmware

```bash
# PlatformIO w wirtualnym środowisku użytkownika (jednorazowo)
python3 -m venv ~/.platformio/penv
~/.platformio/penv/bin/pip install platformio==6.2.0
export PATH="$HOME/.platformio/penv/bin:$PATH"
```

### Token

```bash
cp include/secrets.example.h include/secrets.h
openssl rand -hex 32          # wynik wpisz jako STONITH_AUTH_TOKEN w include/secrets.h
chmod 600 include/secrets.h
```

Ten sam token trafia na węzły do `/etc/fence_esp32/token`; robi to
`cluster/install-agent.sh`, który czyta go z `include/secrets.h`. Zmiana tokenu wymaga
ponownego wgrania firmware i ponownej instalacji tokenu na węzłach.

### Kompilacja, wgranie, log

```bash
pio run                       # kompilacja (środowisko esp32dev)
pio run -t upload             # wgranie przez micro-USB — tylko świadomie
pio device monitor            # log, 115200 bd
```

Przykładowy log:

```
[       312 ms] START: urządzenie STONITH, firmware 1.0.0, przyczyna resetu: włączenie zasilania
[       313 ms] RADIO: Wi-Fi i Bluetooth wyłączone
[       313 ms] WATCHDOG: 8000 ms (pętla główna, zadanie przekaźników)
[       314 ms] PRZEKAŹNIKI: zadanie impulsów co 5 ms, bezpiecznik co 10 ms (maks. HIGH 10000 ms)
[       314 ms] SIEĆ: W5500 (SPI 10 MHz, odpytywanie co 10 ms, bez INT), adres 192.168.0.20/24, ...
[      2410 ms] SIEĆ: link aktywny (100 Mb/s, full duplex)
[      2411 ms] SIEĆ: adres IP 192.168.0.20
[     61002 ms] PRZEKAŹNIK K1 (node1) -> HIGH (przycisk wciśnięty) [akcja off, faza press, seq 1]
[     61004 ms] HTTP POST /off?node=1 klient 192.168.0.11 -> 202
[     69005 ms] PRZEKAŹNIK K1 (node1) -> LOW (przycisk zwolniony) [akcja off, faza idle, seq 1]
```

Znacznik czasu to milisekundy od startu urządzenia. Przy zmianie stanu przekaźnika
jest to dokładna chwila zapisu pinu.

## API HTTP

Port 80, odpowiedzi `application/json`. **Każde** żądanie wymaga nagłówka
`X-Auth-Token`. Kolejność kontroli: **401** (brak lub zły token) → **404** (nieznana
ścieżka) → **405** (zła metoda, nagłówek `Allow`) → **400** (`node` inny niż `1`/`2`)
→ **409** (kanał zajęty) → **202**. Przy każdym błędzie przekaźniki pozostają bez zmian.

| Żądanie | Akcja | Czas |
|---|---|---|
| `POST /off?node=N` | wciśnięcie | 8000 ms |
| `POST /on?node=N` | wciśnięcie | 400 ms |
| `POST /reboot?node=N` | wciśnięcie 8000 ms, przerwa 5000 ms, wciśnięcie 400 ms | 13 400 ms |
| `GET /status` | stan urządzenia | — |

```bash
TOKEN=$(sed -n 's/^#define STONITH_AUTH_TOKEN "\(.*\)"$/\1/p' include/secrets.h)
# na węźle: TOKEN=$(sudo cat /etc/fence_esp32/token)
S=http://192.168.0.20

curl -i -H "X-Auth-Token: $TOKEN" $S/status
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/off?node=1"
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/on?node=1"
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/reboot?node=2"

# błędy
curl -i $S/status                                              # 401
curl -i -H "X-Auth-Token: $TOKEN" $S/nic                       # 404
curl -i -H "X-Auth-Token: $TOKEN" "$S/off?node=1"              # 405 (GET zamiast POST)
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/off?node=3"      # 400
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/off?node=1"; \
curl -i -X POST -H "X-Auth-Token: $TOKEN" "$S/on?node=1"       # 202, potem 409
```

Odpowiedź 202:

```json
{"node":1,"action":"off","seq":4,"duration_ms":8000}
```

Odpowiedź 409: `{"error":"busy","node":1,"action":"off"}`. Pozostałe błędy:
`{"error":"unauthorized"|"not_found"|"method_not_allowed"|"bad_node"}`.

`GET /status`:

```json
{"firmware":"1.0.0","uptime_ms":123456,"link":"up","nodes":[
 {"node":1,"relay":true,"busy":true,"action":"off","phase":"press","seq":4,
  "last_action":"off","last_action_ms":120000},
 {"node":2,"relay":false,"busy":false,"action":"none","phase":"idle","seq":0,
  "last_action":"none","last_action_ms":null}]}
```

| Pole | Znaczenie |
|---|---|
| `uptime_ms` | czas od startu urządzenia (64 bity); spadek oznacza restart |
| `link` | `up`/`down` — stan interfejsu W5500 |
| `relay` | fizyczny stan pinu (`true` = przycisk wciśnięty) |
| `busy`, `action`, `phase` | bieżąca akcja; fazy: `idle`, `press`, `pause`, `press2` |
| `seq` | licznik przyjętych akcji kanału od startu urządzenia |
| `last_action`, `last_action_ms` | ostatnia przyjęta akcja i `uptime_ms` jej przyjęcia |

### Panel GUI na stacji administratora — aplikacja `stonith-panel`

Ręczne `on`/`off` dla każdego węzła i stan węzłów na podstawie pinga, z odliczaniem do
następnego pingu. Kod: `panel/stonith_panel/` (Python, PySide6).

**Instalacja (Arch Linux).** Panel jest zwykłym pakietem pacmana, widocznym w menu
programów jako „Panel STONITH”:

```bash
cd panel/packaging
makepkg -si            # buduje, testuje (ok. 1 min) i instaluje; bez testów: --nocheck
makepkg -sif           # ponownie po zmianie kodu
sudo pacman -R stonith-panel                          # odinstalowanie
```

| Co | Gdzie |
|---|---|
| polecenie | `/usr/bin/stonith-panel` |
| kod aplikacji | `/usr/lib/stonith-panel/stonith_panel/` |
| wpis w menu programów | `/usr/share/applications/stonith-panel.desktop` |
| ikona | `/usr/share/icons/hicolor/scalable/apps/stonith-panel.svg` |
| przykładowe ustawienia | `/usr/share/doc/stonith-panel/config.example.ini` |

- Zależności: `python`, `pyside6`, `iputils` (ping), `openssh`.
- Kod leży poza `site-packages` Pythona, więc aktualizacja Pythona w systemie nie
  wymaga przebudowania pakietu.
- Wersję trzymają `__version__` w `panel/stonith_panel/__init__.py` i `pkgver` w
  `PKGBUILD`. Muszą być równe — pilnuje tego `check()`.
- Skrót na pulpicie to kopia wpisu `.desktop` z bitem wykonywalności (Plasma inaczej
  pyta, czy ufać plikowi):
  `install -m 755 /usr/share/applications/stonith-panel.desktop ~/Desktop/`.

**Ustawienia.** Plik `~/.config/stonith-panel/config.ini`, sekcja `[panel]`. Nazwy
ustawień są takie jak opcje wiersza poleceń (`--token-file` → `token_file`).
Zainstalowana aplikacja nie wie, gdzie leży repozytorium, więc trzeba jej wskazać token:

```ini
[panel]
token_file = /ścieżka/do/repozytorium/include/secrets.h
```

- Pierwszeństwo: opcja wiersza poleceń, plik, wartość wbudowana (ESP32 192.168.0.20,
  node1 .10, node2 .11, ping co 5 s, klaster co 10 s, klucz `~/.ssh/stonith_panel`).
- Bez `token_file` panel szuka tokenu w `~/.config/stonith-panel/token`.
- Błąd w pliku ustawień albo brak tokenu panel zgłasza okienkiem i się nie uruchamia.

```bash
stonith-panel                                         # to samo co ikona w menu i na pulpicie
stonith-panel --interval 2 --token-file /ścieżka/token
python3 tools/stonith_gui.py                          # prosto z repozytorium, bez instalacji
```

- Stan węzła to wynik `ping -c 1 -W 1`: odpowiada → **WŁĄCZONY**, brak odpowiedzi →
  **WYŁĄCZONY**, błąd pinga → **NIEZNANY**. Ograniczenia pinga — jak w agencie.
- Co `--interval` panel pyta też `GET /status`. W trakcie impulsu pyta co 0,5 s i pokazuje
  fazę oraz pozostały czas. Widać również impulsy wysłane spoza panelu (np. przez
  Pacemakera).
- Każda akcja wymaga potwierdzenia.
  - `on` jest wysyłane tylko wtedy, gdy węzeł nie odpowiada na ping, bo krótkie
    wciśnięcie działającego węzła mogłoby go wyłączyć.
  - POST bez odpowiedzi nie jest ponawiany.

**Stan klastra.** Co `--cluster-interval` (domyślnie 10 s) panel łączy się przez SSH z
oboma węzłami i pokazuje:

- ocenę ogólną: **SPRAWNY**, **UWAGA** albo **PROBLEM**;
- tabelę węzłów: Pacemaker, kworum Corosync (głosy), QDevice, rolę i dysk DRBD,
  replikację;
- spójność danych DRBD;
- DC, partycję z kworum, `stonith-enabled`, tryb konserwacji, zasoby z rozmieszczeniem;
- listę uwag.

Zmiany uwag trafiają do logu zdarzeń. Każdy węzeł raportuje swój widok, więc przy
podziale klastra widać rozbieżność, np. jeden węzeł bez kworum albo DRBD `StandAlone`.
Węzeł z celowo zatrzymanym klastrem to **UWAGA**, dopóki drugi ma kworum.

**Sterowanie.** Każda akcja wymaga potwierdzenia. W trakcie akcji pozostałe przyciski
klastra są zablokowane, a wynik `pcs` trafia do logu zdarzeń.

| Przycisk | Polecenie | Gdzie |
|---|---|---|
| Włącz / Wyłącz twardo | impuls `on` 0,4 s / `off` 8 s przez ESP32 | ESP32 |
| Zamknij system | `pcs cluster stop`, potem `systemctl poweroff` — bez ogradzania | ten węzeł |
| Standby / Wyjdź ze standby | `pcs node standby\|unstandby N` | ten węzeł (albo drugi) |
| Zatrzymaj / Uruchom klaster | `pcs cluster stop\|start` | ten węzeł |
| Ogrodź | `pcs stonith fence N --off` (test STONITH; trzeba wpisać nazwę węzła) | drugi węzeł |
| Tryb konserwacji | `pcs property set maintenance-mode=true\|false` | węzeł z Pacemakerem |
| Wyczyść błędy zasobów | `pcs resource cleanup` | węzeł z Pacemakerem |

„Wyłącz twardo” na aktywnym członku klastra ostrzega, że Pacemaker dodatkowo go ogrodzi.
Bezpieczna droga to „Zamknij system”.

**Dostęp do węzłów.** Panel łączy się osobnym kluczem z **wymuszonym poleceniem**. Na
węźle uruchamia wyłącznie `cluster/cluster-panel`, bez powłoki i przekierowań
(`restrict`).

- Żądane polecenie jest tylko tekstem porównywanym z zamkniętą listą: `status` plus
  akcje z tabeli. Nazwa węzła musi występować w `crm_node -l`.
- Węzeł nie ogrodzi sam siebie.
- Każda akcja trafia do dziennika (`journalctl -t cluster-panel`).
- Klucz ma więc uprawnienia porównywalne z tokenem ESP32, który już leży na tej stacji.
- **Dlaczego root zamiast sudo:** sudo-rs na węzłach zapisuje w dzienniku każde
  wywołanie.
- **Dlaczego jedno trwałe połączenie:** panel używa `ControlMaster`, dzięki czemu sshd
  nie loguje nowego połączenia co 10 s.

```bash
# stacja administratora
ssh-keygen -t ed25519 -N "" -C "stonith-panel@$(uname -n)" -f ~/.ssh/stonith_panel
# każdy węzeł, jako root (skrypt skopiowany z repozytorium)
install -o root -g root -m 0755 cluster-panel /usr/local/sbin/cluster-panel
echo 'restrict,command="/usr/local/sbin/cluster-panel" <zawartość ~/.ssh/stonith_panel.pub>' \
    >> /root/.ssh/authorized_keys
```

Po zmianie wpisu w `authorized_keys` zamknij trwałe połączenia panelu, bo istniejące
połączenie zachowuje opcje z chwili logowania:

```bash
for a in 192.168.0.10 192.168.0.11; do
    ssh -o ControlPath="$XDG_RUNTIME_DIR/stonith-panel-%C" -O exit root@$a
done
```

Wycofanie dostępu:

1. Na węzłach usuń linię `stonith-panel@…` z `/root/.ssh/authorized_keys` oraz plik
   `/usr/local/sbin/cluster-panel`.
2. Na stacji usuń `~/.ssh/stonith_panel*`.

Bez klucza panel działa dalej, a część „Klaster” pokazuje „BRAK DOSTĘPU”.

## Testy

```bash
pio test -e native                                   # 26 testów logiki firmware (Unity)
python3 -m unittest discover -s agent/tests -v       # 32 testy agenta z symulatorem (1 pominięty bez schematu RNG)
# opcjonalnie walidacja metadanych schematem z fence-agents (lib/metadata.rng):
FENCE_AGENTS_RNG=/ścieżka/metadata.rng python3 -m unittest discover -s agent/tests -v
python3 -m unittest discover -s panel/tests          # 288 testów panelu (ok. 1 min)
python3 -m unittest discover -s cluster/zabbix/tests # 25 testów zbieracza stanu klastra
python3 -m unittest discover -s tools/tests          # 22 testy narzędzi pomiarowych (w tym symulator i sonda OT)
python3 -m unittest discover -s cluster/services/ot/tests  # 14 testów kolektora usługi OT
python3 -m unittest discover -s cluster/perf/tests   # 3 testy podsumowania testów bazowych fio
# te same testy na kopii zainstalowanej z pakietu zamiast na źródłach:
STONITH_PANEL_PATH=/usr/lib/stonith-panel python3 -m unittest discover -s panel/tests
```

- Testy natywne obejmują: czasy impulsów ze specyfikacji, sekwencję reboot, odrzucanie
  akcji na zajętym kanale, niezależność kanałów, przepełnienie `millis()`, minimalny
  czas faz przy spóźnionym tiku, bezpiecznik (próg, przepełnienie, liczenie zadziałań),
  porównanie tokenu, walidację `node` i dokładny format JSON.
- Testy agenta obejmują:
  - `off` z pingiem do 127.0.0.1 (odpowiada → 1) i 192.0.2.1 (nie odpowiada → 0);
  - `401`, `409`, timeout POST przy przyjętej akcji (bez powtórzenia), zgubiony POST
    (jedno ponowienie po sprawdzeniu `seq`);
  - restart urządzenia w trakcie impulsu, urządzenie niedostępne;
  - `status`, `monitor`, `list`, `on`, `reboot`, tryb linii poleceń, alias `port`,
    ignorowanie `nodename`, brak tokenu w wyjściu;
  - XML metadanych i `validate-all`.
- Testy panelu nie łączą się z prawdziwym ESP32 ani z węzłami: urządzenie udaje
  symulator, `ssh` jest podstawiony przez `PATH`, okno działa na platformie Qt
  `offscreen`. Obejmują:
  - `device`: API (202, 409, 401, zły `node`), zgubiony POST bez ponowienia, pomijanie
    proxy ze środowiska, timeout, odczyt tokenu, interpretację wyniku pinga;
  - `cluster`: parsery na prawdziwym wyjściu `cluster-panel status` z obu węzłów
    (`panel/tests/fixtures/`) i jego wariantach awaryjnych — brak kworum, `StandAlone`,
    split-brain, synchronizacja, zatrzymany klaster; ocenę klastra; wywołania `ssh`;
  - `config`, `app`: plik ustawień, pierwszeństwo opcji, błędy zgłaszane okienkiem,
    start programu jako osobnego procesu;
  - `gui`: okno od kliknięcia do skutku — potwierdzenia, blokadę `on` dla węzła
    odpowiadającego na ping, wpisanie nazwy przed ogrodzeniem, jedną akcję klastra
    naraz, log zdarzeń, zgodność czasów impulsów z `include/config.h`;
  - `packaging`: uruchamiacz w układzie katalogów pakietu, wpis `.desktop`, ikonę,
    zgodność wersji kodu i pakietu.
- Testy usługi OT nie potrzebują brokera ani bazy:
  - kolektor (`cluster/services/ot/tests/`): parsowanie wiadomości i konfiguracji, partie
    (limit rozmiaru), potwierdzenie dopiero po zapisie i tylko dla QoS 1, ponawianie zapisu
    przed potwierdzeniem, opróżnianie odebranych wiadomości przy zatrzymaniu (także przy
    niedostępnej bazie — wtedy bez potwierdzenia), powiadomienie `sd_notify` o gotowości;
  - symulator i sonda (`tools/tests/test_ot.py`, 12 testów) z udawanym brokerem MQTT: kodowanie
    pakietów; QoS 1 z buforem dostarcza wszystko, bez bufora traci pomiary z przerwy, QoS 0 traci
    wysłane; zgubiony PUBACK daje powtórzenie; broker niedostępny, potem dostępny; bilans sondy
    (strata, powtórzenia, odrzucone, przerwa zapisu, opróżnianie zaległości).
- Testy podsumowania testów bazowych (`cluster/perf/tests/`): tabela lokalnie/DRBD z wyników
  fio, brak pliku lub sekcji, komunikat przed danymi JSON.
- `pio test` dla `esp32dev` jest wyłączone (`test_ignore = *`), żeby przypadkiem nie
  wgrać testów na płytkę.

## Agent fence_esp32

### Działanie akcji

| Akcja | Działanie | Kod wyjścia |
|---|---|---|
| `off` | **zawsze** impuls → czekanie na koniec impulsu (`/status`: `seq` + `busy`) → `ping -c ping_count -W 1` wszystkich adresów z `ping_target` jednocześnie | 0 „Success: Powered OFF” gdy żaden nie odpowiada; 1 gdy którykolwiek odpowiada lub błąd |
| `on` | ping: węzeł odpowiada → bez impulsu; inaczej impuls → czekanie na ping maks. `power_timeout` | 0 „Already ON” / „Powered ON”; 1 |
| `reboot` | `off` (z weryfikacją) → 5 s → `on` | 0 gdy `off` się udał (Fence Agent API: nieudane `on` nie zmienia wyniku, trafia do logu); 1 |
| `status` | `GET /status` (niedostępne/401 → 1) → ping | 0 „Status: ON”, 2 „Status: OFF”, 1 |
| `monitor` | tylko `GET /status` z tokenem, bez pingowania węzłów | 0 / 1 |
| `list` | kanały z `/status`: `1`, `2` | 0 / 1 |
| `metadata`, `validate-all` | XML wg `lib/metadata.rng` / kontrola parametrów i tokenu | 0 / 1 |

Agent nie korzysta z `fencing.py`. Przy stanie zgodnym z akcją `fencing.py` kończy
„Already OFF” bez impulsu, a zawieszony węzeł (włączony, nieodpowiadający) nie
zostałby wyłączony.

**Brak ponawiania POST w ciemno.** Jeśli POST nie dostanie odpowiedzi, agent czeka
1 s i sprawdza w `/status`, czy `seq` kanału wzrósł, a `last_action` się zgadza:

- tak → akcja przyjęta, agent kontynuuje bez drugiego POST;
- nie → agent ponawia POST jeden raz;
- nie da się ustalić → błąd.

Spadek `uptime_ms` albo `seq` oznacza restart urządzenia w trakcie impulsu. Impuls
jest wtedy niepewny, więc wynik to błąd.

### Parametry

| Parametr | Domyślnie | Opis |
|---|---|---|
| `ip` | — (wymagany) | adres urządzenia |
| `ipport` | 80 | port API |
| `plug` (alias `port`) | — (wymagany) | kanał: `1` albo `2` |
| `password` / `password_script` | — | token / polecenie wypisujące token (ma pierwszeństwo) |
| `ping_target` | — (wymagany) | adres(y) węzła po przecinku |
| `ping_count` | 3 | liczba pingów na adres przy weryfikacji |
| `power_timeout` | 180 s | czas oczekiwania na ping po `on` |
| `http_timeout` | 5 s | timeout pojedynczego żądania HTTP |
| `verbose` | — | kopia logu na stderr |

Nieznane parametry (np. `nodename`, który Pacemaker zawsze przekazuje) są pomijane
z wpisem do logu.

### Ręczne użycie (na węźle)

```bash
# opcje z linii poleceń
sudo fence_esp32 -o status -a 192.168.0.20 -n 2 -S 'cat /etc/fence_esp32/token' \
    --ping-target 192.168.0.11 -v
# opcje ze stdin — tak wywołuje agenta Pacemaker
printf 'action=monitor\nip=192.168.0.20\npassword_script=cat /etc/fence_esp32/token\n' \
    | sudo fence_esp32
```

### Log i pomiar czasu fencingu

Agent loguje do sysloga z tagiem `fence_esp32`. Każdy wpis zawiera czas uniksowy w ms
(`t=`) i czas od startu agenta (`+…ms`). Token nigdy nie jest logowany.

```bash
journalctl -t fence_esp32 -o short-precise
```

```
t=1759420000123 +2ms [off plug=1] START akcji off (urządzenie 192.168.0.20:80)
t=1759420000161 +40ms [off plug=1] PRZYJĘTO: akcja off, seq=5, impuls 8000 ms
t=1759420008420 +8299ms [off plug=1] KONIEC IMPULSU: seq=5
t=1759420011431 +11310ms [off plug=1] PING 192.168.0.10: brak odpowiedzi
t=1759420011432 +11311ms [off plug=1] WYNIK: Success: Powered OFF
```

Szacowany czas `off` to ok. 11–12 s: impuls 8 s, odpytywanie ≤ 0,25 s i ping 3 × 1 s.
To mieści się w `pcmk_off_timeout=45s`.

## Konfiguracja klastra

Skrypty są tylko przygotowane — uruchamiasz je sam, świadomie.

### 1. Instalacja agenta i tokenu — `cluster/install-agent.sh`

Uruchamiany na stacji administratora z dostępem SSH (i `sudo`) do obu węzłów:

```bash
SSH_USER=admin cluster/install-agent.sh            # domyślnie 192.168.0.10 i 192.168.0.11
```

Skrypt wykonuje kolejno:

- instaluje `/usr/sbin/fence_esp32` (root, 0755) i `/etc/fence_esp32/token`
  (root, 0600; katalog 0700). Token jest przesyłany plikiem, nie argumentem polecenia;
- sprawdza `fence_esp32 -o metadata`, `pcs stonith describe fence_esp32` i
  `fence_esp32 -o monitor` — ten ostatni tylko `GET /status`, bez impulsu;
- tylko **raportuje** `HandlePowerKey` (i `HandlePowerKeyLongPress`) z
  `systemd-logind`. Oczekiwane jest `ignore`: krótki impuls `on` trafiający w
  działający lub uruchamiający się węzeł nie może wywołać łagodnego wyłączenia
  systemu. Od 4.10.2026 oba węzły mają `HandlePowerKey=ignore`:
  `cluster/logind-klaster.conf` → `/etc/systemd/logind.conf.d/klaster.conf`, potem
  `systemctl reload systemd-logind` (bez restartu). Wcześniej impuls `off` najpierw
  uruchamiał łagodne zamykanie systemu, a zasilanie znikało po 4 s przytrzymania (T8).

### 2. Zasoby STONITH — `cluster/stonith-setup.sh`

Uruchamiany jako root na jednym węźle:

```bash
sudo cluster/stonith-setup.sh --dry-run      # przygotuj i pokaż zmiany
sudo cluster/stonith-setup.sh                # wypchnij (z potwierdzeniem „tak”)
```

Nazwy węzłów skrypt sprawdza w `crm_node -l`. Inne nazwy niż node1/node2 podaj przez
`NODE1_NAME=… NODE2_NAME=…`. Wszystkie zmiany powstają w kopii CIB (`pcs cluster cib`,
`pcs -f`) i trafiają do klastra jednym `pcs cluster cib-push new.xml
diff-against=original.xml`:

```
pcs -f new.xml stonith create fence_node1 fence_esp32 ip=192.168.0.20 plug=1 \
    ping_target=192.168.0.10,10.10.10.1 password_script="cat /etc/fence_esp32/token" \
    pcmk_host_map="node1:1" pcmk_off_timeout=45s pcmk_reboot_action=off \
    op monitor interval=60s meta failure-timeout=2min --agent-validation
pcs -f new.xml stonith create fence_node2 … plug=2 ping_target=192.168.0.11,10.10.10.2 pcmk_host_map="node2:2" …
pcs -f new.xml constraint location fence_node1 avoids node1=INFINITY
pcs -f new.xml constraint location fence_node2 avoids node2=INFINITY
pcs -f new.xml property set stonith-action=off
pcs -f new.xml property set stonith-enabled=true          # na końcu
```

`failure-timeout=2min`: gdy ESP32 jest chwilowo nieosiągalny, monitor i ponowny start zasobu
ogradzającego zawodzą, a Pacemaker blokuje zasób na stałe. Bez wygasania błędu klaster po
powrocie ESP32 nadal nie mógłby ogradzać — do ręcznego `pcs resource cleanup` (test T7,
4.10.2026). Z `failure-timeout` zasób startuje sam po 2 minutach.

Zachowanie Pacemakera 3.0.1 sprawdzone w źródłach (`lib/fencing/st_actions.c`,
`st_client.c`, `st_rhcs.c`):

- **Argument celu.** Metadane `fence_esp32` zawierają `plug`, więc to `plug` jest
  domyślnym argumentem celu (`stonith__default_host_arg`). Skonfigurowane `plug=N` nie
  jest nadpisywane. `pcmk_host_map` (domyślnie `pcmk_host_check=static-list`) mówi,
  który węzeł dane urządzenie ogradza. `pcmk_host_argument` nie trzeba ustawiać.
- **Akcja reboot.** `pcmk_reboot_action=off` zamienia żądanie `reboot` na `off`; to
  samo wymusza `stonith-action=off`.
- **Przekazywane parametry.** Pacemaker zawsze dodaje `nodename=<węzeł>` i pomija
  parametry `pcmk_*`.
- **Walidacja.** `--agent-validation` uruchamia `validate-all` z celem zastępczym
  `node1`. Dlatego `plug` musi być ustawiony jawnie — inaczej dostałby wartość `node1`.
- **Token** zostaje w pliku na węźle: w CIB jest tylko `password_script`. Skrypt
  sprawdza to przed wypchnięciem.
- **Akcja `on`** może trwać do `power_timeout` (180 s), więcej niż domyślny
  `stonith-timeout` (60 s). Pacemaker przy tej konfiguracji jej nie wywołuje (brak
  unfencingu). Jeśli kiedyś będzie, ustaw `pcmk_on_timeout` ≥ 200 s.

### 3. Poprawka agenta IPaddr2 — `cluster/ipaddr2-altname.patch`

W resource-agents 4.17 (Ubuntu 26.04) obsługa nazw alternatywnych kart (altname) w
`ocf:heartbeat:IPaddr2` ma dwa błędy.

1. **Węzeł bez VIP zgłasza „Not installed”.**
   - Gdy adresu nie ma na żadnej karcie, `find_interface` zwraca spację zamiast pustego
     wyniku.
   - `ip_served` sprawdza wtedy stan DOWN na **wszystkich** interfejsach.
   - Każdy interfejs DOWN daje kod 5 („Not installed”), a Pacemaker po nim zakazuje
     uruchamiania VIP na tym węźle. Takim interfejsem jest np. nieużywany `virbr0` albo
     bezpośredni kabel `enp1s0` do wyłączonego drugiego węzła.
   - VIP nie przechodził więc na węzeł, który przeżył awarię drugiego.
2. **Kontrola stanu karty nie działa.**
   - `ip addr show` dostaje naraz nazwę karty i jej altname (`eno1 enp0s25 …`).
   - `ip` odrzuca takie wywołanie, więc kontrola stanu karty nigdy nie działa.

Poprawka ma dwie linie i jest zainstalowana na obu węzłach przez `dpkg-divert`, więc
aktualizacja pakietu jej nie nadpisze. Oryginał leży obok jako `IPaddr2.distrib`.

```bash
# instalacja (root, na każdym węźle; plik łatki skopiowany z repozytorium)
f=/usr/lib/ocf/resource.d/heartbeat/IPaddr2
cp "$f" /tmp/IPaddr2.new && patch /tmp/IPaddr2.new < ipaddr2-altname.patch
install -m 0755 /tmp/IPaddr2.new "$f.lab-new" && cp -p "$f" "$f.distrib"
dpkg-divert --local --no-rename --divert "$f.distrib" --add "$f"
mv "$f.lab-new" "$f"                        # atomowa podmiana, monitor VIP bez przerwy
pcs resource cleanup ClusterVIP             # raz, na dowolnym węźle
# wycofanie (np. gdy pakiet dostanie poprawkę)
rm "$f" && dpkg-divert --local --rename --remove "$f"
```

Kontrola: `cibadmin -Q --xpath "//node_state[@uname='node2']//lrm_resource[@id='ClusterVIP']"`.
Na węźle bez VIP wynik sprawdzenia ma `rc-code="7"` (nie działa), a nie `5`.

### 4. Sieć klastra — kabel 2,5G i Open vSwitch z RSTP (`cluster/network/`)

```
            Cisco (korzeń RSTP, 32769)
           /                      \
     eno1 1G (Root)          eno1 1G (Root)
   node1 [OVS br0] ===kabel 2,5G=== [OVS br0] node2
              enp1s0 (bez VLAN): 10.10.10.1/30 <-> .2/30, MTU 9000
              enp1s0.100 (VLAN 100): port br0, RSTP blokuje go po stronie node2
```

**Kabel bezpośredni 2,5G** (`enp1s0`, Realtek RTL8125) to osobna sieć 10.10.10.0/30 z
MTU 9000. Przechodzą nim:

- replikacja DRBD `r0` (10.10.10.x:7788);
- łącze 1 Corosync z `knet_link_priority: 2`, czyli aktywne. Łącze 0 przez LAN jest
  zapasowe.

Przy awarii przełącznika węzły dalej się widzą i mają kworum (2 z 3 głosów bez QDevice).
Przy awarii kabla Corosync przechodzi na LAN, a DRBD czeka na kabel (fencing DRBD — sekcja 5).

`enp1s0` ma w netplan `ignore-carrier: true` (od 4.10.2026). Bez tego systemd-networkd zdejmuje
adres 10.10.10.x, gdy kabel traci link (restart sąsiada, wyjęty kabel). DRBD 8.4 przy próbie
połączenia dostaje wtedy `bind before connect failed, err = -99` i przechodzi w `StandAlone` —
replikacja nie wraca sama. Tak było przy obu restartach 4.10.2026: połączenie przywrócił
dopiero agent DRBD przy starcie instancji na wracającym węźle. Zmianę wdrożono na działających
węzłach bez `netplan apply`: nowy plik `/run/systemd/network/10-netplan-enp1s0.network`
(wyrenderowany przez `netplan generate --root-dir` w katalogu próbnym) i `networkctl reload`.

**Mostek `br0` = Open vSwitch z RSTP** (pakiet `openvswitch-switch`):

- Porty: `eno1` (uplink) i `enp1s0.100` (VLAN 100 na kablu 2,5G, zapasowy uplink przez
  sąsiada). Adres węzła jest na `br0`.
- Trójkąt Cisco–node1–node2 to pętla. RSTP utrzymuje `enp1s0.100` na node2 w stanie
  `Alternate/Discarding`, więc na co dzień każdy węzeł używa swojego `eno1`.
- Po awarii `eno1` port VLAN 100 przechodzi w `Forwarding` w ciągu sekund. Węzeł z tym
  samym adresem i VIP działa przez sąsiada, bez ogradzania.
- `rstp-priority 61440`: korzeniem zostaje Cisco (8001 < 61440). Domyślne 32768 dałoby
  węzłowi pierwszeństwo przed przełącznikiem, bo Cisco dodaje do priorytetu numer VLAN 1.
  Priorytet jest wpisany **bezpośrednio do bazy OVS** (`cluster/network/rstp-priority.sh`),
  nie w netplan — patrz uwaga niżej.
- Na portach `enp1s0.100` ustawiono `rstp-port-auto-edge=false`. Port bez BPDU nie może
  wtedy sam uznać się za brzegowy i otworzyć pętli. To ustawienie żyje w bazie OVS, nie
  w netplan.
- `hwaddr` mostka = MAC karty `eno1`. Router ER605 ignoruje gratuitous ARP, więc zmiana
  MAC-a odcięłaby węzeł od routera do czasu wygaśnięcia wpisu ARP.
- Dlaczego OVS, a nie mostek Linuksa: jądro ma tylko stary STP (przełączanie 30–50 s),
  a `mstpd` (RSTP) nie jest dostępny w Ubuntu 26.04.

Kontrola: `ovs-appctl rstp/show br0` (role portów) i `corosync-cfgtool -s` (oba łącza).

**Uwaga:** `netplan apply` na węźle z VIP usuwa adres VIP z `br0`, bo systemd-networkd
kasuje „obce” adresy przy przekonfigurowaniu. Przed zmianą sieci przenieś usługę
(„Standby”) albo po zmianie wykonaj `pcs resource cleanup ClusterVIP`.

**Uwaga 3 — netplan a `network-online` (4.10.2026).** Netplan generuje dla
`systemd-networkd-wait-online` warunek `--any --dns -o routable -i enp1s0`, czyli czeka na DNS
na kablu 2,5G, którego tam nie ma. Start czekał pełne 2 min, a Corosync
(`After=network-online.target`) dołączał do klastra ok. 2 min po starcie węzła. Poprawka:
`cluster/network/wait-online-klaster.conf` →
`/etc/systemd/system/systemd-networkd-wait-online.service.d/20-klaster.conf` — czeka na
`br0:routable` i adres na `enp1s0` (także bez linku), limit 60 s. Netplan bez zmian.

**Uwaga 2 — netplan a priorytet RSTP (incydent 4.10.2026).** Przy każdym starcie
(`netplan-ovs-cleanup.service`) i każdym `netplan apply` netplan usuwa wszystkie ustawienia
OVS, które sam oznaczył (`external-ids: netplan/...`), a potem odtwarza je po kolei:
najpierw `rstp_enable=true`, później `other-config:rstp-priority`. Gdy priorytet był
w netplan, węzeł przez ułamek sekundy miał domyślne 32768, ogłaszał się korzeniem, a Cisco
przebudowywał drzewo. Porty bez RSTP (router, Raspberry Pi z QNetd, ESP32) czekały
2 × forward-delay = 30 s. Przy starcie node2 po aktualizacji cała sieć labu zniknęła na 30 s
(Zabbix: wszystkie hosty za przełącznikiem niedostępne, router dostępny). node1 stracił
QDevice, a sam miał 1 z 3 głosów — stracił kworum i zatrzymał usługę: VIP nie działał 42 s.
Poprawka: priorytet bez znacznika netplana (`rstp-priority.sh`; wartość w bazie OVS przetrwa
restart). Dodatkowo warto na Cisco: `spanning-tree guard root` na portach węzłów
(Gi1/0/3, Gi1/0/4) i `spanning-tree portfast` na portach routera, Pi i ESP32 — wtedy żaden
węzeł nie przejmie korzenia, a urządzenia końcowe nie czekają 30 s.

**Łączność LAN w Pacemakerze:** klon `ping_lan` (`ocf:pacemaker:ping`) pinguje router
(192.168.0.1) i przełącznik (192.168.0.3), atrybut `pingd` ma wartość 0–2000. Reguła
`DRBD_r0-clone rule role=Promoted score-attribute=pingd` to **preferencja**, nie zakaz:

- węzeł, który sam stracił łączność z LAN, oddaje usługę;
- awaria routera widziana przez oba węzły niczego nie przenosi.

`dampen=30s` (od 4.10.2026, wcześniej 5 s): monitory `ping_lan` na węzłach nie działają w tej
samej chwili (co 10 s, przesunięte), więc przy awarii przełącznika jeden węzeł zgłasza spadek
`pingd` kilka sekund przed drugim. Przy 5 s klaster zdążył uznać różnicę (1000 wobec 2000)
i przeniósł usługę na node1, a po 6 s z powrotem (test T7). 30 s pozwala obu węzłom zgłosić
nowy stan, zanim atrybut trafi do CIB. Koszt: przy utracie LAN tylko przez jeden węzeł usługa
przenosi się po ok. 30–40 s.

### 5. Fencing DRBD i poprawka `crm-fence-peer.sh` — `cluster/crm-fence-peer-pacemaker3.patch`

W `r0` ustawiono `fencing resource-and-stonith` oraz handlery
`fence-peer "crm-fence-peer.sh --role=Promoted"` i `after-resync-target "crm-unfence-peer.sh"`.
Po zerwaniu replikacji Primary zakłada w Pacemakerze blokadę „Promoted tylko tutaj”.
Druga strona zdejmuje ją po resynchronizacji.

Skrypt z drbd-utils 9.22 wymaga przy Pacemakerze 3 dwóch zmian:

1. **`--role=Promoted`**: rola `Master` jest odrzucana przez schemat CIB `pacemaker-4.0`.
2. **Łatka:**
   - Pacemaker ≥ 2.1.7 zapisuje w `node_state` atrybuty `in_ccm`/`crmd` jako znacznik
     czasu zamiast `true`/`online`.
   - Bez łatki skrypt nie rozpoznaje osiągalnego partnera i zawsze czeka swój limit 90 s.
     Promocja przy przełączeniu przekraczała wtedy limit Pacemakera (1 min 30 s) i usługa
     stała ok. 100 s.
   - Z łatką blokada powstaje w ok. 0,1 s.
   - Instalacja jak w sekcji 3: `dpkg-divert` i oryginał jako `.distrib`.
     `crm-unfence-peer.sh` jest dowiązaniem do tego samego pliku.

**`resource-and-stonith` zamiast `resource-only`** (od 3.10.2026, zmiana w biegu przez
`drbdadm adjust r0`, kopia poprzedniej wersji: `/etc/drbd.d/r0.res.bak-przed-resource-and-stonith`):

- Po zerwaniu replikacji Primary wstrzymuje zapisy, dopóki handler nie potwierdzi blokady
  partnera. Z łatką trwa to ok. 0,1 s; bez łatki byłoby to 90 s.
- Gdy Primary jest odcięty od klastra i nie może założyć blokady, jego zapisy stoją, aż
  partner go ogrodzi. Żaden potwierdzony zapis nie ginie i po powrocie węzła nie ma
  split-brain. Przy `resource-only` odcięty Primary przyjmowałby zapisy aż do ogrodzenia,
  a te zapisy przepadłyby.
- Koszt: gdy STONITH nie działa (np. ESP32 bez zasilania), usługa na odciętym węźle stoi,
  zamiast działać na danych, które i tak zostałyby odrzucone.

### 6. Monitoring — Zabbix 7.4 (`cluster/zabbix/`)

Serwer Zabbix 7.4 działa na maszynie wirtualnej `OL-10.2` (Oracle Linux 10) na stacji
administratora, zmostkowanej do LAN labu (adres 192.168.0.30, sieć opisana niżej). Maszyna
startuje razem ze stacją: `virsh autostart OL-10.2` i włączona usługa `libvirtd.service`
(sam socket nie uruchamia maszyn przy starcie).

- Interfejs WWW: `http://192.168.0.30:8080/`, konto `Admin`. Hasło jest w
  `/root/zabbix-admin-password` na VM.
- Baza danych: PostgreSQL 16, hasło w `/root/zabbix-db-password`.
- SELinux zostaje w trybie Enforcing.
- Instalacja serwera: `install-zabbix.sh` (idempotentna).
- Konfiguracja przez API — skrypty uruchamiane na VM jako root, wszystkie idempotentne:
  - `zbxapi.py` — wspólny klient JSON-RPC. Loguje się tokenem API „lab-stonith-skrypty”
    z `/root/zabbix-api-token` (tworzy go przy pierwszym uruchomieniu), więc skrypty nie
    potrzebują hasła Admina;
  - `provision.py` — grupy, szablon, hosty, pozycje, mapy wartości, wyzwalacze, widok zbiorczy;
  - `services.py` — drzewo usług i SLA;
  - `dashboards.py` — mapa sieci (tworzona od nowa) i dashboard (aktualizowany w miejscu, adres stały);
  - `notifications.py` — powiadomienia e-mail i przypomnienia;
  - `maintenance.py --minutes N` / `--end` — okno serwisowe na czas prac i testów
    (dane zbierane, e-maile wstrzymane);
  - `viewer.py` — konto tylko do odczytu `podglad` (zrzuty ekranu, eksport, osobny ekran);
  - `check.py` — szybki przegląd: kluczowe wartości, aktywne problemy, pozycje nieobsługiwane,
    wyzwalacze bez instrukcji postępowania;
  - `runbook.py` — instrukcje postępowania przy alarmach: trafiają do opisu wyzwalaczy
    i do e-maili („Co zrobić”); `python3 runbook.py > RUNBOOK.md` tworzy dokument, a `--latex`
    tabelę dodatku dokumentacji (wklejaną między znaczniki `% --- runbook`).
- Kolejność przy odtwarzaniu: `install-odbc.sh` (z `/root/ot-historian-password`), `provision.py`, `services.py`, moduł kafelka (niżej),
  `dashboards.py`, `notifications.py`, `viewer.py`.
- Strefa czasowa interfejsu: Europe/Warsaw (ustawia `provision.py`).

**Sieć (od 14.10.2026):** stacja administratora jest podłączona kablem do S1, port `Gi1/0/8`.
Karta `enp6s0` jest portem mostka `br0` (NetworkManager, STP wyłączone, MAC karty). Stacja
ma na `br0` adres `192.168.0.4/24` bez bramy i DNS — Internet idzie przez Wi-Fi (192.168.1.100,
rezerwacja DHCP na routerze domowym). VM jest podpięta do `br0` i dostaje `192.168.0.30`
z rezerwacji DHCP na ER605 (MAC `52:54:00:14:f2:80`); bramą i DNS jest ER605, przez niego
wychodzą też e-maile. Nazwa hosta VM: `zabbix.homelab.lan` (statyczna, `hostnamectl`). Agenty mają `Server=192.168.0.30` i obsługują tylko sprawdzenia pasywne.
Panel jest dostępny pod tym samym adresem z każdego miejsca, które widzi LAN labu, także
z zewnątrz przez WireGuard (VPS → ER605). Klienci VPN mają adresy spoza LAN (np. Mac 10.10.0.10),
więc stacja ma routing według źródła (profil `br0`): reguła `from 192.168.0.4 lookup 100`,
w tablicy 100 `192.168.0.0/24 dev br0` i `default via 192.168.0.1` — odpowiedzi z adresu w labie
wracają przez ER605, a zwykły ruch stacji dalej idzie przez Wi-Fi. Tą drogą działa też RDP
do stacji (KRdp, `192.168.0.4:3389`). Tunel `wg-lab` (10.20.0.2) jest na stacji wyłączony
(`connection.autoconnect no`) i zostaje jako zapasowy dostęp.

**Węzły:** `install-agent-node.sh` instaluje `zabbix-agent2` i zbieracz `cluster-state-dump`.

- Zbieracz to usługa `cluster-state` z pętlą co 15 s, uruchomiona jako root. Zapisuje
  `/run/cluster-state/metrics`, a agent czyta go kluczem `cluster.metric[<klucz>]`, bez sudo.
  sudo-rs logowałoby każde wywołanie, a timer co 15 s — dwa wpisy systemd.
- Szablon „STONITH cluster node” ma 49 pozycji z tagiem `component`:
  - DRBD: stan, role, dyski, dane niezsynchronizowane, przepływność replikacji i dysku
    (liczniki `ns/nr/dw/dr` z `/proc/drbd` przeliczane na B/s);
  - kworum (głosy), QDevice, łącza Corosync osobno: `link0` (LAN) i `link1` (kabel 2,5G),
    ich opóźnienie i liczba zerwań od startu (statystyki knet z `corosync-cmapctl -m stats`);
  - Pacemaker: DC, położenie VIP i instancji Promoted, nieudane akcje, `stonith-enabled`,
    tryb konserwacji, węzły online, `pingd`; zasoby ogradzające uruchomione, zasoby
    zablokowane, w awarii i niezarządzane;
  - historia STONITH (`stonith_admin --history '*' --verbose` — bez `--verbose` jedno zdarzenie na
    węzeł): liczba **udanych** ogrodzeń (nieudane próby, np. bez ESP32, się nie liczą) i opis
    ostatniego zdarzenia;
  - role i stany portów RSTP;
  - postęp i szacowany koniec resynchronizacji DRBD;
  - system plików na DRBD: czy zamontowany na tym węźle, zajętość, wolne miejsce;
  - wersja jądra (`/proc/sys/kernel/osrelease`) i modułu DRBD (`/proc/drbd`).
- Liczby 0/1 mają mapy wartości („Spójna/NIESPÓJNA”, „Jest/BRAK”, „Własny (eno1)/PRZEZ SĄSIADA”).
- Pozycje tekstowe stanu (rola DRBD, DC, położenie VIP, porty RSTP, ostatnie ogrodzenie)
  zapisują tylko zmiany i raz na godzinę. Ich historia jest więc dziennikiem zmian.
- 22 wyzwalacze, m.in.:
  - DRBD StandAlone (możliwy split-brain), brak kworum;
  - zerwane łącze Corosync (osobno LAN i kabel 2,5G);
  - wyłączony STONITH, **nie wszystkie zasoby ogradzające działają** (węzła nie da się
    ogrodzić), **ogrodzono węzeł** (wzrost liczby udanych ogrodzeń w ciągu 10 min — `last() >
    min(10m)`, więc spadek po `stonith_admin --history <węzeł> --cleanup` nie podnosi alarmu;
    opis zdarzenia w danych operacyjnych);
  - zasoby zablokowane lub w awarii; niezarządzane poza trybem konserwacji;
  - chwilowe zerwanie łącza Corosync krótsze niż okres zbieracza (wzrost licznika knet);
  - **awaria uplinku: ruch przez sąsiada (VLAN 100)**;
  - przestarzałe dane zbieracza;
  - system plików DRBD zajęty w ponad 80% (ostrzeżenie) i 90% (wysoki).
- Na węzłach makro `{$NET.IF.IFNAME.NOT_MATCHES}` pomija w wykrywaniu interfejsy
  `ovs-system` i `virbrN`. `br0` zostaje (ruch), choć jego prędkość jest nieobsługiwana.

**Widok zbiorczy — host `klaster`** (17 pozycji obliczanych z danych obu węzłów):

- Węzeł bez migawki z ostatnich 90 s (np. ogrodzony) jest pomijany. Kafelki przeglądu
  pokazują więc prawdę także wtedy, gdy jeden węzeł nie działa.
- Położenie VIP, instancji Promoted i DC: 0 brak, 1 node1, 2 node2, 3 węzły widzą co innego.
- Najlepsza wartość spośród węzłów: replikacja, kworum, QDevice, łącza Corosync, węzły online,
  STONITH, zasoby ogradzające uruchomione, ruch przez sąsiada, nieudane akcje, zajętość i wolne miejsce systemu plików DRBD
  (z węzła, na którym jest zamontowany); najmniejszy postęp synchronizacji; liczba węzłów
  raportujących; ping VIP.
- Wyzwalacze: usługa bez VIP na żadnym węźle (katastrofa), brak instancji Promoted, brak
  danych z obu węzłów, rozbieżny widok DC lub VIP przez minutę (wysoki).
- Na node1: różne wersje jądra na węzłach (informacja) i różne wersje modułu DRBD (średni).

**Pozostałe hosty:**

- Ping ICMP (szablon „ICMP Ping”): VIP, ESP32, QDevice, przełącznik, router.
- ESP32 dodatkowo: `GET /status` przez HTTP z tokenem w ukrytym makrze `{$ESP32.TOKEN}`.
  Pozycje: link, czas pracy (restart urządzenia), stan przekaźników, liczniki impulsów.
- Wyzwalacze ESP32 obejmują m.in. „przekaźnik wciśnięty > 1 min” i „wykonano impuls”.
- QDevice dodatkowo: dostępność portu QNetd 5403 (sprawdzenie TCP z serwera).
- VIP dodatkowo: przygotowane sprawdzenia usług NAS (TCP 2049, TCP 445, HTTP 8000) z wyzwalaczami
  `service=usluga` — wyłączone do wdrożenia usług (`NAS_ENABLED` w `provision.py`).
- VIP, usługa OT (`cluster/services/ot/`, od 15.10.2026): porty 1883 i 5432 (tag `service=ot`, wchodzą
  do SLA) oraz pozycje „Database monitor” — zapytania ODBC z serwera na VIP rolą `historian`
  (widoki `ot_tempo`, `ot_ostatnie`, rozmiar tabeli): pomiarów na minutę, urządzeń, opóźnienie zapisu,
  temperatura/ciśnienie/przepływ trzech urządzeń. Sterownik: `install-odbc.sh`; hasło
  w `/root/ot-historian-password` na VM → ukryte makro. Alarmy „brak nowych pomiarów od 2 minut”
  i „opóźnienie zapisu powyżej 30 s” (`component=ot`, bez wpływu na SLA). Uzasadnienie wyboru
  zapytań z serwera zamiast wtyczki agenta 2: `cluster/services/ot/README.md`, sekcja „Monitoring”.

**Pomiar przełączeń — `tools/failover_probe.py`** (na stacji administratora):

- pinguje VIP, node1 i node2 co 0,2 s, a opcjonalnie (`--tcp nazwa=adres:port`) sprawdza
  gotowość portów usług — przerwa usługi obejmuje też jej start po przeniesieniu VIP
  (pozycje w Zabbixie dla nazw `nfs`, `smb`, `restic`, `mqtt`, `pgsql`);
- przerwę dłuższą niż 0,5 s wysyła do pozycji trapper hosta `failover-probe`
  (`failover.gap[cel]` w sekundach, `failover.lost[cel]`, `failover.event`) protokołem
  zabbix_sender.

Zabbix odpytuje najczęściej co 1 s i zwraca zbiorcze wyniki, więc do mierzenia przerw
poniżej sekundy służy skrypt, a Zabbix przechowuje i pokazuje wyniki.

**Usługi i SLA — `services.py`:**

- Usługa „Klaster STONITH” ma 6 części wybierających problemy po tagach: VIP i usługa OT
  (`service=usluga`, `service=ot`), replikacja DRBD, Pacemaker, kworum (Corosync i QDevice), ogradzanie
  (STONITH i ESP32), sieć (RSTP, router, przełącznik).
- Część jest niedostępna przy dowolnym swoim problemie. Cały klaster — dopiero przy problemie
  wysokim lub katastrofie; ostrzeżenia (np. ruch przez sąsiada) nie psują dostępności.
- SLA „Klaster STONITH”: dostępność dzienna, cel 99,9%, od 4.10.2026.

**Mapa i dashboard — `dashboards.py`:**

- Mapa „Lab STONITH — sieć” w układzie warstwowym: dostęp (stacja, router, VIP), przełącznik
  z QDevice, ESP32, węzły z kablem 2,5G. Łącza nie przecinają się. Zmieniają kolor według
  wyzwalaczy: uplinki, kabel 2,5G, QNetd, VIP, ESP32 oraz przekaźniki K1/K2.
- Dashboard „Klaster STONITH” (publiczny) ma 7 stron:

  | Strona | Zawartość |
  |---|---|
  | Przegląd | 8 kafelków stanu z widoku zbiorczego (gdzie działa usługa, ping VIP, replikacja, kworum, QDevice, łącza Corosync, węzły online, STONITH), problemy według ważności, aktywne problemy, mapa, siatka stanu każdego węzła, czasy ICMP, położenie usługi w czasie, SLA |
  | Klaster | DC, Promoted, nieudane akcje, węzły raportujące, uplink, ogrodzenia, zajętość `/mnt/drbd`, postęp synchronizacji DRBD; tabela szczegółów węzłów (DRBD, QDevice, `pingd`, port korzenia, CPU z wykresikiem); replikacja i dane niezsynchronizowane DRBD, opóźnienie łączy Corosync (LAN i kabel 2,5G), głosy, `pingd`; dziennik zmian położenia usługi i DC; problemy klastra |
  | Usługa OT | porty MQTT i PostgreSQL na VIP, pomiarów na minutę, urządzeń, opóźnienie zapisu, rozmiar historiana; wykresy napływu i zaległości (czas opróżniania po przełączeniu), temperatura/ciśnienie/przepływ trzech urządzeń, porty w czasie; problemy usługi OT, przerwy portów z `failover_probe.py --tcp` |
  | Sieć | mapa, kafelki RSTP każdego węzła (port korzenia, rola VLAN 100, uplink, ping), ruch eno1 / enp1s0 / enp1s0.100, czasy i straty ICMP, port QNetd |
  | Węzły | wersje jądra i DRBD, czas pracy, procesory, RAM, agent; tabela zasobów z wykresikami; CPU, pamięć, obciążenie, dysk, zapis DRBD, ruch |
  | STONITH | `stonith-enabled`, zasoby ogradzające uruchomione, link, czas pracy i firmware ESP32, stan przekaźników K1/K2, liczniki impulsów, ogrodzenia; wykresy impulsów i ICMP; problemy i historia ogradzania |
  | Dostępność | raport SLA za 7 dni, ostatnie przerwy z `failover_probe.py`, wykres przerw z 30 dni, dziennik pomiarów, najczęstsze problemy |

**Moduł „Kafelek stanu” — `modules/statustile/`.** Wbudowany widżet „Item value” pokazuje
wartość zmapowaną jako „Spójna (1)” i nie da się tego wyłączyć. Moduł pokazuje samo słowo,
koloruje tło według progów (liczby) albo wzorców (tekst), dopasowuje czcionkę do kafelka
i oznacza paskami dane starsze niż cztery interwały pozycji (z uwzględnieniem kroku
„odrzuć niezmienione z pulsem”). Instalacja na VM:

```bash
cp -r modules/statustile /usr/share/zabbix/ui/modules/ && restorecon -R /usr/share/zabbix/ui/modules
# włączenie: Administracja → Ogólne → Moduły → Skanuj katalog, albo przez API:
#   module.create {"id": "lab_status_tile", "relative_path": "modules/statustile", "status": 1}
```

**Narzędzia na stacji administratora** (konto `podglad`; hasło w `~/.config/lab-stonith/zabbix-viewer-password`
(0600) — kopia `/root/zabbix-viewer-password` z VM, podawana jako `--password-file`):

- `tools/zabbix_screenshots.py` — zrzuty PNG wszystkich stron dashboardu (Playwright
  z Chromium bez ekranu); do sprawdzania wyglądu i ilustracji w pracy.
- `tools/zabbix_export.py` — eksport szablonu, hostów i mapy do `cluster/zabbix/export/`
  (YAML, bez wartości ukrytych makr).
- `tools/zabbix_charts.py --from "RRRR-MM-DD GG:MM" --to … --out katalog` — wykresy PNG z historii
  (`chart.php` serwera, bez przeglądarki) dla zadanego okna: CPU i iowait węzłów, replikacja DRBD,
  kabel 2,5 GbE, opóźnienie zapisu usługi OT; przykład: `docs/zrzuty-zabbix/kampania-ot/`.
- `tools/zabbix_report.py --from "RRRR-MM-DD GG:MM" [--to …]` — raport Markdown z okna
  czasowego: problemy z czasem trwania, statystyki opóźnień i strat ICMP, łączy, kworum,
  replikacji i CPU, zmiany położenia usługi i DC, przerwy zmierzone przez sondę.
- Dashboard na osobnym ekranie (bez menu): adres dashboardu z `&kiosk=1`, konto `podglad`.

**Powiadomienia e-mail — `notifications.py`:**

- Wbudowane medium „Gmail” wysyła przez `smtp.gmail.com:587` (STARTTLS, z weryfikacją
  certyfikatu). Loguje się hasłem aplikacji Google konta `admin@example.com`
  (Konto Google → Bezpieczeństwo → weryfikacja dwuetapowa → Hasła do aplikacji).
- Hasło leży w `/root/gmail-app-password` (0600) i w bazie Zabbixa. Bez tego pliku medium
  zostaje wyłączone.
- Użytkownik Admin dostaje e-mail dla ważności od „ostrzeżenie” wzwyż. Informacje, np. każdy
  impuls wysłany z panelu, są pomijane.
- Akcja „Lab STONITH: powiadomienia e-mail” obejmuje grupę Lab STONITH i wysyła wiadomość
  o problemie (z instrukcją „Co zrobić”), o jego rozwiązaniu i o potwierdzeniu w interfejsie.
- Akcja „Lab STONITH: przypomnienia (wysoki i katastrofa)” co godzinę przypomina
  o niepotwierdzonym problemie wysokim lub katastrofie; potwierdzenie w interfejsie ją zatrzymuje.
- W oknie serwisowym (`maintenance.py`) obie akcje są wstrzymane.

```bash
python3 /root/notifications.py --password   # pyta o hasło aplikacji (niewidoczne), potem konfiguruje
python3 /root/notifications.py --test       # problem testowy: e-mail o problemie i o rozwiązaniu
```

Test wywołuje problem „Test powiadomień e-mail” wartością 1 w pozycji trapper `notify.test`
hosta `failover-probe`. Potem czeka na wysłanie wiadomości i rozwiązuje problem wartością 0.

### 7. Zabezpieczenia węzłów — `cluster/security/` (wdrożone 4.10.2026)

- Zapora nftables (`nftables-klaster.service`, tabela `inet klaster`): przepuszcza tylko ruch
  klastra między węzłami (Corosync 5405/5406, DRBD 7788 po kablu, pcsd 2224), SSH z LAN,
  tunelu i od drugiego węzła, agenta Zabbix od 192.168.0.30 i ICMP. Monitorowana w Zabbixie.
- `needrestart` nie restartuje usług klastra; pakiety klastra nie aktualizują się same;
  aktualizacje automatyczne rozsunięte (node1 03:30, node2 05:30).
- Kontrolowany restart / aktualizacja węzła: `rolling-restart` (zainstalowany w
  `/usr/local/sbin`): `--check`, bez opcji (restart), `--upgrade` (aktualizacja + restart),
  po starcie `--finish`. Z `--auto` standby jest atrybutem „do restartu” — węzeł wraca do
  klastra sam, a `--finish` tylko sprawdza stan.
- Klaster: `resource-stickiness=100`, `ping_target` przez obie sieci, heurystyka QDevice
  (ping routera).
- Raport audytu i instrukcja odtworzenia: `cluster/security/README.md`.

### 8. Usługi na klastrze — `cluster/services/`

#### Usługa OT — symulowana instalacja przemysłowa (wdrożona 15.10.2026)

Główna usługa klastra (decyzja autora z 15.10.2026): scenariusz IT/OT z praktyki zawodowej.
Sterowniki, symulowane na stacji, wysyłają pomiary z numerami kolejnymi do brokera MQTT na
adresie VIP; kolektor zapisuje je w PostgreSQL na DRBD (historian), a Zabbix rysuje wykresy.
Usługa świadomie łamie kryterium „realny użytek w domu” z [`cluster/services/README.md`](cluster/services/README.md):
w zamian daje mierzalny przypadek przemysłowy — każda strata i każde powtórzenie pomiaru są
widoczne w bilansie. Tylko pakiety Ubuntu: PostgreSQL 18.6, Mosquitto 2.0.22, paho-mqtt 2.1.0,
psycopg2 2.9.11. Pełny opis, decyzje i ryzyka: [`cluster/services/ot/README.md`](cluster/services/ot/README.md).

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
| `tools/ot_sim.py` | stacja | N sterowników `plc0001…`: pomiar co 1 s, QoS 0/1, bufor store-and-forward, numer kolejny; dziennik potwierdzeń |
| Mosquitto 2.0 | zasób `ot_mosquitto` | broker na VIP (1883, z hasłem) i na `localhost` (bez hasła, dla kolektora); sesje i kolejki w `/mnt/drbd/mosquitto` |
| kolektor `ot_collector.py` | zasób `ot_collector` | subskrypcja `zaklad/+/pomiar`, zapis partiami (do 500 wiadomości lub 100 ms), PUBACK dopiero po COMMIT |
| PostgreSQL 18 | zasób `ot_pgsql` | baza `historian` w `/mnt/drbd/postgresql`: tabela `pomiary`, widoki `ot_tempo`, `ot_ostatnie`, `ot_serie` |
| `tools/ot_probe.py` | stacja | bilans serii po numerach kolejnych: RPO aplikacji, odrzucone, powtórzenia, RTO zapisu, opóźnienie |

Najważniejsze decyzje: kolektor potwierdza po COMMIT (z `synchronous_commit` i DRBD w protokole C
potwierdzona wiadomość jest na dyskach obu węzłów), partiami, bo osobny COMMIT na wiadomość
(1000/s przy 1000 urządzeń) nie zmieściłby się w czasie fsync przez DRBD; tabela bez
unikalności `(urzadzenie, seq)`, żeby powtórzenia dało się zmierzyć; trwałość brokera na DRBD
z sesją trwałą kolektora; stałe UID/GID (`postgres` 2300, `mosquitto` 2320, `historian` 2330),
bo pliki na DRBD należą do numerów.

**Kolejność zasobów i poprawka „VIP po grupie OT” (18.10.2026).**

```
od 18.10.2026:  promote DRBD_r0-clone → DRBD_FS → g_ot (ot_pgsql → ot_mosquitto → ot_collector) → ClusterVIP
do 18.10.2026:  promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_ot
zatrzymanie:    ClusterVIP ✕ → kolektor zapisuje i potwierdza odebrane (do 5 s) → broker → baza → DRBD
```

Pierwszy przebieg kampanii z przełączeniem kontrolowanym (A3-1, T1) stracił 369 potwierdzonych
pomiarów: VIP startował przed usługą, więc urządzenia łączyły się z brokerem na nowym węźle,
zanim kolektor wznowił sesję, a broker nie dostarcza wiadomości do przywróconej sesji, dopóki
kolektor się nie połączy (311 pomiarów z 0,54 s); zginęło też 49 ze 108 pomiarów z kolejki
starego brokera i 9 tuż po wznowieniu sesji (razem 369). Poprawka zamyka okno, w którym urządzenia mają brokera bez kolektora:

| Element | Plik | Zmiana |
|---|---|---|
| kolejność i kolokacja | `pcs-vip-po-ot.sh` | usuwa 4 ograniczenia (VIP z `DRBD_FS`, `DRBD_FS` → VIP, `g_ot` z VIP, VIP → `g_ot`), dodaje 4 (`g_ot` z `DRBD_FS`, `DRBD_FS` → `g_ot`, VIP z `g_ot`, `g_ot` → VIP) |
| nasłuch na VIP przed VIP | `sysctl-vip.conf` → `/etc/sysctl.d/60-klaster-vip.conf` | `net.ipv4.ip_nonlocal_bind = 1`: broker i PostgreSQL wiążą gniazda z 192.168.0.50, zanim adres jest na węźle |
| gotowość kolektora | `ot-collector.service`, `ot_collector.py` | `Type=notify`: `READY=1` dopiero po SUBACK; przy zatrzymaniu najpierw zapis i potwierdzenie odebranych |

Wdrożona 18.10.2026 o 15:36–15:38 bez żadnej akcji na zasobach. Powtórka A3 (T1 × 3): RPO 0,
bez powtórzeń, przerwa usługi 7,0–7,2 s. Ping VIP mierzy teraz dostępność usługi (przerwa
ok. 7 s zamiast ok. 1 s). Kolejne usługi przy VIP też ustawiać **przed** adresem.

**Okno ryzyka.** Broker potwierdza urządzeniu (PUBACK) po odebraniu pomiaru, a nie po zapisie
w historianie. Przy awarii węzła (T4, T8) giną pomiary między PUBACK a COMMIT — RPO aplikacji
rzędu jednej partii kolektora, choć RPO bloków DRBD = 0. Przy przełączeniu kontrolowanym okno
się zamyka (broker zapisuje stan przy zatrzymaniu, kolektor kończy partię). QoS 0 traci wszystko,
co urządzenie wysłało w czasie przerwy; QoS 1 bez bufora — pomiary z czasu przerwy; z buforem
dosyła je po wznowieniu (z powtórzeniami tych, których PUBACK nie dotarł).

**Kolokacja z VIP (decyzja 18.10.2026).** Nieudany start zasobu z `g_ot`
(`start-failure-is-fatal=true`) przenosi cały stos — DRBD, system plików, VIP — na drugi węzeł;
padnięcie procesu w trakcie pracy kończy się restartem w miejscu (monitor co 15 s, jednostki pod
Pacemakerem mają `Restart=no`). Zostaje tak, bo OT jest główną usługą klastra. Zasady:

1. zmiany konfiguracji OT na działającym klastrze tylko przy `pcs resource unmanage g_ot`
   (potem `pcs resource manage g_ot`, w razie potrzeby `pcs resource cleanup g_ot`);
2. bez `failure-timeout` na `g_ot` — błąd obecny na obu węzłach przerzucałby stos cyklicznie;
3. usługi dodatkowe przy VIP (NAS, maszyna wirtualna, RADIUS) z `critical=false`, żeby ich
   awaria nie przenosiła OT.

**Wdrożenie** (root; szczegóły w README usługi):

```bash
cluster/services/ot/install-node.sh            # OBA węzły: konta o stałych numerach, pakiety, konfiguracja
cluster/services/ot/init-data.sh plc           # węzeł Primary: initdb na DRBD, baza i rola historian, konto MQTT
cluster/services/ot/pcs-ot.sh --dry-run        # jeden węzeł: grupa g_ot w kopii CIB, różnice, symulacja
cluster/services/ot/pcs-ot.sh                  # wypchnięcie po potwierdzeniu
cluster/services/ot/pcs-vip-po-ot.sh --dry-run # potem bez --dry-run: VIP po grupie (zawsze po pcs-ot.sh)
```

Zapora: reguła w `cluster/security/nftables-klaster.nft` przepuszcza do VIP porty 1883 i 5432
z 192.168.0.0/24. Limit plików brokera 65 536 (`mosquitto-limity.conf`; 1000 urządzeń zajmuje ok.
1010 deskryptorów, domyślny limit to 1024). Na stacji hasła w `~/.mqtt-lab` (konto `plc`)
i `~/.pg-historian` (rola `historian`), prawa 0600. Monitoring usługi w Zabbixie: sekcja 6.

Trzy pułapki Ubuntu 26.04 z wdrożenia (obsługuje je `install-node.sh`):

| Objaw | Przyczyna | Poprawka |
|---|---|---|
| `postgresql@18-main` po `disable` nadal `enabled-runtime` | generator `postgresql-common` włącza instancję przy starcie, gdy `start.conf` ma `auto` | `start.conf` → `manual` |
| broker nie startuje: „Duplicate persistence_location” | plik z pakietu ustawia `persistence_location`, Mosquitto 2.0 odrzuca drugi wpis | wpis pakietu zakomentowany |
| broker nie startuje: „Unable to open pwfile”, `apparmor="DENIED"` | profil AppArmor brokera dopuszcza tylko `/var/lib/mosquitto` | `/etc/apparmor.d/local/mosquitto` z dostępem do `/mnt/drbd/mosquitto` |

Wyniki bez awarii: próba 10 urządzeń × 60 s — RPO 0, bez powtórzeń, największe opóźnienie zapisu
0,13 s; seria ciągła 16.10 08:59 – 18.10 13:36 (52,6 h, 10 urządzeń): 1 893 931 pomiarów, wszystkie
w bazie, RPO 0, bez powtórzeń, największe opóźnienie zapisu 0,22 s.

#### Pozostałe etapy

Przygotowane, niewdrożone: NAS (NFSv4, Samba, restic) i Radicale; DNS (Unbound) to opcjonalny
etap 3, opisany bez skryptów — `cluster/services/README.md`. PostgreSQL z etapu 2 (ta sama konfiguracja) prowadzi dziś usługa
OT; `pcs-ot.sh` odmawia, gdy istnieje zasób `app_pgsql`. Sprawdzenia usług NAS w Zabbixie są
utworzone, ale wyłączone (`NAS_ENABLED` w `provision.py`).

### 9. Testy wydajnościowe — `cluster/perf/` (18–19.10.2026)

Pomiar czasu niedostępności usług i analiza obciążenia klastra przy przełączaniu (założenie 4
z karty tematu). Dwie części: testy bazowe (koszt replikacji, łącze) i kampania z usługą OT.

#### Testy bazowe (18.10.2026) — `cluster/perf/README.md`

Ten sam dysk z replikacją i bez: Kingston A400 SATA 240 GB (SSD bez DRAM) na obu węzłach,
pomiar na node1 jako DRBD Primary (jądro 7.0.0-38, DRBD 8.4.11, fio 3.41), profil „lokalny”
w `/var/tmp`, „DRBD” w `/mnt/drbd`; plik 4 GiB, profile po 60 s, jeden przebieg (rozrzut
niemierzony). Uruchomienie: `cluster/perf/bazowe.sh`, podsumowanie: `cluster/perf/podsumuj.py`.

| Pomiar | Lokalnie | Na DRBD | Uwaga |
|---|---|---|---|
| zapis sekwencyjny (1 MiB, kolejka 8) | 482 MB/s | 306 MB/s | 306 MB/s ≈ 2,45 Gb/s — ogranicza kabel, nie dysk |
| COMMIT (8 KiB + `fdatasync`), na sekundę | 968 | 622 | kolektor OT robi najwyżej 10 COMMIT/s |
| COMMIT, mediana / 99. percentyl | 0,73 / 1,99 ms | 1,20 / 3,16 ms | +0,47 ms to RTT kabla i flush na dysku partnera |
| losowy zapis 4 KiB, kolejka 32 | 76 795 IOPS | 12 339 IOPS | spadek do 16% — największy koszt replikacji |
| losowy odczyt 4 KiB, kolejka 32 | 59 023 IOPS | 63 771 IOPS | bez różnicy: DRBD czyta lokalnie |
| iperf3 TCP po kablu 2,5 GbE (MTU 9000) | — | — | 2475 / 2477 Mb/s w obie strony, 0 retransmisji |
| RTT (100 pakietów) | — | — | kabel 0,266 ms, LAN 0,331 ms |

Wykres Zabbixa nie zastępuje pomiaru: liczniki DRBD są czytane co 30 s i uśredniane, więc
13-sekundowy zapis 306 MB/s wygląda na wykresie jak szczyt ok. 105 MB/s.

#### Kampania z usługą OT (18–19.10.2026) — `cluster/perf/wyniki/ot-kampania-20261018/`

Plan i procedura: [`docs/plan-serii-ot.md`](docs/plan-serii-ot.md); wyniki i analiza:
[`README.md`](cluster/perf/wyniki/ot-kampania-20261018/README.md) kampanii, jeden wiersz
`przebiegi.csv` na przebieg (21 przebiegów ze zdarzeniem — 9 w sesji A, 12 w sesji B — i próba P0), dzienniki sond i `vmstat`.
Konfiguracja bazowa: 100 urządzeń, pomiar co 1 s, QoS 1, bufor 600 pomiarów, sesja trwała
kolektora, autozapis brokera co 1800 s; każdy wariant zmienia jeden czynnik. Przed kampanią:
limit plików brokera, archiwum i `TRUNCATE` historiana, okno serwisowe Zabbixa; ciągły symulator
stoi (te same identyfikatory klientów MQTT). Jeden przebieg prowadzi `tools/ot_przebieg.sh`
(uruchamiany w terminalu operatora — potrzebuje kontroli zadań, `set -m`); przerwy portów mierzy
`tools/failover_probe.py --tcp`, bilans `tools/ot_probe.py`, czas izolacji
`tools/ot_wykryj_odciecie.sh`.

**P0 — 1000 urządzeń, 5 min bez zdarzeń:** 300 012 pomiarów, bez strat i powtórzeń, ok. 60 000
pomiarów/min, opóźnienie zapisu do 0,27 s; CPU węzła z usługą 14% (szczyt 26%), replikacja
1,13 MB/s (ok. 1,1 KB na pomiar, 0,4% kabla), broker 1009 deskryptorów.

| Scenariusz | Przebiegi | Przerwa usługi (port 1883) | Ogrodzenie po | RPO aplikacji | Uwagi |
|---|---|---|---|---|---|
| T9a: padnięcie brokera (`kill -9`) | A1 | 12,0 s | — | 0 | restart w miejscu, VIP i baza bez zmian (pomiar przed poprawką VIP; od niej VIP znika na czas restartu) |
| T9b: nieudany start brokera | A2 | 18,0 s | — | 0 | cały stos na drugi węzeł, bez ogradzania |
| T1 przed poprawką VIP | A3-1 | 5,2 s | — | **369** | urządzenia u brokera przed kolektorem |
| T1 po poprawce: 10 / 100 / 1000 urządzeń | A5, A3b-1…3, A6 | 7,0–7,2 s | — | 0 | bez powtórzeń, zaległości w 1,1–1,4 s |
| T1, QoS 0 | A4 | 7,0 s | — | **757** | wszystko wysłane w czasie przerwy |
| T4 i T8, konfiguracja bazowa | B1-1…3, B2-1…3 | 24,3–27,3 s | ok. 14 / 19,6 s¹ | 1–12 | jedna partia kolektora; RPO bloków 0, bez split-brain |
| T4, QoS 0 | B3 | 28,1 s | 23,4 s | **890** | giną pomiary wysłane „w ciemno” przed wykryciem zerwania (brak odpowiedzi na PINGREQ) — średnio ok. 9 s z 28 s przerwy; potem urządzenia buforują |
| T4, bez bufora | B4 | 25,7 s | 20,9 s | 9 | **1327** pomiarów odrzuconych przez urządzenia (ok. 13 s z 25,7 s przerwy) |
| T4, sesja czysta / autozapis co 1000 zmian | B5, B6 | 25,2 / 25,6 s | 20,6 / 21,0 s | 5 / 12 | bez wpływu; B6: 1 powtórzenie z pliku trwałości |
| T4, 10 / 1000 urządzeń | B7, B8 | 28,5 / 28,1 s | 24,6 / 22,4 s | 0 / 34 | B8: szczyt CPU węzła przejmującego 69% |

¹ Ogrodzenie liczone od zdarzenia, z historii `stonith_admin` — tylko tam, gdzie zapisano (B1-1, B2-3).

Obciążenie przy 1000 urządzeń: T1 (A6) — węzeł przejmujący średnio 19,5% CPU w oknie
przełączenia, szczyt 54% 10 s po zdarzeniu, zaległość ok. 7 tys. pomiarów opróżniona w 1,2 s;
T4 (B8) — szczyt 69%, iowait do 26%, odtwarzanie PostgreSQL (`redo`) 0,69 s, opróżnienie
zaległości 1,3 s. Resynchronizacja po powrocie węzła (A6, przy 1000 urządzeń): 520 MB w 98 s (ok. 5,3 MB/s) —
ogranicza regulator DRBD, nie łącze; w T10a bez obciążenia usługą ok. 1,13 GiB w ok. 70 s. Wykresy Zabbixa z sesji B: `docs/zrzuty-zabbix/kampania-ot/`.

Wnioski:

- przełączenie kontrolowane (T1) — przerwa usługi ok. 7 s niezależnie od liczby urządzeń,
  po poprawce RPO 0;
- awaria węzła (T4, T8) — 24–29 s: wykrycie i decyzja ok. 6–10 s, ogrodzenie (impuls 8 s
  i ping) kończy się 19,6–24,6 s po zdarzeniu (w B1-1 ok. 14 s), start stosu ok. 4–5 s;
- RPO aplikacji przy QoS 1 z buforem to jedna partia kolektora (0 / 1–12 / 34 pomiary przy
  10 / 100 / 1000 urządzeń), RPO bloków DRBD = 0 w każdym przebiegu, bez split-brain;
- QoS 0 traci pomiary wysłane przed wykryciem zerwania (przy T1 — z całej przerwy), brak bufora —
  pomiary z czasu bez połączenia; sesja czysta i częsty autozapis brokera po poprawce nie
  zmieniają wyniku;
- zaległości (QoS 1 z buforem) opróżniają się w ok. 1 s, a 1000 urządzeń mieści się w zasobach z dużym zapasem.

## Procedura pierwszego uruchomienia

**Etap 1 — przewody węzłów WYPIĘTE z zacisków COM/NO.**

1. Wgraj firmware i otwórz `pio device monitor`.
2. Sprawdź log startu: przyczyna resetu, adres 192.168.0.20, link aktywny. Przy
   włączaniu zasilania i przy resecie przyciskiem EN żaden przekaźnik nie może kliknąć.
3. Podłącz multimetr (ciągłość) do COM–NO kanału K1.
4. Dla każdej akcji i obu kanałów (`curl` z sekcji API):
   - `off` — klik, zwarcie COM–NO ok. 8 s (zmierz stoperem; dokładnie: znaczniki
     HIGH/LOW w logu);
   - `on` — krótki klik ok. 0,4 s;
   - `reboot` — 8 s zwarcia, 5 s przerwy, 0,4 s zwarcia;
   - w trakcie impulsu `GET /status` musi odpowiadać (`busy: true`, właściwa faza);
   - druga akcja na zajętym kanale → 409, a akcja na drugim kanale w tym czasie → 202.
5. Kody błędów: 401 bez tokenu (brak kliknięcia), 404, 405, 400.
6. Odporność:
   - odłącz kabel sieciowy na ponad 60 s → w logu utrata linku, potem odzyskiwanie W5500,
     bez kliknięcia;
   - podłącz kabel → API wraca;
   - reset ESP32 w trakcie impulsu `off` → przekaźnik natychmiast puszcza, po starcie
     brak kliknięcia.
7. Na stacji administratora: `fence_esp32 -o monitor` i `-o status`
   (`ping_target` = dowolny adres).

**Etap 2 — podłączenie do węzłów** (najpierw jeden węzeł, klaster w trybie
konserwacji albo zatrzymany na tym węźle).

1. Podłącz przewody K1 do złącza przycisku node1 (COM/NO, NC puste). Zwróć uwagę, że
   przycisk na froncie jest odłączony — `on` to jedyny sposób włączenia węzła.
2. Węzeł wyłączony: `fence_esp32 -o on` → węzeł startuje, wynik „Powered ON” w czasie
   < 180 s.
3. Węzeł działa: `fence_esp32 -o off` → wyłączenie po ok. 4 s przytrzymania, wynik
   „Powered OFF”. Zanotuj czasy z `journalctl -t fence_esp32`.
4. **`off` na już wyłączonym węźle.** Wciśnięcie przycisku wyłączonego komputera
   zwykle go włącza; po > 4 s przytrzymania płyta wymusza wyłączenie. Sprawdź, czy
   węzeł **zostaje wyłączony** po 8-sekundowym impulsie — także po odczekaniu kilku
   minut, ze względu na ustawienia BIOS (AC Recovery, Wake-on-LAN). Agent wysyła impuls
   zawsze, więc ten przypadek występuje przy każdym powtórnym ogradzaniu. Sprawdzone
   testem T10b (20.10.2026): na OptiPlex 990 w S5 z zasilaniem impuls włączył węzeł,
   8 s przytrzymania go wyłączyło i pozostał wyłączony przez 3 min 53 s, do ręcznego włączenia — `cluster/perf/wyniki/t10-20261020/`.
5. `on` na działającym węźle → „Already ON”, bez kliknięcia.
6. `reboot` (ręcznie, przez agenta) i `POST /reboot` (ręcznie, przez API).
7. Powtórz dla node2 / K2.

**Etap 3 — klaster.**

1. `cluster/install-agent.sh`, potem `cluster/stonith-setup.sh --dry-run`, przegląd
   zmian i wypchnięcie.
2. `pcs stonith status` — oba urządzenia uruchomione, każde na węźle, którego **nie**
   ogradza.
3. Test kontrolowany: `pcs stonith fence node2` z node1, a następnie symulacja awarii
   (np. odłączenie sieci klastra jednego węzła). Zmierz czas od wykrycia awarii do
   „Powered OFF” w logach.

## Ograniczenia

Do rozdziału pracy.

- **HTTP bez TLS.**
  - Token płynie jawnym tekstem, więc każdy, kto podsłuchuje sieć 192.168.0.0/24, może
    go przechwycić i wyłączać węzły.
  - Brak ochrony przed powtórzeniem żądania (replay).
  - Ograniczenie wynika z mocy obliczeniowej i pamięci ESP32 oraz prostoty projektu.
    Środki zaradcze: wydzielona sieć/VLAN zarządzania, filtrowanie ruchu do 192.168.0.20.
  - Token jest porównywany w stałym czasie, ale API nie ma ograniczenia liczby prób.
- **Weryfikacja tylko pingiem.**
  - Urządzenie nie ma informacji zwrotnej o zasilaniu węzła; „brak odpowiedzi na ping”
    oznacza tylko brak odpowiedzi sieci.
  - Fałszywy sukces `off` jest możliwy, gdy węzeł działa, a nie odpowiada: zawieszenie
    (impuls 8 s nadal go wyłącza, ale nie da się tego potwierdzić), zapora ICMP,
    awaria karty sieciowej.
  - Fałszywy błąd jest możliwy, gdy na adres odpowiada inne urządzenie.
  - Dlatego `ping_target` obejmuje oba interfejsy węzła: adres w LAN i adres na kablu
    2,5G (od 4.10.2026); węzeł jest uznany za wyłączony, gdy milczą oba. Agent pinguje oba
    adresy jednocześnie: kolejno weryfikacja trwała 6 s zamiast 3 s (test T4: ogrodzenie
    14,3 s zamiast ok. 11 s).
- **Pojedynczy punkt awarii.**
  - Jedno urządzenie, jeden zasilacz USB, jeden kabel sieciowy i jedna sieć obsługują
    oba węzły. Awaria urządzenia uniemożliwia fencing, a klaster bez skutecznego
    fencingu nie przejmie zasobów: wstrzymuje się, co jest bezpieczne, ale zmniejsza
    dostępność.
  - Brak drugiego poziomu fencingu (np. `fence_ipmilan`/AMT, SBD).
- **Impuls 8 s.**
  - Wyłączenie trwa co najmniej 4 s przytrzymania (override ACPI płyty). Agent czeka na
    pełne 8 s plus ping, łącznie ok. 11–12 s; w tym czasie zasoby nie są przejmowane.
  - Na wyłączonym węźle wciśnięcie najpierw go włącza, a dopiero przytrzymanie
    wyłącza — **potwierdzone testem T10b (20.10.2026):** na węźle w S5 z zasilaniem impuls `off`
    włączył komputer, a po 8 s przytrzymania twardo go wyłączył (OptiPlex 990);
    `cluster/perf/wyniki/t10-20261020/`.
  - Zachowanie zależy od BIOS-u Della.
- **Obsługa HTTP w jednym wątku.**
  - Wolny lub złośliwy klient może zablokować pętlę główną: nagłówki do 2 s, treść
    POST do 5 s na fragment.
  - Impulsy i bezpiecznik działają niezależnie. Długotrwała blokada kończy się jednak
    restartem przez watchdog (8 s), co przerywa trwający impuls (kierunek bezpieczny)
    i powoduje błąd agenta oraz ponowienie fencingu przez Pacemaker.
- **Wyścig przy ponowieniu POST.** Agent ponawia POST tylko po potwierdzeniu w
  `/status`, że pierwsza próba nie została przyjęta. Żądanie opóźnione w sieci dłużej
  niż ok. 1 s mogłoby jednak dotrzeć po sprawdzeniu. Skutkiem byłby drugi impuls (dla
  `off` nieszkodliwy) albo odpowiedź 409.
- **Przerwa usługi przy awarii węzła: 24–29 s** (kampania z usługą OT, sekcja 9). Większość
  to wykrycie awarii przez Corosync i zebranie kworum (ok. 6–10 s) oraz ogrodzenie — impuls
  8 s i ping — zakończone 19,6–24,6 s po zdarzeniu (w B1-1 ok. 14 s); przełączenie kontrolowane
  trwa ok. 7 s.
- **Okno ryzyka usługi OT.** MQTT z QoS 1 potwierdza urządzeniu odbiór przez brokera, a nie
  zapis w historianie. Przy awarii węzła giną pomiary z partii, której kolektor nie zdążył
  zapisać: 0 / 1–12 / 34 przy 10 / 100 / 1000 urządzeń, choć RPO bloków DRBD = 0. Po awarii
  broker wczytuje stan z ostatniego autozapisu (domyślnie co 1800 s), więc może dostarczyć
  ponownie wiadomości, które były wtedy w drodze. Po poprawce „VIP po grupie OT” broker nie ma
  w chwili awarii kolejki dla kolektora, więc skutkiem są powtórzenia, nie straty (analiza:
  `docs/zrzuty-zabbix/kampania-ot/README.md`); przed poprawką wiadomości kolejkowane po
  autozapisie dla odłączonego kolektora mogły zginąć.
- **Wolna resynchronizacja DRBD.** Po powrocie węzła przy 1000 urządzeń (A6) 520 MB zmian
  nadrabia się 98 s (ok. 5,3 MB/s), choć łącze daje 306 MB/s — ogranicza domyślny regulator
  resynchronizacji. W T10a, bez obciążenia usługą, ok. 1,13 GiB zajęło ok. 70 s (co najmniej
  ok. 16 MiB/s), więc tempo zależy od warunków; przyczyna różnicy nie jest zbadana. Przez
  ten czas kopia na wracającym węźle jest `Inconsistent`, więc kolejna awaria węzła aktywnego
  zatrzymałaby usługę. Podniesienie limitu (`resync-rate`, `c-max-rate`) czeka na decyzję.
- **Dokładność czasów.**
  - Fazy impulsu trwają co najmniej nominalny czas, z dokładnością +5 ms (okres
    zadania).
  - Bezpiecznik gwarantuje maks. 10 s stanu HIGH przy próbkowaniu co 10 ms.
  - Restart ESP32 lub W5500 nie wywołuje impulsu dzięki programowemu stanowi LOW na
    starcie i sprzętowym pulldownom.
