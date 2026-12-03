// Sterowanie przekaźnikami: bezpieczny start, zadanie impulsów i bezpiecznik.
#pragma once

#include <stdint.h>

#include "api_util.h"
#include "pulse_channel.h"

// MUSI być pierwszym wywołaniem w setup(): oba wyjścia przekaźników OUTPUT LOW.
void relaysSafeInit();

// Uruchamia zadanie maszyny stanów impulsów i bezpiecznik. false = błąd.
bool relaysBegin();

// Przyjęcie akcji dla węzła 1..NODE_COUNT. Przy Accepted przekaźnik jest
// załączany natychmiast, a seq i duration_ms opisują przyjętą akcję.
// Przy Busy current_action to akcja, która zajmuje kanał.
stonith::StartResult relaysRequest(uint8_t node, stonith::Action action, uint32_t* seq,
                                   uint32_t* duration_ms, stonith::Action* current_action);

// Migawka stanu kanału do /status (relay = fizyczny stan pinu).
void relaysSnapshot(uint8_t node, stonith::NodeStatus* out);
