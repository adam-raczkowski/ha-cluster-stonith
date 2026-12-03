# -*- coding: utf-8 -*-
"""Testy agenta fence_esp32 z symulatorem urządzenia (tools/fake_esp32.py).

Uruchomienie:  python3 -m unittest discover -s agent/tests -v

Agent jest uruchamiany jako osobny proces z opcjami na stdin — dokładnie tak,
jak robi to Pacemaker. Testy off/status używają prawdziwego pinga:
127.0.0.1 (zawsze odpowiada) i 192.0.2.1 (TEST-NET-1, RFC 5737 — nigdy nie
odpowiada). Testy on/reboot podstawiają przez PATH fałszywy ping, który
„odpowiada”, gdy symulator oznaczył węzeł jako włączony.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / "agent" / "fence_esp32"
sys.path.insert(0, str(ROOT / "tools"))

from fake_esp32 import FakeESP32  # noqa: E402

TOKEN = "test-token-0123456789abcdef0123456789abcdef"
REACHABLE = "127.0.0.1"
UNREACHABLE = "192.0.2.1"
TIME_SCALE = 0.01  # impulsy symulatora 100× krótsze (off: 80 ms)

FAKE_PING = """#!/bin/sh
# Fałszywy ping do testów: ostatni argument to adres; „odpowiada”, gdy istnieje
# plik stanu utworzony przez test (węzeł włączony).
for addr; do :; done
[ -n "$FAKE_PING_SLEEP" ] && sleep "$FAKE_PING_SLEEP"
[ -e "$FAKE_PING_STATE/$addr" ] && exit 0
exit 1
"""


def _ping_rc(address):
    ping = shutil.which("ping")
    if ping is None:
        return None
    try:
        return subprocess.run([ping, "-n", "-q", "-c", "1", "-W", "1", address],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=10).returncode
    except (OSError, subprocess.TimeoutExpired):
        return None


PING_LOCAL_OK = _ping_rc(REACHABLE) == 0
PING_TESTNET_SILENT = _ping_rc(UNREACHABLE) == 1
NEEDS_PING = unittest.skipUnless(PING_LOCAL_OK and PING_TESTNET_SILENT,
                                 "ping niedostępny albo brak trasy do 192.0.2.1")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AgentTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeESP32(TOKEN, time_scale=TIME_SCALE).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name) / "state"
        self.state_dir.mkdir()

    def tearDown(self):
        self.fake.stop()
        self.tmp.cleanup()

    def options(self, **overrides):
        opts = {
            "action": "off",
            "ip": "127.0.0.1",
            "ipport": str(self.fake.port),
            "plug": "1",
            "password": TOKEN,
            "ping_target": UNREACHABLE,
            "ping_count": "1",
            "http_timeout": "1",
            "nodename": "node1",  # Pacemaker zawsze go przekazuje — agent ma go zignorować
        }
        opts.update(overrides)
        return {k: v for k, v in opts.items() if v is not None}

    def run_agent(self, options=None, args=None, fake_ping=False, timeout=60, ping_sleep=None):
        env = os.environ.copy()
        env["FENCE_ESP32_SYSLOG"] = "0"
        if fake_ping:
            bindir = Path(self.tmp.name) / "bin"
            bindir.mkdir(exist_ok=True)
            ping = bindir / "ping"
            ping.write_text(FAKE_PING)
            ping.chmod(0o755)
            env["PATH"] = "%s:%s" % (bindir, env.get("PATH", ""))
            env["FAKE_PING_STATE"] = str(self.state_dir)
            if ping_sleep is not None:
                env["FAKE_PING_SLEEP"] = str(ping_sleep)
        stdin = "".join("%s=%s\n" % kv for kv in (options or {}).items())
        return subprocess.run([sys.executable, str(AGENT)] + (args or []), input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=env, timeout=timeout)

    # --- pomocnicze dla fałszywego pinga ---

    def set_node_power(self, address, on):
        marker = self.state_dir / address
        if on:
            marker.touch()
        elif marker.exists():
            marker.unlink()

    def simulate_node(self, address, boots=True):
        """Węzeł reaguje na impulsy: off wyłącza, on włącza (gdy boots=True)."""
        def on_pulse_end(node, action):
            if action == "off":
                self.set_node_power(address, False)
            elif action in ("on", "reboot") and boots:
                self.set_node_power(address, True)
        self.fake.on_pulse_end = on_pulse_end

    def actions(self):
        return [(r["path"], r["node"]) for r in self.fake.accepted_actions()]


class MetadataAndValidationTests(AgentTestCase):
    def test_metadata_is_valid_xml(self):
        result = self.run_agent({"action": "metadata"})
        self.assertEqual(result.returncode, 0, result.stderr)
        root = ET.fromstring(result.stdout)
        self.assertEqual(root.tag, "resource-agent")
        self.assertEqual(root.get("name"), "fence_esp32")
        self.assertTrue(root.get("shortdesc"))
        self.assertIsNotNone(root.find("longdesc"))
        self.assertIsNotNone(root.find("vendor-url"))
        params = {p.get("name"): p for p in root.find("parameters")}
        for name in ("action", "ip", "ipport", "plug", "port", "password", "password_script",
                     "ping_target", "ping_count", "power_timeout", "http_timeout"):
            self.assertIn(name, params)
        # reguły z lib/metadata.rng (fence-agents)
        for p in params.values():
            self.assertIn(p.get("unique"), ("0", "1"))
            self.assertIn(p.get("required"), ("0", "1"))
            self.assertIsNotNone(p.find("getopt").get("mixed"))
            self.assertIn(p.find("content").get("type"),
                          ("boolean", "string", "second", "integer", "select"))
            self.assertEqual(p.find("shortdesc").get("lang"), "en")
        for name in ("ip", "plug", "ping_target"):
            self.assertEqual(params[name].get("required"), "1", name)
        self.assertEqual(params["plug"].get("obsoletes"), "port")
        self.assertEqual(params["port"].get("deprecated"), "1")
        self.assertEqual(params["ipport"].find("content").get("default"), "80")
        self.assertEqual(params["ping_count"].find("content").get("default"), "3")
        self.assertEqual(params["power_timeout"].find("content").get("default"), "180")
        self.assertEqual(params["http_timeout"].find("content").get("default"), "5")
        actions = {a.get("name"): a for a in root.find("actions")}
        self.assertEqual(set(actions), {"on", "off", "reboot", "status", "monitor", "list",
                                        "metadata", "validate-all"})
        self.assertEqual(actions["on"].get("automatic"), "0")

    @unittest.skipUnless(shutil.which("xmllint") and os.environ.get("FENCE_AGENTS_RNG"),
                         "ustaw FENCE_AGENTS_RNG=ścieżka do fence-agents lib/metadata.rng")
    def test_metadata_validates_against_fence_agents_schema(self):
        result = self.run_agent({"action": "metadata"})
        check = subprocess.run(["xmllint", "--noout", "--relaxng", os.environ["FENCE_AGENTS_RNG"],
                                "-"], input=result.stdout, universal_newlines=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_validate_all_ok(self):
        result = self.run_agent(self.options(action="validate-all"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.fake.requests, [], "validate-all nie łączy się z urządzeniem")

    def test_validate_all_with_password_script(self):
        token_file = Path(self.tmp.name) / "token"
        token_file.write_text(TOKEN + "\n")
        opts = self.options(action="validate-all", password=None,
                            password_script="cat %s" % token_file)
        self.assertEqual(self.run_agent(opts).returncode, 0)
        opts["password_script"] = "false"
        self.assertEqual(self.run_agent(opts).returncode, 1)

    def test_validate_all_rejects_bad_configuration(self):
        cases = {
            "brak ip": {"ip": None},
            "plug 3": {"plug": "3"},
            "plug jako nazwa węzła": {"plug": "node1"},
            "brak plug": {"plug": None},
            "brak ping_target": {"ping_target": None},
            "ping_target jak opcja": {"ping_target": "-f"},
            "brak tokenu": {"password": None},
            "zły port": {"ipport": "70000"},
            "zły http_timeout": {"http_timeout": "abc"},
            "zły ping_count": {"ping_count": "0"},
        }
        for name, override in cases.items():
            with self.subTest(name):
                result = self.run_agent(self.options(action="validate-all", **override))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Failed:", result.stderr)

    def test_unknown_action(self):
        result = self.run_agent(self.options(action="explode"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.fake.requests, [])


class OffTests(AgentTestCase):
    @NEEDS_PING
    def test_off_ok_sends_pulse_and_waits_for_its_end(self):
        # węzeł już nie odpowiada na ping — impuls i tak musi zostać wysłany
        result = self.run_agent(self.options())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Success: Powered OFF")
        self.assertEqual(self.actions(), [("/off", "1")])
        # agent zakończył się dopiero po końcu impulsu
        self.assertFalse(self.fake.status()["nodes"][0]["busy"])

    @NEEDS_PING
    def test_off_fails_when_node_still_answers_ping(self):
        result = self.run_agent(self.options(ping_target=REACHABLE))
        self.assertEqual(result.returncode, 1)
        self.assertIn("nadal odpowiada", result.stderr)
        self.assertEqual(self.actions(), [("/off", "1")])  # impuls był wysłany

    @NEEDS_PING
    def test_off_succeeds_when_node_does_not_answer(self):
        result = self.run_agent(self.options(ping_target=UNREACHABLE, plug="2"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.actions(), [("/off", "2")])

    @NEEDS_PING
    def test_off_fails_when_any_of_several_targets_answers(self):
        result = self.run_agent(self.options(ping_target="%s,%s" % (UNREACHABLE, REACHABLE)))
        self.assertEqual(result.returncode, 1)
        self.assertIn(REACHABLE, result.stderr)

    def test_off_pings_all_targets_at_once(self):
        # 3 cele po 1,5 s: kolejno ≥ 4,5 s, równolegle ok. 1,5 s (T4 4.10.2026: dwa cele po 3 s)
        targets = ["192.0.2.11", "192.0.2.12", "192.0.2.13"]
        started = time.monotonic()
        result = self.run_agent(self.options(ping_target=",".join(targets), verbose="1"),
                                fake_ping=True, ping_sleep=1.5)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 3.5)
        # log w kolejności z ping_target mimo równoległego pingowania
        positions = [result.stderr.find("PING %s:" % t) for t in targets]
        self.assertTrue(all(p >= 0 for p in positions), result.stderr)
        self.assertEqual(positions, sorted(positions))

    def test_unauthorized(self):
        result = self.run_agent(self.options(password="zly-token-ale-wystarczajaco-dlugi-123"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("401", result.stderr)
        self.assertEqual(self.actions(), [])

    def test_busy_channel_409(self):
        self.fake.occupy(1, "on", 30)
        result = self.run_agent(self.options())
        self.assertEqual(result.returncode, 1)
        self.assertIn("409", result.stderr)
        self.assertEqual(self.fake.status()["nodes"][0]["seq"], 1)  # nic nowego nie przyjęto

    @NEEDS_PING
    def test_post_timeout_but_action_accepted_is_not_repeated(self):
        self.fake.action_response_delay = 2.5  # > http_timeout=1
        result = self.run_agent(self.options(verbose="1"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.actions()), 1)
        posts = [r for r in self.fake.requests if r["method"] == "POST"]
        self.assertEqual(len(posts), 1, "POST nie może być ponowiony w ciemno")
        self.assertIn("sprawdzam w /status", result.stderr)

    @NEEDS_PING
    def test_lost_post_is_retried_once_after_checking_status(self):
        self.fake.drop_actions = 1
        result = self.run_agent(self.options())
        self.assertEqual(result.returncode, 0, result.stderr)
        posts = [r for r in self.fake.requests if r["method"] == "POST"]
        self.assertEqual(len(posts), 2)
        self.assertEqual(len(self.actions()), 1)

    def test_lost_post_twice_fails(self):
        self.fake.drop_actions = 2
        result = self.run_agent(self.options())
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.actions(), [])

    def test_device_restart_during_pulse_is_failure(self):
        self.fake.restart_after_accept = True
        result = self.run_agent(self.options(ping_target=UNREACHABLE))
        self.assertEqual(result.returncode, 1)
        self.assertIn("zrestartowało", result.stderr)

    def test_device_unreachable(self):
        port = str(free_port())
        for action in ("off", "status", "monitor", "list"):
            with self.subTest(action):
                result = self.run_agent(self.options(action=action, ipport=port))
                self.assertEqual(result.returncode, 1, result.stderr)

    @NEEDS_PING
    def test_port_alias_and_unknown_parameters_are_ignored(self):
        opts = self.options(plug=None, port="2", nodename="node2", foo="bar", verbose="1")
        result = self.run_agent(opts)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.actions(), [("/off", "2")])
        self.assertIn("ignoruję nieznany parametr: nodename", result.stderr)
        self.assertIn("ignoruję nieznany parametr: foo", result.stderr)

    @NEEDS_PING
    def test_token_is_never_printed(self):
        result = self.run_agent(self.options(verbose="1"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PRZYJĘTO", result.stderr)  # log z pomiarem czasu
        self.assertIn("KONIEC IMPULSU", result.stderr)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)


class StatusMonitorListTests(AgentTestCase):
    @NEEDS_PING
    def test_status_on(self):
        result = self.run_agent(self.options(action="status", ping_target=REACHABLE))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Status: ON")
        self.assertEqual(self.actions(), [])

    @NEEDS_PING
    def test_status_off(self):
        result = self.run_agent(self.options(action="status", ping_target=UNREACHABLE))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout.strip(), "Status: OFF")

    def test_status_unauthorized(self):
        result = self.run_agent(self.options(action="status", password="x" * 40))
        self.assertEqual(result.returncode, 1)

    def test_monitor_checks_only_device(self):
        # bez ping_target — monitor nie pinguje węzłów
        result = self.run_agent(self.options(action="monitor", ping_target=None, plug=None))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r["path"] for r in self.fake.requests], ["/status"])

    def test_monitor_unauthorized(self):
        result = self.run_agent(self.options(action="monitor", password="x" * 40))
        self.assertEqual(result.returncode, 1)

    def test_list(self):
        result = self.run_agent(self.options(action="list", plug=None))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split(), ["1", "2"])

    @NEEDS_PING
    def test_command_line_mode(self):
        args = ["-o", "status", "-a", "127.0.0.1", "-u", str(self.fake.port), "-n", "1",
                "-p", TOKEN, "--ping-target", REACHABLE, "--ping-count", "1"]
        result = self.run_agent(args=args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Status: ON")


class OnRebootTests(AgentTestCase):
    NODE = "node1.test"

    def test_on_when_already_on_sends_no_pulse(self):
        self.set_node_power(self.NODE, True)
        result = self.run_agent(self.options(action="on", ping_target=self.NODE), fake_ping=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Success: Already ON")
        self.assertEqual(self.actions(), [])

    def test_on_powers_node_on(self):
        self.simulate_node(self.NODE)
        result = self.run_agent(self.options(action="on", ping_target=self.NODE), fake_ping=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Success: Powered ON")
        self.assertEqual(self.actions(), [("/on", "1")])

    def test_on_fails_when_node_never_answers(self):
        self.simulate_node(self.NODE, boots=False)
        result = self.run_agent(self.options(action="on", ping_target=self.NODE,
                                             power_timeout="2"), fake_ping=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.actions(), [("/on", "1")])

    def test_reboot_is_off_pause_on(self):
        self.set_node_power(self.NODE, True)
        self.simulate_node(self.NODE)
        started = time.monotonic()
        result = self.run_agent(self.options(action="reboot", ping_target=self.NODE),
                                fake_ping=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Success: Rebooted")
        # agent realizuje reboot jako off + on (endpoint /reboot jest do użytku ręcznego)
        self.assertEqual(self.actions(), [("/off", "1"), ("/on", "1")])
        self.assertGreaterEqual(time.monotonic() - started, 5.0)

    def test_reboot_fails_when_off_fails(self):
        self.set_node_power(self.NODE, True)  # węzeł nie gaśnie (brak symulacji impulsu)
        result = self.run_agent(self.options(action="reboot", ping_target=self.NODE),
                                fake_ping=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.actions(), [("/off", "1")])


if __name__ == "__main__":
    unittest.main()
