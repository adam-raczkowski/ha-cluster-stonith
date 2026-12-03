# -*- coding: utf-8 -*-
"""Testy modułu gui: okno panelu od kliknięcia do skutku.

Okno działa naprawdę (platforma Qt offscreen — bez ekranu), z prawdziwymi wątkami
i zegarem. ESP32 udaje tools/fake_esp32.py, ssh — skrypt z support.FAKE_SSH, ping —
funkcja sterowana z testu. Okna dialogowe są podmienione: test ustawia odpowiedź
i sprawdza, o co pytano. Skutek akcji jest sprawdzany tam, gdzie powstaje: w dzienniku
żądań symulatora i w zapisie wywołań ssh.
"""

import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support
from fake_esp32 import PHASES, FakeESP32

APP = support.qt_app()

from PySide6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from stonith_panel import gui  # noqa: E402
from stonith_panel.device import Device  # noqa: E402
from stonith_panel.gui import MainWindow  # noqa: E402

TOKEN, NODE1, NODE2 = support.TOKEN, support.NODE1, support.NODE2
NODE1_STATUS = support.fixture("status-node1.txt")
NODE2_STATUS = support.fixture("status-node2.txt")
YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
CLUSTER_KINDS = ("shutdown", "standby", "cluster", "fence")


def plain(label):
    """Tekst etykiety bez znaczników HTML."""
    return html.unescape(re.sub(r"<[^>]+>", "", label.text()))


def stopped(status):
    """Stan węzła po `pcs cluster stop`: bez Pacemakera, Corosync i QDevice."""
    for name, text in (("crm_mon", support.CRM_STOPPED), ("quorum", support.QUORUM_STOPPED),
                       ("qdevice", support.QDEVICE_STOPPED), ("drbd", support.DRBD_UNCONFIGURED)):
        status = support.replace_section(status, name, text)
    return status


class WindowCase(unittest.TestCase):
    TIME_SCALE = 0.05  # impulsy symulatora 20× krótsze (off: 400 ms, on: 20 ms)
    INTERVAL = 0.2
    CLUSTER_INTERVAL = 0.3

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ssh = support.FakeSSH(self.tmp.name).install()
        self.addCleanup(self.ssh.remove)
        self.fake = FakeESP32(TOKEN, time_scale=self.TIME_SCALE).start()
        self.addCleanup(self.fake.stop)
        self.pings = {NODE1: (True, "0,050 ms"), NODE2: (False, "")}
        self.ping_calls = []
        self.dialogs = []  # (rodzaj, tytuł, treść) każdego okna dialogowego
        self.answer = YES  # odpowiedź na pytania „Tak/Nie”
        self.typed = ("", False)  # wynik pola do wpisania nazwy węzła
        self.window = None
        for target, name, value in (
                (gui, "ping", self.fake_ping),
                # szybszy zegar okna — sama logika bez zmian
                (gui, "TICK_MS", 40), (gui, "FAST_STATUS_S", 0.1),
                (QMessageBox, "question", self.dialog("question", lambda: self.answer)),
                (QMessageBox, "warning", self.dialog("warning", lambda: None)),
                (QMessageBox, "information", self.dialog("information", lambda: None)),
                (QInputDialog, "getText", self.dialog("input", lambda: self.typed))):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_ping(self, address):
        self.ping_calls.append(address)
        return self.pings[address]

    def dialog(self, kind, result):
        def show(parent, title, text, *args, **kwargs):
            self.dialogs.append((kind, title, text))
            return result()
        return show

    def open(self, key=True, port=None, token=TOKEN):
        device = Device("127.0.0.1", port or self.fake.port, token)
        ssh_key = str(self.ssh.key) if key else str(Path(self.tmp.name) / "brak-klucza")
        self.window = MainWindow(device, [NODE1, NODE2], self.INTERVAL, ssh_key, "root",
                                 self.CLUSTER_INTERVAL)
        self.addCleanup(self.close_window)
        self.window.show()
        self.node1, self.node2 = self.window.panels
        self.cluster = self.window.cluster_panel
        return self.window

    def close_window(self):
        self.window.timer.stop()
        support.pump(self.idle)  # wątki w tle kończą pracę, zanim zniknie okno
        self.window.close()
        self.window.deleteLater()
        APP.processEvents()

    def idle(self):
        window = self.window
        return (not window.status_in_flight and window.cluster_pending == 0
                and window.cluster_action is None
                and not any(panel.pinging or panel.sending for panel in window.panels))

    # --- pomocnicze ---

    def log(self):
        return self.window.log_view.toPlainText()

    def lines(self):
        """Wiersze logu zdarzeń bez godziny."""
        return [line[10:] for line in self.log().splitlines()]

    def wait(self, condition, what="warunek", timeout=5.0):
        if not support.pump(condition, timeout):
            self.fail("nie doczekano się: %s\nlog zdarzeń:\n%s" % (what, self.log()))

    def wait_log(self, text):
        self.wait(lambda: text in self.log(), "wpis w logu „%s”" % text)

    def ready(self):
        """ESP32 odczytany i oba węzły przepingowane."""
        self.wait(lambda: self.window.status is not None
                  and all(panel.ping_info != "jeszcze nie sprawdzano" for panel in self.window.panels),
                  "pierwszy odczyt ESP32 i pingi")

    def cluster_ready(self):
        self.wait(lambda: self.window.cluster_assessment is not None, "pierwszy odczyt klastra")

    def freeze(self):
        """Zatrzymuje cykl odświeżania; trwające odczyty dobiegają końca."""
        self.window.timer.stop()
        self.wait(self.idle, "koniec odczytów w tle")

    def healthy_cluster(self):
        self.ssh.set_status(NODE1, NODE1_STATUS)
        self.ssh.set_status(NODE2, NODE2_STATUS)

    def posts(self):
        return [r for r in self.fake.requests if r["method"] == "POST"]

    def cluster_buttons(self):
        return ([panel.cluster_buttons[kind] for panel in self.window.panels
                 for kind in CLUSTER_KINDS]
                + [self.cluster.maintenance_button, self.cluster.cleanup_button])


