#!/usr/bin/env python3
"""Testy symulatora sterowników (ot_sim.py) i sondy strat i duplikatów (ot_probe.py).

Udawany broker MQTT na gniazdach lokalnych przyjmuje CONNECT/PUBLISH/PINGREQ, umie udawać
awarię (zamyka połączenia i odrzuca nowe) oraz gubić PUBACK.

    python3 -m unittest discover -s tools/tests -v
"""
import argparse
import pathlib
import socket
import struct
import sys
import tempfile
import threading
import time
import types
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import ot_probe  # noqa: E402
import ot_sim  # noqa: E402


class FakeBroker:
    """Minimalny broker: rejestruje PUBLISH jako (klient, temat, dane, qos, dup)."""

    def __init__(self):
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(64)
        self.port = self.listener.getsockname()[1]
        self.messages, self.connections, self.lock = [], [], threading.Lock()
        self.down, self.hung, self.ack, self.closed = False, False, True, False
        threading.Thread(target=self.accept_loop, daemon=True).start()

    def accept_loop(self):
        while not self.closed:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            if self.down:
                conn.close()
                continue
            with self.lock:
                self.connections.append(conn)
            threading.Thread(target=self.serve, args=(conn,), daemon=True).start()

    def serve(self, conn):
        buffer, client = b"", "?"
        try:
            while True:
                data = conn.recv(65536)
                if not data:
                    return
                if self.hung:   # broker „wisi”: połączenie otwarte, pakiety giną
                    continue
                packets, buffer = ot_sim.parse_packets(buffer + data)
                for ptype, flags, body in packets:
                    if ptype == ot_sim.CONNECT:
                        length = struct.unpack("!H", body[10:12])[0]
                        client = body[12:12 + length].decode()
                        conn.sendall(b"\x20\x02\x00\x00")
                    elif ptype == ot_sim.PUBLISH:
                        topic, payload, qos, pid, dup = ot_sim.parse_publish(flags, body)
                        with self.lock:
                            self.messages.append((client, topic, payload, qos, dup))
                        if qos == 1 and self.ack:
                            conn.sendall(ot_sim.packet(ot_sim.PUBACK, 0, struct.pack("!H", pid)))
                    elif ptype == ot_sim.PINGREQ:
                        conn.sendall(ot_sim.packet(ot_sim.PINGRESP))
                    elif ptype == ot_sim.DISCONNECT:
                        return
        except OSError:
            return
        finally:
            conn.close()

    def outage(self):
        self.down = True
        with self.lock:
            for conn in self.connections:
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                conn.close()
            self.connections.clear()

    def restore(self):
        self.down = False

    def close(self):
        self.closed = True
        self.outage()
        self.listener.close()

    def seqs(self):
        with self.lock:
            return [int(payload.split(b'"seq":')[1].split(b",")[0]) for _, _, payload, _, _ in self.messages]


class PacketTest(unittest.TestCase):

    def test_remaining_length_encoding(self):
        self.assertEqual(ot_sim.encode_length(0), b"\x00")
        self.assertEqual(ot_sim.encode_length(127), b"\x7f")
        self.assertEqual(ot_sim.encode_length(128), b"\x80\x01")
        self.assertEqual(ot_sim.encode_length(16384), b"\x80\x80\x01")

    def test_publish_roundtrip_and_partial_buffer(self):
        data = ot_sim.publish_packet("zaklad/plc0001/pomiar", b"x" * 200, qos=1, pid=513, dup=True)
        packets, rest = ot_sim.parse_packets(data[:50])
        self.assertEqual((packets, rest), ([], data[:50]))
        packets, rest = ot_sim.parse_packets(data + ot_sim.packet(ot_sim.PINGRESP) + b"\xd0")
        self.assertEqual(rest, b"\xd0")
        self.assertEqual([p[0] for p in packets], [ot_sim.PUBLISH, ot_sim.PINGRESP])
        self.assertEqual(ot_sim.parse_publish(packets[0][1], packets[0][2]),
                         ("zaklad/plc0001/pomiar", b"x" * 200, 1, 513, True))

    def test_connect_packet_flags(self):
        body = ot_sim.connect_packet("plc0001", "plc", "tajne", keepalive=10)[2:]
        self.assertEqual(body[:7], b"\x00\x04MQTT\x04")
        self.assertEqual(body[7], 0x02 | 0x80 | 0x40)
        self.assertEqual(struct.unpack("!H", body[8:10])[0], 10)
        self.assertEqual(ot_sim.connect_packet("a")[2:][7], 0x02)


