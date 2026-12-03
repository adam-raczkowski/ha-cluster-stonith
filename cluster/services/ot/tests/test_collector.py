#!/usr/bin/env python3
"""Testy kolektora historiana (bez paho-mqtt i psycopg2: logika partii i parsowania).

    python3 -m unittest discover -s cluster/services/ot/tests -v
"""
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import ot_collector  # noqa: E402


def message(**overrides):
    data = {"seria": "s1", "urzadzenie": "plc0001", "seq": 7, "czas": 1760000000.5,
            "temperatura": 61.2, "cisnienie": 4.01, "przeplyw": 12.5}
    data.update(overrides)
    return json.dumps(data).encode()


class ParseTest(unittest.TestCase):

    def test_full_message(self):
        self.assertEqual(ot_collector.parse_message(message()),
                         ("s1", "plc0001", 7, 1760000000.5, 61.2, 4.01, 12.5))

    def test_optional_values_missing_or_wrong_type(self):
        row = ot_collector.parse_message(message(temperatura=None, cisnienie="x"))
        self.assertEqual(row[4:], (None, None, 12.5))
        self.assertIsNone(ot_collector.parse_message(message(przeplyw=True))[6])

    def test_rejects_garbage(self):
        for payload in (b"", b"{", b"[]", b"\xff", message(seq="abc"), message(seria=5), message(seq=True)):
            self.assertIsNone(ot_collector.parse_message(payload), payload)
        self.assertIsNone(ot_collector.parse_message(b'{"seria":"s","urzadzenie":"p","seq":1}'))

    def test_config_defaults_and_overrides(self):
        cfg = ot_collector.config({})
        self.assertEqual((cfg["qos"], cfg["clean_session"], cfg["batch"], cfg["batch_ms"]), (1, False, 500, 100))
        cfg = ot_collector.config({"OT_QOS": "0", "OT_CLEAN_SESSION": "1", "OT_BATCH": "zle", "OT_BATCH_MS": "0"})
        self.assertEqual((cfg["qos"], cfg["clean_session"], cfg["batch"], cfg["batch_ms"]), (0, True, 500, 0))


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, seconds):
        self.t += seconds


class BatcherTest(unittest.TestCase):

    def setUp(self):
        self.clock = FakeClock()
        self.stored, self.acked, self.fail = [], [], 0

        def store(rows):
            if self.fail:
                self.fail -= 1
                raise RuntimeError("baza niedostępna")
            self.stored.append(list(rows))
        self.b = ot_collector.Batcher(store, lambda mid, qos: self.acked.append((mid, qos)), size=3,
                                      max_wait=0.1, clock=self.clock, sleep=self.clock.sleep)

    def test_empty_queue(self):
        self.assertEqual(self.b.run_once(timeout=0.01), 0)
        self.assertEqual(self.stored, [])

    def test_batch_limited_by_size(self):
        for i in range(5):
            self.b.put(i, 1, ("s", "p", i, 1.0, None, None, None))
        self.assertEqual(self.b.run_once(timeout=0.01), 3)
        self.assertEqual(self.b.run_once(timeout=0.01), 2)
        self.assertEqual([len(x) for x in self.stored], [3, 2])
        self.assertEqual(self.acked, [(i, 1) for i in range(5)])

    def test_ack_after_store_and_only_for_qos1(self):
        self.b.put(1, 0, ("s", "p", 1, 1.0, None, None, None))
        self.b.put(2, 1, ("s", "p", 2, 1.0, None, None, None))
        self.b.run_once(timeout=0.01)
        self.assertEqual(self.acked, [(2, 1)])

    def test_rejected_message_is_acked_but_not_stored(self):
        self.b.put(9, 1, None)
        self.assertEqual(self.b.run_once(timeout=0.01), 0)
        self.assertEqual((self.stored, self.acked, self.b.rejected), ([], [(9, 1)], 1))

    def test_store_failure_retries_before_ack(self):
        self.fail = 2
        self.b.put(1, 1, ("s", "p", 1, 1.0, None, None, None))
        self.assertEqual(self.b.run_once(timeout=0.01), 1)
        self.assertEqual((len(self.stored), self.acked, self.b.retries, self.clock.t), (1, [(1, 1)], 2, 2.0))

    def test_drain_stores_and_acks_everything_received(self):
        for i in range(5):
            self.b.put(i, 1, ("s", "p", i, 1.0, None, None, None))
        self.assertEqual(self.b.drain(limit=5.0), 5)
        self.assertTrue(self.b.queue.empty())
        self.assertEqual(self.acked, [(i, 1) for i in range(5)])

    def test_drain_gives_up_without_ack_when_database_down(self):
        self.fail = 100  # baza nie odpowiada do końca
        self.b.put(1, 1, ("s", "p", 1, 1.0, None, None, None))
        self.assertEqual(self.b.drain(limit=3.0), 0)
        self.assertEqual(self.acked, [])  # bez potwierdzenia: broker dostarczy ponownie
        self.assertLessEqual(self.clock.t, 4.0)


class NotifyTest(unittest.TestCase):

    def test_without_socket_does_nothing(self):
        self.assertFalse(ot_collector.notify("READY=1", env={}))

    def test_sends_state_to_notify_socket(self):
        import socket
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = f"{tmp}/notify"
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as server:
                server.bind(path)
                self.assertTrue(ot_collector.notify("READY=1", env={"NOTIFY_SOCKET": path}))
                self.assertEqual(server.recv(100), b"READY=1")

    def test_unreachable_socket_is_reported_not_raised(self):
        self.assertFalse(ot_collector.notify("READY=1", env={"NOTIFY_SOCKET": "/nonexistent/notify"}))


if __name__ == "__main__":
    unittest.main()
