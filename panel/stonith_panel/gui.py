# -*- coding: utf-8 -*-
"""Okno panelu (PySide6): stan i zasilanie węzłów, stan i akcje klastra, log zdarzeń."""

import functools
import html
import math
import os
import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .cluster import (DRBD_SYNCING, LEVELS, assess, cluster_snapshot, cluster_view,
                      data_consistency, fetch_cluster, resources_text, run_panel_command)
from .device import ping
from .fmt import COLOR_OFF, COLOR_ON, COLOR_UNKNOWN, colored, dot, format_duration

# Czasy impulsów jak w include/config.h (reboot = 8000 + 5000 + 400).
PULSE_MS = {"off": 8000, "on": 400, "reboot": 13400}
PHASE_NAMES = {"press": "przycisk wciśnięty", "pause": "przerwa", "press2": "drugie wciśnięcie"}

TICK_MS = 200  # odświeżanie widoku i odliczania
FAST_STATUS_S = 0.5  # odpytywanie /status w trakcie impulsu


class Dispatcher(QObject):
    """Uruchamia blokujące wywołania w wątkach, a wynik oddaje w wątku GUI."""

    _done = Signal(object, object)

    def __init__(self):
        super().__init__()
        self._done.connect(self._deliver)

    def run(self, function, callback):
        def worker():
            try:
                result = function()
            except Exception as error:  # wyjątek trafia do wywołującego jako wynik
                result = error
            try:
                self._done.emit(callback, result)
            except RuntimeError:
                pass  # okno już zamknięte, obiekt Qt usunięty — wynik niepotrzebny

        threading.Thread(target=worker, daemon=True).start()

    @Slot(object, object)
    def _deliver(self, callback, result):
        callback(result)