class DeviceViewTest(WindowCase):
    def test_start(self):
        window = self.open(key=False)
        self.ready()
        self.assertEqual(window.windowTitle(), "STONITH — panel węzłów")
        self.assertRegex(plain(window.header), r"^● ESP32 127\.0\.0\.1 — firmware fake-1\.0\.0 · "
                                               r"link up · uptime \d+ min$")
        self.assertEqual(self.node1.title(), "node1 — 127.0.0.1 · przekaźnik K1")
        self.assertEqual(self.node2.title(), "node2 — 192.0.2.1 · przekaźnik K2")
        self.assertEqual(self.lines()[0], "Panel uruchomiony: ESP32 http://127.0.0.1:%d, "
                                          "ping co 0.2 s" % self.fake.port)
        self.assertIn("ESP32: połączono (firmware fake-1.0.0)", self.lines())
        self.assertEqual(self.posts(), [])

    def test_ping_states(self):
        self.open(key=False)
        self.ready()
        self.assertEqual((self.node1.state.text(), self.node1.ping_label.text()),
                         ("WŁĄCZONY", "ping: odpowiada (0,050 ms)"))
        self.assertEqual((self.node2.state.text(), self.node2.ping_label.text()),
                         ("WYŁĄCZONY", "ping: brak odpowiedzi"))
        self.assertIn("node1 (127.0.0.1): odpowiada na ping — WŁĄCZONY", self.lines())
        self.assertIn("node2 (192.0.2.1): nie odpowiada na ping — WYŁĄCZONY", self.lines())

    def test_ping_error_is_unknown_state(self):
        self.open(key=False)
        self.ready()
        self.pings[NODE1] = (None, "nie znaleziono programu ping")
        self.wait(lambda: self.node1.state.text() == "NIEZNANY", "stan NIEZNANY")
        self.assertEqual(self.node1.ping_label.text(), "ping: nie znaleziono programu ping")
        self.assertIn("node1 (127.0.0.1): błąd pinga: nie znaleziono programu ping", self.lines())
        # nie wiadomo, czy węzeł działa — „Włącz” jest dostępne, ale i tak sprawdzi ping
        self.assertTrue(self.node1.on_button.isEnabled())

    def test_pings_repeat_and_state_is_logged_once(self):
        self.open(key=False)
        self.ready()
        self.wait(lambda: self.ping_calls.count(NODE1) >= 4 and self.ping_calls.count(NODE2) >= 4,
                  "kolejne pingi")
        self.assertEqual(self.log().count("odpowiada na ping — WŁĄCZONY"), 1)
        self.assertEqual(self.log().count("nie odpowiada na ping — WYŁĄCZONY"), 1)
        self.assertRegex(self.node1.countdown.text(), r"^(następny ping za \d+ s|pinguję…)$")

    def test_power_buttons(self):
        self.open(key=False)
        self.ready()
        # node1 odpowiada na ping: krótkie wciśnięcie mogłoby go wyłączyć
        self.assertFalse(self.node1.on_button.isEnabled())
        self.assertEqual(self.node1.on_button.toolTip(),
                         "Węzeł odpowiada na ping — krótkie wciśnięcie mogłoby go wyłączyć")
        self.assertTrue(self.node1.off_button.isEnabled())
        self.assertTrue(self.node2.on_button.isEnabled())
        self.assertTrue(self.node2.off_button.isEnabled())
        self.assertEqual(self.node2.relay_label.text(),
                         "przekaźnik: zwolniony · brak akcji od startu ESP32")
        self.assertTrue(self.node2.progress.isHidden())

    def test_device_unreachable(self):
        self.open(key=False, port=support.free_port())
        self.wait(lambda: self.window.device_error is not None, "błąd połączenia")
        self.assertRegex(plain(self.window.header), r"^● ESP32 127\.0\.0\.1 — brak połączenia")
        for panel in self.window.panels:
            self.assertFalse(panel.on_button.isEnabled())
            self.assertFalse(panel.off_button.isEnabled())
            self.assertEqual(panel.relay_label.text(), "przekaźnik: brak danych z ESP32")
        # pingi węzłów działają niezależnie od ESP32
        self.wait(lambda: self.node1.state.text() == "WŁĄCZONY", "ping mimo braku ESP32")
        support.pump(lambda: False, 0.7)  # kilka kolejnych nieudanych odczytów
        self.assertEqual(self.log().count("ESP32: brak połączenia"), 1)

    def test_wrong_token(self):
        self.open(key=False, token="zly-token")
        self.wait(lambda: len(self.fake.requests) >= 3, "kolejne odczyty z błędnym tokenem")
        self.assertEqual(plain(self.window.header),
                         "● ESP32 127.0.0.1 — urządzenie odrzuciło token (HTTP 401)")
        self.assertEqual({r["code"] for r in self.fake.requests}, {401})
        self.assertFalse(self.node2.off_button.isEnabled())
        self.assertEqual(self.log().count("ESP32: urządzenie odrzuciło token (HTTP 401)"), 1)

    def test_device_lost_and_back(self):
        self.open(key=False)
        self.ready()
        port = self.fake.port
        self.fake.stop()
        self.wait(lambda: self.window.device_error is not None, "utrata ESP32")
        self.assertFalse(self.node2.off_button.isEnabled())
        self.fake = FakeESP32(TOKEN, port=port, time_scale=self.TIME_SCALE).start()
        self.addCleanup(self.fake.stop)
        self.wait(lambda: self.window.status is not None, "powrót ESP32")
        self.assertEqual(self.log().count("ESP32: połączono (firmware fake-1.0.0)"), 2)
        self.wait(lambda: self.node2.off_button.isEnabled(), "przyciski po powrocie ESP32")

    def test_device_restart_is_logged(self):
        self.open(key=False)
        self.ready()
        self.fake.simulate_restart()
        self.wait_log("ESP32: urządzenie zrestartowało się (spadek uptime)")

    def test_pulse_times_match_firmware_simulator(self):
        for action, phases in PHASES.items():
            self.assertEqual(gui.PULSE_MS[action], sum(ms for _, ms, _ in phases), action)
            for name, _, _ in phases:
                self.assertIn(name, gui.PHASE_NAMES)

    def test_pulse_times_match_firmware_config(self):
        # pasek postępu liczy czas impulsu z tych stałych — mają być jak w include/config.h
        text = (support.ROOT / "include" / "config.h").read_text(encoding="utf-8")
        ms = {name: int(value) for name, value in re.findall(
            r"constexpr uint32_t (PULSE_\w+_MS) = (\d+);", text)}
        self.assertEqual(gui.PULSE_MS, {
            "off": ms["PULSE_OFF_MS"], "on": ms["PULSE_ON_MS"],
            "reboot": (ms["PULSE_REBOOT_PRESS_MS"] + ms["PULSE_REBOOT_PAUSE_MS"]
                       + ms["PULSE_REBOOT_PRESS2_MS"])})