def config(port, **overrides):
    base = {"host": "127.0.0.1", "port": port, "user": None, "password": None, "topic_prefix": "t",
            "interval": 0.05, "qos": 1, "capacity": 0, "max_inflight": 20, "keepalive": 10.0,
            "ack_timeout": 0.3, "reconnect": 0.1, "connect_timeout": 1.0, "drain": 1.0}
    return argparse.Namespace(**{**base, **overrides})


class DeviceTest(unittest.TestCase):

    def setUp(self):
        self.broker = FakeBroker()
        self.addCleanup(self.broker.close)
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = pathlib.Path(self.dir.name) / "journal.log"

    def run_device(self, cfg, scenario):
        journal = ot_sim.Journal(self.path, "seria test")
        device = ot_sim.Device("plc0001", cfg, journal, "test")
        stop = threading.Event()
        thread = threading.Thread(target=device.run, args=(stop,), daemon=True)
        thread.start()
        scenario()
        stop.set()
        thread.join(cfg.drain + 3)
        self.assertFalse(thread.is_alive())
        journal.close()
        _, entries = ot_probe.read_journal(self.path)
        return device, entries

    def outage_scenario(self, before=0.3, during=0.5, after=0.6, hang=False):
        """Przerwa: broker zamyka połączenia i odrzuca nowe (jak RST z nowego węzła) albo
        z hang=True wisi — połączenie otwarte, pakiety giną (jak VIP, pod którym nikogo nie ma)."""
        def scenario():
            time.sleep(before)
            if hang:
                self.broker.hung = True
            else:
                self.broker.outage()
            time.sleep(during)
            self.broker.hung = False
            self.broker.restore()
            time.sleep(after)
        return scenario

    def test_qos1_with_buffer_delivers_everything(self):
        # zawieszony broker nie odpowiada też na CONNECT: krótki connect_timeout, dłuższy czas po przerwie
        device, entries = self.run_device(config(self.broker.port, qos=1, capacity=1000, connect_timeout=0.2),
                                          self.outage_scenario(hang=True, after=0.9))
        self.assertGreaterEqual(device.disconnects, 1)
        self.assertEqual(sorted(entries), [("plc0001", i) for i in range(1, len(entries) + 1)])
        dropped = [key for key, (_, ack) in entries.items() if ack is None]
        self.assertEqual(dropped, [])
        self.assertEqual(set(self.broker.seqs()), {seq for _, seq in entries})
        self.assertTrue(any(dup for *_, dup in self.broker.messages))  # ponowne wysłanie po wznowieniu

    def test_qos1_without_buffer_drops_during_outage(self):
        device, entries = self.run_device(config(self.broker.port, qos=1, capacity=0), self.outage_scenario())
        dropped = {seq for (_, seq), (_, ack) in entries.items() if ack is None}
        acked = {seq for (_, seq), (_, ack) in entries.items() if ack is not None}
        self.assertGreaterEqual(len(dropped), 3)
        self.assertTrue(acked <= set(self.broker.seqs()))     # potwierdzone dotarły
        self.assertTrue(dropped.isdisjoint(self.broker.seqs()))  # odrzucone nigdy nie poszły
        self.assertGreater(max(acked), max(dropped))          # po przerwie urządzenie wróciło

    def test_qos0_loses_sent_measurements(self):
        device, entries = self.run_device(config(self.broker.port, qos=0, capacity=0, keepalive=0.4),
                                          self.outage_scenario(hang=True))
        acked = {seq for (_, seq), (_, ack) in entries.items() if ack is not None}
        self.assertTrue(acked - set(self.broker.seqs()))  # „wysłane” w czasie zawieszenia przepadły
        self.assertGreaterEqual(device.disconnects, 1)   # wykryte po PINGREQ bez odpowiedzi
        self.assertGreater(max(self.broker.seqs()), max(acked - set(self.broker.seqs())))  # i wróciło

    def test_lost_puback_causes_duplicate(self):
        def scenario():
            time.sleep(0.2)
            self.broker.ack = False
            time.sleep(0.6)   # ack_timeout 0,3 s → urządzenie zrywa i łączy się ponownie
            self.broker.ack = True
            time.sleep(0.5)
        device, entries = self.run_device(config(self.broker.port, qos=1, capacity=100), scenario)
        self.assertGreaterEqual(device.disconnects, 1)
        seqs = self.broker.seqs()
        self.assertGreater(len(seqs), len(set(seqs)))
        self.assertEqual([key for key, (_, ack) in entries.items() if ack is None], [])

    def test_unreachable_broker_then_available(self):
        self.broker.outage()
        device, entries = self.run_device(config(self.broker.port, qos=1, capacity=5), self.outage_scenario(0.3, 0.0, 0.6))
        dropped = [seq for (_, seq), (_, ack) in entries.items() if ack is None]
        self.assertTrue(dropped)                       # bufor 5 → najstarsze przepadły
        self.assertGreaterEqual(device.connects, 1)
        self.assertEqual(sorted(set(self.broker.seqs())), [s for s in sorted(seq for _, seq in entries) if s not in dropped])


