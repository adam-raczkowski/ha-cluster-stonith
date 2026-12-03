#!/usr/bin/env python3
"""Testy zbieracza cluster-state-dump na prawdziwych wyjściach poleceń z node2 (4.10.2026).

    python3 -m unittest discover -s cluster/zabbix/tests -v

Dane w fixtures/ to wyjścia: /proc/drbd, crm_mon, stonith_admin --history, corosync-quorumtool,
corosync-qdevice-tool, corosync-cfgtool, ovs-appctl rstp/show oraz plik metryk zapisany
w tej samej chwili przez działający zbieracz (expected_metrics_node2.txt). Scenariusze awarii
powstają przez podmianę fragmentów tych wyjść.
"""
import importlib.machinery
import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
FIX = HERE / "fixtures"
COMMANDS = {  # pierwszy element polecenia -> plik z wyjściem
    "crm_mon": "crm_mon.xml",
    "stonith_admin": "stonith_history.xml",
    "corosync-quorumtool": "quorumtool.txt",
    "corosync-qdevice-tool": "qdevice_tool.txt",
    "corosync-cfgtool": "cfgtool.txt",
    "ovs-appctl": "rstp_show.txt",
    "corosync-cmapctl": "cmap_stats.txt",
    "nft": "nft_table.txt",
}
# klucze zmieniające się w czasie (znacznik czasu, liczniki DRBD, wolne miejsce) — nie porównywane
VOLATILE = {"ts", "drbd.ns", "drbd.nr", "drbd.dw", "drbd.dr", "fs.free", "fs.used_pct",
            "corosync.link0_latency", "corosync.link1_latency"}
RESYNC = """version: 8.4.11 (api:1/proto:86-101)
 0: cs:SyncSource ro:Primary/Secondary ds:UpToDate/Inconsistent C r-----
    ns:1048576 nr:0 dw:2048 dr:1050000 al:1 bm:0 lo:0 pe:3 ua:0 ap:0 ep:1 wo:f oos:524288
	[=====>..............] sync'ed: 31.4% (512/746)M
	finish: 0:01:23 speed: 6,316 (6,100) K/sec
"""


