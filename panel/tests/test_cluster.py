# -*- coding: utf-8 -*-
"""Testy modułu cluster: parsery stanu węzła i ocena klastra.

Punkt wyjścia to prawdziwe wyjście `cluster-panel status` z obu węzłów (fixtures/):
klaster sprawny, DC node1, usługa i DRBD Primary na node2. Stany awaryjne powstają
przez podmianę pojedynczych sekcji albo atrybutów XML w tych danych.
"""

import unittest
import xml.etree.ElementTree as ET

import support
from stonith_panel import cluster
from stonith_panel.fmt import COLOR_OFF, COLOR_ON, COLOR_UNKNOWN
from support import (CRM_STOPPED, DRBD_HEADER, DRBD_NO_MODULE, DRBD_STANDALONE,
                     DRBD_SYNC_SOURCE, DRBD_SYNC_TARGET, DRBD_UNCONFIGURED, DRBD_WFCONNECTION,
                     QDEVICE_STOPPED, QUORUM_STOPPED)

NODE1_STATUS = support.fixture("status-node1.txt")
NODE2_STATUS = support.fixture("status-node2.txt")


def section(status_text, name):
    return cluster.parse_sections(status_text)[name][1]


def snapshot(status_text, **replaced):
    """Migawka węzła z danych wzorcowych; replaced: nazwa sekcji → nowy tekst."""
    sections = dict(cluster.parse_sections(status_text))
    for name, text in replaced.items():
        sections[name] = (0, text)
    return cluster.cluster_snapshot(sections)


def healthy():
    return {1: snapshot(NODE1_STATUS), 2: snapshot(NODE2_STATUS)}


def crm_xml(status_text, edit):
    """crm_mon XML z danych wzorcowych po zmianie wykonanej przez edit(root)."""
    root = ET.fromstring(section(status_text, "crm_mon"))
    edit(root)
    return ET.tostring(root, encoding="unicode")


def both(edit=None, **replaced):
    """Obie migawki z tą samą zmianą crm_mon (klaster ma jeden wspólny stan Pacemakera)."""
    result = {}
    for node, text in ((1, NODE1_STATUS), (2, NODE2_STATUS)):
        extra = dict(replaced)
        if edit is not None:
            extra["crm_mon"] = crm_xml(text, edit)
        result[node] = snapshot(text, **extra)
    return result


def set_attr(path, **attributes):
    def edit(root):
        found = root.findall(path)
        assert found, "brak elementu %s w danych wzorcowych" % path
        for element in found:
            for name, value in attributes.items():
                element.set(name, value)
    return edit


class ParseSectionsTest(unittest.TestCase):
    def test_real_output(self):
        sections = cluster.parse_sections(NODE1_STATUS)
        self.assertEqual(list(sections), ["host", "crm_mon", "quorum", "qdevice", "drbd"])
        self.assertEqual({rc for rc, _ in sections.values()}, {0})
        self.assertEqual(sections["host"], (0, "node1"))
        self.assertTrue(sections["crm_mon"][1].startswith("<pacemaker-result"))
        self.assertTrue(sections["crm_mon"][1].endswith("</pacemaker-result>"))

    def test_exit_code(self):
        text = "=== quorum\nCannot initialize CMAP service\n=== rc quorum 1\n"
        self.assertEqual(cluster.parse_sections(text),
                         {"quorum": (1, "Cannot initialize CMAP service")})

    def test_empty_section(self):
        self.assertEqual(cluster.parse_sections("=== drbd\n\n=== rc drbd 0\n"), {"drbd": (0, "")})

    def test_only_matching_end_marker_closes_section(self):
        text = "=== a\nwiersz\n=== rc b 0\n=== c\n=== rc a 3\n"
        self.assertEqual(cluster.parse_sections(text), {"a": (3, "wiersz\n=== rc b 0\n=== c")})

    def test_text_outside_sections_is_ignored(self):
        text = "Warning: Permanently added host\n=== host\nnode1\n=== rc host 0\nśmieci\n"
        self.assertEqual(cluster.parse_sections(text), {"host": (0, "node1")})

    def test_unterminated_section_is_dropped(self):
        # ucięte wyjście (zerwane połączenie) nie może udawać pełnej sekcji
        self.assertEqual(cluster.parse_sections("=== host\nnode1\n=== rc host 0\n=== drbd\n 0: cs"),
                         {"host": (0, "node1")})

    def test_no_sections(self):
        self.assertEqual(cluster.parse_sections(""), {})
        self.assertEqual(cluster.parse_sections("cluster-panel: niedozwolone polecenie: x\n"), {})


