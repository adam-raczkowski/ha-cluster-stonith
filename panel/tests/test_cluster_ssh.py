# -*- coding: utf-8 -*-
"""Testy modułu cluster: wywołania ssh (odczyt stanu i akcje cluster-panel).

Program ssh jest podmieniony przez PATH skryptem z support.FAKE_SSH — funkcje
uruchamiają prawdziwy proces, ale nic nie wychodzi poza ten komputer.
"""

import os
import tempfile
import unittest
from unittest import mock

import support
from stonith_panel import cluster
from stonith_panel.cluster import ClusterError

NODE1_STATUS = support.fixture("status-node1.txt")


class SshCommandTest(unittest.TestCase):
    def test_arguments(self):
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "/run/user/1000"}):
            command = cluster.ssh_command("192.168.0.10", "root", "/klucz", "standby node1")
        self.assertEqual(command, [
            "ssh", "-i", "/klucz", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "ConnectTimeout=3", "-o", "ServerAliveInterval=5",
            "-o", "ServerAliveCountMax=2", "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ControlMaster=auto", "-o", "ControlPath=/run/user/1000/stonith-panel-%C",
            "-o", "ControlPersist=60", "root@192.168.0.10", "standby node1"])

    def test_remote_command_is_one_argument(self):
        # polecenie jest porównywane na węźle z zamkniętą listą — nie może się rozpaść
        command = cluster.ssh_command("a", "root", "/k", "fence node2")
        self.assertEqual(command[-2:], ["root@a", "fence node2"])

    def test_control_path_without_runtime_dir(self):
        for environment in ({}, {"XDG_RUNTIME_DIR": ""}):
            with self.subTest(environment=environment):
                with mock.patch.dict(os.environ, environment):
                    if not environment:
                        os.environ.pop("XDG_RUNTIME_DIR", None)
                    command = cluster.ssh_command("a", "u", "/k", "status")
                self.assertIn("ControlPath=/tmp/stonith-panel-%C", command)


class SshCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ssh = support.FakeSSH(self.tmp.name).install()
        self.addCleanup(self.ssh.remove)
        self.key = str(self.ssh.key)


class FetchClusterTest(SshCase):
    def test_reads_sections(self):
        self.ssh.set_status("192.168.0.10", NODE1_STATUS)
        sections = cluster.fetch_cluster("192.168.0.10", "root", self.key)
        self.assertEqual(list(sections), ["host", "crm_mon", "quorum", "qdevice", "drbd"])
        self.assertEqual(sections, cluster.parse_sections(NODE1_STATUS))

    def test_runs_ssh_with_panel_key(self):
        self.ssh.set_status("192.168.0.10", NODE1_STATUS)
        cluster.fetch_cluster("192.168.0.10", "operator", self.key)
        self.assertEqual(self.ssh.argv(),
                         [cluster.ssh_command("192.168.0.10", "operator", self.key, "status")[1:]])
        self.assertEqual(self.ssh.calls(), [("operator@192.168.0.10", "status")])

    def test_node_unreachable(self):
        with self.assertRaisesRegex(
                ClusterError, r"^SSH: ssh: connect to host 192\.0\.2\.1 port 22: No route to host$"):
            cluster.fetch_cluster("192.0.2.1", "root", self.key)

    def test_no_sections_and_no_message(self):
        self.ssh.set_status("192.168.0.10", "")
        with self.assertRaisesRegex(ClusterError, r"^SSH: kod wyjścia 0$"):
            cluster.fetch_cluster("192.168.0.10", "root", self.key)

    def test_truncated_output(self):
        self.ssh.set_status("192.168.0.10", "=== host\nnode1\n")
        with self.assertRaises(ClusterError):
            cluster.fetch_cluster("192.168.0.10", "root", self.key)

    def test_timeout(self):
        self.ssh.set_status("192.168.0.10", NODE1_STATUS)
        self.ssh.set_delay(5)
        with mock.patch.object(cluster, "SSH_TIMEOUT_S", 0.3):
            with self.assertRaisesRegex(ClusterError, r"^SSH: .*timed out"):
                cluster.fetch_cluster("192.168.0.10", "root", self.key)

    def test_ssh_not_installed(self):
        with mock.patch.dict(os.environ, {"PATH": self.tmp.name}):
            with self.assertRaisesRegex(ClusterError, r"^SSH: "):
                cluster.fetch_cluster("192.168.0.10", "root", self.key)


class RunPanelCommandTest(SshCase):
    def test_success(self):
        self.ssh.set_action(0, out="node1: Cluster node standby\n")
        result = cluster.run_panel_command("192.168.0.10", "root", self.key, "standby node1")
        self.assertEqual(result, (0, "node1: Cluster node standby"))
        self.assertEqual(self.ssh.calls(), [("root@192.168.0.10", "standby node1")])

    def test_failure_returns_code_and_both_streams(self):
        self.ssh.set_action(1, out="Stopping Cluster (pacemaker)...\n",
                            err="Error: Stopping the node will cause a loss of the quorum\n")
        code, output = cluster.run_panel_command("192.168.0.10", "root", self.key, "cluster-stop")
        self.assertEqual(code, 1)
        self.assertEqual(output, "Stopping Cluster (pacemaker)...\n"
                                 "Error: Stopping the node will cause a loss of the quorum")

    def test_rejected_by_cluster_panel(self):
        self.ssh.set_action(2, err="cluster-panel: niedozwolone polecenie: rm -rf /\n")
        self.assertEqual(cluster.run_panel_command("192.168.0.10", "root", self.key, "rm -rf /"),
                         (2, "cluster-panel: niedozwolone polecenie: rm -rf /"))

    def test_ssh_failure(self):
        self.ssh.set_action(255, err="\nssh: connect to host 192.168.0.10 port 22: "
                                     "Connection refused\n")
        with self.assertRaisesRegex(
                ClusterError, r"^SSH: ssh: connect to host 192\.168\.0\.10 port 22: Connection refused$"):
            cluster.run_panel_command("192.168.0.10", "root", self.key, "cleanup")

    def test_remote_command_exit_255_with_output_is_not_ssh_failure(self):
        self.ssh.set_action(255, out="coś wypisało\n")
        self.assertEqual(cluster.run_panel_command("192.168.0.10", "root", self.key, "cleanup"),
                         (255, "coś wypisało"))

    def test_read_only_script_on_node(self):
        # dawny cluster-status ignoruje polecenie i zwraca stan — akcja NIE została wykonana
        self.ssh.set_action(0, out=NODE1_STATUS)
        with self.assertRaisesRegex(ClusterError, "skrypt tylko do odczytu"):
            cluster.run_panel_command("192.168.0.10", "root", self.key, "standby node1")

    def test_timeout(self):
        self.ssh.set_action(0)
        self.ssh.set_delay(5)
        with mock.patch.object(cluster, "ACTION_TIMEOUT_S", 0.3):
            with self.assertRaisesRegex(ClusterError, r"^SSH: .*timed out"):
                cluster.run_panel_command("192.168.0.10", "root", self.key, "cluster-start")

    def test_action_is_sent_once(self):
        self.ssh.set_action(1, err="Error\n")
        cluster.run_panel_command("192.168.0.11", "root", self.key, "fence node1")
        self.assertEqual(self.ssh.calls(), [("root@192.168.0.11", "fence node1")])


if __name__ == "__main__":
    unittest.main()
