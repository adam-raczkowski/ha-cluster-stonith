// Maszyna stanów impulsów jednego kanału (jednego przekaźnika / węzła).
//
// Moduł nie zależy od Arduino: czas podaje wywołujący (w firmware — millis()),
// dzięki czemu logikę testujemy na PC. Arytmetyka czasu jest odporna na
// przepełnienie licznika 32-bitowego (różnica liczb bez znaku).
#pragma once

#include <stdint.h>

namespace stonith {

enum class Action : uint8_t { None = 0, Off, On, Reboot };

// Press  — przekaźnik załączony (przycisk wciśnięty),
// Pause  — przerwa między wciśnięciami (tylko reboot),
// Press2 — drugie wciśnięcie (tylko reboot).
enum class Phase : uint8_t { Idle = 0, Press, Pause, Press2 };

enum class StartResult : uint8_t { Accepted = 0, Busy, InvalidAction };

struct PulseTiming {
  uint32_t off_ms;
  uint32_t on_ms;
  uint32_t reboot_press_ms;
  uint32_t reboot_pause_ms;
  uint32_t reboot_press2_ms;
};

const char* actionName(Action action);
const char* phaseName(Phase phase);

// Łączny czas akcji (dla reboot: wciśnięcie + przerwa + wciśnięcie).
uint32_t actionDurationMs(const PulseTiming& timing, Action action);

class PulseChannel {
 public:
  explicit PulseChannel(const PulseTiming& timing);

  // Przyjęcie nowej akcji. Kanał zajęty → Busy, stan bez zmian.
  // Po przyjęciu przekaźnik ma być załączony od razu (relayOn() == true).
  StartResult start(Action action, uint32_t now_ms);

  // Przesuwa maszynę stanów. Każda faza trwa co najmniej swój nominalny czas,
  // liczony od chwili faktycznego wejścia w fazę. Zwraca true, gdy zmienił się
  // żądany stan przekaźnika.
  bool tick(uint32_t now_ms);

  // Natychmiastowe przerwanie akcji (używa go bezpiecznik). Zwraca true,
  // gdy kanał był zajęty.
  bool abort();

  bool relayOn() const { return relay_on_; }
  bool busy() const { return phase_ != Phase::Idle; }
  Action action() const { return action_; }
  Phase phase() const { return phase_; }
  // Licznik przyjętych akcji (od startu urządzenia).
  uint32_t seq() const { return seq_; }
  Action lastAction() const { return last_action_; }
  // Czas przyjęcia ostatniej akcji (w jednostkach zegara wywołującego).
  uint32_t lastStartMs() const { return last_start_ms_; }

 private:
  uint32_t phaseDurationMs() const;
  void enterPhase(Phase phase, uint32_t now_ms);

  PulseTiming timing_;
  Action action_ = Action::None;
  Phase phase_ = Phase::Idle;
  bool relay_on_ = false;
  uint32_t phase_start_ms_ = 0;
  uint32_t seq_ = 0;
  Action last_action_ = Action::None;
  uint32_t last_start_ms_ = 0;
};

}  // namespace stonith
