# Errata do schematów urządzenia STONITH — rev. 1.0 → 1.1

Źródło: przegląd schematów `stonith_esp32_rysunki.pdf` (rev. 1.0 z 31.08.2026) wykonany 4.09.2026.
Werdykt przeglądu: mechanizm
zadziała z posiadanymi częściami — ESP32 zwiera przycisk, węzeł zostaje sprzętowo wyłączony po 8 s,
Pacemaker dostaje sukces i przejmuje zasoby. Poniżej zmiany do naniesienia na rysunki (rev. 1.1);
same rysunki rev. 1.0 w repozytorium pozostają niezmienione, generator (`tools/rysunki/`)
pozwala je przerobić.

Zmiany dotykają: RYS. 1 (uwagi), RYS. 2 (wiersz 1 wykazu + zakres szyny + uwaga + wariant B),
RYS. 3 (punkt 2 procedury), RYS. 5 (nowy blok), RYS. 6 (dwie uwagi). RYS. 4 bez zmian w tej erracie
(RYS. 4 ma osobne rewizje 2.x — patrz README).

## Podsumowanie przeglądu (4.09.2026)

**Bez tego fencing nie zadziała lub zadziała niebezpiecznie** (zmiany wyłącznie w ułożeniu,
firmware i konfiguracji):

1. **Przewód 1 poza otworem c14,r2.** Jedyna rzecz na płytce, która może zabić ESP32 — c14,r2 to
   pin 3V3 ESP32. Przeprowadzić VIN → szyna inną trasą (r1). Zero nowych części.
2. **Weryfikacja W5500 metodą z zasilaniem, nie omomierzem.** Moduł bez stabilizatora ma pin
   „5V” jako NC — po prostu nie wstanie. Zasilić moduł samodzielnie 5 V, zmierzyć pin 3V3.
3. **`HandlePowerKey=ignore` na obu węzłach.** Bez tego impuls `on` na działającym węźle wyłączy go
   łagodnie, a Pacemaker po `reboot` zobaczy niespójny stan.
4. **`stonith-action=off` + `pcmk_reboot_action=off`.** Jedyną akcją w klastrze jest 8 s `off`,
   którego skutek jest deterministyczny i sprawdzalny pingiem.
5. **Mutex w firmware.** Dwa równoległe żądania = dwa przekaźniki naraz.
6. **Wi-Fi/BT wyłączone w firmware** — pobór prądu (szczyty ~250 mA) przy zasilaniu z micro USB.
   Kryterium: ≥ 4,6 V na c16 przy zwartym przekaźniku; poniżej — zasilacz 5 V w zaciski ARK.

**Sprawdzić na etapie testów, bez zmian projektu:** test kliknięcia przekaźnika przy 3,3 V w trybie H;
test „węzeł wyłączony → `off` → nadal wyłączony” (zachowanie PCH); test pęsetą z RYS. 4.

**Do rozdziału „ograniczenia” w pracy, bez zmian w sprzęcie:** ping nie odróżnia węzła wyłączonego
od odciętego od sieci; token w czystym tekście (allowlist adresów źródłowych w firmware — 3 linie);
gołe szyny — lutować przewody sygnałowe przed położeniem szyn.

Kolejność: pkt 1–2 przed montażem, pkt 3–6 przed `stonith-enabled=true`, reszta to testy i tekst pracy.

## RYS. 2 — jedyna zmiana geometrii

Wykaz połączeń, wiersz 1:

```
1  ESP32 VIN  c4,r2 → c4,r1 → c16,r1 → szyna +5 V  c16,r2
```

Szyny:

```
+5 V — kolumna c16, wiersze r1 … r22
GND  — kolumna c18, wiersze r2 … r22
```

Powód do wpisania w uwagi: przewód prowadzony wprost wzdłuż r2 przechodzi nad lutem c14,r2 =
pin **3V3** ESP32. Przetarcie izolacji = 5 V na szynie 3,3 V. Przewód 2 biegnie analogicznie nad
c14,r3, ale to GND→GND — bez zmian.

Nowa uwaga montażowa:

```
Przewody sygnałowe (6–10, 13–18) lutować PRZED położeniem gołych szyn c16 i c18.
Szyny krzyżują się z ośmioma przewodami w izolacji — grot przy szynie ją topi.
```

## RYS. 3 — procedura weryfikacji W5500, punkt 2

