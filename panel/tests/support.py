# -*- coding: utf-8 -*-
"""Wspólne zaplecze testów panelu: ścieżki, dane, fałszywy ssh, pętla zdarzeń Qt.

Testowany jest pakiet z repozytorium (panel/stonith_panel) albo — gdy ustawiono
STONITH_PANEL_PATH — kopia zainstalowana, np. /usr/lib/stonith-panel.

Żaden test nie łączy się z prawdziwym urządzeniem ani z węzłami: ESP32 udaje
tools/fake_esp32.py na 127.0.0.1, ssh jest podmieniony przez PATH, a ping w testach
okna — funkcją. Dane w fixtures/ to prawdziwe wyjście `cluster-panel status` z obu
węzłów (klaster sprawny, usługa na node2).
"""

import os
import re
import socket
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PACKAGING = ROOT / "panel" / "packaging"
PACKAGE_PATH = Path(os.environ.get("STONITH_PANEL_PATH") or ROOT / "panel").resolve()

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(PACKAGE_PATH))

import stonith_panel  # noqa: E402

# pomyłka w ścieżce nie może po cichu przetestować innej kopii niż wskazana
LOADED_FROM = Path(stonith_panel.__file__).resolve().parents[1]
if LOADED_FROM != PACKAGE_PATH:
    raise ImportError("stonith_panel wczytany z %s zamiast z %s" % (LOADED_FROM, PACKAGE_PATH))

TOKEN = "test-token-0123456789abcdef0123456789abcdef"
NODE1 = "127.0.0.1"
NODE2 = "192.0.2.1"  # TEST-NET-1 (RFC 5737) — nigdy nie odpowiada


def _guard_device():
    """Bezpiecznik: w testach klient API rozmawia wyłącznie z 127.0.0.1.

    Prawdziwe urządzenie wyłącza komputery — pomyłka w teście (np. domyślny adres
    192.168.0.20) ma skończyć się błędem testu, a nie żądaniem do ESP32.
    """
    from stonith_panel.device import Device
    original = Device.request

    def request(self, method, path):
        if self.host != "127.0.0.1":
            raise AssertionError("test próbuje połączyć się z urządzeniem %s" % self.host)
        return original(self, method, path)

    Device.request = request


_guard_device()

FAKE_SSH = """#!/bin/sh
# Fałszywy ssh do testów: ostatni argument to polecenie panelu, przedostatni — cel
# (użytkownik@adres). Każde wywołanie trafia do pliku calls (argumenty rozdzielone
# tabulatorem). Stan węzła jest w pliku <adres>.status — jego brak udaje węzeł
# niedostępny. Akcje: wyjście z action.out i action.err, kod z action.rc.
target= command= line=
for arg; do target=$command; command=$arg; line="$line$arg\t"; done
address=${target#*@}
# cały wiersz jednym zapisem: okno pyta oba węzły równocześnie
printf '%s\\n' "$line" >> "$FAKE_SSH_DIR/calls"
[ -e "$FAKE_SSH_DIR/delay" ] && sleep "$(cat "$FAKE_SSH_DIR/delay")"
if [ "$command" = status ]; then
    if [ ! -e "$FAKE_SSH_DIR/$address.status" ]; then
        echo "ssh: connect to host $address port 22: No route to host" >&2
        exit 255
    fi
    cat "$FAKE_SSH_DIR/$address.status"
    exit 0
fi
[ -e "$FAKE_SSH_DIR/action.out" ] && cat "$FAKE_SSH_DIR/action.out"
[ -e "$FAKE_SSH_DIR/action.err" ] && cat "$FAKE_SSH_DIR/action.err" >&2
exit "$(cat "$FAKE_SSH_DIR/action.rc" 2>/dev/null || echo 0)"
"""


# Stany awaryjne: tekst pojedynczych sekcji `cluster-panel status` (klaster zatrzymany,
# DRBD w trakcie synchronizacji, bez połączenia, po split-brainie).
CRM_STOPPED = """<pacemaker-result api-version="2.38" request="crm_mon -1 --output-as=xml">
  <status code="102" message="Not connected">
    <errors>
      <error>crm_mon: Connection to cluster failed: Connection refused</error>
    </errors>
  </status>
</pacemaker-result>
"""
QUORUM_STOPPED = "Cannot initialize CMAP service\n"
QDEVICE_STOPPED = ("Can't connect to QDevice socket (is QDevice running?): "
                   "No such file or directory\n")

DRBD_HEADER = "version: 8.4.11 (api:1/proto:86-101)\nsrcversion: 6F636EB0EFFE9AB768214D5 \n"
DRBD_SYNC_TARGET = DRBD_HEADER + (
    " 0: cs:SyncTarget ro:Secondary/Primary ds:Inconsistent/UpToDate C r-----\n"
    "    ns:0 nr:1048576 dw:1048576 dr:0 al:0 bm:0 lo:0 pe:0 ua:0 ap:0 ep:1 wo:f oos:3145728\n"
    "\t[====>...............] sync'ed: 25.1% (3072/4096)M\n"
    "\tfinish: 0:01:12 speed: 43,264 (43,264) want: 44,000 K/sec\n")
