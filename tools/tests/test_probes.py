#!/usr/bin/env python3
"""Testy narzędzi pomiarowych: failover_probe.py (śledzenie przerw, sonda TCP) i write_probe.py.

    python3 -m unittest discover -s tools/tests -v
"""
import pathlib
import socket
import sys
import tempfile
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import db_probe  # noqa: E402
import failover_probe  # noqa: E402
import write_probe  # noqa: E402


def args(**kw):
    base = {"threshold": 0.5, "interval": 0.2, "no_zabbix": False, "server": "s", "port": 1, "host": "h"}
    return types.SimpleNamespace(**{**base, **kw})


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.t += max(seconds, 0.2)


class GapTrackerTest(unittest.TestCase):

    def setUp(self):
        failover_probe.summary.clear()
        self.sent = []

    def send(self, *a):
        self.sent.append(a[3])
        return "processed: 3"

    def test_short_gap_not_reported(self):
        t = failover_probe.GapTracker("vip", "10.0.0.1", args(), self.send)
        t.ok(1.0)
        t.failed()
        t.ok(1.4)
        self.assertEqual(self.sent, [])
        self.assertEqual(failover_probe.summary["vip"], [0, 0.0])

    def test_gap_reported_with_lost_count(self):
        t = failover_probe.GapTracker("vip", "10.0.0.1", args(), self.send)
        t.ok(1.0)
        for _ in range(9):
            t.failed()
        t.ok(3.0)
        items = self.sent[0]
        self.assertEqual(items[0][:2], ("failover.gap[vip]", 2.0))
        self.assertEqual(items[1][:2], ("failover.lost[vip]", 9))
        self.assertIn("przerwa 2.00 s, utracone 9", items[2][1])
        self.assertEqual(failover_probe.summary["vip"], [1, 2.0])

    def test_no_zabbix(self):
        t = failover_probe.GapTracker("vip", "10.0.0.1", args(no_zabbix=True), self.send)
        t.ok(1.0)
        t.ok(5.0)
        self.assertEqual(self.sent, [])
        self.assertEqual(failover_probe.summary["vip"][0], 1)

    def test_tcp_watch_detects_outage(self):
        clock = FakeClock()
        answers = iter([True] * 3 + [False] * 10 + [True] * 3)
        failover_probe.watch_tcp("nfs", "10.0.0.50:2049", args(no_zabbix=True),
                                 probe=lambda h, p, timeout: next(answers), clock=clock, sleep=clock.sleep,
                                 rounds=16)
        count, longest = failover_probe.summary["nfs"]
        self.assertEqual(count, 1)
        self.assertAlmostEqual(longest, 2.2, places=3)  # 10 nieudanych prób co 0,2 s + 1 okres

    def test_tcp_ready_real_socket(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        self.assertTrue(failover_probe.tcp_ready("127.0.0.1", port, 1))
        server.close()
        self.assertFalse(failover_probe.tcp_ready("127.0.0.1", port, 1))


class WriteProbeTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = pathlib.Path(self.dir.name)
        self.data, self.ack = d / "probe.log", d / "ack.log"

    def test_all_acknowledged_writes_present(self):
        clock = FakeClock()
        self.assertEqual(write_probe.write(self.data, self.ack, 0.1, 0.5, count=20, clock=clock,
                                           sleep=clock.sleep), 20)
        result = write_probe.verify(self.data, self.ack)
        self.assertEqual((result["potwierdzone"], result["w_pliku"], result["utracone_potwierdzone"]),
                         (20, 20, []))

    def test_lost_acknowledged_write_detected(self):
        self.data.write_text("1 10.0\n2 10.1\n4 12.5\n")
        self.ack.write_text("1 10.0\n2 10.1\n3 10.2\n4 12.5\n")
        result = write_probe.verify(self.data, self.ack)
        self.assertEqual(result["utracone_potwierdzone"], [3])
        self.assertEqual(result["najdluzsza_przerwa_s"], 2.4)

    def test_unacknowledged_write_in_file_is_fine(self):
        self.data.write_text("1 10.0\n2 10.1\n")
        self.ack.write_text("1 10.0\n")
        self.assertEqual(write_probe.verify(self.data, self.ack)["utracone_potwierdzone"], [])


class FakeDatabase:
    """Udaje psql: przechowuje wiersze; w oknie „awarii” połączenie się nie udaje."""

    def __init__(self, clock, down=(), lose=()):
        self.rows, self.clock, self.down, self.lose = set(), clock, down, set(lose)

    def __call__(self, command, **kw):
        sql = command[-1]
        if any(a <= self.clock() < b for a, b in self.down):
            return types.SimpleNamespace(returncode=2, stdout="")
        if sql.startswith("INSERT"):
            seq = int(sql.split("VALUES (")[1].split(")")[0])
            if seq not in self.lose:  # „utracony” zapis: potwierdzony, ale nie trafił do tabeli
                self.rows.add(seq)
            return types.SimpleNamespace(returncode=0, stdout=f"{seq}\n")
        if sql.startswith("SELECT"):
            return types.SimpleNamespace(returncode=0, stdout="\n".join(map(str, sorted(self.rows))))
        return types.SimpleNamespace(returncode=0, stdout="")


class DbProbeTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = pathlib.Path(self.dir.name)
        (d / "haslo").write_text("x")
        self.args = types.SimpleNamespace(ack=str(d / "ack.log"), host="h", user="u", dbname="d",
                                          password_file=str(d / "haslo"), interval=0.2, threshold=1.0)

    def test_failover_without_loss(self):
        clock = FakeClock()
        db = FakeDatabase(clock, down=[(1002.0, 1010.0)])
        db_probe.write(self.args, run=db, clock=clock, sleep=clock.sleep, count=30)
        result = db_probe.verify(self.args, run=db)
        self.assertEqual((result["potwierdzone"], result["utracone_potwierdzone"]), (30, []))
        self.assertGreaterEqual(result["najdluzsza_przerwa_s"], 8.0)

    def test_lost_committed_transaction_detected(self):
        clock = FakeClock()
        db = FakeDatabase(clock, lose={7})
        db_probe.write(self.args, run=db, clock=clock, sleep=clock.sleep, count=10)
        self.assertEqual(db_probe.verify(self.args, run=db)["utracone_potwierdzone"], [7])


if __name__ == "__main__":
    unittest.main()