class NodePanel(QGroupBox):
    """Stan jednego węzła (ping + kanał przekaźnika) i przyciski on/off."""

    def __init__(self, node, address, owner):
        super().__init__("node%d — %s · przekaźnik K%d" % (node, address, node))
        self.node = node
        self.address = address
        self.ping_state = None  # True = odpowiada, False = nie odpowiada, None = nieznany
        self.ping_info = "jeszcze nie sprawdzano"
        self.pinging = False
        self.next_ping_at = 0.0
        self.sending = False  # trwa kontrola przed impulsem albo POST
        self.was_busy = False
        self.own_seq = None  # seq ostatniej akcji przyjętej z tego panelu

        self.dot = QLabel()
        self.state = QLabel()
        font = self.state.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        self.state.setFont(font)
        self.dot.setFont(font)
        self.state.setToolTip("Stan na podstawie pinga %s" % address)
        self.countdown = QLabel()
        self.countdown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.ping_label = QLabel()
        self.relay_label = QLabel()
        self.relay_label.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        policy = self.progress.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # przyciski nie skaczą, gdy pasek się pojawia
        self.progress.setSizePolicy(policy)
        self.progress.setVisible(False)
        # zasilanie przez ESP32
        self.on_button = QPushButton("Włącz")
        self.off_button = QPushButton("Wyłącz twardo")
        self.on_button.clicked.connect(lambda: owner.request_action(self, "on"))
        self.off_button.clicked.connect(lambda: owner.request_action(self, "off"))
        # akcje klastra przez SSH (cluster-panel); etykiety i dostępność ustawia okno
        self.cluster_buttons = {kind: QPushButton() for kind in ("shutdown", "standby",
                                                                 "cluster", "fence")}
        for kind, button in self.cluster_buttons.items():
            button.clicked.connect(functools.partial(owner.node_cluster_action, self, kind))

        top = QHBoxLayout()
        top.addWidget(self.dot)
        top.addWidget(self.state)
        top.addStretch(1)
        top.addWidget(self.countdown)
        controls = QGridLayout()
        controls.addWidget(QLabel("Zasilanie:"), 0, 0)
        for column, button in enumerate((self.on_button, self.off_button,
                                         self.cluster_buttons["shutdown"]), start=1):
            controls.addWidget(button, 0, column)
        controls.addWidget(QLabel("Klaster:"), 1, 0)
        for column, kind in enumerate(("standby", "cluster", "fence"), start=1):
            controls.addWidget(self.cluster_buttons[kind], 1, column)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.ping_label)
        layout.addWidget(self.relay_label)
        layout.addWidget(self.progress)
        layout.addStretch(1)
        layout.addLayout(controls)

    def set_cluster_controls(self, controls):
        """controls: {rodzaj: (aktywny, etykieta, podpowiedź)} — z MainWindow.node_controls()."""
        for kind, (enabled, label, tooltip) in controls.items():
            button = self.cluster_buttons[kind]
            button.setText(label)
            button.setEnabled(enabled)
            button.setToolTip(tooltip)

    def refresh(self, now, status, status_age_s):
        if self.ping_state is True:
            color, text = COLOR_ON, "WŁĄCZONY"
        elif self.ping_state is False:
            color, text = COLOR_OFF, "WYŁĄCZONY"
        else:
            color, text = COLOR_UNKNOWN, "NIEZNANY"
        self.dot.setText(dot(color))
        self.state.setText(text)
        if self.pinging:
            self.countdown.setText("pinguję…")
        else:
            seconds = max(0, math.ceil(self.next_ping_at - now))
            self.countdown.setText("następny ping za %d s" % seconds)

        if self.ping_state is True:
            self.ping_label.setText("ping: odpowiada (%s)" % self.ping_info)
        elif self.ping_state is False:
            self.ping_label.setText("ping: brak odpowiedzi")
        else:
            self.ping_label.setText("ping: %s" % self.ping_info)

        channel = None
        if status is not None:
            channel = next((n for n in status["nodes"] if n.get("node") == self.node), None)
        busy = bool(channel and channel.get("busy"))
        self.relay_label.setText(self._relay_text(channel, status, status_age_s))
        self._show_pulse(channel if busy else None, status, status_age_s)

        can_act = channel is not None and not busy and not self.sending
        self.on_button.setEnabled(can_act and self.ping_state is not True)
        self.off_button.setEnabled(can_act)
        self.on_button.setToolTip(
            "Węzeł odpowiada na ping — krótkie wciśnięcie mogłoby go wyłączyć"
            if self.ping_state is True else "Krótkie wciśnięcie przycisku zasilania (0,4 s)")
        self.off_button.setToolTip("Przytrzymanie przycisku zasilania przez 8 s (ESP32) — twarde "
                                   "wyłączenie, jak wyciągnięcie wtyczki")

    def _relay_text(self, channel, status, status_age_s):
        if self.sending:
            return "wysyłanie polecenia…"
        if channel is None:
            return "przekaźnik: brak danych z ESP32"
        relay = "wciśnięty" if channel.get("relay") else "zwolniony"
        last = channel.get("last_action")
        if not last or last == "none" or channel.get("last_action_ms") is None:
            return "przekaźnik: %s · brak akcji od startu ESP32" % relay
        ago = status["uptime_ms"] - channel["last_action_ms"] + status_age_s * 1000
        return "przekaźnik: %s · ostatnia akcja: %s, %s temu (seq %s)" % (
            relay, last, format_duration(ago), channel.get("seq"))

    def _show_pulse(self, channel, status, status_age_s):
        total = PULSE_MS.get(channel.get("action")) if channel else None
        if not total or channel.get("last_action_ms") is None:
            self.progress.setVisible(False)
            return
        elapsed = status["uptime_ms"] - channel["last_action_ms"] + status_age_s * 1000
        remaining = max(0.0, (total - elapsed) / 1000)
        self.progress.setValue(int(min(1000, max(0, elapsed * 1000 / total))))
        self.progress.setFormat(("impuls %s — %s, zostało %.1f s" % (
            channel["action"], PHASE_NAMES.get(channel.get("phase"), channel.get("phase")),
            remaining)).replace(".", ","))
        self.progress.setVisible(True)


