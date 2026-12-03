#include "api_util.h"

#include <inttypes.h>
#include <stdarg.h>
#include <stdio.h>

namespace stonith {

bool constantTimeEquals(const char* given, size_t given_len, const char* expected,
                        size_t expected_len) {
  // volatile: kompilator nie może skrócić pętli po wykryciu pierwszej różnicy.
  volatile uint8_t diff = (given_len == expected_len) ? 0 : 1;
  for (size_t i = 0; i < expected_len; ++i) {
    // Dla krótszego tokenu porównujemy z zerami — liczba iteracji bez zmian.
    const uint8_t g = (i < given_len) ? static_cast<uint8_t>(given[i]) : 0;
    diff = diff | (g ^ static_cast<uint8_t>(expected[i]));
  }
  return diff == 0;
}

bool parseNodeId(const char* text, uint8_t node_count, uint8_t* node_out) {
  if (text == nullptr || node_count == 0 || node_count > 9) {
    return false;
  }
  if (text[0] < '1' || text[0] > static_cast<char>('0' + node_count) || text[1] != '\0') {
    return false;
  }
  *node_out = static_cast<uint8_t>(text[0] - '0');
  return true;
}

namespace {

// Bufor z dopisywaniem i wykrywaniem przepełnienia.
class JsonWriter {
 public:
  JsonWriter(char* buf, size_t size) : buf_(buf), size_(size) {
    if (size_ > 0) buf_[0] = '\0';
  }

  void append(const char* fmt, ...) __attribute__((format(printf, 2, 3))) {
    if (overflow_) return;
    va_list args;
    va_start(args, fmt);
    const int n = vsnprintf(buf_ + len_, size_ - len_, fmt, args);
    va_end(args);
    if (n < 0 || static_cast<size_t>(n) >= size_ - len_) {
      overflow_ = true;
      return;
    }
    len_ += static_cast<size_t>(n);
  }

  int result() const { return overflow_ ? -1 : static_cast<int>(len_); }

 private:
  char* buf_;
  size_t size_;
  size_t len_ = 0;
  bool overflow_ = (size_ == 0);
};

const char* boolName(bool value) { return value ? "true" : "false"; }

}  // namespace

int formatStatusJson(char* buf, size_t size, const DeviceStatus& status) {
  JsonWriter w(buf, size);
  w.append("{\"firmware\":\"%s\",\"uptime_ms\":%" PRIu64 ",\"link\":\"%s\",\"nodes\":[",
           status.firmware, status.uptime_ms, status.link_up ? "up" : "down");
  for (uint8_t i = 0; i < status.node_count; ++i) {
    const NodeStatus& n = status.nodes[i];
    w.append("%s{\"node\":%u,\"relay\":%s,\"busy\":%s,\"action\":\"%s\",\"phase\":\"%s\","
             "\"seq\":%" PRIu32 ",\"last_action\":\"%s\",\"last_action_ms\":",
             i == 0 ? "" : ",", static_cast<unsigned>(n.node), boolName(n.relay),
             boolName(n.busy), actionName(n.action), phaseName(n.phase), n.seq,
             actionName(n.has_last_action ? n.last_action : Action::None));
    if (n.has_last_action) {
      w.append("%" PRIu64 "}", n.last_action_ms);
    } else {
      w.append("null}");
    }
  }
  w.append("]}");
  return w.result();
}

int formatAcceptedJson(char* buf, size_t size, uint8_t node, Action action, uint32_t seq,
                       uint32_t duration_ms) {
  JsonWriter w(buf, size);
  w.append("{\"node\":%u,\"action\":\"%s\",\"seq\":%" PRIu32 ",\"duration_ms\":%" PRIu32 "}",
           static_cast<unsigned>(node), actionName(action), seq, duration_ms);
  return w.result();
}

int formatBusyJson(char* buf, size_t size, uint8_t node, Action current_action) {
  JsonWriter w(buf, size);
  w.append("{\"error\":\"busy\",\"node\":%u,\"action\":\"%s\"}", static_cast<unsigned>(node),
           actionName(current_action));
  return w.result();
}

int formatErrorJson(char* buf, size_t size, const char* error_code) {
  JsonWriter w(buf, size);
  w.append("{\"error\":\"%s\"}", error_code);
  return w.result();
}

}  // namespace stonith
