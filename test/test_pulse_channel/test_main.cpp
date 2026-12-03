// Testy maszyny stanów impulsów (uruchamiane na PC: pio test -e native).
#include <unity.h>

#include "config.h"
#include "pulse_channel.h"

using namespace stonith;

static const PulseTiming kTiming = {PULSE_OFF_MS, PULSE_ON_MS, PULSE_REBOOT_PRESS_MS,
                                    PULSE_REBOOT_PAUSE_MS, PULSE_REBOOT_PRESS2_MS};

void setUp() {}
void tearDown() {}

// Czasy impulsów zgodne ze specyfikacją.
static void test_spec_timings() {
  TEST_ASSERT_EQUAL_UINT32(8000, PULSE_OFF_MS);
  TEST_ASSERT_EQUAL_UINT32(400, PULSE_ON_MS);
  TEST_ASSERT_EQUAL_UINT32(8000, PULSE_REBOOT_PRESS_MS);
  TEST_ASSERT_EQUAL_UINT32(5000, PULSE_REBOOT_PAUSE_MS);
  TEST_ASSERT_EQUAL_UINT32(400, PULSE_REBOOT_PRESS2_MS);
  TEST_ASSERT_EQUAL_UINT32(8000, actionDurationMs(kTiming, Action::Off));
  TEST_ASSERT_EQUAL_UINT32(400, actionDurationMs(kTiming, Action::On));
  TEST_ASSERT_EQUAL_UINT32(13400, actionDurationMs(kTiming, Action::Reboot));
  TEST_ASSERT_EQUAL_UINT32(0, actionDurationMs(kTiming, Action::None));
}

static void test_initial_state_is_safe() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.busy());
  TEST_ASSERT_EQUAL(Action::None, ch.action());
  TEST_ASSERT_EQUAL(Phase::Idle, ch.phase());
  TEST_ASSERT_EQUAL_UINT32(0, ch.seq());
  TEST_ASSERT_EQUAL(Action::None, ch.lastAction());
  // tick bez akcji nic nie zmienia
  TEST_ASSERT_FALSE(ch.tick(123456));
  TEST_ASSERT_FALSE(ch.relayOn());
}

static void test_off_pulse_8000ms() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::Off, 1000));
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_TRUE(ch.busy());
  TEST_ASSERT_EQUAL(Phase::Press, ch.phase());
  TEST_ASSERT_FALSE(ch.tick(1000 + 7999));
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_TRUE(ch.tick(1000 + 8000));
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.busy());
  TEST_ASSERT_EQUAL(Action::None, ch.action());
  TEST_ASSERT_EQUAL(Action::Off, ch.lastAction());
}

static void test_on_pulse_400ms() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::On, 50));
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.tick(50 + 399));
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_TRUE(ch.tick(50 + 400));
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.busy());
}

static void test_reboot_sequence() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::Reboot, 0));
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_EQUAL(Phase::Press, ch.phase());

  TEST_ASSERT_FALSE(ch.tick(7999));
  TEST_ASSERT_TRUE(ch.tick(8000));  // koniec pierwszego wciśnięcia
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_TRUE(ch.busy());  // przerwa to nadal zajęty kanał
  TEST_ASSERT_EQUAL(Phase::Pause, ch.phase());
  TEST_ASSERT_EQUAL(Action::Reboot, ch.action());

  TEST_ASSERT_FALSE(ch.tick(8000 + 4999));
  TEST_ASSERT_TRUE(ch.tick(8000 + 5000));  // drugie wciśnięcie
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_EQUAL(Phase::Press2, ch.phase());

  TEST_ASSERT_FALSE(ch.tick(13000 + 399));
  TEST_ASSERT_TRUE(ch.tick(13000 + 400));
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.busy());
  TEST_ASSERT_EQUAL(Phase::Idle, ch.phase());
}

// Spóźniony tick: faza nigdy nie jest krótsza od nominalnej, a kolejna faza
// liczy się od faktycznej chwili przejścia.
static void test_late_tick_never_shortens_phase() {
  PulseChannel ch(kTiming);
  ch.start(Action::Reboot, 0);
  TEST_ASSERT_TRUE(ch.tick(8020));  // tick spóźniony o 20 ms
  TEST_ASSERT_EQUAL(Phase::Pause, ch.phase());
  TEST_ASSERT_FALSE(ch.tick(8020 + 4999));
  TEST_ASSERT_EQUAL(Phase::Pause, ch.phase());
  TEST_ASSERT_TRUE(ch.tick(8020 + 5000));
  TEST_ASSERT_EQUAL(Phase::Press2, ch.phase());
}

// Bardzo spóźniony tick przechodzi tylko o jedną fazę — przerwa nie zostaje pominięta.
static void test_very_late_tick_advances_one_phase() {
  PulseChannel ch(kTiming);
  ch.start(Action::Reboot, 0);
  ch.tick(60000);
  TEST_ASSERT_EQUAL(Phase::Pause, ch.phase());
  TEST_ASSERT_FALSE(ch.relayOn());
}