class ClusterPanel(QGroupBox):
    """Stan klastra: ocena ogólna, tabela węzłów, spójność danych, zasoby i uwagi."""

    COLUMNS = ("", "Pacemaker", "Kworum (głosy)", "QDevice", "DRBD rola", "DRBD dysk",
               "Replikacja")

    def __init__(self, nodes, owner):
        super().__init__("Klaster")
        self.dot = QLabel()
        self.verdict = QLabel()
        font = self.verdict.font()
        font.setPointSizeF(font.pointSizeF() * 1.3)
        font.setBold(True)
        self.verdict.setFont(font)
        self.dot.setFont(font)
        self.countdown = QLabel()
        self.countdown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top = QHBoxLayout()
        top.addWidget(self.dot)
        top.addWidget(self.verdict)
        top.addStretch(1)
        top.addWidget(self.countdown)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        for column, title in enumerate(self.COLUMNS):
            grid.addWidget(QLabel("<b>%s</b>" % title), 0, column)
        self.cells = {}
        for row, node in enumerate(nodes, start=1):
            grid.addWidget(QLabel("<b>node%d</b>" % node), row, 0)
            self.cells[node] = [QLabel() for _ in self.COLUMNS[1:]]
            for column, cell in enumerate(self.cells[node], start=1):
                grid.addWidget(cell, row, column)
        grid.setColumnStretch(len(self.COLUMNS), 1)

        self.data = QLabel()
        self.info = QLabel()
        self.resources = QLabel()
        self.issues = QLabel()
        for label in (self.data, self.info, self.resources, self.issues):
            label.setWordWrap(True)

        self.refresh_button = QPushButton("Odśwież teraz")
        self.maintenance_button = QPushButton()
        self.cleanup_button = QPushButton("Wyczyść błędy zasobów")
        self.refresh_button.clicked.connect(owner.refresh_cluster_now)
        self.maintenance_button.clicked.connect(lambda: owner.cluster_wide_action("maintenance"))
        self.cleanup_button.clicked.connect(lambda: owner.cluster_wide_action("cleanup"))
        self.refresh_button.setToolTip("Odczyt stanu klastra z obu węzłów bez czekania")
        self.cleanup_button.setToolTip("pcs resource cleanup — kasuje błędy i liczniki awarii, "
                                       "Pacemaker ponownie sprawdza stan zasobów")
        buttons = QHBoxLayout()
        buttons.addWidget(self.refresh_button)
        buttons.addWidget(self.maintenance_button)
        buttons.addWidget(self.cleanup_button)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(grid)
        layout.addWidget(self.data)
        layout.addWidget(self.info)
        layout.addWidget(self.resources)
        layout.addWidget(self.issues)
        layout.addLayout(buttons)

    def set_controls(self, configured, view, busy):
        """Przyciski całego klastra; view — widok Pacemakera (cluster_view) albo None."""
        self.refresh_button.setEnabled(configured)
        maintenance = view is not None and view["crm"]["maintenance_mode"]
        self.maintenance_button.setText("Wyłącz tryb konserwacji" if maintenance
                                        else "Włącz tryb konserwacji")
        self.maintenance_button.setToolTip(
            "pcs property set maintenance-mode — w trybie konserwacji Pacemaker nie uruchamia, "
            "nie zatrzymuje i nie przenosi zasobów")
        self.maintenance_button.setEnabled(view is not None and not busy)
        self.cleanup_button.setEnabled(view is not None and not busy)

    def show_unconfigured(self, key):
        self.setTitle("Klaster")
        self.dot.setText(dot(COLOR_UNKNOWN))
        self.verdict.setText("BRAK DOSTĘPU")
        self.countdown.setText("")
        for cells in self.cells.values():
            for cell in cells:
                cell.setText("—")
        self.data.setText("")
        self.info.setText("")
        self.resources.setText("")
        self.issues.setText("Brak klucza SSH %s — stan klastra nie jest odczytywany "
                            "(README: „Panel GUI”, dostęp do stanu klastra)." % html.escape(key))

    def show_state(self, now, snapshots, assessment, pending, next_at, action=None):
        if action is not None:
            self.countdown.setText("wykonuję: %s…" % action)
        elif pending:
            self.countdown.setText("sprawdzam…")
        else:
            self.countdown.setText("następne sprawdzenie za %d s" % max(0, math.ceil(next_at - now)))
        if assessment is None:
            self.dot.setText(dot(COLOR_UNKNOWN))
            self.verdict.setText("…")
            return
        level, issues = assessment
        color, verdict = LEVELS[level]
        self.dot.setText(dot(color))
        self.verdict.setText(verdict)
        names = [s["cluster_name"] for s in snapshots.values()
                 if isinstance(s, dict) and s["cluster_name"]]
        self.setTitle("Klaster %s" % names[0] if names else "Klaster")
        for node, cells in self.cells.items():
            for cell, text in zip(cells, self._node_cells(snapshots.get(node))):
                cell.setText(text)

        data_color, data_text = data_consistency(snapshots)
        self.data.setText("<b>Spójność danych (DRBD):</b> %s" % colored(data_color, data_text))
        view = cluster_view(snapshots)
        if view is None:
            self.info.setText("<b>Pacemaker:</b> brak widoku klastra z żadnego węzła")
            self.resources.setText("")
        else:
            crm = view["crm"]
            self.info.setText("<b>Pacemaker:</b> DC %s · %s · STONITH %s · konserwacja %s" % (
                html.escape(crm["dc"] or "brak"),
                colored(COLOR_ON, "partycja z kworum") if crm["with_quorum"]
                else colored(COLOR_OFF, "partycja BEZ kworum"),
                colored(COLOR_ON, "włączony") if crm["stonith_enabled"]
                else colored(COLOR_UNKNOWN, "wyłączony"),
                colored(COLOR_UNKNOWN, "tak") if crm["maintenance_mode"] else "nie"))
            self.resources.setText("<b>Zasoby:</b> %s" % html.escape(resources_text(crm)))
        if issues:
            self.issues.setText("<b>Uwagi:</b><br>" + "<br>".join(
                "%s %s" % (dot(LEVELS[level][0]), html.escape(text)) for level, text in issues))
        else:
            self.issues.setText("<b>Uwagi:</b> brak")

    @staticmethod
    def _node_cells(snapshot):
        if not isinstance(snapshot, dict):
            # przyczyna (np. błąd SSH) jest w uwagach pod tabelą
            return [colored(COLOR_UNKNOWN, "brak danych")] + ["—"] * 5
        crm = snapshot["crm"]
        if crm is None:
            pacemaker = colored(COLOR_OFF, "nie działa")
        else:
            me = crm["nodes"].get(snapshot["host"])
            if me is None:
                pacemaker = colored(COLOR_UNKNOWN, "?")
            elif me["unclean"]:
                pacemaker = colored(COLOR_OFF, "unclean")
            elif not me["online"]:
                pacemaker = colored(COLOR_OFF, "offline")
            elif me["standby"] or me["maintenance"]:
                pacemaker = colored(COLOR_UNKNOWN, "standby" if me["standby"] else "konserwacja")
            else:
                pacemaker = colored(COLOR_ON, "online, DC" if me["is_dc"] else "online")
        quorum = snapshot["quorum"]
        if quorum is None:
            votes = colored(COLOR_OFF, "Corosync nie działa")
        else:
            votes = colored(COLOR_ON if quorum["quorate"] else COLOR_OFF, "%s (%s/%s)" % (
                "tak" if quorum["quorate"] else "NIE", quorum["total"], quorum["expected"]))
        state = snapshot["qdevice"]
        qdevice = colored(COLOR_ON if state == "Connected" else COLOR_UNKNOWN, state or "nie działa")
        if not snapshot["drbd"]:
            return [pacemaker, votes, qdevice] + [colored(COLOR_UNKNOWN, "—")] * 3
        device = snapshot["drbd"][0]
        role = html.escape(device["role"] or "?")
        disk = colored(COLOR_ON if device["disk"] == "UpToDate" else COLOR_UNKNOWN,
                       device["disk"] or "?")
        if device["cs"] == "Connected":
            link = colored(COLOR_ON if device["peer_disk"] == "UpToDate" else COLOR_UNKNOWN,
                           "Connected")
        elif device["cs"] in DRBD_SYNCING:
            link = colored(COLOR_UNKNOWN, "%s %s" % (device["cs"], "%.1f%%" % device["sync"]
                                                     if device["sync"] is not None else ""))
        else:
            link = colored(COLOR_OFF if device["cs"] == "StandAlone" else COLOR_UNKNOWN,
                           device["cs"])
        return [pacemaker, votes, qdevice, role, disk, link]