class ParseQuorumTest(unittest.TestCase):
    def test_real_output(self):
        self.assertEqual(cluster.parse_quorum(section(NODE1_STATUS, "quorum")),
                         {"quorate": True, "expected": 3, "total": 3, "quorum": 2,
                          "flags": ["Quorate", "Qdevice"]})

    def test_not_quorate(self):
        text = section(NODE1_STATUS, "quorum").replace("Quorate:          Yes", "Quorate:          No")
        text = text.replace("Total votes:      3", "Total votes:      1")
        text = text.replace("Quorum:           2  ", "Quorum:           2 Activity blocked")
        text = text.replace("Flags:            Quorate Qdevice ", "Flags:            Qdevice ")
        self.assertEqual(cluster.parse_quorum(text),
                         {"quorate": False, "expected": 3, "total": 1, "quorum": 2,
                          "flags": ["Qdevice"]})

    def test_corosync_not_running(self):
        self.assertIsNone(cluster.parse_quorum(QUORUM_STOPPED))
        self.assertIsNone(cluster.parse_quorum(""))

    def test_missing_numbers(self):
        self.assertEqual(cluster.parse_quorum("Quorate: Yes\nTotal votes: x\n"),
                         {"quorate": True, "expected": None, "total": None, "quorum": None,
                          "flags": []})

    def test_membership_table_is_not_parsed_as_fields(self):
        # wiersze tabeli członków zaczynają się od spacji
        quorum = cluster.parse_quorum("Quorate: Yes\n    Nodeid: 7\nExpected votes: 3\n")
        self.assertEqual(quorum["expected"], 3)


class ParseQdeviceTest(unittest.TestCase):
    def test_real_output(self):
        self.assertEqual(cluster.parse_qdevice(section(NODE2_STATUS, "qdevice")),
                         ("Connected", "hacluster_cluster"))

    def test_not_running(self):
        self.assertEqual(cluster.parse_qdevice(QDEVICE_STOPPED), (None, None))

    def test_other_state(self):
        text = section(NODE1_STATUS, "qdevice").replace("State:\t\t\tConnected",
                                                        "State:\t\t\tConnect failed")
        self.assertEqual(cluster.parse_qdevice(text), ("Connect failed", "hacluster_cluster"))


