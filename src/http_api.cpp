// API HTTP urządzenia STONITH.
//
//   POST /off?node=N | /on?node=N | /reboot?node=N   → 202 {node, action, seq, duration_ms}
//   GET  /status                                      → 200 {firmware, uptime_ms, link, nodes[...]}
//
// Kolejność kontroli: 401 (brak/zły X-Auth-Token) → 404 (nieznana ścieżka)
// → 405 (zła metoda) → 400 (zły node) → 409 (kanał zajęty) → 202.
// Przy każdym błędzie żaden przekaźnik nie jest ruszany.
#include "http_api.h"

#include <Arduino.h>
#include <WebServer.h>

#include "api_util.h"
#include "auth_token.h"
#include "config.h"
#include "log.h"
#include "net.h"
#include "relays.h"

using stonith::Action;
using stonith::StartResult;

namespace {

WebServer g_server(HTTP_PORT);
const char* kCollectedHeaders[] = {"X-Auth-Token"};
constexpr char kContentType[] = "application/json";

// Kopia tekstu do logu: tylko drukowalne ASCII, reszta jako '?', z obcięciem.
// Chroni log przed wstrzyknięciem znaków sterujących przez klienta.
void sanitize(const String& in, char* out, size_t size) {
  size_t j = 0;
  for (size_t i = 0; i < in.length() && j + 1 < size; ++i) {
    const char c = in[i];
    out[j++] = (c > 0x20 && c < 0x7F) ? c : '?';
  }
  out[j] = '\0';
}

// Log żądania: metoda, ścieżka (+ parametr node), IP klienta, kod odpowiedzi.
// Tokenu nie logujemy.
void logRequest(int code) {
  char path[64];
  sanitize(g_server.uri(), path, sizeof(path));
  char query[24] = "";
  if (g_server.hasArg("node")) {
    char node[12];
    sanitize(g_server.arg("node"), node, sizeof(node));
    snprintf(query, sizeof(query), "?node=%s", node);
  }
  logMsg("HTTP %s %s%s klient %s -> %d", http_method_str(g_server.method()), path, query,
         g_server.client().remoteIP().toString().c_str(), code);
}

void reply(int code, const char* body, const char* allow = nullptr) {
  if (allow != nullptr) {
    g_server.sendHeader("Allow", allow);
  }
  g_server.sendHeader("Cache-Control", "no-store");
  g_server.send(code, kContentType, body);
  logRequest(code);
}

void replyError(int code, const char* error_code, const char* allow = nullptr) {
  char body[64];
  stonith::formatErrorJson(body, sizeof(body), error_code);
  reply(code, body, allow);
}

bool authorized() {
  const String token = g_server.header("X-Auth-Token");
  return stonith::constantTimeEquals(token.c_str(), token.length(), kAuthToken, kAuthTokenLen);
}

void handleAction(Action action) {
  if (!authorized()) {
    replyError(401, "unauthorized");
    return;
  }
  if (g_server.method() != HTTP_POST) {
    replyError(405, "method_not_allowed", "POST");
    return;
  }
  uint8_t node = 0;
  if (!stonith::parseNodeId(g_server.arg("node").c_str(), NODE_COUNT, &node)) {
    replyError(400, "bad_node");
    return;
  }

  uint32_t seq = 0;
  uint32_t duration_ms = 0;
  Action current = Action::None;
  const StartResult result = relaysRequest(node, action, &seq, &duration_ms, &current);
  char body[128];
  switch (result) {
    case StartResult::Accepted:
      stonith::formatAcceptedJson(body, sizeof(body), node, action, seq, duration_ms);
      reply(202, body);
      return;
    case StartResult::Busy:
      stonith::formatBusyJson(body, sizeof(body), node, current);
      reply(409, body);
      return;
    case StartResult::InvalidAction:
      break;
  }
  replyError(400, "bad_action");
}

void handleStatus() {
  if (!authorized()) {
    replyError(401, "unauthorized");
    return;
  }
  if (g_server.method() != HTTP_GET) {
    replyError(405, "method_not_allowed", "GET");
    return;
  }
  stonith::NodeStatus nodes[NODE_COUNT];
  for (uint8_t i = 0; i < NODE_COUNT; ++i) {
    relaysSnapshot(static_cast<uint8_t>(i + 1), &nodes[i]);
  }
  const stonith::DeviceStatus status = {FIRMWARE_VERSION, uptimeMs(), netLinkUp(), nodes,
                                        NODE_COUNT};
  char body[640];
  if (stonith::formatStatusJson(body, sizeof(body), status) < 0) {
    replyError(500, "internal");
    return;
  }
  reply(200, body);
}

void handleNotFound() {
  if (!authorized()) {
    replyError(401, "unauthorized");
    return;
  }
  replyError(404, "not_found");
}

}  // namespace

void httpBegin() {
  g_server.on("/off", HTTP_ANY, [] { handleAction(Action::Off); });
  g_server.on("/on", HTTP_ANY, [] { handleAction(Action::On); });
  g_server.on("/reboot", HTTP_ANY, [] { handleAction(Action::Reboot); });
  g_server.on("/status", HTTP_ANY, handleStatus);
  g_server.onNotFound(handleNotFound);
  g_server.collectHeaders(kCollectedHeaders, 1);
  g_server.begin();
  logMsg("HTTP: API nasłuchuje na porcie %u", HTTP_PORT);
}

void httpLoop() { g_server.handleClient(); }

void httpRestart() {
  g_server.stop();
  g_server.begin();
  logMsg("HTTP: gniazdo nasłuchujące otwarte ponownie");
}
