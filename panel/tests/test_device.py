# -*- coding: utf-8 -*-
"""Testy modułu device: klient API ESP32, ping, odczyt tokenu.

Urządzenie udaje symulator tools/fake_esp32.py (te same kody i pola JSON co firmware),
a odpowiedzi, których symulator nie umie wysłać (śmieci, cisza) — serwer zastępczy.
"""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import support
from fake_esp32 import FakeESP32
from stonith_panel import device
from stonith_panel.device import Device, DeviceError, ping, read_token

TOKEN = support.TOKEN
TIME_SCALE = 0.01  # impulsy symulatora 100× krótsze (off: 80 ms)


class StubServer:
    """Serwer HTTP odpowiadający zawsze tym samym (kod, treść); zapamiętuje żądania."""

    def __init__(self, code, body):
        stub = self
        self.code, self.body, self.seen = code, body, []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                stub.seen.append({"method": self.command, "path": self.path,
                                  "headers": dict(self.headers.items()),
                                  "body": self.rfile.read(length)})
                self.send_response(stub.code)
                self.send_header("Content-Length", str(len(stub.body)))
                self.end_headers()
                self.wfile.write(stub.body)

            do_GET = do_POST = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class FakeCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeESP32(TOKEN, time_scale=TIME_SCALE).start()
        self.addCleanup(self.fake.stop)
        self.device = Device("127.0.0.1", self.fake.port, TOKEN)


class DeviceUrlTest(unittest.TestCase):
    def test_ipv4(self):
        self.assertEqual(Device("192.168.0.20", 80, "t").base_url, "http://192.168.0.20:80")

    def test_hostname(self):
        self.assertEqual(Device("esp32.lab", 8080, "t").base_url, "http://esp32.lab:8080")

    def test_ipv6_in_brackets(self):
        self.assertEqual(Device("fe80::1", 80, "t").base_url, "http://[fe80::1]:80")

    def test_host_kept_for_display(self):
        self.assertEqual(Device("fe80::1", 80, "t").host, "fe80::1")


class DeviceStatusTest(FakeCase):
    def test_status(self):
        status = self.device.status()
        self.assertEqual(status["firmware"], "fake-1.0.0")
        self.assertEqual(status["link"], "up")
        self.assertGreaterEqual(status["uptime_ms"], 100000)
        self.assertEqual([n["node"] for n in status["nodes"]], [1, 2])
        for node in status["nodes"]:
            self.assertEqual((node["busy"], node["relay"], node["seq"], node["last_action"]),
                             (False, False, 0, "none"))
        self.assertEqual(self.fake.requests, [{"method": "GET", "path": "/status",
                                               "node": None, "code": 200}])

    def test_status_wrong_token(self):
        bad = Device("127.0.0.1", self.fake.port, "zly-token")
        with self.assertRaisesRegex(DeviceError, r"odrzuciło token \(HTTP 401\)"):
            bad.status()

    def test_status_shows_running_pulse(self):
        self.fake.occupy(2, "off", 5)
        nodes = {n["node"]: n for n in self.device.status()["nodes"]}
        self.assertEqual((nodes[2]["busy"], nodes[2]["action"], nodes[2]["phase"],
                          nodes[2]["relay"], nodes[2]["seq"]), (True, "off", "press", True, 1))
        self.assertFalse(nodes[1]["busy"])

    def test_nothing_listening(self):
        dead = Device("127.0.0.1", support.free_port(), TOKEN)
        with self.assertRaisesRegex(DeviceError, "brak połączenia"):
            dead.status()

    def test_proxy_from_environment_is_ignored(self):
        # zmienna http_proxy nie może skierować tokenu do serwera pośredniczącego
        dead_proxy = "http://127.0.0.1:%d" % support.free_port()
        with mock.patch.dict(os.environ, {"http_proxy": dead_proxy, "HTTP_PROXY": dead_proxy}):
            os.environ.pop("no_proxy", None)
            os.environ.pop("NO_PROXY", None)
            self.assertEqual(urllib.request.getproxies().get("http"), dead_proxy)
            fresh = Device("127.0.0.1", self.fake.port, TOKEN)
            self.assertEqual(fresh.status()["firmware"], "fake-1.0.0")