static void test_busy_channel_rejects_new_action() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::Off, 0));
  TEST_ASSERT_EQUAL_UINT32(1, ch.seq());
  TEST_ASSERT_EQUAL(StartResult::Busy, ch.start(Action::On, 100));
  TEST_ASSERT_EQUAL(StartResult::Busy, ch.start(Action::Off, 100));
  // odrzucenie nie zmienia stanu ani licznika
  TEST_ASSERT_EQUAL_UINT32(1, ch.seq());
  TEST_ASSERT_EQUAL(Action::Off, ch.action());
  TEST_ASSERT_EQUAL_UINT32(0, ch.lastStartMs());
  // w przerwie reboot kanał też jest zajęty
  ch.tick(8000);
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::Reboot, 9000));
  ch.tick(17000);
  TEST_ASSERT_EQUAL(Phase::Pause, ch.phase());
  TEST_ASSERT_EQUAL(StartResult::Busy, ch.start(Action::On, 17001));
}

static void test_invalid_action_rejected() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_EQUAL(StartResult::InvalidAction, ch.start(Action::None, 0));
  TEST_ASSERT_FALSE(ch.busy());
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_EQUAL_UINT32(0, ch.seq());
}

static void test_seq_and_last_action() {
  PulseChannel ch(kTiming);
  ch.start(Action::On, 100);
  TEST_ASSERT_EQUAL_UINT32(1, ch.seq());
  TEST_ASSERT_EQUAL_UINT32(100, ch.lastStartMs());
  ch.tick(500);
  ch.start(Action::Off, 600);
  TEST_ASSERT_EQUAL_UINT32(2, ch.seq());
  TEST_ASSERT_EQUAL(Action::Off, ch.lastAction());
  TEST_ASSERT_EQUAL_UINT32(600, ch.lastStartMs());
}

static void test_channels_are_independent() {
  PulseChannel ch1(kTiming);
  PulseChannel ch2(kTiming);
  ch1.start(Action::Off, 0);
  TEST_ASSERT_FALSE(ch2.busy());
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch2.start(Action::On, 10));
  ch1.tick(410);
  ch2.tick(410);
  TEST_ASSERT_TRUE(ch1.relayOn());
  TEST_ASSERT_FALSE(ch2.relayOn());
  TEST_ASSERT_EQUAL_UINT32(1, ch1.seq());
  TEST_ASSERT_EQUAL_UINT32(1, ch2.seq());
}

// millis() przepełnia się po ok. 49,7 dnia — impuls musi trwać poprawnie.
static void test_millis_wraparound() {
  PulseChannel ch(kTiming);
  const uint32_t start = 0xFFFFFFFFu - 100u;
  ch.start(Action::Off, start);
  TEST_ASSERT_FALSE(ch.tick(start + 7999u));  // po przepełnieniu
  TEST_ASSERT_TRUE(ch.relayOn());
  TEST_ASSERT_TRUE(ch.tick(start + 8000u));
  TEST_ASSERT_FALSE(ch.relayOn());
}

static void test_abort_returns_to_safe_state() {
  PulseChannel ch(kTiming);
  TEST_ASSERT_FALSE(ch.abort());
  ch.start(Action::Off, 0);
  TEST_ASSERT_TRUE(ch.abort());
  TEST_ASSERT_FALSE(ch.relayOn());
  TEST_ASSERT_FALSE(ch.busy());
  TEST_ASSERT_EQUAL(Action::None, ch.action());
  TEST_ASSERT_FALSE(ch.tick(20000));
  TEST_ASSERT_FALSE(ch.relayOn());
  // po przerwaniu kanał przyjmuje nowe akcje
  TEST_ASSERT_EQUAL(StartResult::Accepted, ch.start(Action::On, 20000));
  TEST_ASSERT_EQUAL_UINT32(2, ch.seq());
}

static void test_names() {
  TEST_ASSERT_EQUAL_STRING("off", actionName(Action::Off));
  TEST_ASSERT_EQUAL_STRING("on", actionName(Action::On));
  TEST_ASSERT_EQUAL_STRING("reboot", actionName(Action::Reboot));
  TEST_ASSERT_EQUAL_STRING("none", actionName(Action::None));
  TEST_ASSERT_EQUAL_STRING("idle", phaseName(Phase::Idle));
  TEST_ASSERT_EQUAL_STRING("press", phaseName(Phase::Press));
  TEST_ASSERT_EQUAL_STRING("pause", phaseName(Phase::Pause));
  TEST_ASSERT_EQUAL_STRING("press2", phaseName(Phase::Press2));
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_spec_timings);
  RUN_TEST(test_initial_state_is_safe);
  RUN_TEST(test_off_pulse_8000ms);
  RUN_TEST(test_on_pulse_400ms);
  RUN_TEST(test_reboot_sequence);
  RUN_TEST(test_late_tick_never_shortens_phase);
  RUN_TEST(test_very_late_tick_advances_one_phase);
  RUN_TEST(test_busy_channel_rejects_new_action);
  RUN_TEST(test_invalid_action_rejected);
  RUN_TEST(test_seq_and_last_action);
  RUN_TEST(test_channels_are_independent);
  RUN_TEST(test_millis_wraparound);
  RUN_TEST(test_abort_returns_to_safe_state);
  RUN_TEST(test_names);
  return UNITY_END();
}