class ParseDrbdTest(unittest.TestCase):
    def test_real_secondary(self):
        self.assertEqual(cluster.parse_drbd(section(NODE1_STATUS, "drbd")), [
            {"minor": 0, "cs": "Connected", "role": "Secondary", "peer_role": "Primary",
             "disk": "UpToDate", "peer_disk": "UpToDate", "oos": 0, "sync": None}])

    def test_real_primary(self):
        device = cluster.parse_drbd(section(NODE2_STATUS, "drbd"))[0]
        self.assertEqual((device["role"], device["peer_role"]), ("Primary", "Secondary"))

    def test_sync_progress(self):
        device = cluster.parse_drbd(DRBD_SYNC_TARGET)[0]
        self.assertEqual((device["cs"], device["disk"], device["peer_disk"]),
                         ("SyncTarget", "Inconsistent", "UpToDate"))
        self.assertEqual((device["oos"], device["sync"]), (3145728, 25.1))

    def test_standalone(self):
        device = cluster.parse_drbd(DRBD_STANDALONE)[0]
        self.assertEqual((device["cs"], device["role"], device["peer_role"], device["disk"],
                          device["peer_disk"], device["oos"]),
                         ("StandAlone", "Primary", "Unknown", "UpToDate", "DUnknown", 8))

    def test_unconfigured(self):
        self.assertEqual(cluster.parse_drbd(DRBD_UNCONFIGURED), [
            {"minor": 0, "cs": "Unconfigured", "role": None, "peer_role": None, "disk": None,
             "peer_disk": None, "oos": None, "sync": None}])

    def test_two_devices(self):
        text = DRBD_SYNC_TARGET + (" 1: cs:Connected ro:Primary/Secondary ds:UpToDate/UpToDate "
                                   "C r-----\n    ns:1 nr:0 dw:1 dr:1 al:0 bm:0 lo:0 pe:0 ua:0 "
                                   "ap:0 ep:1 wo:f oos:0\n")
        devices = cluster.parse_drbd(text)
        self.assertEqual([d["minor"] for d in devices], [0, 1])
        # postęp i oos należą do urządzenia, pod którym stoją
        self.assertEqual([(d["oos"], d["sync"]) for d in devices], [(3145728, 25.1), (0, None)])

    def test_no_devices(self):
        self.assertEqual(cluster.parse_drbd(DRBD_HEADER), [])
        self.assertEqual(cluster.parse_drbd(DRBD_NO_MODULE), [])
        self.assertEqual(cluster.parse_drbd(""), [])


class ParseCrmMonTest(unittest.TestCase):
    def setUp(self):
        self.crm = cluster.parse_crm_mon(section(NODE1_STATUS, "crm_mon"))

    def test_summary(self):
        self.assertEqual((self.crm["dc"], self.crm["with_quorum"], self.crm["stonith_enabled"],
                          self.crm["maintenance_mode"]), ("node1", True, True, False))
        self.assertEqual(self.crm["failures"], [])

    def test_nodes(self):
        self.assertEqual(self.crm["nodes"], {
            "node1": {"online": True, "standby": False, "maintenance": False, "unclean": False,
                      "is_dc": True, "pending": False},
            "node2": {"online": True, "standby": False, "maintenance": False, "unclean": False,
                      "is_dc": False, "pending": False}})

    def test_resources(self):
        resources = self.crm["resources"]
        self.assertEqual(list(resources), ["DRBD_r0", "DRBD_FS", "ClusterVIP", "fence_node1",
                                           "fence_node2", "ping_lan"])
        self.assertEqual(resources["DRBD_r0"], {
            "placements": [("Promoted", ["node2"]), ("Unpromoted", ["node1"])],
            "failed": False, "managed": True})
        self.assertEqual(resources["fence_node2"]["placements"], [("Started", ["node1"])])
        self.assertEqual(resources["ping_lan"]["placements"],
                         [("Started", ["node2"]), ("Started", ["node1"])])

    def test_both_nodes_report_same_cluster(self):
        other = cluster.parse_crm_mon(section(NODE2_STATUS, "crm_mon"))
        self.assertEqual(other, self.crm)

    def test_pacemaker_not_running(self):
        with self.assertRaisesRegex(ValueError, "Connection to cluster failed: Connection refused"):
            cluster.parse_crm_mon(CRM_STOPPED)

    def test_not_xml(self):
        with self.assertRaisesRegex(ValueError, "^crm_mon: command not found$"):
            cluster.parse_crm_mon("\ncrm_mon: command not found\ndalej\n")
        with self.assertRaisesRegex(ValueError, "^brak odpowiedzi$"):
            cluster.parse_crm_mon("")

    def test_no_summary_no_error(self):
        with self.assertRaisesRegex(ValueError, "^Dziwny stan$"):
            cluster.parse_crm_mon('<pacemaker-result><status code="1" message="Dziwny stan"/>'
                                  '</pacemaker-result>')
        with self.assertRaisesRegex(ValueError, "^brak podsumowania$"):
            cluster.parse_crm_mon("<pacemaker-result/>")

    def test_no_dc(self):
        crm = cluster.parse_crm_mon(crm_xml(NODE1_STATUS, set_attr("summary/current_dc",
                                                                   present="false")))
        self.assertIsNone(crm["dc"])

    def test_options(self):
        def edit(root):
            options = root.find("summary/cluster_options")
            options.set("stonith-enabled", "false")
            options.set("maintenance-mode", "true")
        crm = cluster.parse_crm_mon(crm_xml(NODE1_STATUS, edit))
        self.assertEqual((crm["stonith_enabled"], crm["maintenance_mode"]), (False, True))

    def test_failures_and_resource_flags(self):
        def edit(root):
            failures = ET.SubElement(root, "failures")
            ET.SubElement(failures, "failure", op_key="DRBD_FS_start_0", node="node1",
                          exitstatus="error", exitreason="Couldn't mount device")
            for resource in root.iter("resource"):
                if resource.get("id") == "ClusterVIP":
                    resource.set("failed", "true")
                if resource.get("id") == "DRBD_FS":
                    resource.set("managed", "false")
        crm = cluster.parse_crm_mon(crm_xml(NODE1_STATUS, edit))
        self.assertEqual(crm["failures"], [{"op_key": "DRBD_FS_start_0", "node": "node1",
                                            "exitstatus": "error",
                                            "exitreason": "Couldn't mount device"}])
        self.assertTrue(crm["resources"]["ClusterVIP"]["failed"])
        self.assertFalse(crm["resources"]["DRBD_FS"]["managed"])
        self.assertTrue(crm["resources"]["DRBD_r0"]["managed"])

    def test_one_failed_instance_marks_whole_clone(self):
        def edit(root):
            next(r for r in root.iter("resource") if r.get("id") == "ping_lan").set("failed", "true")
        crm = cluster.parse_crm_mon(crm_xml(NODE1_STATUS, edit))
        self.assertTrue(crm["resources"]["ping_lan"]["failed"])