DRBD_SYNC_SOURCE = DRBD_SYNC_TARGET.replace("SyncTarget", "SyncSource").replace(
    "Secondary/Primary", "Primary/Secondary").replace("Inconsistent/UpToDate",
                                                     "UpToDate/Inconsistent")
DRBD_STANDALONE = DRBD_HEADER + (
    " 0: cs:StandAlone ro:Primary/Unknown ds:UpToDate/DUnknown   r-----\n"
    "    ns:0 nr:0 dw:8 dr:3209 al:1 bm:0 lo:0 pe:0 ua:0 ap:0 ep:1 wo:f oos:8\n")
DRBD_WFCONNECTION = DRBD_HEADER + (
    " 0: cs:WFConnection ro:Primary/Unknown ds:UpToDate/DUnknown C r-----\n"
    "    ns:4 nr:0 dw:12 dr:3209 al:1 bm:0 lo:0 pe:0 ua:0 ap:0 ep:1 wo:f oos:4\n")
DRBD_UNCONFIGURED = DRBD_HEADER + " 0: cs:Unconfigured\n"
DRBD_NO_MODULE = "cat: /proc/drbd: No such file or directory\n"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def replace_section(status, name, text):
    """Wyjście `cluster-panel status` z podmienioną treścią jednej sekcji."""
    pattern = re.compile(r"^=== %s\n.*?^=== rc %s \d+$" % (name, name), re.MULTILINE | re.DOTALL)
    assert pattern.search(status), "brak sekcji %s" % name
    return pattern.sub(lambda match: "=== %s\n%s\n=== rc %s 0" % (name, text.rstrip("\n"), name),
                       status)


def edit_crm(status, edit):
    """Wyjście `cluster-panel status` po zmianie XML crm_mon wykonanej przez edit(root)."""
    match = re.search(r"^=== crm_mon\n(.*?)\n=== rc crm_mon \d+$", status,
                      re.MULTILINE | re.DOTALL)
    root = ET.fromstring(match.group(1))
    edit(root)
    return replace_section(status, "crm_mon", ET.tostring(root, encoding="unicode"))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeSSH:
    """Podstawia program ssh przez PATH na czas testu (jak FAKE_PING w testach agenta)."""

    def __init__(self, directory):
        self.dir = Path(directory)
        self.bin = self.dir / "bin"
        self.key = self.dir / "klucz"
        self._saved = {}

    def install(self):
        self.bin.mkdir()
        script = self.bin / "ssh"
        script.write_text(FAKE_SSH)
        script.chmod(0o755)
        self.key.write_text("to nie jest klucz\n")
        self._saved = {name: os.environ.get(name) for name in ("PATH", "FAKE_SSH_DIR")}
        os.environ["PATH"] = "%s%s%s" % (self.bin, os.pathsep, os.environ.get("PATH", ""))
        os.environ["FAKE_SSH_DIR"] = str(self.dir)
        return self

    def remove(self):
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def set_status(self, address, text):
        # podmiana atomowa: okno może czytać stan w dowolnej chwili
        temporary = self.dir / "status.tmp"
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, self.dir / ("%s.status" % address))

    def clear_status(self, address):
        (self.dir / ("%s.status" % address)).unlink()

    def set_action(self, rc=0, out="", err=""):
        (self.dir / "action.rc").write_text(str(rc))
        (self.dir / "action.out").write_text(out, encoding="utf-8")
        (self.dir / "action.err").write_text(err, encoding="utf-8")

    def set_delay(self, seconds):
        (self.dir / "delay").write_text(str(seconds))

    def argv(self):
        """Argumenty wszystkich dotychczasowych wywołań ssh."""
        path = self.dir / "calls"
        if not path.exists():
            return []
        return [line.split("\t")[:-1] for line in path.read_text().splitlines()]

    def calls(self):
        """[(cel, polecenie)] wszystkich wywołań."""
        return [(args[-2], args[-1]) for args in self.argv()]

    def actions(self):
        """[(cel, polecenie)] bez odczytów stanu."""
        return [call for call in self.calls() if call[1] != "status"]


def qt_app():
    """Jedna QApplication na proces testów; platforma offscreen — bez okien na ekranie."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication(["stonith-panel-test"])


def pump(condition, timeout=5.0):
    """Obsługuje zdarzenia Qt, aż condition() będzie prawdą. Po upływie czasu → False."""
    app = qt_app()
    deadline = time.monotonic() + timeout
    while True:
        app.processEvents()
        if condition():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.005)
