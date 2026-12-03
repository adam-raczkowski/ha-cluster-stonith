#include "log.h"

#include <Arduino.h>
#include <esp_timer.h>
#include <inttypes.h>
#include <stdarg.h>

namespace {

void writeLine(uint64_t at_ms, const char* fmt, va_list args) {
  char line[256];
  constexpr size_t kMax = sizeof(line) - 2;  // miejsce na "\r\n"
  const int n = snprintf(line, kMax, "[%10" PRIu64 " ms] ", at_ms);
  size_t len = (n > 0) ? static_cast<size_t>(n) : 0;
  if (len < kMax - 1) {
    const int m = vsnprintf(line + len, kMax - len, fmt, args);
    if (m > 0) {
      // przy obcięciu vsnprintf zapisał kMax - len - 1 znaków
      len += min(static_cast<size_t>(m), kMax - len - 1);
    }
  } else {
    len = kMax - 1;
  }
  line[len++] = '\r';
  line[len++] = '\n';
  // Jedno wywołanie write na linię: sterownik UART ma własną blokadę,
  // więc linie z różnych zadań nie przeplatają się.
  Serial.write(reinterpret_cast<const uint8_t*>(line), len);
}

}  // namespace

void logInit() {
  // Bufor nadawczy: log nie blokuje zadań, dopóki UART nadąża.
  Serial.setTxBufferSize(2048);
  Serial.begin(115200);
}

uint64_t uptimeMs() { return static_cast<uint64_t>(esp_timer_get_time() / 1000); }

void logMsg(const char* fmt, ...) {
  va_list args;
  va_start(args, fmt);
  writeLine(uptimeMs(), fmt, args);
  va_end(args);
}

void logAt(uint64_t at_ms, const char* fmt, ...) {
  va_list args;
  va_start(args, fmt);
  writeLine(at_ms, fmt, args);
  va_end(args);
}
