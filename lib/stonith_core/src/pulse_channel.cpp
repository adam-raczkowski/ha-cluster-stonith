#include "pulse_channel.h"

namespace stonith {

const char* actionName(Action action) {
  switch (action) {
    case Action::Off:
      return "off";
    case Action::On:
      return "on";
    case Action::Reboot:
      return "reboot";
    case Action::None:
      break;
  }
  return "none";
}

const char* phaseName(Phase phase) {
  switch (phase) {
    case Phase::Press:
      return "press";
    case Phase::Pause:
      return "pause";
    case Phase::Press2:
      return "press2";
    case Phase::Idle:
      break;
  }
  return "idle";
}

uint32_t actionDurationMs(const PulseTiming& timing, Action action) {
  switch (action) {
    case Action::Off:
      return timing.off_ms;
    case Action::On:
      return timing.on_ms;
    case Action::Reboot:
      return timing.reboot_press_ms + timing.reboot_pause_ms + timing.reboot_press2_ms;
    case Action::None:
      break;
  }
  return 0;
}

PulseChannel::PulseChannel(const PulseTiming& timing) : timing_(timing) {}

StartResult PulseChannel::start(Action action, uint32_t now_ms) {
  if (action != Action::Off && action != Action::On && action != Action::Reboot) {
    return StartResult::InvalidAction;
  }
  if (busy()) {
    return StartResult::Busy;
  }
  action_ = action;
  ++seq_;
  last_action_ = action;
  last_start_ms_ = now_ms;
  enterPhase(Phase::Press, now_ms);
  return StartResult::Accepted;
}

bool PulseChannel::tick(uint32_t now_ms) {
  if (phase_ == Phase::Idle) {
    return false;
  }
  // Różnica liczb bez znaku jest poprawna także po przepełnieniu licznika.
  if (now_ms - phase_start_ms_ < phaseDurationMs()) {
    return false;
  }
  const bool was_on = relay_on_;
  if (action_ == Action::Reboot && phase_ == Phase::Press) {
    enterPhase(Phase::Pause, now_ms);
  } else if (action_ == Action::Reboot && phase_ == Phase::Pause) {
    enterPhase(Phase::Press2, now_ms);
  } else {
    // koniec off, on lub drugiego wciśnięcia reboot
    action_ = Action::None;
    enterPhase(Phase::Idle, now_ms);
  }
  return relay_on_ != was_on;
}

bool PulseChannel::abort() {
  if (!busy()) {
    return false;
  }
  action_ = Action::None;
  phase_ = Phase::Idle;
  relay_on_ = false;
  return true;
}

uint32_t PulseChannel::phaseDurationMs() const {
  switch (action_) {
    case Action::Off:
      return timing_.off_ms;
    case Action::On:
      return timing_.on_ms;
    case Action::Reboot:
      if (phase_ == Phase::Press) return timing_.reboot_press_ms;
      if (phase_ == Phase::Pause) return timing_.reboot_pause_ms;
      return timing_.reboot_press2_ms;
    case Action::None:
      break;
  }
  return 0;
}

void PulseChannel::enterPhase(Phase phase, uint32_t now_ms) {
  phase_ = phase;
  phase_start_ms_ = now_ms;
  relay_on_ = (phase == Phase::Press || phase == Phase::Press2);
}

}  // namespace stonith