def load_collector():
    path = HERE.parent / "cluster-state-dump"
    loader = importlib.machinery.SourceFileLoader("cluster_state_dump", str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class CollectorTest(unittest.TestCase):

    def setUp(self):
        self.cs = load_collector()
        self.cs.NODE = "node2"
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cs.OUT_DIR = self.tmp.name
        self.outputs = {cmd: (FIX / name).read_text() for cmd, name in COMMANDS.items()}
        self.drbd = (FIX / "proc_drbd_primary.txt").read_text()
        self.calls = []
        self.cs.run = self.fake_run

    def fake_run(self, *cmd):
        self.calls.append(cmd)
        text = self.outputs.get(cmd[0])
        return (None, "") if text is None else (0, text)

    def snapshot(self):
        drbd = pathlib.Path(self.tmp.name) / "proc_drbd"
        if self.drbd is not None:
            drbd.write_text(self.drbd)
        self.cs.PROC_DRBD = str(drbd)
        return self.cs.snapshot()

    def replace(self, command, old, new):
        self.assertIn(old, self.outputs[command])
        self.outputs[command] = self.outputs[command].replace(old, new)

    # --- stan prawidłowy -------------------------------------------------------------

    def test_matches_live_collector_output(self):
        expected = dict(line.split("=", 1) for line in (FIX / "expected_metrics_node2.txt").read_text().splitlines())
        # plik z node2, na którym /mnt/drbd był zamontowany — tu udajemy ten sam stan
        stat = os.statvfs_result((4096, 4096, 100, 90, 85, 0, 0, 0, 0, 255))
        with mock.patch.object(self.cs.os.path, "ismount", return_value=True), \
                mock.patch.object(self.cs.os, "statvfs", return_value=stat):
            got = {k: str(v) for k, v in self.snapshot().items()}
        self.assertEqual(sorted(got), sorted(expected))
        for key in expected:
            if key not in VOLATILE:
                self.assertEqual(got[key], expected[key], key)

    def test_metrics_file_written_atomically(self):
        self.snapshot()
        out = pathlib.Path(self.tmp.name)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["metrics", "proc_drbd"])
        lines = (out / "metrics").read_text().splitlines()
        self.assertTrue(all("=" in line for line in lines))
        self.assertEqual(oct((out / "metrics").stat().st_mode & 0o777), "0o644")

    def test_secondary_view(self):
        self.drbd = (FIX / "proc_drbd_secondary.txt").read_text()
        m = self.snapshot()
        self.assertEqual((m["drbd.role"], m["drbd.peer_role"], m["drbd.ok"]), ("Secondary", "Primary", 1))

    # --- DRBD ------------------------------------------------------------------------

    def test_drbd_standalone_is_not_ok(self):
        self.drbd = self.drbd.replace("cs:Connected ro:Primary/Secondary ds:UpToDate/UpToDate",
                                      "cs:StandAlone ro:Primary/Unknown ds:UpToDate/DUnknown")
        m = self.snapshot()
        self.assertEqual((m["drbd.cs"], m["drbd.peer_role"], m["drbd.peer_disk"], m["drbd.ok"]),
                         ("StandAlone", "Unknown", "DUnknown", 0))

    def test_drbd_resync_reports_out_of_sync(self):
        self.drbd = self.drbd.replace("cs:Connected ro:Primary/Secondary ds:UpToDate/UpToDate",
                                      "cs:SyncSource ro:Primary/Secondary ds:UpToDate/Inconsistent")
        self.drbd = self.drbd.replace("oos:0", "oos:524288")
        m = self.snapshot()
        self.assertEqual((m["drbd.ok"], m["drbd.oos"]), (0, 524288))

    def test_drbd_resync_progress(self):
        self.drbd = RESYNC
        m = self.snapshot()
        self.assertEqual((m["drbd.cs"], m["drbd.ok"], m["drbd.oos"]), ("SyncSource", 0, 524288))
        self.assertEqual((m["drbd.sync_pct"], m["drbd.sync_eta"]), (31.4, 83))

    def test_no_resync(self):
        m = self.snapshot()
        self.assertEqual((m["drbd.sync_pct"], m["drbd.sync_eta"]), (100.0, 0))

    def test_filesystem_on_primary(self):
        # 1000 bloków po 4 KiB: 400 wolnych, z tego 350 dostępnych dla użytkowników (rezerwa roota)
        stat = os.statvfs_result((4096, 4096, 1000, 400, 350, 0, 0, 0, 0, 255))
        with mock.patch.object(self.cs.os.path, "ismount", return_value=True), \
                mock.patch.object(self.cs.os, "statvfs", return_value=stat):
            m = self.snapshot()
        self.assertEqual((m["fs.mounted"], m["fs.free"]), (1, 350 * 4096))
        self.assertEqual(m["fs.used_pct"], round(100 * 600 / 950, 2))

    def test_filesystem_not_mounted_on_secondary(self):
        with mock.patch.object(self.cs.os.path, "ismount", return_value=False):
            m = self.snapshot()
        self.assertEqual((m["fs.mounted"], m["fs.used_pct"], m["fs.free"]), (0, -1, -1))

    def test_drbd_missing(self):
        self.drbd = None
        m = self.snapshot()
        self.assertEqual((m["drbd.cs"], m["drbd.ok"]), ("none", 0))

    # --- Pacemaker -------------------------------------------------------------------

    def test_pacemaker_down(self):
        self.outputs["crm_mon"] = "crm_mon: Connection to cluster failed: Connection refused\n"
        m = self.snapshot()
        self.assertEqual(m["pcmk.running"], 0)
        self.assertNotIn("pcmk.dc", m)
        self.assertEqual(m["quorum.quorate"], 1)  # pozostałe sekcje działają dalej

    def test_no_fencing_history(self):
        self.outputs["stonith_admin"] = ('<pacemaker-result api-version="2.38"><list name="fencing history" '
                                         'count="0"/><status code="0" message="OK"/></pacemaker-result>')
        m = self.snapshot()
        self.assertEqual((m["stonith.events"], m["stonith.last"]), (0, "brak"))

    def test_fencing_history_counts_every_event(self):
        # prawdziwe wyjście z node1 po teście T4 (4.10.2026): dwa ogrodzenia node2
        self.outputs["stonith_admin"] = (FIX / "stonith_history_verbose.xml").read_text()
        m = self.snapshot()
        self.assertEqual(m["stonith.events"], 2)
        self.assertEqual(m["stonith.last"], "off node2: success, wykonał node1, 2026-10-04 14:00:58")
        history = [c for c in self.calls if c[0] == "stonith_admin"]
        self.assertIn("--verbose", history[0])  # bez niego jedno zdarzenie na węzeł

    def test_fencing_history_counts_only_successful(self):
        # nieudana próba (ESP32 niedostępny, test T6) nie jest ogrodzeniem; opis pokazuje ostatnie zdarzenie
        failed = ('    <fence_event action="off" target="node1" client="pacemaker-controld.2156" origin="node2" '
                  'status="failed" delegate="node2" completed="2026-10-04 14:26:06.513685 +02:00"/>\n')
        xml = (FIX / "stonith_history_verbose.xml").read_text()
        self.outputs["stonith_admin"] = xml.replace("  </list>", failed + "  </list>")
        m = self.snapshot()
        self.assertEqual(m["stonith.events"], 2)
        self.assertEqual(m["stonith.last"], "off node1: failed, wykonał node2, 2026-10-04 14:26:06")

    # --- Corosync i QDevice ----------------------------------------------------------

    def test_quorum_lost(self):
        self.replace("corosync-quorumtool", "Quorate:          Yes", "Quorate:          No")
        self.assertEqual(self.snapshot()["quorum.quorate"], 0)

    def test_qdevice_disconnected(self):
        self.replace("corosync-qdevice-tool", "Connected", "Disconnected")
        m = self.snapshot()
        self.assertEqual((m["qdevice.state"], m["qdevice.connected"]), ("Disconnected", 0))

    def test_direct_cable_link_down(self):
        text = self.outputs["corosync-cfgtool"]
        head, link1 = text.split("LINK ID 1")
        self.outputs["corosync-cfgtool"] = head + "LINK ID 1" + link1.replace("1:\tconnected", "1:\tdisconnected")
        m = self.snapshot()
        self.assertEqual((m["corosync.link0"], m["corosync.link1"], m["corosync.links_connected"]), (1, 0, 1))

    def test_knet_latency_and_drops_of_peer(self):
        # fixture z node2 (Local node ID 2): liczą się tylko statystyki partnera (node1)
        stats = (FIX / "cmap_stats.txt").read_text()
        expected = {}
        for line in stats.splitlines():
            if line.startswith("stats.knet.node1.link") and "latency_ave" in line:
                expected[line.split(".")[3]] = round(int(line.split("= ")[1]) / 1e6, 6)
        m = self.snapshot()
        self.assertEqual(m["corosync.link0_latency"], expected["link0"])
        self.assertEqual(m["corosync.link1_latency"], expected["link1"])
        self.assertIn("corosync.link0_downs", m)

    # --- Pacemaker: zasoby ---------------------------------------------------------------

    def test_fencing_resources_running(self):
        m = self.snapshot()
        self.assertEqual((m["pcmk.stonith_total"], m["pcmk.stonith_started"]), (2, 2))
        self.assertEqual((m["pcmk.blocked"], m["pcmk.failed_resources"], m["pcmk.unmanaged"]), (0, 0, 0))

    def test_fencing_resource_stopped(self):
        fence = '<resource id="fence_node1" resource_agent="stonith:fence_esp32" '
        self.replace("crm_mon", fence + 'role="Started" active="true"', fence + 'role="Stopped" active="false"')
        self.assertEqual(self.snapshot()["pcmk.stonith_started"], 1)

    def test_blocked_and_failed_resource(self):
        self.replace("crm_mon", '<resource id="DRBD_FS" resource_agent="ocf:heartbeat:Filesystem" role="Started" '
                     'active="true" orphaned="false" blocked="false" maintenance="false" managed="true" failed="false"',
                     '<resource id="DRBD_FS" resource_agent="ocf:heartbeat:Filesystem" role="Started" '
                     'active="true" orphaned="false" blocked="true" maintenance="false" managed="false" failed="true"')
        m = self.snapshot()
        self.assertEqual((m["pcmk.blocked"], m["pcmk.failed_resources"], m["pcmk.unmanaged"]), (1, 1, 1))

    # --- RSTP ------------------------------------------------------------------------

    def test_uplink_failure_traffic_via_neighbour(self):
        self.replace("ovs-appctl", "root-port       eno1", "root-port       enp1s0.100")
        self.replace("ovs-appctl", "eno1       Root       Forwarding", "eno1       Disabled   Discarding")
        self.replace("ovs-appctl", "enp1s0.100 Alternate  Discarding", "enp1s0.100 Root       Forwarding")
        m = self.snapshot()
        self.assertEqual((m["rstp.root_port"], m["rstp.backup_role"], m["rstp.backup_active"]),
                         ("enp1s0.100", "Root", 1))

    # --- zapora ------------------------------------------------------------------------

    def test_firewall_loaded(self):
        self.assertEqual(self.snapshot()["fw.active"], 1)

    def test_firewall_missing(self):
        self.cs.run = lambda *cmd: (1, "") if cmd[0] == "nft" else self.fake_run(*cmd)
        self.assertEqual(self.snapshot()["fw.active"], 0)

    # --- odporność -------------------------------------------------------------------

    def test_failing_section_does_not_stop_others(self):
        def broken(m):
            raise RuntimeError("awaria\nwieloliniowa")
        self.cs.rstp = broken
        m = self.snapshot()
        self.assertEqual(m["error.broken"], "awaria wieloliniowa")
        self.assertEqual(m["drbd.ok"], 1)


if __name__ == "__main__":
    unittest.main()
