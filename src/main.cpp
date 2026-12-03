// Oprogramowanie urządzenia STONITH dla dwuwęzłowego klastra Pacemaker.
//
// ESP32 DevKit V1 + W5500 (SPI, bez INT) + 2× przekaźnik SRD-05VDC, które
// zwierają styki przycisków zasilania węzłów (Dell OptiPlex 990 / 9010).
//
// Podział pracy:
//   pętla Arduino (loop)  — obsługa HTTP i nadzór sieci,
//   zadanie „relays”      — maszyny stanów impulsów (relays.cpp),
//   timer „relay_fuse”    — bezpiecznik 10 s na fizycznym stanie pinów,
//   task watchdog         — pilnuje pętli i zadania przekaźników.
#include <Arduino.h>
#include <esp_system.h>
#include <esp_task_wdt.h>
#include <esp_wifi.h>

#include "config.h"
#include "http_api.h"
#include "log.h"
#include "net.h"
#include "relays.h"

namespace {

const char* resetReasonName(esp_reset_reason_t reason) {
  switch (reason) {
    case ESP_RST_POWERON:
      return "włączenie zasilania";
    case ESP_RST_EXT:
      return "reset zewnętrzny";
    case ESP_RST_SW:
      return "restart programowy";
    case ESP_RST_PANIC:
      return "błąd krytyczny (panic)";
    case ESP_RST_INT_WDT:
      return "watchdog przerwań";
    case ESP_RST_TASK_WDT:
      return "watchdog zadań";
    case ESP_RST_WDT:
      return "inny watchdog";
    case ESP_RST_BROWNOUT:
      return "spadek napięcia zasilania (brownout)";
    case ESP_RST_DEEPSLEEP:
      return "wybudzenie z głębokiego uśpienia";
    default:
      return "inna";
  }
}

void radiosOff() {
  // Wi-Fi nie jest nigdy inicjalizowane (brak WiFi.h). Wywołania zwracają
  // ESP_ERR_WIFI_NOT_INIT — są jawnym potwierdzeniem, że radio nie działa.
  esp_wifi_stop();
  esp_wifi_deinit();
  // Pamięć kontrolera BT zwalnia rdzeń przy starcie (initArduino); tu
  // dodatkowo upewniamy się, że kontroler jest zatrzymany.
  btStop();
  logMsg("RADIO: Wi-Fi i Bluetooth wyłączone");
}

void watchdogBegin() {
  esp_task_wdt_config_t config = {};
  config.timeout_ms = WDT_TIMEOUT_MS;
  config.idle_core_mask = 1 << 0;  // jak w domyślnej konfiguracji rdzenia: IDLE rdzenia 0
  config.trigger_panic = true;     // przekroczenie → restart ESP32 (przekaźniki LOW)
  if (esp_task_wdt_reconfigure(&config) == ESP_ERR_INVALID_STATE) {
    esp_task_wdt_init(&config);
  }
  enableLoopWDT();  // rdzeń karmi watchdoga po każdym przebiegu loop()
  logMsg("WATCHDOG: %lu ms (pętla główna, zadanie przekaźników)",
         static_cast<unsigned long>(WDT_TIMEOUT_MS));
}

}  // namespace

void setup() {
  // NAJPIERW: przekaźniki w stan bezpieczny. Do tej chwili piny są wejściami,
  // a zewnętrzne pulldowny 10 kΩ trzymają wejścia modułu przekaźników w LOW.
  relaysSafeInit();

  logInit();
  logMsg("START: urządzenie STONITH, firmware %s, przyczyna resetu: %s", FIRMWARE_VERSION,
         resetReasonName(esp_reset_reason()));

  radiosOff();
  watchdogBegin();

  if (!relaysBegin()) {
    // Bez zadania impulsów i bezpiecznika urządzenie nie może przyjmować akcji.
    logMsg("BŁĄD: nie udało się uruchomić obsługi przekaźników — restart");
    delay(1000);
    esp_restart();
  }

  netBegin();
  httpBegin();
  logMsg("START zakończony");
}

void loop() {
  httpLoop();
  if (netLoop()) {
    httpRestart();
  }
}