class PowerActionTest(WindowCase):
    def start(self):
        self.open(key=False)
        self.ready()

    def test_off(self):
        self.start()
        self.node2.off_button.click()
        self.assertEqual(len(self.dialogs), 1)
        kind, title, text = self.dialogs[0]
        self.assertEqual((kind, title), ("question", "Wyłączyć node2?"))
        self.assertIn("Przekaźnik K2 przytrzyma przycisk zasilania node2 (192.0.2.1) przez 8 s.",
                      text)
        self.assertIn("Węzeł nie odpowiada na ping.", text)
        self.wait_log("node2: PRZYJĘTO off, seq 1, impuls 8000 ms")
        self.assertEqual(self.posts(), [{"method": "POST", "path": "/off", "node": "2",
                                         "code": 202}])
        # w trakcie impulsu: pasek postępu, kanał zablokowany, drugi kanał wolny
        self.wait(lambda: not self.node2.progress.isHidden(), "pasek postępu impulsu")
        self.assertRegex(self.node2.progress.format(),
                         r"^impuls off — przycisk wciśnięty, zostało \d+,\d s$")
        self.assertTrue(self.node2.relay_label.text().startswith(
            "przekaźnik: wciśnięty · ostatnia akcja: off, "))
        self.assertFalse(self.node2.off_button.isEnabled())
        self.assertFalse(self.node2.on_button.isEnabled())
        self.assertTrue(self.node1.off_button.isEnabled())
        self.assertTrue(self.node1.progress.isHidden())
        # po impulsie
        self.wait_log("node2: koniec impulsu off")
        self.wait(lambda: self.node2.progress.isHidden() and self.node2.off_button.isEnabled(),
                  "odblokowanie kanału po impulsie")
        self.assertRegex(self.node2.relay_label.text(),
                         r"^przekaźnik: zwolniony · ostatnia akcja: off, \d+ s temu \(seq 1\)$")
        lines = self.lines()
        self.assertLess(lines.index("node2: wysyłam off (przekaźnik K2)"),
                        lines.index("node2: PRZYJĘTO off, seq 1, impuls 8000 ms"))
        self.assertNotIn("spoza panelu", self.log())  # własny impuls to nie impuls „z zewnątrz”
        self.assertEqual(len(self.posts()), 1)

    def test_off_declined(self):
        self.start()
        self.answer = NO
        self.node1.off_button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Wyłączyć node1?"))
        support.pump(lambda: False, 0.4)
        self.assertEqual(self.posts(), [])
        self.assertNotIn("wysyłam", self.log())
        self.assertFalse(self.node1.sending)

    def test_off_dialog_for_running_node(self):
        self.start()
        self.answer = NO
        self.node1.off_button.click()
        text = self.dialogs[0][2]
        self.assertIn("To twarde wyłączenie — niezapisane dane na węźle przepadną.", text)
        self.assertNotIn("Węzeł nie odpowiada na ping", text)
        self.assertNotIn("członkiem klastra", text)  # bez klucza panel nie zna stanu klastra

    def test_off_warns_about_active_cluster_member(self):
        self.healthy_cluster()
        self.open()
        self.ready()
        self.cluster_ready()
        self.answer = NO
        self.node1.off_button.click()
        text = self.dialogs[0][2]
        self.assertIn("UWAGA: node1 jest aktywnym członkiem klastra.", text)
        self.assertIn("Bezpieczniej: „Zamknij system” albo najpierw „Zatrzymaj klaster”.", text)
        self.assertEqual(self.posts(), [])

    def test_on_when_node_is_down(self):
        self.start()
        self.freeze()
        pings_before = len(self.ping_calls)
        self.node2.on_button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Włączyć node2?"))
        self.assertIn("Przekaźnik K2 wciśnie przycisk zasilania node2 (192.0.2.1) na 0,4 s.",
                      self.dialogs[0][2])
        self.wait_log("node2: PRZYJĘTO on, seq 1, impuls 400 ms")
        # tuż przed impulsem panel jeszcze raz sprawdził ping właśnie tego węzła
        self.assertEqual(self.ping_calls[pings_before:], [NODE2])
        self.assertEqual(self.posts(), [{"method": "POST", "path": "/on", "node": "2",
                                         "code": 202}])

    def test_on_is_not_sent_when_node_answers_in_the_meantime(self):
        self.start()
        self.freeze()
        self.assertTrue(self.node2.on_button.isEnabled())
        self.pings[NODE2] = (True, "1,000 ms")  # węzeł wstał po ostatnim pingu panelu
        self.node2.on_button.click()
        self.wait(lambda: len(self.dialogs) == 2, "ostrzeżenie o niewysłanym impulsie")
        self.assertEqual(self.dialogs[1], ("warning", "Impuls on nie został wysłany",
                                           "node2: węzeł odpowiada na ping."))
        self.assertEqual(self.posts(), [])
        self.assertIn("node2: on NIE wysłane — węzeł odpowiada na ping", self.lines())
        self.assertNotIn("node2: wysyłam on", self.log())
        self.assertFalse(self.node2.sending)
        self.assertEqual(self.node2.state.text(), "WŁĄCZONY")
        self.assertFalse(self.node2.on_button.isEnabled())

    def test_on_is_not_sent_when_ping_cannot_be_checked(self):
        self.start()
        self.freeze()
        self.pings[NODE2] = (None, "nie znaleziono programu ping")
        self.node2.on_button.click()
        self.wait(lambda: len(self.dialogs) == 2, "ostrzeżenie o niewysłanym impulsie")
        self.assertEqual(self.dialogs[1], (
            "warning", "Impuls on nie został wysłany",
            "node2: nie można sprawdzić pinga (nie znaleziono programu ping)."))
        self.assertEqual(self.posts(), [])
        self.assertFalse(self.node2.sending)

    def test_on_is_refused_for_running_node_even_past_the_button(self):
        self.start()
        self.freeze()
        self.node1.on_button.click()  # przycisk wyłączony — kliknięcie nic nie robi
        self.assertEqual(self.dialogs, [])
        self.window.request_action(self.node1, "on")  # z pominięciem przycisku
        self.wait(lambda: len(self.dialogs) == 2, "ostrzeżenie o niewysłanym impulsie")
        self.assertEqual(self.dialogs[1][:2], ("warning", "Impuls on nie został wysłany"))
        self.assertEqual(self.posts(), [])

    def test_on_declined(self):
        self.start()
        self.freeze()
        self.answer = NO
        pings_before = len(self.ping_calls)
        self.node2.on_button.click()
        support.pump(lambda: False, 0.3)
        self.assertEqual((self.posts(), self.ping_calls[pings_before:]), ([], []))

    def test_busy_channel(self):
        self.start()
        self.freeze()  # panel jeszcze nie wie, że kanał jest zajęty
        self.fake.occupy(2, "off", 5)
        self.node2.off_button.click()
        self.wait_log("node2: kanał zajęty (trwa off) — off nie wysłane")
        self.assertEqual(self.fake.accepted_actions(), [])
        self.assertFalse(self.node2.sending)

    def test_lost_post_is_not_retried(self):
        self.start()
        self.fake.drop_actions = 1
        self.node2.off_button.click()
        self.wait_log("Polecenie NIE jest ponawiane; czy zostało przyjęte, pokaże licznik seq "
                      "w /status.")
        self.assertRegex(self.log(), r"node2: off — brak odpowiedzi \(.+\)\. Polecenie NIE jest")
        statuses = len(self.fake.requests)
        self.wait(lambda: len(self.fake.requests) >= statuses + 4, "kolejne odczyty /status")
        self.assertEqual(self.posts(), [{"method": "POST", "path": "/off", "node": "2",
                                         "code": None}])
        self.assertEqual(self.fake.accepted_actions(), [])
        self.assertTrue(self.node2.off_button.isEnabled())

    def test_other_device_answers(self):
        self.start()
        self.freeze()
        self.window.on_action(self.node2, "off", (401, {"error": "unauthorized"}))
        self.window.on_action(self.node2, "off", (500, {"error": "awaria"}))
        self.window.on_action(self.node2, "on", (400, None))
        self.window.on_action(self.node2, "on", (202, None))  # bez treści: czas z PULSE_MS
        self.assertEqual(self.lines()[-4:], [
            "node2: urządzenie odrzuciło token (HTTP 401)",
            "node2: off — nieoczekiwana odpowiedź HTTP 500 awaria",
            "node2: on — nieoczekiwana odpowiedź HTTP 400 ",
            "node2: PRZYJĘTO on, seq None, impuls 400 ms"])

    def test_pulse_sent_by_someone_else(self):
        self.start()
        self.fake.start_action(1, "off")  # jak Pacemaker przez agenta fence_esp32
        self.wait_log("node1: impuls off (seq 1) wysłany spoza panelu")
        self.wait_log("node1: koniec impulsu off")
        self.assertEqual(self.log().count("wysłany spoza panelu"), 1)
        self.assertEqual(self.posts(), [])

    def test_node_is_pinged_right_after_pulse(self):
        self.start()
        self.fake.start_action(2, "off")
        self.wait_log("node2: koniec impulsu off")
        pings = self.ping_calls.count(NODE2)
        self.wait(lambda: self.ping_calls.count(NODE2) > pings, "ping po impulsie", timeout=0.15)


