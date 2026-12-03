// Testy funkcji pomocniczych API (uruchamiane na PC: pio test -e native).
#include <string.h>
#include <unity.h>

#include "api_util.h"

using namespace stonith;

void setUp() {}
void tearDown() {}

static bool eq(const char* given, const char* expected) {
  return constantTimeEquals(given, strlen(given), expected, strlen(expected));
}

static void test_constant_time_equals() {
  const char* token = "0123456789abcdef0123456789abcdef";
  TEST_ASSERT_TRUE(eq(token, token));
  TEST_ASSERT_FALSE(eq("0123456789abcdef0123456789abcdeX", token));  // ostatni znak
  TEST_ASSERT_FALSE(eq("X123456789abcdef0123456789abcdef", token));  // pierwszy znak
  TEST_ASSERT_FALSE(eq("0123456789abcdef", token));                  // prefiks
  TEST_ASSERT_FALSE(eq("0123456789abcdef0123456789abcdef0", token)); // dłuższy
  TEST_ASSERT_FALSE(eq("", token));
  TEST_ASSERT_FALSE(constantTimeEquals(nullptr, 0, token, strlen(token)));
}

static void test_parse_node_id() {
  uint8_t node = 0;
  TEST_ASSERT_TRUE(parseNodeId("1", 2, &node));
  TEST_ASSERT_EQUAL_UINT8(1, node);
  TEST_ASSERT_TRUE(parseNodeId("2", 2, &node));
  TEST_ASSERT_EQUAL_UINT8(2, node);
  const char* bad[] = {"", "0", "3", "01", "1 ", " 1", "+1", "-1", "x", "12", "1\n"};
  for (const char* text : bad) {
    TEST_ASSERT_FALSE_MESSAGE(parseNodeId(text, 2, &node), text);
  }
  TEST_ASSERT_FALSE(parseNodeId(nullptr, 2, &node));
}

static NodeStatus makeNode(uint8_t id) {
  NodeStatus n{};
  n.node = id;
  n.action = Action::None;
  n.phase = Phase::Idle;
  n.last_action = Action::None;
  return n;
}

static void test_status_json_format() {
  NodeStatus nodes[2] = {makeNode(1), makeNode(2)};
  nodes[0].relay = true;
  nodes[0].busy = true;
  nodes[0].action = Action::Reboot;
  nodes[0].phase = Phase::Press;
  nodes[0].seq = 3;
  nodes[0].last_action = Action::Reboot;
  nodes[0].has_last_action = true;
  nodes[0].last_action_ms = 5000000000ULL;  // > 32 bity
  const DeviceStatus st = {"1.0.0", 5000000123ULL, true, nodes, 2};
  char buf[512];
  const int len = formatStatusJson(buf, sizeof(buf), st);
  TEST_ASSERT_EQUAL_STRING(
      "{\"firmware\":\"1.0.0\",\"uptime_ms\":5000000123,\"link\":\"up\",\"nodes\":["
      "{\"node\":1,\"relay\":true,\"busy\":true,\"action\":\"reboot\",\"phase\":\"press\","
      "\"seq\":3,\"last_action\":\"reboot\",\"last_action_ms\":5000000000},"
      "{\"node\":2,\"relay\":false,\"busy\":false,\"action\":\"none\",\"phase\":\"idle\","
      "\"seq\":0,\"last_action\":\"none\",\"last_action_ms\":null}]}",
      buf);
  TEST_ASSERT_EQUAL_INT(static_cast<int>(strlen(buf)), len);
}

static void test_status_json_buffer_too_small() {
  NodeStatus nodes[2] = {makeNode(1), makeNode(2)};
  const DeviceStatus st = {"1.0.0", 1, false, nodes, 2};
  char buf[64];
  TEST_ASSERT_EQUAL_INT(-1, formatStatusJson(buf, sizeof(buf), st));
}

static void test_small_json_responses() {
  char buf[128];
  formatAcceptedJson(buf, sizeof(buf), 2, Action::Reboot, 7, 13400);
  TEST_ASSERT_EQUAL_STRING("{\"node\":2,\"action\":\"reboot\",\"seq\":7,\"duration_ms\":13400}",
                           buf);
  formatBusyJson(buf, sizeof(buf), 1, Action::Off);
  TEST_ASSERT_EQUAL_STRING("{\"error\":\"busy\",\"node\":1,\"action\":\"off\"}", buf);
  formatErrorJson(buf, sizeof(buf), "unauthorized");
  TEST_ASSERT_EQUAL_STRING("{\"error\":\"unauthorized\"}", buf);
  TEST_ASSERT_EQUAL_INT(-1, formatErrorJson(buf, 5, "unauthorized"));
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_constant_time_equals);
  RUN_TEST(test_parse_node_id);
  RUN_TEST(test_status_json_format);
  RUN_TEST(test_status_json_buffer_too_small);
  RUN_TEST(test_small_json_responses);
  return UNITY_END();
}