Zastąpić pomiar rezystancji:

```
2. Zasil moduł SAMODZIELNIE z zasilacza 5 V (limit prądu 300 mA), zmierz napięcie
   na pinie 3V3 modułu:
   ok. 3,3 V        → moduł ma stabilizator. WARIANT A (podstawowy).
   0 V, brak poboru → pin 5V jest NC, brak stabilizatora. WARIANT B.
   ok. 5 V          → BŁĄD, natychmiast odłącz — pin 5V zwarty z 3V3.
```

**Wariant B** (moduł bez stabilizatora, bez wymiany części) — zmiany w wykazie RYS. 2:

```
4  ESP32 3V3  c14,r2 → W5500 3V3  c22,r3      (zamiast: W5500 5V c22,r7 → szyna +5 V)
   Pin 5V modułu pozostaje NIEPODŁĄCZONY.
   C1 i C2 zostają na szynie +5 V — buforują wejście stabilizatora DevKita.
```

W wariancie B otwór c14,r2 jest zajęty, więc korekta trasy przewodu 1 przestaje być opcjonalna.

## RYS. 1 — nowe uwagi 5–7

```
5. Wi-Fi i Bluetooth wyłączone w firmware (WiFi.mode(WIFI_OFF); btStop()).
   Bez tego szczyty poboru ESP32 ~250 mA przy zasilaniu przez micro USB
   zaniżają szynę poniżej progu zadziałania cewki.
6. Kryterium odbioru zasilania: ≥ 4,6 V na szynie +5 V przy zwartym przekaźniku.
   Poniżej — zasilacz 5 V wpiąć w zaciski ARK, VIN pracuje wtedy jako WEJŚCIE.
7. Jednoczesna praca dwóch przekaźników jest blokowana programowo (mutex).
```

## RYS. 5 — blok „KONFIGURACJA OS I KLASTRA”

Na obu węzłach:

```ini
# /etc/systemd/logind.conf
HandlePowerKey=ignore
```

```bash
systemctl restart systemd-logind
```

W klastrze:

```bash
pcs property set stonith-action=off
pcs stonith update fence_node1 pcmk_reboot_action=off pcmk_off_timeout=45s
pcs stonith update fence_node2 pcmk_reboot_action=off pcmk_off_timeout=45s
```

Uwaga do bloku:

```
Impuls 400 ms na pracującym węźle to zdarzenie ACPI power button — bez
HandlePowerKey=ignore systemd wykonałby graceful shutdown. Przytrzymanie 8 s
działa niezależnie od OS (override w PCH).
Sekwencja reboot pozostaje w API wyłącznie do testów ręcznych; klaster używa off.
Reset ESP32 w trakcie impulsu zwalnia styk dzięki R1/R2 — to główny argument
za pulldownami.
```

## RYS. 6 — dwie pozycje

```
Firmware przyjmuje żądania wyłącznie z 192.168.0.10 i 192.168.0.11
(allowlist adresu źródłowego). Token X-Auth-Token przesyłany jest jawnie
w VLAN 1 — ograniczenie prototypu.

OGRANICZENIE WERYFIKACJI: kontrola ping nie odróżnia węzła wyłączonego od
węzła odciętego od sieci. Wykrywa wyłącznie awarię wykonawczą w przypadku,
gdy węzeł był osiągalny po ICMP mimo utraty łączności Corosync.
```

## Firmware — fragment do bloku „mutex”

```cpp
static volatile bool pulseActive = false;

bool pulse(uint8_t pin, uint32_t ms) {
  if (pulseActive) return false;          // -> HTTP 409 Conflict
  pulseActive = true;
  digitalWrite(pin, HIGH); delay(ms); digitalWrite(pin, LOW);
  pulseActive = false;
  return true;
}
```

## Co z tego zostało wdrożone (stan wg repozytorium, 20.10.2026)

Do sprawdzenia przy pisaniu rozdziału 5 względem `README.md`, `src/` i `cluster/`: `HandlePowerKey`,
`stonith-action=off`, `pcmk_reboot_action=off`, mutex/stan maszyny impulsów w firmware, allowlist
adresów źródłowych, wyłączenie Wi-Fi/BT. Punkty 1–2 (trasa przewodu VIN, wariant zasilania W5500)
dotyczą fizycznego montażu prototypu — stan faktyczny potwierdzić na zdjęciach w `docs/zdjecia/`.