class ClusterViewTest(WindowCase):
    def test_without_key(self):
        self.healthy_cluster()
        self.open(key=False)
        self.ready()
        self.assertEqual(self.cluster.verdict.text(), "BRAK DOSTĘPU")
        self.assertIn("Brak klucza SSH", self.cluster.issues.text())
        self.assertIn("brak-klucza", self.cluster.issues.text())
        for button in self.cluster_buttons() + [self.cluster.refresh_button]:
            self.assertFalse(button.isEnabled(), button.text())
        self.assertEqual([plain(cell) for cell in self.cluster.cells[1]], ["—"] * 6)
        support.pump(lambda: False, 0.5)
        self.assertEqual(self.ssh.calls(), [])
        self.assertTrue(self.node2.off_button.isEnabled())  # zasilanie działa bez klucza

    def test_key_added_while_running(self):
        self.healthy_cluster()
        self.open(key=False)
        self.ready()
        Path(self.window.ssh_key).write_text("klucz\n")
        self.wait(lambda: self.cluster.verdict.text() == "SPRAWNY", "odczyt po dodaniu klucza")

    def test_healthy(self):
        self.healthy_cluster()
        self.open()
        self.cluster_ready()
        self.assertEqual(self.cluster.verdict.text(), "SPRAWNY")
        self.assertEqual(self.cluster.title(), "Klaster hacluster_cluster")
        self.assertEqual([plain(cell) for cell in self.cluster.cells[1]],
                         ["online, DC", "tak (3/3)", "Connected", "Secondary", "UpToDate",
                          "Connected"])
        self.assertEqual([plain(cell) for cell in self.cluster.cells[2]],
                         ["online", "tak (3/3)", "Connected", "Primary", "UpToDate", "Connected"])
        self.assertEqual(plain(self.cluster.data), "Spójność danych (DRBD): SPÓJNE — obie kopie "
                                                   "UpToDate, replikacja Connected")
        self.assertEqual(plain(self.cluster.info), "Pacemaker: DC node1 · partycja z kworum · "
                                                   "STONITH włączony · konserwacja nie")
        self.assertEqual(plain(self.cluster.resources), (
            "Zasoby: DRBD_r0: Promoted node2, Unpromoted node1 · DRBD_FS: Started node2 · "
            "ClusterVIP: Started node2 · fence_node1: Started node2 · "
            "fence_node2: Started node1 · ping_lan: Started node1, Started node2"))
        self.assertEqual(plain(self.cluster.issues), "Uwagi: brak")
        self.assertIn("Klaster: SPRAWNY — brak uwag", self.lines())
        self.assertEqual(set(self.ssh.calls()), {("root@127.0.0.1", "status"),
                                                 ("root@192.0.2.1", "status")})

    def test_reading_state_sends_no_actions(self):
        self.healthy_cluster()
        self.open()
        self.cluster_ready()
        self.wait(lambda: len(self.ssh.calls()) >= 8, "kolejne odczyty stanu")
        self.assertEqual(self.ssh.actions(), [])
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.log().count("Klaster: SPRAWNY"), 1)

    def test_one_node_unreachable(self):
        self.ssh.set_status(NODE1, NODE1_STATUS)
        self.open()
        self.cluster_ready()
        issue = ("node2: brak danych o klastrze (SSH: ssh: connect to host 192.0.2.1 port 22: "
                 "No route to host)")
        self.assertEqual(self.cluster.verdict.text(), "UWAGA")
        self.assertEqual([plain(cell) for cell in self.cluster.cells[2]],
                         ["brak danych", "—", "—", "—", "—", "—"])
        self.assertEqual(plain(self.cluster.cells[1][0]), "online, DC")
        self.assertIn(issue, plain(self.cluster.issues))
        self.assertEqual(self.lines().count("Klaster: UWAGA"), 1)
        self.assertIn("Klaster: UWAGA — " + issue, self.lines())

    def test_no_node_reachable(self):
        self.open()
        self.cluster_ready()
        self.assertEqual(self.cluster.verdict.text(), "PROBLEM")
        self.assertIn("brak danych o klastrze z żadnego węzła", plain(self.cluster.issues))
        self.assertEqual(plain(self.cluster.info),
                         "Pacemaker: brak widoku klastra z żadnego węzła")
        self.assertEqual(plain(self.cluster.data),
                         "Spójność danych (DRBD): nieznana — brak danych DRBD")
        for button in self.cluster_buttons():
            self.assertFalse(button.isEnabled(), button.text())
        self.assertTrue(self.cluster.refresh_button.isEnabled())

    def test_problem_appears_and_clears(self):
        self.healthy_cluster()
        self.open()
        self.cluster_ready()
        issue = "node2 drbd0: StandAlone — replikacja wyłączona, możliwy split-brain"
        self.ssh.set_status(NODE2, support.replace_section(NODE2_STATUS, "drbd",
                                                           support.DRBD_STANDALONE))
        self.wait_log("Klaster: PROBLEM — " + issue)
        self.assertEqual(self.cluster.verdict.text(), "PROBLEM")
        self.assertEqual(plain(self.cluster.cells[2][5]), "StandAlone")
        self.assertIn("ZAGROŻONA", plain(self.cluster.data))
        calls = len(self.ssh.calls())
        self.wait(lambda: len(self.ssh.calls()) >= calls + 4, "kolejne odczyty stanu")
        self.ssh.set_status(NODE2, NODE2_STATUS)
        self.wait_log("Klaster: ustąpiło — " + issue)
        self.wait(lambda: self.cluster.verdict.text() == "SPRAWNY", "powrót do SPRAWNY")
        self.assertEqual(self.log().count("Klaster: PROBLEM — " + issue), 1)

    def test_sync_progress_does_not_flood_log(self):
        self.ssh.set_status(NODE1, support.replace_section(NODE1_STATUS, "drbd",
                                                           support.DRBD_SYNC_TARGET))
        self.ssh.set_status(NODE2, NODE2_STATUS)
        self.open()
        self.cluster_ready()
        self.assertEqual(self.cluster.verdict.text(), "UWAGA")
        self.assertEqual(plain(self.cluster.cells[1][5]), "SyncTarget 25.1%")
        self.ssh.set_status(NODE1, support.replace_section(
            NODE1_STATUS, "drbd", support.DRBD_SYNC_TARGET.replace("25.1%", "60.4%")))
        self.wait(lambda: plain(self.cluster.cells[1][5]) == "SyncTarget 60.4%", "postęp 60,4%")
        self.assertIn("SYNCHRONIZACJA 60.4%", plain(self.cluster.data))
        self.assertEqual(self.log().count("node1 drbd0: synchronizacja"), 1)

    def test_stopped_cluster_on_one_node(self):
        self.ssh.set_status(NODE1, stopped(NODE1_STATUS))
        self.ssh.set_status(NODE2, NODE2_STATUS)
        self.open()
        self.cluster_ready()
        self.assertEqual(self.cluster.verdict.text(), "UWAGA")  # node2 ma kworum
        self.assertEqual([plain(cell) for cell in self.cluster.cells[1]],
                         ["nie działa", "Corosync nie działa", "nie działa", "?", "?",
                          "Unconfigured"])


