// Sterowanie przekaźnikami.
//
// Trzy niezależne mechanizmy:
//  1. relaysSafeInit()  — pierwsze instrukcje setup(): piny OUTPUT LOW.
//  2. Zadanie „relays”  — co RELAY_TICK_MS przesuwa maszyny stanów impulsów
//     (moduł stonith_core) i ustawia piny. Ma priorytet wyższy niż pętla
//     Arduino, więc obsługa HTTP (która może chwilę blokować) nie wydłuża
//     ani nie skraca impulsów.
//  3. Bezpiecznik       — okresowy timer esp_timer (osobne zadanie systemowe),
//     który odczytuje FIZYCZNY stan pinów i wymusza LOW, gdy którykolwiek
//     jest HIGH dłużej niż FUSE_MAX_HIGH_MS. Nie korzysta z maszyny stanów.
#include "relays.h"

#include <Arduino.h>
#include <driver/gpio.h>
#include <esp_task_wdt.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>

#include <atomic>

#include "config.h"
#include "log.h"
#include "relay_fuse.h"

using stonith::Action;
using stonith::Phase;
using stonith::PulseChannel;
using stonith::RelayFuse;
using stonith::StartResult;

namespace {

constexpr gpio_num_t kPins[NODE_COUNT] = {static_cast<gpio_num_t>(PIN_RELAY_NODE1),
                                          static_cast<gpio_num_t>(PIN_RELAY_NODE2)};

constexpr stonith::PulseTiming kTiming = {PULSE_OFF_MS, PULSE_ON_MS, PULSE_REBOOT_PRESS_MS,
                                          PULSE_REBOOT_PAUSE_MS, PULSE_REBOOT_PRESS2_MS};

// --- stan chroniony muteksem g_mutex (zadanie przekaźników + obsługa HTTP) ---
SemaphoreHandle_t g_mutex = nullptr;
PulseChannel g_channels[NODE_COUNT] = {PulseChannel(kTiming), PulseChannel(kTiming)};
bool g_output[NODE_COUNT] = {false, false};  // stan ostatnio wpisany na pin przez logikę akcji

// --- bezpiecznik: stan używany wyłącznie w kontekście timera esp_timer ---
RelayFuse g_fuses[NODE_COUNT] = {RelayFuse(FUSE_TRIP_AFTER_MS), RelayFuse(FUSE_TRIP_AFTER_MS)};
esp_timer_handle_t g_fuse_timer = nullptr;
// Flaga zadziałania: ustawia bezpiecznik, kasuje zadanie przekaźników.
std::atomic<bool> g_fuse_tripped[NODE_COUNT] = {false, false};

// Zdarzenie do zalogowania po zwolnieniu muteksu.
struct RelayEvent {
  uint64_t at_ms;
  uint8_t node;
  bool high;
  bool fuse;  // true = zadziałał bezpiecznik
  Action action;
  Phase phase;
  uint32_t seq;
};

void logEvent(const RelayEvent& e) {
  if (e.fuse) {
    logAt(e.at_ms,
          "BŁĄD: BEZPIECZNIK K%u (node%u): przekaźnik HIGH dłużej niż %lu ms — wymuszono LOW, "
          "przerwano akcję %s (seq %lu)",
          e.node, e.node, static_cast<unsigned long>(FUSE_MAX_HIGH_MS),
          stonith::actionName(e.action), static_cast<unsigned long>(e.seq));
    return;
  }
  logAt(e.at_ms, "PRZEKAŹNIK K%u (node%u) -> %s [akcja %s, faza %s, seq %lu]", e.node, e.node,
        e.high ? "HIGH (przycisk wciśnięty)" : "LOW (przycisk zwolniony)",
        stonith::actionName(e.action), stonith::phaseName(e.phase),
        static_cast<unsigned long>(e.seq));
}

RelayEvent describe(uint8_t idx, bool high, bool fuse) {
  const PulseChannel& ch = g_channels[idx];
  RelayEvent e;
  e.at_ms = uptimeMs();
  e.node = static_cast<uint8_t>(idx + 1);
  e.high = high;
  e.fuse = fuse;
  // po zakończeniu akcji kanał jest wolny — logujemy akcję, która się skończyła
  e.action = ch.busy() ? ch.action() : ch.lastAction();
  e.phase = ch.phase();
  e.seq = ch.seq();
  return e;
}

// Wywoływać z zajętym muteksem. Ustawia pin zgodnie z maszyną stanów.
// Zwraca true, gdy stan pinu się zmienił (event do zalogowania).
bool applyOutputLocked(uint8_t idx, RelayEvent* event) {
  const bool want = g_channels[idx].relayOn();
  if (want == g_output[idx]) {
    return false;
  }
  gpio_set_level(kPins[idx], want ? 1 : 0);
  g_output[idx] = want;
  *event = describe(idx, want, false);
  return true;
}

// Bezpiecznik (kontekst zadania esp_timer). Działa niezależnie od tego, czy
// zadanie przekaźników i pętla główna w ogóle się wykonują.
void fuseCheck(void*) {
  const uint32_t now = static_cast<uint32_t>(esp_timer_get_time() / 1000);
  for (uint8_t i = 0; i < NODE_COUNT; ++i) {
    // OUTPUT w rdzeniu 3.x to tryb wejście+wyjście — odczyt daje stan pada.
    const bool high = gpio_get_level(kPins[i]) != 0;
    if (g_fuses[i].update(high, now)) {
      gpio_set_level(kPins[i], 0);
      g_fuse_tripped[i].store(true);
    }
  }
}

void relayTask(void*) {
  esp_task_wdt_add(nullptr);  // zadanie pod nadzorem watchdoga
  TickType_t last_wake = xTaskGetTickCount();
  for (;;) {
    vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(RELAY_TICK_MS));
    esp_task_wdt_reset();

    RelayEvent events[NODE_COUNT * 2];
    size_t count = 0;
    xSemaphoreTake(g_mutex, portMAX_DELAY);
    const uint32_t now = millis();
    for (uint8_t i = 0; i < NODE_COUNT; ++i) {
      if (g_fuse_tripped[i].exchange(false)) {
        // bezpiecznik już wymusił LOW — przerywamy akcję, żeby jej nie wznowić
        events[count++] = describe(i, false, true);
        g_channels[i].abort();
      }
      g_channels[i].tick(now);
      if (applyOutputLocked(i, &events[count])) {
        ++count;
      }
    }
    xSemaphoreGive(g_mutex);

    for (size_t k = 0; k < count; ++k) {
      logEvent(events[k]);
    }
  }
}

}  // namespace