class SnapshotTest(unittest.TestCase):
    def test_real_node(self):
        s = snapshot(NODE2_STATUS)
        self.assertEqual((s["host"], s["crm_error"], s["qdevice"], s["cluster_name"]),
                         ("node2", None, "Connected", "hacluster_cluster"))
        self.assertEqual(s["crm"]["dc"], "node1")
        self.assertTrue(s["quorum"]["quorate"])
        self.assertEqual(s["drbd"][0]["role"], "Primary")

    def test_stopped_cluster(self):
        s = snapshot(NODE1_STATUS, crm_mon=CRM_STOPPED, quorum=QUORUM_STOPPED,
                     qdevice=QDEVICE_STOPPED, drbd=DRBD_UNCONFIGURED)
        self.assertIsNone(s["crm"])
        self.assertEqual(s["crm_error"], "crm_mon: Connection to cluster failed: Connection refused")
        self.assertIsNone(s["quorum"])
        self.assertEqual(s["quorum_error"], "Cannot initialize CMAP service")
        self.assertEqual((s["qdevice"], s["cluster_name"]), (None, None))
        self.assertTrue(s["qdevice_error"].startswith("Can't connect to QDevice socket"))

    def test_missing_sections(self):
        s = cluster.cluster_snapshot({})
        self.assertEqual(s, {"host": "", "crm": None, "crm_error": "brak odpowiedzi",
                             "quorum": None, "quorum_error": "brak odpowiedzi", "qdevice": None,
                             "cluster_name": None, "qdevice_error": "brak odpowiedzi", "drbd": []})