class MainWindow(QMainWindow):
    def __init__(self, device, addresses, interval, ssh_key=None, ssh_user="root",
                 cluster_interval=10.0):
        super().__init__()
        self.setWindowTitle("STONITH — panel węzłów")
        # ikona aplikacji z pakietu; bez instalacji (start z repozytorium) — systemowa
        self.setWindowIcon(QIcon.fromTheme("stonith-panel", QIcon.fromTheme("system-shutdown")))
        self.device = device
        self.interval = interval
        self.dispatcher = Dispatcher()
        self.status = None  # ostatnia poprawna odpowiedź /status
        self.status_at = 0.0
        self.device_error = None
        self.status_in_flight = False
        self.next_status_at = 0.0
        self.fast_until = 0.0  # do tej chwili /status co FAST_STATUS_S

        # stan klastra przez SSH
        self.ssh_key = ssh_key
        self.ssh_user = ssh_user
        self.cluster_interval = cluster_interval
        self.cluster_snapshots = {}  # węzeł → migawka (dict) albo wyjątek
        self.cluster_assessment = None
        self.cluster_pending = 0
        self.next_cluster_at = 0.0
        self.cluster_issue_keys = None  # uwagi z poprzedniej oceny (do logu zmian)
        self.cluster_action = None  # opis trwającej akcji klastra (jedna naraz)

        self.header = QLabel()
        self.panels = [NodePanel(i + 1, address, self) for i, address in enumerate(addresses)]
        self.cluster_panel = ClusterPanel([panel.node for panel in self.panels], self)
        # część „Klaster” nie może się zgniatać, gdy przybywa uwag — miejsce oddaje log
        self.cluster_panel.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(500)
        self.log_view.setMinimumHeight(100)

        nodes = QHBoxLayout()
        for panel in self.panels:
            nodes.addWidget(panel)
        layout = QVBoxLayout()
        layout.addWidget(self.header)
        layout.addLayout(nodes)
        layout.addWidget(self.cluster_panel)
        layout.addWidget(QLabel("Zdarzenia:"))
        layout.addWidget(self.log_view, 1)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)
        self.log("Panel uruchomiony: ESP32 %s, ping co %g s" % (device.base_url, interval))
        self.tick()

    # --- cykl odświeżania ---

    def tick(self):
        now = time.monotonic()
        for panel in self.panels:
            if not panel.pinging and now >= panel.next_ping_at:
                panel.pinging = True
                self.dispatcher.run(functools.partial(ping, panel.address),
                                    functools.partial(self.on_ping, panel))
        if not self.status_in_flight and now >= self.next_status_at:
            self.status_in_flight = True
            self.dispatcher.run(self.device.status, self.on_status)
        if self.cluster_pending == 0 and now >= self.next_cluster_at and self.cluster_configured():
            self.cluster_pending = len(self.panels)
            for panel in self.panels:
                self.dispatcher.run(functools.partial(self.fetch_snapshot, panel.address),
                                    functools.partial(self.on_cluster, panel.node))
        self.refresh(now)

    def cluster_configured(self):
        # sprawdzane w każdym cyklu: po dodaniu klucza panel zaczyna czytać bez restartu
        return self.ssh_key is not None and os.path.exists(self.ssh_key)

    def fetch_snapshot(self, address):
        return cluster_snapshot(fetch_cluster(address, self.ssh_user, self.ssh_key))

    def refresh(self, now):
        age = now - self.status_at
        if self.status is not None:
            link = self.status.get("link")
            self.header.setText("%s ESP32 %s — firmware %s · link %s · uptime %s" % (
                dot(COLOR_ON if link == "up" else COLOR_UNKNOWN), html.escape(self.device.host),
                html.escape(str(self.status.get("firmware"))), html.escape(str(link)),
                format_duration(self.status["uptime_ms"] + age * 1000)))
        elif self.device_error is not None:
            self.header.setText("%s ESP32 %s — %s" % (dot(COLOR_OFF), html.escape(self.device.host),
                                                      html.escape(self.device_error)))
        else:
            self.header.setText("%s ESP32 %s — łączenie…" % (dot(COLOR_UNKNOWN),
                                                           html.escape(self.device.host)))
        for panel in self.panels:
            panel.refresh(now, self.status, age)
            panel.set_cluster_controls(self.node_controls(panel.node))
        configured = self.cluster_configured()
        if configured:
            self.cluster_panel.show_state(now, self.cluster_snapshots, self.cluster_assessment,
                                          self.cluster_pending > 0, self.next_cluster_at,
                                          self.cluster_action)
        else:
            self.cluster_panel.show_unconfigured(self.ssh_key or "(nie podano)")
        self.cluster_panel.set_controls(configured, cluster_view(self.cluster_snapshots),
                                        self.cluster_action is not None)

    # --- akcje klastra (cluster-panel przez SSH) ---

    def node_name(self, node):
        snapshot = self.cluster_snapshots.get(node)
        if isinstance(snapshot, dict) and snapshot["host"]:
            return snapshot["host"]
        return "node%d" % node

    def other_node(self, node):
        return next(panel.node for panel in self.panels if panel.node != node)

    def cluster_member(self, node):
        """Węzeł w widoku Pacemakera (online, standby, …) albo None."""
        view = cluster_view(self.cluster_snapshots)
        return view["crm"]["nodes"].get(self.node_name(node)) if view is not None else None

    def pacemaker_running(self, node):
        snapshot = self.cluster_snapshots.get(node)
        return isinstance(snapshot, dict) and snapshot["crm"] is not None

    def exec_node(self, preferred=None):
        """Węzeł z działającym Pacemakerem do wykonania polecenia pcs (najlepiej preferred)."""
        if preferred is not None and self.pacemaker_running(preferred):
            return preferred
        running = [panel.node for panel in self.panels if self.pacemaker_running(panel.node)]
        return running[0] if running else None

    def node_controls(self, node):
        """Przyciski klastra węzła: {rodzaj: (aktywny, etykieta, podpowiedź)}."""
        busy = self.cluster_action is not None
        name = self.node_name(node)
        reachable = isinstance(self.cluster_snapshots.get(node), dict)
        no_access = "brak odczytu stanu klastra z %s (SSH)" % name
        member = self.cluster_member(node)
        online = member is not None and member["online"]
        controls = {}
        if member is not None and member["standby"]:
            controls["standby"] = (not busy and online, "Wyjdź ze standby",
                                   "pcs node unstandby — węzeł znów może prowadzić zasoby")
        else:
            controls["standby"] = (not busy and online, "Standby",
                                   "pcs node standby — zasoby przechodzą na drugi węzeł, węzeł "
                                   "zostaje w klastrze" if online
                                   else "%s nie jest online w Pacemakerze" % name)
        if self.pacemaker_running(node):
            controls["cluster"] = (not busy, "Zatrzymaj klaster",
                                   "pcs cluster stop na %s — zasoby przechodzą na drugi węzeł" % name)
        else:
            controls["cluster"] = (not busy and reachable, "Uruchom klaster",
                                   "pcs cluster start na %s" % name if reachable else no_access)
        controls["shutdown"] = (not busy and reachable, "Zamknij system",
                                "Zatrzymanie klastra na %s, potem wyłączenie systemu (bez "
                                "ogradzania)" % name if reachable else no_access)
        other = self.other_node(node)
        other_snapshot = self.cluster_snapshots.get(other)
        can_fence = (isinstance(other_snapshot, dict) and other_snapshot["crm"] is not None
                     and other_snapshot["crm"]["stonith_enabled"])
        controls["fence"] = (not busy and can_fence, "Ogrodź",
                             "pcs stonith fence %s z node%d — test STONITH: twarde wyłączenie "
                             "przez ESP32" % (name, other) if can_fence else
                             "wymaga działającego Pacemakera z włączonym STONITH na node%d" % other)
        return controls

    def node_cluster_action(self, panel, kind):
        node = panel.node
        name = self.node_name(node)
        enabled, _, _ = self.node_controls(node)[kind]
        if not enabled:
            return
        if kind == "standby":
            member = self.cluster_member(node)
            if member is not None and member["standby"]:
                words, title = ["unstandby", name], "Wyjść ze standby: %s?" % name
                text = ("%s znów będzie mógł prowadzić zasoby. Zależnie od ograniczeń i "
                        "„lepkości” zasoby mogą na niego wrócić." % name)
            else:
                words, title = ["standby", name], "Przełączyć %s w standby?" % name
                text = ("Zasoby z %s przejdą na drugi węzeł. Węzeł zostaje w klastrze i dalej "
                        "głosuje w kworum." % name)
            self.confirm_and_run(self.exec_node(node), words, title, text)
        elif kind == "cluster":
            if self.pacemaker_running(node):
                title = "Zatrzymać klaster na %s?" % name
                text = ("Pacemaker i Corosync na %s zostaną zatrzymane, a zasoby przejdą na drugi "
                        "węzeł. Kworum utrzyma drugi węzeł z głosem QDevice — pcs odmówi, gdyby "
                        "groziła jego utrata." % name)
                self.confirm_and_run(node, ["cluster-stop"], title, text)
            else:
                self.confirm_and_run(node, ["cluster-start"], "Uruchomić klaster na %s?" % name,
                                     "Corosync i Pacemaker na %s zostaną uruchomione." % name)
        elif kind == "shutdown":
            text = ("Klaster na %s zostanie zatrzymany (zasoby przejdą na drugi węzeł), a potem "
                    "system się wyłączy. Pacemaker nie będzie go ogradzał. Włączysz go "
                    "przyciskiem „Włącz”." % name)
            self.confirm_and_run(node, ["shutdown"], "Zamknąć system %s?" % name, text)
        elif kind == "fence":
            other = self.other_node(node)
            typed, ok = QInputDialog.getText(
                self, "Ogrodzić %s?" % name,
                "TEST STONITH: Pacemaker na node%d wyłączy %s przez ESP32 (przycisk zasilania "
                "przytrzymany 8 s). Węzeł zostanie twardo wyłączony, a zasoby przejdą na node%d.\n\n"
                "Wpisz nazwę węzła (%s), aby potwierdzić:" % (other, name, other, name))
            if not ok:
                return
            if typed.strip() != name:
                QMessageBox.information(self, "Anulowano", "Nazwa się nie zgadza — nic nie wysłano.")
                return
            self.start_cluster_action(other, ["fence", name], "ogrodzenie %s" % name)

    def cluster_wide_action(self, kind):
        view = cluster_view(self.cluster_snapshots)
        node = self.exec_node()
        if view is None or node is None or self.cluster_action is not None:
            return
        if kind == "maintenance":
            if view["crm"]["maintenance_mode"]:
                self.confirm_and_run(node, ["maintenance", "off"], "Wyłączyć tryb konserwacji?",
                                     "Pacemaker wznowi zarządzanie zasobami i może je od razu "
                                     "uruchamiać lub przenosić.")
            else:
                self.confirm_and_run(node, ["maintenance", "on"], "Włączyć tryb konserwacji?",
                                     "Pacemaker przestanie zarządzać zasobami: nie uruchomi, nie "
                                     "zatrzyma i nie przeniesie ich, dopóki tryb jest włączony.")
        elif kind == "cleanup":
            self.confirm_and_run(node, ["cleanup"], "Wyczyścić błędy zasobów?",
                                 "pcs resource cleanup kasuje historię błędów i liczniki awarii; "
                                 "Pacemaker ponownie sprawdzi stan zasobów.")

    def refresh_cluster_now(self):
        self.next_cluster_at = 0.0
        self.tick()

    def confirm_and_run(self, node, words, title, text):
        if node is None:
            return
        answer = QMessageBox.question(self, title, text,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.start_cluster_action(node, words, "%s (na %s)" % (" ".join(words),
                                                                   self.node_name(node)))

    def start_cluster_action(self, node, words, description):
        address = next(panel.address for panel in self.panels if panel.node == node)
        self.cluster_action = description
        self.log("Klaster: %s — wysyłam na %s" % (description, self.node_name(node)))
        self.dispatcher.run(functools.partial(run_panel_command, address, self.ssh_user,
                                              self.ssh_key, " ".join(words)),
                            functools.partial(self.on_cluster_action, description))
        self.refresh(time.monotonic())

    def on_cluster_action(self, description, result):
        self.cluster_action = None
        if isinstance(result, Exception):
            self.log("Klaster: %s — BŁĄD: %s" % (description, result))
            message = str(result)
        else:
            code, output = result
            self.log("Klaster: %s — %s" % (description, "OK" if code == 0 else "BŁĄD (kod %d)" % code))
            for line in output.splitlines()[:12]:
                self.log("    %s" % line)
            message = None if code == 0 else output or "kod wyjścia %d" % code
        self.next_cluster_at = 0.0  # od razu odczytujemy skutek
        self.refresh(time.monotonic())
        if message is not None:
            QMessageBox.warning(self, "Akcja nie powiodła się", "%s:\n\n%s" % (description, message))

    def on_cluster(self, node, result):
        self.cluster_snapshots[node] = result
        self.cluster_pending -= 1
        if self.cluster_pending > 0:
            return
        now = time.monotonic()
        self.next_cluster_at = now + self.cluster_interval
        self.cluster_assessment = assess(self.cluster_snapshots)
        self.log_cluster_changes(*self.cluster_assessment)
        self.refresh(now)

    def log_cluster_changes(self, level, issues):
        # klucz uwagi bez liczb: postęp synchronizacji czy liczba głosów nie zaśmiecają logu
        current = {re.sub(r"[\d.,]+", "#", text): (lvl, text) for lvl, text in issues}
        previous = self.cluster_issue_keys
        if previous is None:
            self.log("Klaster: %s%s" % (LEVELS[level][1], "" if issues else " — brak uwag"))
            previous = {}
        for key in current.keys() - previous.keys():
            lvl, text = current[key]
            self.log("Klaster: %s — %s" % (LEVELS[lvl][1], text))
        for key in previous.keys() - current.keys():
            self.log("Klaster: ustąpiło — %s" % previous[key][1])
        self.cluster_issue_keys = current

    def on_ping(self, panel, result):
        panel.pinging = False
        self.apply_ping(panel, result)
        panel.next_ping_at = time.monotonic() + self.interval
        self.refresh(time.monotonic())

    def apply_ping(self, panel, result):
        state, info = (None, str(result)) if isinstance(result, Exception) else result
        if state != panel.ping_state or (state is None and info != panel.ping_info):
            if state is True:
                change = "odpowiada na ping — WŁĄCZONY"
            elif state is False:
                change = "nie odpowiada na ping — WYŁĄCZONY"
            else:
                change = "błąd pinga: %s" % info
            self.log("node%d (%s): %s" % (panel.node, panel.address, change))
        panel.ping_state, panel.ping_info = state, info

    def on_status(self, result):
        self.status_in_flight = False
        now = time.monotonic()
        if isinstance(result, Exception):
            message = str(result)
            if message != self.device_error:
                self.log("ESP32: %s" % message)
            self.device_error = message
            self.status = None
        else:
            if self.status is None:
                self.log("ESP32: połączono (firmware %s)" % result.get("firmware"))
            elif result.get("uptime_ms", 0) < self.status.get("uptime_ms", 0):
                self.log("ESP32: urządzenie zrestartowało się (spadek uptime)")
            self.device_error = None
            self.status = result
            self.status_at = now
            for panel in self.panels:
                self.track_pulse(panel, now)
        busy = self.status is not None and any(n.get("busy") for n in self.status["nodes"])
        self.next_status_at = now + (FAST_STATUS_S if busy or now < self.fast_until
                                     else self.interval)
        self.refresh(now)

    def track_pulse(self, panel, now):
        channel = next((n for n in self.status["nodes"] if n.get("node") == panel.node), None)
        busy = bool(channel and channel.get("busy"))
        if busy and not panel.was_busy and channel.get("seq") != panel.own_seq:
            self.log("node%d: impuls %s (seq %s) wysłany spoza panelu" % (
                panel.node, channel.get("action"), channel.get("seq")))
        if panel.was_busy and not busy:
            last = channel.get("last_action") if channel else "?"
            self.log("node%d: koniec impulsu %s" % (panel.node, last))
            panel.next_ping_at = now  # od razu sprawdzamy skutek impulsu
            self.next_cluster_at = min(self.next_cluster_at, now + 2)
        panel.was_busy = busy

    # --- akcje ---

    def request_action(self, panel, action):
        target = "node%d (%s)" % (panel.node, panel.address)
        if action == "off":
            title = "Wyłączyć node%d?" % panel.node
            text = ("Przekaźnik K%d przytrzyma przycisk zasilania %s przez 8 s.\n"
                    "To twarde wyłączenie — niezapisane dane na węźle przepadną."
                    % (panel.node, target))
            if panel.ping_state is False:
                text += ("\n\nWęzeł nie odpowiada na ping. Jeśli jest wyłączony, wciśnięcie "
                         "najpierw go włączy, a dopiero przytrzymanie wyłączy.")
            member = self.cluster_member(panel.node)
            if member is not None and member["online"]:
                text += ("\n\nUWAGA: %s jest aktywnym członkiem klastra. Pacemaker uzna wyłączenie "
                         "za awarię i dodatkowo go ogrodzi. Bezpieczniej: „Zamknij system” albo "
                         "najpierw „Zatrzymaj klaster”." % self.node_name(panel.node))
        else:
            title = "Włączyć node%d?" % panel.node
            text = ("Przekaźnik K%d wciśnie przycisk zasilania %s na 0,4 s.\n\n"
                    "Przed wysłaniem sprawdzę ping: jeśli węzeł odpowiada, impuls nie zostanie "
                    "wysłany (krótkie wciśnięcie mogłoby go wyłączyć)." % (panel.node, target))
        answer = QMessageBox.question(self, title, text,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        panel.sending = True
        self.refresh(time.monotonic())
        if action == "on":
            self.dispatcher.run(functools.partial(ping, panel.address),
                                functools.partial(self.on_check_before_on, panel))
        else:
            self.send(panel, action)

    def on_check_before_on(self, panel, result):
        self.apply_ping(panel, result)
        if panel.ping_state is False:
            self.send(panel, "on")
            return
        panel.sending = False
        if panel.ping_state is True:
            reason = "węzeł odpowiada na ping"
        else:
            reason = "nie można sprawdzić pinga (%s)" % panel.ping_info
        self.log("node%d: on NIE wysłane — %s" % (panel.node, reason))
        self.refresh(time.monotonic())
        QMessageBox.warning(self, "Impuls on nie został wysłany", "node%d: %s." % (panel.node, reason))

    def send(self, panel, action):
        self.log("node%d: wysyłam %s (przekaźnik K%d)" % (panel.node, action, panel.node))
        self.dispatcher.run(functools.partial(self.device.action, action, panel.node),
                            functools.partial(self.on_action, panel, action))

    def on_action(self, panel, action, result):
        panel.sending = False
        now = time.monotonic()
        if isinstance(result, Exception):
            self.log("node%d: %s — %s. Polecenie NIE jest ponawiane; czy zostało przyjęte, "
                     "pokaże licznik seq w /status." % (panel.node, action, result))
        else:
            code, data = result
            data = data if isinstance(data, dict) else {}
            if code == 202:
                panel.own_seq = data.get("seq")
                duration_ms = data.get("duration_ms", PULSE_MS[action])
                self.log("node%d: PRZYJĘTO %s, seq %s, impuls %s ms" % (
                    panel.node, action, data.get("seq"), duration_ms))
                self.fast_until = now + duration_ms / 1000 + 2
                self.next_status_at = now
            elif code == 409:
                self.log("node%d: kanał zajęty (trwa %s) — %s nie wysłane" % (
                    panel.node, data.get("action"), action))
            elif code == 401:
                self.log("node%d: urządzenie odrzuciło token (HTTP 401)" % panel.node)
            else:
                self.log("node%d: %s — nieoczekiwana odpowiedź HTTP %d %s" % (
                    panel.node, action, code, data.get("error", "")))
        self.refresh(now)

    def log(self, message):
        self.log_view.appendPlainText("%s  %s" % (datetime.now().strftime("%H:%M:%S"), message))
