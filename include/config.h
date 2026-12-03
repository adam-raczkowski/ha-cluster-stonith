// Wszystkie stałe konfiguracyjne urządzenia STONITH w jednym miejscu.
//
// Plik nie zależy od Arduino — dołączają go również testy natywne, które
// sprawdzają czasy impulsów i ich relację do bezpiecznika.
#pragma once

#include <stdint.h>

#define FIRMWARE_VERSION "1.0.0"

// ---------------------------------------------------------------------------
// Piny (sprzęt jest stały — nie zmieniać)
// ---------------------------------------------------------------------------

// Przekaźniki SRD-05VDC, zworka H: HIGH = przekaźnik załączony = zwarte COM–NO
// = wciśnięty przycisk zasilania. Na obu liniach zewnętrzny pulldown 10 kΩ.
constexpr int PIN_RELAY_NODE1 = 25;  // IN1 → K1 → przycisk zasilania node1
constexpr int PIN_RELAY_NODE2 = 26;  // IN2 → K2 → przycisk zasilania node2
constexpr uint8_t NODE_COUNT = 2;

// W5500 po SPI (VSPI). Pin INT nie jest podłączony — sterownik pracuje
// w trybie odpytywania (polling). GPIO5 to pin konfiguracyjny ESP32,
// W5500 ma na nim pull-up — nic więcej do niego nie dołączamy.
constexpr int PIN_W5500_MOSI = 23;
constexpr int PIN_W5500_MISO = 19;
constexpr int PIN_W5500_SCLK = 18;
constexpr int PIN_W5500_CS = 5;
constexpr int PIN_W5500_RST = 4;

// Zachowawczy zegar SPI dla połączeń na płytce uniwersalnej (≤ 10 MHz).
constexpr uint8_t W5500_SPI_MHZ = 10;
// Okres odpytywania W5500 przez sterownik ESP-IDF (zastępuje przerwanie INT).
constexpr uint32_t W5500_POLL_PERIOD_MS = 10;
// Reset sprzętowy W5500: wg noty katalogowej RSTn musi być LOW ≥ 500 µs,
// po zwolnieniu układ potrzebuje ok. 1 ms na stabilizację PLL — dajemy zapas.
constexpr uint32_t W5500_RESET_LOW_US = 1000;
constexpr uint32_t W5500_RESET_SETTLE_MS = 50;

// ---------------------------------------------------------------------------
// Sieć (adres statyczny)
// ---------------------------------------------------------------------------

constexpr uint8_t NET_IP[4] = {192, 168, 0, 20};
constexpr uint8_t NET_GATEWAY[4] = {192, 168, 0, 1};
constexpr uint8_t NET_SUBNET[4] = {255, 255, 255, 0};
constexpr uint8_t NET_DNS[4] = {192, 168, 0, 1};
constexpr uint16_t HTTP_PORT = 80;

// Nadzór sieci: co NET_CHECK_PERIOD_MS sprawdzamy, czy W5500 odpowiada po SPI.
// Po NET_CHECK_FAIL_LIMIT kolejnych błędach albo po NET_LINK_DOWN_RESET_MS
// bez linku: reset sprzętowy W5500 (GPIO4) i ponowna inicjalizacja.
constexpr uint32_t NET_CHECK_PERIOD_MS = 5000;
constexpr uint8_t NET_CHECK_FAIL_LIMIT = 3;
constexpr uint32_t NET_LINK_DOWN_RESET_MS = 60000;

// ---------------------------------------------------------------------------
// Impulsy (czasy wciśnięcia przycisku zasilania)
// ---------------------------------------------------------------------------

// off: przytrzymanie > 4 s wymusza wyłączenie zasilania płyty (override ACPI).
constexpr uint32_t PULSE_OFF_MS = 8000;
// on: krótkie wciśnięcie włącza wyłączony komputer.
constexpr uint32_t PULSE_ON_MS = 400;
// reboot: wyłączenie, przerwa, włączenie.
constexpr uint32_t PULSE_REBOOT_PRESS_MS = 8000;
constexpr uint32_t PULSE_REBOOT_PAUSE_MS = 5000;
constexpr uint32_t PULSE_REBOOT_PRESS2_MS = 400;

// Okres zadania obsługującego maszynę stanów impulsów. Koniec fazy wypada
// najpóźniej RELAY_TICK_MS po upływie jej czasu (faza nigdy nie jest krótsza).
constexpr uint32_t RELAY_TICK_MS = 5;

// ---------------------------------------------------------------------------
// Bezpiecznik przekaźników (niezależny od maszyny stanów)
// ---------------------------------------------------------------------------

// Żaden przekaźnik nie może być HIGH dłużej niż FUSE_MAX_HIGH_MS.
constexpr uint32_t FUSE_MAX_HIGH_MS = 10000;
// Bezpiecznik próbkuje fizyczny stan pinu co FUSE_CHECK_PERIOD_MS.
constexpr uint32_t FUSE_CHECK_PERIOD_MS = 10;
// Próg zadziałania: stan HIGH mógł zacząć się do jednego okresu przed pierwszą
// próbką i trwać do jednego okresu po przekroczeniu progu — odejmujemy oba,
// aby fizyczny czas HIGH nigdy nie przekroczył FUSE_MAX_HIGH_MS.
constexpr uint32_t FUSE_TRIP_AFTER_MS = FUSE_MAX_HIGH_MS - 2 * FUSE_CHECK_PERIOD_MS;

static_assert(PULSE_OFF_MS + RELAY_TICK_MS < FUSE_TRIP_AFTER_MS,
              "impuls off musi być krótszy od progu bezpiecznika");
static_assert(PULSE_ON_MS + RELAY_TICK_MS < FUSE_TRIP_AFTER_MS,
              "impuls on musi być krótszy od progu bezpiecznika");
static_assert(PULSE_REBOOT_PRESS_MS + RELAY_TICK_MS < FUSE_TRIP_AFTER_MS,
              "pierwsze wciśnięcie reboot musi być krótsze od progu bezpiecznika");
static_assert(PULSE_REBOOT_PRESS2_MS + RELAY_TICK_MS < FUSE_TRIP_AFTER_MS,
              "drugie wciśnięcie reboot musi być krótsze od progu bezpiecznika");

// ---------------------------------------------------------------------------
// Watchdog
// ---------------------------------------------------------------------------

// Task watchdog pilnuje pętli głównej (HTTP + nadzór sieci) i zadania przekaźników.
// Musi być dłuższy niż najgorszy legalny czas obsługi żądania przez WebServer
// (limit nagłówków 2 s, patrz platformio.ini). Po zadziałaniu: restart ESP32,
// piny wracają do stanu wejścia, pulldown 10 kΩ trzyma przekaźniki w LOW.
constexpr uint32_t WDT_TIMEOUT_MS = 8000;

// Zadanie przekaźników: priorytet wyższy niż pętla Arduino (1), ten sam rdzeń.
constexpr uint32_t RELAY_TASK_PRIORITY = 10;
constexpr uint32_t RELAY_TASK_STACK = 4096;
constexpr int RELAY_TASK_CORE = 1;