class ClusterViewTest(unittest.TestCase):
    def test_prefers_dc(self):
        snapshots = healthy()
        self.assertIs(cluster.cluster_view(snapshots), snapshots[1])
        reordered = {2: snapshots[2], 1: snapshots[1]}
        self.assertIs(cluster.cluster_view(reordered), snapshots[1])

    def test_falls_back_to_any_node_with_pacemaker(self):
        snapshots = healthy()
        self.assertIs(cluster.cluster_view({1: cluster.ClusterError("SSH"), 2: snapshots[2]}),
                      snapshots[2])
        stopped = snapshot(NODE1_STATUS, crm_mon=CRM_STOPPED)
        self.assertIs(cluster.cluster_view({1: stopped, 2: snapshots[2]}), snapshots[2])

    def test_no_view(self):
        self.assertIsNone(cluster.cluster_view({}))
        self.assertIsNone(cluster.cluster_view({1: cluster.ClusterError("SSH"),
                                                2: snapshot(NODE2_STATUS, crm_mon=CRM_STOPPED)}))


class AssessTest(unittest.TestCase):
    def assess(self, snapshots):
        level, issues = cluster.assess(snapshots)
        self.assertEqual(level, max((lvl for lvl, _ in issues), default=0))
        self.assertEqual([lvl for lvl, _ in issues], sorted((lvl for lvl, _ in issues),
                                                            reverse=True))  # najpierw problemy
        return level, issues

    def test_healthy_real_cluster(self):
        self.assertEqual(self.assess(healthy()), (0, []))

    def test_no_data_at_all(self):
        self.assertEqual(self.assess({}), (2, [(2, "brak danych o klastrze z żadnego węzła")]))

    def test_both_nodes_unreachable(self):
        level, issues = self.assess({1: cluster.ClusterError("SSH: timeout"),
                                     2: cluster.ClusterError("SSH: No route to host")})
        self.assertEqual(level, 2)
        self.assertEqual(issues, [(2, "brak danych o klastrze z żadnego węzła"),
                                  (1, "node1: brak danych o klastrze (SSH: timeout)"),
                                  (1, "node2: brak danych o klastrze (SSH: No route to host)")])

    def test_one_node_unreachable(self):
        level, issues = self.assess({1: snapshot(NODE1_STATUS),
                                     2: cluster.ClusterError("SSH: No route to host")})
        self.assertEqual((level, issues),
                         (1, [(1, "node2: brak danych o klastrze (SSH: No route to host)")]))

    def test_no_quorum(self):
        quorum = section(NODE1_STATUS, "quorum").replace(
            "Quorate:          Yes", "Quorate:          No").replace(
            "Total votes:      3", "Total votes:      1")
        level, issues = self.assess({1: snapshot(NODE1_STATUS, quorum=quorum),
                                     2: snapshot(NODE2_STATUS)})
        self.assertEqual(level, 2)
        self.assertIn((2, "node1: BRAK KWORUM (1 z 3 głosów)"), issues)

    def test_cluster_stopped_on_one_node_is_a_warning(self):
        # celowe „Zatrzymaj klaster” na node1: node2 ma kworum (własny głos + QDevice)
        def edit(root):
            next(n for n in root.iterfind("nodes/node") if n.get("name") == "node1").set(
                "online", "false")
            for resource in root.iter("resource"):
                node = resource.find("node")
                if node is not None and node.get("name") == "node1":
                    resource.set("role", "Stopped")
                    resource.remove(node)
        quorum = section(NODE2_STATUS, "quorum").replace("Total votes:      3",
                                                         "Total votes:      2")
        snapshots = {
            1: snapshot(NODE1_STATUS, crm_mon=CRM_STOPPED, quorum=QUORUM_STOPPED,
                        qdevice=QDEVICE_STOPPED, drbd=DRBD_UNCONFIGURED),
            2: snapshot(NODE2_STATUS, crm_mon=crm_xml(NODE2_STATUS, edit), quorum=quorum,
                        drbd=DRBD_WFCONNECTION)}
        level, issues = self.assess(snapshots)
        self.assertEqual(level, 1)
        self.assertEqual(sorted(text for _, text in issues), sorted([
            "node1: Corosync nie działa (Cannot initialize CMAP service)",
            "node1: Pacemaker — crm_mon: Connection to cluster failed: Connection refused",
            "node1 drbd0: Unconfigured — brak połączenia z partnerem",
            "node2 drbd0: WFConnection — brak połączenia z partnerem",
            "node1: offline w Pacemakerze",
            "zasób fence_node2 zatrzymany"]))

    def test_cluster_stopped_everywhere_is_a_problem(self):
        stopped = dict(crm_mon=CRM_STOPPED, quorum=QUORUM_STOPPED, qdevice=QDEVICE_STOPPED)
        level, issues = self.assess({1: snapshot(NODE1_STATUS, **stopped),
                                     2: snapshot(NODE2_STATUS, **stopped)})
        self.assertEqual(level, 2)
        self.assertEqual(issues, [
            (2, "node1: Corosync nie działa (Cannot initialize CMAP service)"),
            (2, "node1: Pacemaker — crm_mon: Connection to cluster failed: Connection refused"),
            (2, "node2: Corosync nie działa (Cannot initialize CMAP service)"),
            (2, "node2: Pacemaker — crm_mon: Connection to cluster failed: Connection refused")])

    def test_qdevice(self):
        failed = section(NODE1_STATUS, "qdevice").replace("State:\t\t\tConnected",
                                                          "State:\t\t\tConnect failed")
        level, issues = self.assess({1: snapshot(NODE1_STATUS, qdevice=failed),
                                     2: snapshot(NODE2_STATUS, qdevice=QDEVICE_STOPPED)})
        self.assertEqual(level, 1)
        self.assertEqual(issues, [
            (1, "node1: QDevice — Connect failed"),
            (1, "node2: QDevice nie działa (Can't connect to QDevice socket (is QDevice "
                "running?): No such file or directory)")])

    def test_drbd_synchronising(self):
        level, issues = self.assess({1: snapshot(NODE1_STATUS, drbd=DRBD_SYNC_TARGET),
                                     2: snapshot(NODE2_STATUS, drbd=DRBD_SYNC_SOURCE)})
        self.assertEqual((level, issues), (1, [(1, "node1 drbd0: synchronizacja (25.1%)"),
                                               (1, "node2 drbd0: synchronizacja (25.1%)")]))

    def test_drbd_sync_without_progress_line(self):
        text = DRBD_SYNC_TARGET.replace("SyncTarget", "WFBitMapT").split("\t")[0]
        _, issues = self.assess({1: snapshot(NODE1_STATUS, drbd=text), 2: snapshot(NODE2_STATUS)})
        self.assertEqual(issues, [(1, "node1 drbd0: synchronizacja (WFBitMapT)")])

    def test_drbd_standalone(self):
        level, issues = self.assess({1: snapshot(NODE1_STATUS),
                                     2: snapshot(NODE2_STATUS, drbd=DRBD_STANDALONE)})
        self.assertEqual(level, 2)
        self.assertEqual(issues, [(2, "node2 drbd0: StandAlone — replikacja wyłączona, możliwy "
                                      "split-brain")])

    def test_drbd_split_brain(self):
        level, issues = self.assess({1: snapshot(NODE1_STATUS, drbd=DRBD_STANDALONE),
                                     2: snapshot(NODE2_STATUS, drbd=DRBD_STANDALONE)})
        self.assertEqual(level, 2)
        self.assertIn((2, "DRBD Primary na obu węzłach — split-brain"), issues)
        self.assertEqual(len(issues), 3)

    def test_drbd_disk_not_up_to_date(self):
        text = section(NODE1_STATUS, "drbd").replace("ds:UpToDate/UpToDate",
                                                     "ds:Inconsistent/UpToDate")
        level, issues = self.assess({1: snapshot(NODE1_STATUS, drbd=text),
                                     2: snapshot(NODE2_STATUS)})
        self.assertEqual((level, issues), (1, [(1, "node1 drbd0: dyski Inconsistent/UpToDate")]))

    def test_drbd_missing(self):
        level, issues = self.assess({1: snapshot(NODE1_STATUS, drbd=DRBD_NO_MODULE),
                                     2: snapshot(NODE2_STATUS)})
        self.assertEqual((level, issues), (1, [(1, "node1: brak urządzeń w /proc/drbd")]))

    def test_partition_without_quorum(self):
        level, issues = self.assess(both(set_attr("summary/current_dc", with_quorum="false")))
        self.assertEqual((level, issues), (2, [(2, "Pacemaker: partycja bez kworum")]))

    def test_node_states(self):
        cases = [({"unclean": "true"}, 2, "node2: stan nieczysty (unclean) — wymaga ogrodzenia"),
                 ({"online": "false"}, 1, "node2: offline w Pacemakerze"),
                 ({"standby": "true"}, 1, "node2: standby"),
                 ({"maintenance": "true"}, 1, "node2: tryb konserwacji węzła")]
        for attributes, expected_level, text in cases:
            with self.subTest(text=text):
                def edit(root):
                    node = next(n for n in root.iterfind("nodes/node") if n.get("name") == "node2")
                    for name, value in attributes.items():
                        node.set(name, value)
                self.assertEqual(self.assess(both(edit)), (expected_level, [(expected_level, text)]))

    def test_standby_and_maintenance_together(self):
        def edit(root):
            node = next(n for n in root.iterfind("nodes/node") if n.get("name") == "node1")
            node.set("standby", "true")
            node.set("maintenance", "true")
        self.assertEqual(self.assess(both(edit))[1],
                         [(1, "node1: standby"), (1, "node1: tryb konserwacji węzła")])

    def test_stonith_disabled(self):
        def edit(root):
            root.find("summary/cluster_options").set("stonith-enabled", "false")
        self.assertEqual(self.assess(both(edit)), (1, [
            (1, "STONITH wyłączony (stonith-enabled=false) — brak ochrony przed split-brainem")]))

    def test_maintenance_mode(self):
        def edit(root):
            root.find("summary/cluster_options").set("maintenance-mode", "true")
        self.assertEqual(self.assess(both(edit)),
                         (1, [(1, "klaster w trybie konserwacji (maintenance-mode)")]))

    def test_operation_failures(self):
        def edit(root):
            failures = ET.SubElement(root, "failures")
            ET.SubElement(failures, "failure", op_key="DRBD_FS_start_0", node="node1",
                          exitstatus="error", exitreason="Couldn't mount device")
            ET.SubElement(failures, "failure", op_key="ClusterVIP_monitor_20000", node="node2",
                          exitstatus="not running", exitreason="")
        self.assertEqual(self.assess(both(edit)), (2, [
            (2, "błąd operacji DRBD_FS_start_0 na node1: Couldn't mount device"),
            (2, "błąd operacji ClusterVIP_monitor_20000 na node2: not running")]))

    def test_resource_flags(self):
        def edit(root):
            for resource in root.iter("resource"):
                if resource.get("id") == "ClusterVIP":
                    resource.set("failed", "true")
                elif resource.get("id") == "DRBD_FS":
                    resource.set("role", "Stopped")
                    resource.remove(resource.find("node"))
                elif resource.get("id") == "fence_node1":
                    resource.set("managed", "false")
        self.assertEqual(self.assess(both(edit)), (2, [
            (2, "zasób ClusterVIP w stanie błędu"),
            (1, "zasób DRBD_FS zatrzymany"),
            (1, "zasób fence_node1 niezarządzany (unmanaged)")]))

    def test_view_comes_from_one_node_only(self):
        # uwagi Pacemakera nie dublują się, choć oba węzły zgłaszają ten sam stan
        def edit(root):
            root.find("summary/cluster_options").set("stonith-enabled", "false")
        self.assertEqual(len(self.assess(both(edit))[1]), 1)