class ClusterActionTest(WindowCase):
    def start(self, node1=NODE1_STATUS, node2=NODE2_STATUS):
        self.ssh.set_status(NODE1, node1)
        self.ssh.set_status(NODE2, node2)
        self.open()
        self.ready()
        self.wait(lambda: len(self.window.cluster_snapshots) == 2
                  and self.window.cluster_assessment is not None, "odczyt klastra z obu węzłów")

    def finished(self, description, outcome="OK"):
        self.wait_log("Klaster: %s — %s" % (description, outcome))
        self.wait(lambda: self.window.cluster_action is None, "koniec akcji")

    def test_controls_in_healthy_cluster(self):
        self.start()
        for panel in self.window.panels:
            self.assertEqual({kind: (button.text(), button.isEnabled())
                              for kind, button in panel.cluster_buttons.items()},
                             {"shutdown": ("Zamknij system", True), "standby": ("Standby", True),
                              "cluster": ("Zatrzymaj klaster", True), "fence": ("Ogrodź", True)})
        self.assertEqual(self.cluster.maintenance_button.text(), "Włącz tryb konserwacji")
        for button in (self.cluster.maintenance_button, self.cluster.cleanup_button,
                       self.cluster.refresh_button):
            self.assertTrue(button.isEnabled())
        self.assertEqual(self.node1.cluster_buttons["fence"].toolTip(),
                         "pcs stonith fence node1 z node2 — test STONITH: twarde wyłączenie "
                         "przez ESP32")

    def test_standby(self):
        self.start()
        self.node1.cluster_buttons["standby"].click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Przełączyć node1 w standby?"))
        # akcja trwa: pozostałe przyciski klastra są zablokowane
        self.assertEqual(self.window.cluster_action, "standby node1 (na node1)")
        self.assertEqual(self.cluster.countdown.text(), "wykonuję: standby node1 (na node1)…")
        for button in self.cluster_buttons():
            self.assertFalse(button.isEnabled(), button.text())
        self.finished("standby node1 (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "standby node1")])
        self.assertIn("Klaster: standby node1 (na node1) — wysyłam na node1", self.lines())
        self.wait(lambda: all(button.isEnabled() for button in self.cluster_buttons()),
                  "odblokowanie przycisków po akcji")
        self.assertEqual([kind for kind, _, _ in self.dialogs], ["question"])
        self.assertEqual(self.posts(), [])  # akcje klastra nie dotykają ESP32

    def test_unstandby(self):
        def edit(root):
            next(n for n in root.iterfind("nodes/node") if n.get("name") == "node1").set(
                "standby", "true")
        self.start(support.edit_crm(NODE1_STATUS, edit), support.edit_crm(NODE2_STATUS, edit))
        button = self.node1.cluster_buttons["standby"]
        self.assertEqual(button.text(), "Wyjdź ze standby")
        self.assertEqual(self.node2.cluster_buttons["standby"].text(), "Standby")
        self.assertEqual(plain(self.cluster.cells[1][0]), "standby")
        button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Wyjść ze standby: node1?"))
        self.finished("unstandby node1 (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "unstandby node1")])

    def test_cluster_stop(self):
        self.start()
        self.node2.cluster_buttons["cluster"].click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Zatrzymać klaster na node2?"))
        self.finished("cluster-stop (na node2)")
        self.assertEqual(self.ssh.actions(), [("root@192.0.2.1", "cluster-stop")])

    def test_cluster_start(self):
        self.start(node1=stopped(NODE1_STATUS))
        button = self.node1.cluster_buttons["cluster"]
        self.assertEqual((button.text(), button.isEnabled()), ("Uruchom klaster", True))
        self.assertEqual(self.node2.cluster_buttons["cluster"].text(), "Zatrzymaj klaster")
        button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Uruchomić klaster na node1?"))
        self.finished("cluster-start (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "cluster-start")])

    def test_shutdown(self):
        self.start()
        self.node2.cluster_buttons["shutdown"].click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Zamknąć system node2?"))
        self.assertIn("Pacemaker nie będzie go ogradzał.", self.dialogs[0][2])
        self.finished("shutdown (na node2)")
        self.assertEqual(self.ssh.actions(), [("root@192.0.2.1", "shutdown")])
        self.assertEqual(self.posts(), [])

    def test_fence_needs_typed_node_name_and_runs_on_other_node(self):
        self.start()
        self.typed = ("node1", True)
        self.node1.cluster_buttons["fence"].click()
        kind, title, text = self.dialogs[0]
        self.assertEqual((kind, title), ("input", "Ogrodzić node1?"))
        self.assertIn("Pacemaker na node2 wyłączy node1 przez ESP32", text)
        self.assertIn("Wpisz nazwę węzła (node1), aby potwierdzić:", text)
        self.finished("ogrodzenie node1")
        self.assertEqual(self.ssh.actions(), [("root@192.0.2.1", "fence node1")])
        self.assertIn("Klaster: ogrodzenie node1 — wysyłam na node2", self.lines())
        # ogradza Pacemaker przez agenta — panel sam nie wysyła impulsu do ESP32
        self.assertEqual(self.posts(), [])

    def test_fence_other_direction(self):
        self.start()
        self.typed = (" node2 ", True)  # spacje wokół nazwy nie przeszkadzają
        self.node2.cluster_buttons["fence"].click()
        self.finished("ogrodzenie node2")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "fence node2")])

    def test_fence_wrong_name_sends_nothing(self):
        self.start()
        for typed in ("node2", "", "NODE1", "node"):
            with self.subTest(typed=typed):
                self.dialogs.clear()
                self.typed = (typed, True)
                self.node1.cluster_buttons["fence"].click()
                self.assertEqual(self.dialogs[-1], ("information", "Anulowano",
                                                    "Nazwa się nie zgadza — nic nie wysłano."))
                self.assertIsNone(self.window.cluster_action)
        support.pump(lambda: False, 0.3)
        self.assertEqual(self.ssh.actions(), [])

    def test_fence_cancelled(self):
        self.start()
        self.typed = ("node1", False)  # nazwa wpisana, ale okno zamknięte przez „Anuluj”
        self.node1.cluster_buttons["fence"].click()
        self.assertEqual([kind for kind, _, _ in self.dialogs], ["input"])
        support.pump(lambda: False, 0.3)
        self.assertEqual(self.ssh.actions(), [])

    def test_fence_unavailable_without_stonith(self):
        def edit(root):
            root.find("summary/cluster_options").set("stonith-enabled", "false")
        self.start(support.edit_crm(NODE1_STATUS, edit), support.edit_crm(NODE2_STATUS, edit))
        button = self.node1.cluster_buttons["fence"]
        self.assertFalse(button.isEnabled())
        self.assertEqual(button.toolTip(),
                         "wymaga działającego Pacemakera z włączonym STONITH na node2")
        self.typed = ("node1", True)
        button.click()
        self.window.node_cluster_action(self.node1, "fence")  # z pominięciem przycisku
        self.assertEqual(self.dialogs, [])
        self.assertEqual(self.ssh.actions(), [])
        self.assertEqual(self.cluster.verdict.text(), "UWAGA")

    def test_fence_unavailable_when_other_node_has_no_pacemaker(self):
        self.start(node2=stopped(NODE2_STATUS))
        self.assertFalse(self.node1.cluster_buttons["fence"].isEnabled())
        self.assertTrue(self.node2.cluster_buttons["fence"].isEnabled())

    def test_maintenance_on(self):
        self.start()
        self.cluster.maintenance_button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Włączyć tryb konserwacji?"))
        self.finished("maintenance on (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "maintenance on")])

    def test_maintenance_off(self):
        def edit(root):
            root.find("summary/cluster_options").set("maintenance-mode", "true")
        self.start(support.edit_crm(NODE1_STATUS, edit), support.edit_crm(NODE2_STATUS, edit))
        self.assertEqual(self.cluster.maintenance_button.text(), "Wyłącz tryb konserwacji")
        self.assertIn("konserwacja tak", plain(self.cluster.info))
        self.cluster.maintenance_button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Wyłączyć tryb konserwacji?"))
        self.finished("maintenance off (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "maintenance off")])

    def test_cleanup(self):
        self.start()
        self.cluster.cleanup_button.click()
        self.assertEqual(self.dialogs[0][:2], ("question", "Wyczyścić błędy zasobów?"))
        self.finished("cleanup (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "cleanup")])

    def test_cluster_wide_action_goes_to_node_with_pacemaker(self):
        self.start(node1=stopped(NODE1_STATUS))
        self.cluster.cleanup_button.click()
        self.finished("cleanup (na node2)")
        self.assertEqual(self.ssh.actions(), [("root@192.0.2.1", "cleanup")])

    def test_declined(self):
        self.start()
        self.answer = NO
        for button in (self.node1.cluster_buttons["standby"], self.node1.cluster_buttons["cluster"],
                       self.node2.cluster_buttons["shutdown"], self.cluster.maintenance_button,
                       self.cluster.cleanup_button):
            button.click()
            self.assertIsNone(self.window.cluster_action)
        self.assertEqual(len(self.dialogs), 5)
        support.pump(lambda: False, 0.3)
        self.assertEqual(self.ssh.actions(), [])

    def test_failed_action(self):
        self.start()
        self.ssh.set_action(1, out="Stopping Cluster (pacemaker)...\n",
                            err="Error: Stopping the node will cause a loss of the quorum\n")
        self.node1.cluster_buttons["cluster"].click()
        self.finished("cluster-stop (na node1)", "BŁĄD (kod 1)")
        self.assertIn("    Error: Stopping the node will cause a loss of the quorum", self.lines())
        self.assertEqual(self.dialogs[-1], (
            "warning", "Akcja nie powiodła się",
            "cluster-stop (na node1):\n\nStopping Cluster (pacemaker)...\n"
            "Error: Stopping the node will cause a loss of the quorum"))
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "cluster-stop")])  # bez ponowień

    def test_ssh_failure_during_action(self):
        self.start()
        self.ssh.set_action(255, err="ssh: connect to host 127.0.0.1 port 22: Connection refused\n")
        self.cluster.cleanup_button.click()
        problem = "SSH: ssh: connect to host 127.0.0.1 port 22: Connection refused"
        self.finished("cleanup (na node1)", "BŁĄD: " + problem)
        self.assertEqual(self.dialogs[-1], ("warning", "Akcja nie powiodła się",
                                            "cleanup (na node1):\n\n" + problem))

    def test_read_only_script_on_node(self):
        self.start()
        self.ssh.set_action(0, out=NODE1_STATUS)  # dawny cluster-status: zwraca stan, nic nie robi
        self.node1.cluster_buttons["standby"].click()
        self.wait(lambda: self.dialogs[-1][0] == "warning", "ostrzeżenie")
        self.assertIn("na węźle jest skrypt tylko do odczytu", self.dialogs[-1][2])
        self.assertIn("BŁĄD: na węźle jest skrypt tylko do odczytu", self.log())

    def test_one_action_at_a_time(self):
        self.start()
        self.ssh.set_delay(0.4)
        self.node1.cluster_buttons["standby"].click()
        self.node2.cluster_buttons["cluster"].click()  # zablokowany
        self.cluster.cleanup_button.click()  # zablokowany
        self.window.node_cluster_action(self.node2, "shutdown")  # z pominięciem przycisków
        self.window.cluster_wide_action("maintenance")
        self.finished("standby node1 (na node1)")
        self.assertEqual(self.ssh.actions(), [("root@127.0.0.1", "standby node1")])
        self.assertEqual(len(self.dialogs), 1)


