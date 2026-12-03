// Testy bezpiecznika przekaźnika (uruchamiane na PC: pio test -e native).
#include <unity.h>

#include "config.h"
#include "relay_fuse.h"

using namespace stonith;

void setUp() {}
void tearDown() {}

static void test_threshold_guarantees_max_high_time() {
  // Najgorszy przypadek: HIGH zaczyna się tuż po próbce, a wyłączenie następuje
  // jeden okres po przekroczeniu progu — łącznie nie więcej niż 10 s.
  TEST_ASSERT_EQUAL_UINT32(10000, FUSE_MAX_HIGH_MS);
  TEST_ASSERT_TRUE(FUSE_TRIP_AFTER_MS + 2 * FUSE_CHECK_PERIOD_MS <= FUSE_MAX_HIGH_MS);
  // Najdłuższa legalna faza (8 s) z zapasem na okres zadania przekaźników.
  TEST_ASSERT_TRUE(PULSE_OFF_MS + RELAY_TICK_MS < FUSE_TRIP_AFTER_MS);
}

static void test_low_never_trips() {
  RelayFuse fuse(FUSE_TRIP_AFTER_MS);
  for (uint32_t t = 0; t < 60000; t += FUSE_CHECK_PERIOD_MS) {
    TEST_ASSERT_FALSE(fuse.update(false, t));
  }
  TEST_ASSERT_EQUAL_UINT32(0, fuse.tripCount());
}

static void test_legal_pulse_does_not_trip() {
  RelayFuse fuse(FUSE_TRIP_AFTER_MS);
  uint32_t t = 0;
  for (; t <= PULSE_OFF_MS; t += FUSE_CHECK_PERIOD_MS) {
    TEST_ASSERT_FALSE(fuse.update(true, t));
  }
  TEST_ASSERT_FALSE(fuse.update(false, t));
  TEST_ASSERT_FALSE(fuse.tripped());
}

static void test_trips_at_threshold_and_holds_until_low() {
  RelayFuse fuse(FUSE_TRIP_AFTER_MS);
  TEST_ASSERT_FALSE(fuse.update(true, 1000));
  TEST_ASSERT_FALSE(fuse.update(true, 1000 + FUSE_TRIP_AFTER_MS - 1));
  TEST_ASSERT_TRUE(fuse.update(true, 1000 + FUSE_TRIP_AFTER_MS));
  TEST_ASSERT_TRUE(fuse.tripped());
  // dopóki pin jest HIGH, nakaz wymuszenia LOW trwa (jedno zadziałanie)
  TEST_ASSERT_TRUE(fuse.update(true, 1000 + FUSE_TRIP_AFTER_MS + 10));
  TEST_ASSERT_EQUAL_UINT32(1, fuse.tripCount());
  // pin opadł — bezpiecznik wraca do czuwania
  TEST_ASSERT_FALSE(fuse.update(false, 1000 + FUSE_TRIP_AFTER_MS + 20));
  TEST_ASSERT_FALSE(fuse.tripped());
}

static void test_measurement_restarts_after_low() {
  RelayFuse fuse(FUSE_TRIP_AFTER_MS);
  fuse.update(true, 0);
  fuse.update(true, 8000);
  fuse.update(false, 8010);  // koniec impulsu
  TEST_ASSERT_FALSE(fuse.update(true, 9000));  // nowy impuls liczony od nowa
  TEST_ASSERT_FALSE(fuse.update(true, 9000 + FUSE_TRIP_AFTER_MS - 1));
  TEST_ASSERT_TRUE(fuse.update(true, 9000 + FUSE_TRIP_AFTER_MS));
}

static void test_counts_each_episode() {
  RelayFuse fuse(100);
  fuse.update(true, 0);
  fuse.update(true, 100);
  fuse.update(false, 110);
  fuse.update(true, 200);
  fuse.update(true, 300);
  TEST_ASSERT_EQUAL_UINT32(2, fuse.tripCount());
}

static void test_wraparound() {
  RelayFuse fuse(FUSE_TRIP_AFTER_MS);
  const uint32_t start = 0xFFFFFFFFu - 50u;
  TEST_ASSERT_FALSE(fuse.update(true, start));
  TEST_ASSERT_FALSE(fuse.update(true, start + FUSE_TRIP_AFTER_MS - 1u));
  TEST_ASSERT_TRUE(fuse.update(true, start + FUSE_TRIP_AFTER_MS));
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_threshold_guarantees_max_high_time);
  RUN_TEST(test_low_never_trips);
  RUN_TEST(test_legal_pulse_does_not_trip);
  RUN_TEST(test_trips_at_threshold_and_holds_until_low);
  RUN_TEST(test_measurement_restarts_after_low);
  RUN_TEST(test_counts_each_episode);
  RUN_TEST(test_wraparound);
  return UNITY_END();
}