class ProbeTest(unittest.TestCase):

    def entries(self, n, interval=1.0, dropped=(), t0=1000.0):
        return {("plc0001", i): (t0 + i * interval, None if i in dropped else t0 + i * interval + 0.01)
                for i in range(1, n + 1)}

    def rows(self, entries, missing=(), dup=(), outage=None, lag_after=0.0):
        rows = {}
        for key, (t, _) in entries.items():
            if key[1] in missing:
                continue
            received = t + 0.05
            if outage and outage[0] <= t < outage[1]:
                received = outage[1] + lag_after  # zapisane po przerwie, z opóźnieniem
            rows[key] = (2 if key[1] in dup else 1, received)
        return rows

    def test_clean_run(self):
        entries = self.entries(10)
        result = ot_probe.analyse(entries, self.rows(entries), 2.0)
        self.assertEqual((result["utracone_potwierdzone"], result["powtorzenia"], result["w_bazie"]), ([], 0, 10))
        self.assertAlmostEqual(result["przerwa_zapisu_s"], 1.0, places=3)
        self.assertEqual(result["czas_oproznienia_s"], 0.0)

    def test_loss_duplicates_and_device_drops(self):
        entries = self.entries(10, dropped={4, 5})
        result = ot_probe.analyse(entries, self.rows(entries, missing={4, 5, 7}, dup={2, 3}), 2.0)
        self.assertEqual(result["utracone_potwierdzone"], [("plc0001", 7)])
        self.assertEqual((result["odrzucone_przez_urzadzenia"], result["powtorzenia"],
                          result["pomiary_z_powtorzeniami"], result["w_bazie"]), (2, 2, 2, 7))

    def test_outage_gap_and_backlog_drain(self):
        entries = self.entries(30)
        rows = self.rows(entries, outage=(1010.0, 1020.0), lag_after=3.0)
        result = ot_probe.analyse(entries, rows, 2.0)
        self.assertAlmostEqual(result["przerwa_zapisu_s"], 1020.05 - 1009.05, places=2)
        self.assertAlmostEqual(result["max_opoznienie_s"], 13.0, places=3)
        self.assertAlmostEqual(result["czas_oproznienia_s"], 1023.0 - 1020.05, places=3)  # od pierwszego zapisu po przerwie

    def test_journal_header_and_fetch_rows(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "j.log"
            path.write_text("# seria 20261015-1200 urzadzen 2 qos 1\nplc0001 1 10.0 10.1\nplc0002 1 10.0 -\nx\n")
            header, entries = ot_probe.read_journal(path)
            self.assertEqual(header, {"seria": "20261015-1200", "urzadzen": "2", "qos": "1"})
            self.assertEqual(entries, {("plc0001", 1): (10.0, 10.1), ("plc0002", 1): (10.0, None)})
            (pathlib.Path(d) / "haslo").write_text("x")
            args = types.SimpleNamespace(host="h", user="u", dbname="d", password_file=str(pathlib.Path(d) / "haslo"))
            calls = []

            def run(command, **kw):
                calls.append(command)
                return types.SimpleNamespace(returncode=0, stdout="plc0001 1 2 10.5\nplc0002 1 1 10.6\n", stderr="")
            rows = ot_probe.fetch_rows(args, "20261015-1200", run=run)
            self.assertEqual(rows, {("plc0001", 1): (2, 10.5), ("plc0002", 1): (1, 10.6)})
            self.assertIn("seria = '20261015-1200'", calls[0][-1])


if __name__ == "__main__":
    unittest.main()