class DataConsistencyTest(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(cluster.data_consistency(healthy()),
                         (COLOR_ON, "SPÓJNE — obie kopie UpToDate, replikacja Connected"))

    def test_no_data(self):
        expected = (COLOR_UNKNOWN, "nieznana — brak danych DRBD")
        self.assertEqual(cluster.data_consistency({}), expected)
        self.assertEqual(cluster.data_consistency({1: cluster.ClusterError("x")}), expected)
        self.assertEqual(cluster.data_consistency({1: snapshot(NODE1_STATUS, drbd="")}), expected)

    def test_standalone_wins_over_everything(self):
        color, text = cluster.data_consistency({1: snapshot(NODE1_STATUS, drbd=DRBD_SYNC_TARGET),
                                                2: snapshot(NODE2_STATUS, drbd=DRBD_STANDALONE)})
        self.assertEqual(color, COLOR_OFF)
        self.assertTrue(text.startswith("ZAGROŻONA — replikacja wyłączona (StandAlone)"))

    def test_synchronising(self):
        self.assertEqual(
            cluster.data_consistency({1: snapshot(NODE1_STATUS, drbd=DRBD_SYNC_TARGET),
                                      2: snapshot(NODE2_STATUS, drbd=DRBD_SYNC_SOURCE)}),
            (COLOR_UNKNOWN, "SYNCHRONIZACJA 25.1% — kopia docelowa jeszcze niespójna"))

    def test_connected_but_not_up_to_date(self):
        text = section(NODE1_STATUS, "drbd").replace("ds:UpToDate/UpToDate",
                                                     "ds:Inconsistent/UpToDate")
        self.assertEqual(cluster.data_consistency({1: snapshot(NODE1_STATUS, drbd=text)}),
                         (COLOR_UNKNOWN, "NIEPEŁNA — dyski Inconsistent/UpToDate"))

    def test_no_replication(self):
        self.assertEqual(
            cluster.data_consistency({1: snapshot(NODE1_STATUS, drbd=DRBD_UNCONFIGURED),
                                      2: snapshot(NODE2_STATUS, drbd=DRBD_WFCONNECTION)}),
            (COLOR_UNKNOWN, "BEZ REPLIKACJI — Unconfigured, WFConnection; dane aktualne tylko "
                            "na jednym węźle"))

    def test_one_node_is_enough(self):
        self.assertEqual(cluster.data_consistency({1: cluster.ClusterError("SSH"),
                                                   2: snapshot(NODE2_STATUS)})[0], COLOR_ON)


class ResourcesTextTest(unittest.TestCase):
    def test_real_cluster(self):
        crm = cluster.parse_crm_mon(section(NODE1_STATUS, "crm_mon"))
        self.assertEqual(cluster.resources_text(crm), (
            "DRBD_r0: Promoted node2, Unpromoted node1 · DRBD_FS: Started node2 · "
            "ClusterVIP: Started node2 · fence_node1: Started node2 · "
            "fence_node2: Started node1 · ping_lan: Started node1, Started node2"))

    def test_stopped_and_unknown_role(self):
        crm = {"resources": {"A": {"placements": [("Stopped", [])]},
                             "B": {"placements": [("Dziwna", ["n2"]), ("Started", ["n1"]),
                                                  ("Promoted", ["n3", "n4"])]}}}
        self.assertEqual(cluster.resources_text(crm),
                         "A: Stopped · B: Promoted n3/n4, Started n1, Dziwna n2")

    def test_no_resources(self):
        self.assertEqual(cluster.resources_text({"resources": {}}),
                         "brak skonfigurowanych zasobów")


class LevelsTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(cluster.LEVELS, {0: (COLOR_ON, "SPRAWNY"), 1: (COLOR_UNKNOWN, "UWAGA"),
                                          2: (COLOR_OFF, "PROBLEM")})


if __name__ == "__main__":
    unittest.main()
