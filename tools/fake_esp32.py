#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Symulator API firmware urządzenia STONITH (ESP32 + W5500).

Odtwarza zachowanie firmware z punktu widzenia sieci: te same ścieżki, kody
odpowiedzi i pola JSON (patrz src/http_api.cpp i lib/stonith_core/src/api_util.cpp).
Służy do testów agenta fence_esp32 i do ręcznych prób z curl bez sprzętu:

    python3 tools/fake_esp32.py --port 8080 --token sekret --time-scale 0.1
    curl -H 'X-Auth-Token: sekret' http://127.0.0.1:8080/status

W testach używany jako klasa FakeESP32 — pozwala wstrzykiwać awarie
(opóźnione lub zgubione odpowiedzi, zajęty kanał, restart urządzenia).
"""

import argparse
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

FIRMWARE = "fake-1.0.0"

# Fazy akcji jak w firmware (include/config.h): (nazwa fazy, czas w ms, przekaźnik HIGH?)
PHASES = {
    "off": [("press", 8000, True)],
    "on": [("press", 400, True)],
    "reboot": [("press", 8000, True), ("pause", 5000, False), ("press2", 400, True)],
}


class Channel:
    def __init__(self):
        self.seq = 0
        self.action = None  # bieżąca akcja albo None
        self.phases = []  # [(nazwa, czas w s, HIGH?)] bieżącej akcji (już przeskalowane)
        self.started = 0.0
        self.last_action = None
        self.last_action_ms = None


class FakeESP32:
    def __init__(self, token, host="127.0.0.1", port=0, time_scale=1.0, verbose=False):
        self.token = token
        self.host = host
        self.port = port
        self.time_scale = time_scale
        self.verbose = verbose
        self.lock = threading.Lock()
        self._boot = time.monotonic()
        # „uptime” startuje od dużej wartości, by restart był jednoznacznie widoczny
        self._boot_offset_ms = 100000
        self.channels = {1: Channel(), 2: Channel()}
        self.link_up = True
        # dziennik żądań: słowniki {method, path, node, code}
        self.requests = []

        # --- wstrzykiwanie awarii (używane przez testy) ---
        self.action_response_delay = 0.0  # akcja przyjęta od razu, odpowiedź 202 opóźniona (s)
        self.drop_actions = 0  # tyle kolejnych POST akcji: zerwanie połączenia BEZ przyjęcia
        self.restart_after_accept = False  # pierwszy GET /status po przyjęciu → restart urządzenia
        self.on_pulse_end = None  # wywołanie (node, action) po zakończeniu akcji
        self._restart_armed = False

        self._server = None
        self._thread = None

    # --- cykl życia serwera ---

    def start(self):
        handler = type("Handler", (_Handler,), {"fake": self})
        self._server = ThreadingHTTPServer((self.host, self.port), handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    # --- stan urządzenia ---

    def uptime_ms(self):
        return int((time.monotonic() - self._boot) * 1000) + self._boot_offset_ms

    def simulate_restart(self):
        """Jak restart ESP32: liczniki seq od zera, uptime od zera, przekaźniki LOW."""
        with self.lock:
            self._boot = time.monotonic()
            self._boot_offset_ms = 0
            self.channels = {1: Channel(), 2: Channel()}

    def occupy(self, node, action, seconds):
        """Zajmuje kanał akcją trwającą podaną liczbę sekund (do testów 409)."""
        with self.lock:
            ch = self.channels[node]
            ch.seq += 1
            ch.action = action
            ch.phases = [("press", seconds, True)]
            ch.started = time.monotonic()
            ch.last_action = action
            ch.last_action_ms = self.uptime_ms()

    def accepted_actions(self):
        return [r for r in self.requests if r["code"] == 202]

    def _state(self, node):
        """Przesuwa symulację kanału i zwraca (busy, akcja, faza, relay). Wołać z blokadą."""
        ch = self.channels[node]
        if ch.action is None:
            return False, "none", "idle", False
        elapsed = time.monotonic() - ch.started
        boundary = 0.0
        for name, duration, high in ch.phases:
            boundary += duration
            if elapsed < boundary:
                return True, ch.action, name, high
        finished = ch.action
        ch.action = None
        ch.phases = []
        if self.on_pulse_end is not None:
            self.on_pulse_end(node, finished)
        return False, "none", "idle", False

    def start_action(self, node, action):
        """Zwraca (kod, JSON) jak firmware: 202 albo 409."""
        with self.lock:
            busy, current, _, _ = self._state(node)
            if busy:
                return 409, {"error": "busy", "node": node, "action": current}
            ch = self.channels[node]
            ch.seq += 1
            ch.action = action
            ch.phases = [(n, ms / 1000.0 * self.time_scale, h) for n, ms, h in PHASES[action]]
            ch.started = time.monotonic()
            ch.last_action = action
            ch.last_action_ms = self.uptime_ms()
            if self.restart_after_accept:
                self._restart_armed = True
            duration = sum(ms for _, ms, _ in PHASES[action])
            return 202, {"node": node, "action": action, "seq": ch.seq, "duration_ms": duration}

    def status(self):
        if self._restart_armed:
            self._restart_armed = False
            self.restart_after_accept = False
            self.simulate_restart()
        with self.lock:
            nodes = []
            for node in sorted(self.channels):
                busy, action, phase, relay = self._state(node)
                ch = self.channels[node]
                nodes.append({
                    "node": node,
                    "relay": relay,
                    "busy": busy,
                    "action": action,
                    "phase": phase,
                    "seq": ch.seq,
                    "last_action": ch.last_action or "none",
                    "last_action_ms": ch.last_action_ms,
                })
            return {"firmware": FIRMWARE, "uptime_ms": self.uptime_ms(),
                    "link": "up" if self.link_up else "down", "nodes": nodes}


class _Handler(BaseHTTPRequestHandler):
    fake = None  # ustawiane przez FakeESP32.start()
    server_version = "fake-esp32"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):
        if self.fake.verbose:
            super().log_message(fmt, *args)

    def _send(self, code, body, allow=None, delay=0.0):
        url = urlsplit(self.path)
        node = parse_qs(url.query).get("node", [None])[0]
        self.fake.requests.append({"method": self.command, "path": url.path, "node": node,
                                   "code": code})
        if delay:
            time.sleep(delay)
        payload = json.dumps(body, separators=(",", ":")).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            if allow:
                self.send_header("Allow", allow)
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass  # klient już zrezygnował (test timeoutu)

    def _handle(self):
        fake = self.fake
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(min(length, 4096))
        url = urlsplit(self.path)
        token = self.headers.get("X-Auth-Token") or ""
        if not hmac.compare_digest(token.encode(), fake.token.encode()):
            self._send(401, {"error": "unauthorized"})
            return
        if url.path in ("/off", "/on", "/reboot"):
            if self.command != "POST":
                self._send(405, {"error": "method_not_allowed"}, allow="POST")
                return
            values = parse_qs(url.query, keep_blank_values=True).get("node", [])
            if len(values) < 1 or values[0] not in ("1", "2"):
                self._send(400, {"error": "bad_node"})
                return
            if fake.drop_actions > 0:
                # zgubiona odpowiedź: akcja NIE przyjęta, połączenie zamknięte bez odpowiedzi
                fake.drop_actions -= 1
                fake.requests.append({"method": self.command, "path": url.path,
                                      "node": values[0], "code": None})
                self.close_connection = True
                return
            code, body = fake.start_action(int(values[0]), url.path[1:])
            self._send(code, body, delay=fake.action_response_delay if code == 202 else 0.0)
            return
        if url.path == "/status":
            if self.command != "GET":
                self._send(405, {"error": "method_not_allowed"}, allow="GET")
                return
            self._send(200, fake.status())
            return
        self._send(404, {"error": "not_found"})

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _handle


def main():
    parser = argparse.ArgumentParser(description="Symulator API urządzenia STONITH (ESP32)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--token", required=True)
    parser.add_argument("--time-scale", type=float, default=1.0,
                        help="mnożnik czasów impulsów (np. 0.1 = 10× szybciej)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    fake = FakeESP32(args.token, args.host, args.port, args.time_scale, verbose=True)
    fake.start()
    print("fake_esp32 nasłuchuje na http://%s:%d (Ctrl+C kończy)" % (args.host, fake.port))
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        fake.stop()


if __name__ == "__main__":
    main()