void relaysSafeInit() {
  for (gpio_num_t pin : kPins) {
    gpio_set_level(pin, 0);  // zatrzask wyjścia = 0, zanim pin stanie się wyjściem
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
}

bool relaysBegin() {
  g_mutex = xSemaphoreCreateMutex();
  if (g_mutex == nullptr) {
    return false;
  }

  esp_timer_create_args_t args = {};
  args.callback = &fuseCheck;
  args.dispatch_method = ESP_TIMER_TASK;
  args.name = "relay_fuse";
  args.skip_unhandled_events = true;
  if (esp_timer_create(&args, &g_fuse_timer) != ESP_OK ||
      esp_timer_start_periodic(g_fuse_timer, FUSE_CHECK_PERIOD_MS * 1000ULL) != ESP_OK) {
    return false;
  }

  if (xTaskCreatePinnedToCore(relayTask, "relays", RELAY_TASK_STACK, nullptr, RELAY_TASK_PRIORITY,
                              nullptr, RELAY_TASK_CORE) != pdPASS) {
    return false;
  }
  logMsg("PRZEKAŹNIKI: zadanie impulsów co %lu ms, bezpiecznik co %lu ms (maks. HIGH %lu ms)",
         static_cast<unsigned long>(RELAY_TICK_MS), static_cast<unsigned long>(FUSE_CHECK_PERIOD_MS),
         static_cast<unsigned long>(FUSE_MAX_HIGH_MS));
  return true;
}

StartResult relaysRequest(uint8_t node, Action action, uint32_t* seq, uint32_t* duration_ms,
                          Action* current_action) {
  const uint8_t idx = static_cast<uint8_t>(node - 1);
  RelayEvent event;
  bool changed = false;

  xSemaphoreTake(g_mutex, portMAX_DELAY);
  const StartResult result = g_channels[idx].start(action, millis());
  if (result == StartResult::Accepted) {
    *seq = g_channels[idx].seq();
    *duration_ms = stonith::actionDurationMs(kTiming, action);
    // przekaźnik załączamy od razu — czas fazy liczy się od tej chwili
    changed = applyOutputLocked(idx, &event);
  } else {
    *current_action = g_channels[idx].action();
  }
  xSemaphoreGive(g_mutex);

  if (changed) {
    logEvent(event);
  }
  return result;
}

void relaysSnapshot(uint8_t node, stonith::NodeStatus* out) {
  const uint8_t idx = static_cast<uint8_t>(node - 1);
  xSemaphoreTake(g_mutex, portMAX_DELAY);
  const PulseChannel& ch = g_channels[idx];
  const uint32_t now = millis();
  out->node = node;
  out->relay = gpio_get_level(kPins[idx]) != 0;
  out->busy = ch.busy();
  out->action = ch.action();
  out->phase = ch.phase();
  out->seq = ch.seq();
  out->last_action = ch.lastAction();
  out->has_last_action = ch.seq() > 0;
  // przeliczenie chwili przyjęcia (millis, 32 bity) na uptime 64-bitowy
  out->last_action_ms = uptimeMs() - static_cast<uint64_t>(now - ch.lastStartMs());
  xSemaphoreGive(g_mutex);
}