class ClusterRefreshTest(WindowCase):
    CLUSTER_INTERVAL = 60  # po pierwszym odczycie panel sam długo nie pyta

    def start(self):
        self.healthy_cluster()
        self.open()
        self.ready()
        self.wait(lambda: len(self.window.cluster_snapshots) == 2
                  and self.window.cluster_pending == 0, "odczyt klastra z obu węzłów")
        self.assertEqual(len(self.ssh.calls()), 2)

    def test_no_reads_between_intervals(self):
        self.start()
        support.pump(lambda: False, 0.6)
        self.assertEqual(len(self.ssh.calls()), 2)
        self.assertRegex(self.cluster.countdown.text(), r"^następne sprawdzenie za (59|60) s$")

    def test_refresh_now(self):
        self.start()
        self.cluster.refresh_button.click()
        self.wait(lambda: len(self.ssh.calls()) == 4, "odczyt na żądanie")
        self.assertEqual(self.ssh.actions(), [])

    def test_state_is_read_right_after_action(self):
        self.start()
        self.cluster.cleanup_button.click()
        self.wait(lambda: len(self.ssh.calls()) == 5, "odczyt stanu zaraz po akcji")
        self.assertEqual(self.ssh.calls()[2], ("root@127.0.0.1", "cleanup"))
        self.assertEqual(sorted(self.ssh.calls()[3:]), [("root@127.0.0.1", "status"),
                                                        ("root@192.0.2.1", "status")])


if __name__ == "__main__":
    unittest.main()