class DeviceActionTest(FakeCase):
    def test_off_accepted(self):
        code, data = self.device.action("off", 1)
        self.assertEqual(code, 202)
        self.assertEqual(data, {"node": 1, "action": "off", "seq": 1, "duration_ms": 8000})
        self.assertEqual(self.fake.requests[-1], {"method": "POST", "path": "/off",
                                                  "node": "1", "code": 202})

    def test_on_and_reboot_durations(self):
        self.assertEqual(self.device.action("on", 2)[1]["duration_ms"], 400)
        self.assertEqual(self.device.action("reboot", 1)[1]["duration_ms"], 13400)

    def test_channels_are_independent(self):
        self.fake.occupy(1, "off", 5)
        self.assertEqual(self.device.action("off", 2)[0], 202)

    def test_busy_channel(self):
        self.fake.occupy(1, "off", 5)
        code, data = self.device.action("on", 1)
        self.assertEqual(code, 409)
        self.assertEqual(data, {"error": "busy", "node": 1, "action": "off"})
        self.assertEqual(self.fake.accepted_actions(), [])

    def test_bad_node(self):
        code, data = self.device.action("off", 3)
        self.assertEqual((code, data), (400, {"error": "bad_node"}))

    def test_wrong_token_is_returned_not_raised(self):
        bad = Device("127.0.0.1", self.fake.port, "zly-token")
        self.assertEqual(bad.action("off", 1), (401, {"error": "unauthorized"}))
        self.assertEqual(self.fake.accepted_actions(), [])

    def test_lost_post_is_not_retried(self):
        # zerwane połączenie bez odpowiedzi: jeden POST, wyjątek, żadnego ponowienia
        self.fake.drop_actions = 1
        with self.assertRaisesRegex(DeviceError, "brak odpowiedzi"):
            self.device.action("off", 1)
        posts = [r for r in self.fake.requests if r["method"] == "POST"]
        self.assertEqual(posts, [{"method": "POST", "path": "/off", "node": "1", "code": None}])
        self.assertEqual(self.fake.drop_actions, 0)
        self.assertEqual(self.fake.accepted_actions(), [])


class DeviceWireFormatTest(unittest.TestCase):
    def serve(self, code, body):
        stub = StubServer(code, body)
        self.addCleanup(stub.stop)
        return stub, Device("127.0.0.1", stub.port, TOKEN)

    def test_post_has_token_and_empty_body(self):
        stub, dev = self.serve(202, b'{"seq":7}')
        self.assertEqual(dev.action("off", 2), (202, {"seq": 7}))
        request = stub.seen[0]
        self.assertEqual((request["method"], request["path"]), ("POST", "/off?node=2"))
        self.assertEqual(request["headers"]["X-Auth-Token"], TOKEN)
        self.assertEqual(request["headers"]["Content-Length"], "0")
        self.assertEqual(request["body"], b"")

    def test_get_has_token(self):
        stub, dev = self.serve(200, json.dumps({"nodes": []}).encode())
        self.assertEqual(dev.status(), {"nodes": []})
        self.assertEqual((stub.seen[0]["method"], stub.seen[0]["path"]), ("GET", "/status"))
        self.assertEqual(stub.seen[0]["headers"]["X-Auth-Token"], TOKEN)

    def test_status_not_json(self):
        _, dev = self.serve(200, b"<html>to nie ESP32</html>")
        with self.assertRaisesRegex(DeviceError, r"nieoczekiwana odpowiedź GET /status \(HTTP 200\)"):
            dev.status()

    def test_status_without_nodes(self):
        for body in (b'{"firmware":"x"}', b'{"nodes":"brak"}', b"[1,2]", b"", b"\xff\xfe"):
            with self.subTest(body=body):
                _, dev = self.serve(200, body)
                with self.assertRaisesRegex(DeviceError, "nieoczekiwana odpowiedź"):
                    dev.status()

    def test_status_server_error(self):
        _, dev = self.serve(500, b'{"error":"x"}')
        with self.assertRaisesRegex(DeviceError, r"HTTP 500"):
            dev.status()

    def test_action_with_unparsable_body(self):
        _, dev = self.serve(202, b"nie json")
        self.assertEqual(dev.action("on", 1), (202, None))

    def test_silent_server_times_out(self):
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)  # połączenie zostaje przyjęte, odpowiedź nigdy nie nadchodzi
        dev = Device("127.0.0.1", listener.getsockname()[1], TOKEN)
        with mock.patch.object(device, "HTTP_TIMEOUT_S", 0.3):
            with self.assertRaisesRegex(DeviceError, "brak odpowiedzi"):
                dev.status()
            with self.assertRaisesRegex(DeviceError, "brak odpowiedzi"):
                dev.action("off", 1)


class ReadTokenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "token"

    def write(self, text):
        self.path.write_text(text, encoding="utf-8")
        return self.path

    def test_secrets_header(self):
        text = ('// Szablon pliku z tokenem\n#pragma once\n\n'
                '#define STONITH_AUTH_TOKEN "0123456789abcdef0123456789abcdef"\n')
        self.assertEqual(read_token(self.write(text)), "0123456789abcdef0123456789abcdef")

    def test_repository_template(self):
        # prawdziwy szablon z repozytorium ma ten sam układ co include/secrets.h
        token = read_token(support.ROOT / "include" / "secrets.example.h")
        self.assertEqual(token, "ZMIEN_MNIE_wygeneruj_przez_openssl_rand_hex_32")

    def test_plain_token_file(self):
        self.assertEqual(read_token(self.write("  abcDEF123!~\n")), "abcDEF123!~")

    def test_accepts_str_path(self):
        self.assertEqual(read_token(str(self.write("abc"))), "abc")

    def test_empty_file(self):
        for text in ("", "\n \n", '#define STONITH_AUTH_TOKEN ""\n'):
            with self.subTest(text=text):
                with self.assertRaisesRegex(ValueError, "nie ma poprawnego tokenu"):
                    read_token(self.write(text))

    def test_token_with_space_or_non_ascii(self):
        for text in ("dwa slowa", "zażółć", "tab\tulator", '#define STONITH_AUTH_TOKEN "a b"'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    read_token(self.write(text))

    def test_error_does_not_reveal_token(self):
        with self.assertRaises(ValueError) as caught:
            read_token(self.write("sekret z odstepem"))
        self.assertNotIn("sekret", str(caught.exception))

    def test_missing_file(self):
        with self.assertRaises(OSError):
            read_token(Path(self.tmp.name) / "nie-ma")

    def test_directory_instead_of_file(self):
        with self.assertRaises(OSError):
            read_token(self.tmp.name)


def completed(returncode, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


PING_OK = """PING 192.168.0.10 (192.168.0.10) 56(84) bytes of data.

--- 192.168.0.10 ping statistics ---
1 packets transmitted, 1 received, 0% packet loss, time 0ms
rtt min/avg/max/mdev = 4.266/4.270/4.266/0.000 ms
"""


class PingResultTest(unittest.TestCase):
    """Interpretacja wyniku programu ping (bez wysyłania pakietów)."""

    def run_ping(self, result=None, error=None):
        with mock.patch.object(device.shutil, "which", return_value="/usr/bin/ping"), \
                mock.patch.object(device.subprocess, "run", return_value=result,
                                  side_effect=error) as run:
            outcome = ping("192.168.0.10")
        return outcome, run

    def test_reply_with_rtt(self):
        outcome, run = self.run_ping(completed(0, PING_OK))
        self.assertEqual(outcome, (True, "4,270 ms"))
        self.assertEqual(run.call_args.args[0],
                         ["/usr/bin/ping", "-n", "-q", "-c", "1", "-W", "1", "192.168.0.10"])
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_reply_without_rtt_line(self):
        self.assertEqual(self.run_ping(completed(0, "1 received\n"))[0], (True, ""))

    def test_no_reply(self):
        self.assertEqual(self.run_ping(completed(1, "0 received\n"))[0], (False, ""))

    def test_error_with_message(self):
        result = completed(2, "", "ping: zly.adres: Name or service not known\ndrugi wiersz\n")
        self.assertEqual(self.run_ping(result)[0],
                         (None, "ping: zly.adres: Name or service not known"))

    def test_error_without_message(self):
        self.assertEqual(self.run_ping(completed(2))[0], (None, "kod wyjścia 2"))

    def test_timeout(self):
        state, info = self.run_ping(error=subprocess.TimeoutExpired("ping", 5))[0]
        self.assertIsNone(state)
        self.assertIn("timed out", info)

    def test_cannot_execute(self):
        state, info = self.run_ping(error=PermissionError(13, "Permission denied"))[0]
        self.assertIsNone(state)
        self.assertIn("Permission denied", info)

    def test_ping_not_installed(self):
        with mock.patch.object(device.shutil, "which", return_value=None):
            self.assertEqual(ping("192.168.0.10"), (None, "nie znaleziono programu ping"))


def _ping_rc(address):
    path = shutil.which("ping")
    if path is None:
        return None
    try:
        return subprocess.run([path, "-n", "-q", "-c", "1", "-W", "1", address],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=10).returncode
    except (OSError, subprocess.TimeoutExpired):
        return None


NEEDS_PING = unittest.skipUnless(_ping_rc(support.NODE1) == 0 and _ping_rc(support.NODE2) == 1,
                                 "ping niedostępny albo brak trasy do 192.0.2.1")


class PingRealTest(unittest.TestCase):
    """Prawdziwy ping: 127.0.0.1 (zawsze odpowiada) i 192.0.2.1 (nigdy nie odpowiada)."""

    @NEEDS_PING
    def test_reachable(self):
        state, info = ping(support.NODE1)
        self.assertIs(state, True)
        self.assertRegex(info, r"^\d+,\d+ ms$")

    @NEEDS_PING
    def test_unreachable(self):
        self.assertEqual(ping(support.NODE2), (False, ""))

    @NEEDS_PING
    def test_unresolvable_name(self):
        state, info = ping("nie-ma-takiego-hosta.invalid")
        self.assertIsNone(state)
        self.assertTrue(info)


if __name__ == "__main__":
    unittest.main()
