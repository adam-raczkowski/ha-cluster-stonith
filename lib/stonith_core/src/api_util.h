// Pomocnicze funkcje API HTTP niezależne od Arduino: porównanie tokenu
// w stałym czasie, walidacja parametru node i formatowanie odpowiedzi JSON.
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "pulse_channel.h"

namespace stonith {

// Porównanie tokenu w czasie zależnym wyłącznie od długości oczekiwanego
// tokenu (nie od miejsca pierwszej różnicy) — utrudnia atak czasowy.
bool constantTimeEquals(const char* given, size_t given_len, const char* expected,
                        size_t expected_len);

// Akceptuje dokładnie "1".."node_count" (bez spacji, zer wiodących itp.).
bool parseNodeId(const char* text, uint8_t node_count, uint8_t* node_out);

struct NodeStatus {
  uint8_t node;
  bool relay;  // fizyczny stan pinu: true = HIGH = przycisk wciśnięty
  bool busy;
  Action action;  // bieżąca akcja (None, gdy kanał wolny)
  Phase phase;
  uint32_t seq;  // licznik przyjętych akcji
  Action last_action;
  bool has_last_action;
  uint64_t last_action_ms;  // uptime w chwili przyjęcia ostatniej akcji
};

struct DeviceStatus {
  const char* firmware;
  uint64_t uptime_ms;
  bool link_up;
  const NodeStatus* nodes;
  uint8_t node_count;
};

// Funkcje formatujące zwracają długość tekstu albo -1, gdy bufor jest za mały.
int formatStatusJson(char* buf, size_t size, const DeviceStatus& status);
int formatAcceptedJson(char* buf, size_t size, uint8_t node, Action action, uint32_t seq,
                       uint32_t duration_ms);
int formatBusyJson(char* buf, size_t size, uint8_t node, Action current_action);
int formatErrorJson(char* buf, size_t size, const char* error_code);

}  // namespace stonith
