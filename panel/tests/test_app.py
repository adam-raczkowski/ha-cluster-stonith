# -*- coding: utf-8 -*-
"""Testy modułu app: opcje wiersza poleceń, plik ustawień, start programu.

Start jest sprawdzany dwojako: funkcja main() w procesie testów (okno powstaje na
platformie offscreen) oraz cały program jako osobny proces `python -m stonith_panel`.
"""

import contextlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import support
from fake_esp32 import FakeESP32

APP = support.qt_app()

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import stonith_panel  # noqa: E402
from stonith_panel import app, config, gui  # noqa: E402
from stonith_panel.gui import MainWindow  # noqa: E402

TOKEN = support.TOKEN


def parse(argv, defaults=None):
    """parse_args z przechwyconym wyjściem: (opcje | kod wyjścia, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            result = app.parse_args(argv, defaults or config.defaults())
        except SystemExit as exit_:
            result = exit_.code
    return result, out.getvalue(), err.getvalue()


class ParseArgsTest(unittest.TestCase):
    def test_no_options_gives_defaults(self):
        defaults = config.defaults()
        args, _, _ = parse([], defaults)
        for key, value in defaults.items():
            self.assertEqual(getattr(args, key), value, key)
        self.assertIsNone(args.config)

    def test_defaults_come_from_settings_file(self):
        defaults = dict(config.defaults(), device="10.0.0.5", port=8080, interval=2.0)
        args, _, _ = parse(["--port", "81"], defaults)
        self.assertEqual((args.device, args.port, args.interval), ("10.0.0.5", 81, 2.0))

    def test_all_options(self):
        args, _, _ = parse(["--device", "127.0.0.1", "--port", "8080", "--token-file", "/t",
                            "--node1", "10.0.0.1", "--node2", "10.0.0.2", "--interval", "2",
                            "--ssh-key", "/k", "--ssh-user", "operator",
                            "--cluster-interval", "30", "--config", "/c.ini"])
        self.assertEqual(vars(args), {
            "config": "/c.ini", "device": "127.0.0.1", "port": 8080, "token_file": "/t",
            "node1": "10.0.0.1", "node2": "10.0.0.2", "interval": 2.0, "ssh_key": "/k",
            "ssh_user": "operator", "cluster_interval": 30.0})

    def test_too_short_periods(self):
        code, _, err = parse(["--interval", "0.5"])
        self.assertEqual(code, 2)
        self.assertIn("--interval: co najmniej 1 s", err)
        code, _, err = parse(["--cluster-interval", "1.9"])
        self.assertEqual(code, 2)
        self.assertIn("--cluster-interval: co najmniej 2 s", err)
        self.assertEqual(parse(["--interval", "nan"])[0], 2)

    def test_shortest_allowed_periods(self):
        args, _, _ = parse(["--interval", "1", "--cluster-interval", "2"])
        self.assertEqual((args.interval, args.cluster_interval), (1.0, 2.0))

    def test_bad_values(self):
        self.assertEqual(parse(["--port", "osiem"])[0], 2)
        self.assertEqual(parse(["--interval", "szybko"])[0], 2)
        self.assertEqual(parse(["--nieznana"])[0], 2)
        self.assertEqual(parse(["nadmiarowy"])[0], 2)

    def test_abbreviated_options_are_rejected(self):
        # skrót --conf ominąłby wczesne wczytanie pliku ustawień
        self.assertEqual(parse(["--conf", "/c.ini"])[0], 2)
        self.assertEqual(parse(["--dev", "10.0.0.1"])[0], 2)

    def test_version(self):
        code, out, _ = parse(["--version"])
        self.assertEqual((code, out), (0, "stonith-panel %s\n" % stonith_panel.__version__))

    def test_help(self):
        code, out, _ = parse(["--help"], dict(config.defaults(), device="10.0.0.5"))
        self.assertEqual(code, 0)
        self.assertIn("usage: stonith-panel", out)
        self.assertIn("adres ESP32 (10.0.0.5)", out)  # wartość z pliku widać w pomocy
        for option in ("--config", "--device", "--port", "--token-file", "--node1", "--node2",
                       "--interval", "--ssh-key", "--ssh-user", "--cluster-interval", "--version"):
            self.assertIn(option, out)


class ConfigPathTest(unittest.TestCase):
    def test_absent(self):
        self.assertIsNone(app.config_path([]))
        self.assertIsNone(app.config_path(["--device", "x", "--help"]))

    def test_given(self):
        self.assertEqual(app.config_path(["--config", "/a.ini"]), "/a.ini")
        self.assertEqual(app.config_path(["--config=/a.ini"]), "/a.ini")
        self.assertEqual(app.config_path(["--port", "81", "--config", "/a.ini", "--nieznana"]),
                         "/a.ini")


class MainCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        # pusty katalog domowy: bez ustawień użytkownika i bez klucza SSH panelu
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)
        self.fake = FakeESP32(TOKEN).start()
        self.addCleanup(self.fake.stop)
        self.token_file = self.home / "token"
        self.token_file.write_text(TOKEN + "\n")
        self.critical = []
        self.seen = None

    def write_config(self, text):
        path = self.home / ".config" / "stonith-panel" / "config.ini"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_main(self, argv):
        """main() bez pętli zdarzeń: zamiast exec() zapisuje stan okna i je zamyka."""
        def fake_exec(application):
            windows = [w for w in QApplication.topLevelWidgets() if isinstance(w, MainWindow)
                       and w.isVisible()]
            self.assertEqual(len(windows), 1)
            window = windows[0]
            self.seen = {
                "url": window.device.base_url, "token": window.device.token,
                "addresses": [panel.address for panel in window.panels],
                "interval": window.interval, "ssh_key": window.ssh_key,
                "ssh_user": window.ssh_user, "cluster_interval": window.cluster_interval,
                "size": (window.width(), window.height()), "title": window.windowTitle(),
                "desktop_file": application.desktopFileName(),
                "name": application.applicationName(),
                "version": application.applicationVersion()}
            window.timer.stop()
            support.pump(lambda: not window.status_in_flight
                         and not any(panel.pinging for panel in window.panels))
            window.close()
            return 0

        def critical(parent, title, text):
            self.critical.append((title, text))

        err = io.StringIO()
        with mock.patch.object(QApplication, "exec", fake_exec), \
                mock.patch.object(QMessageBox, "critical", critical), \
                mock.patch.object(gui, "ping", lambda address: (False, "")), \
                contextlib.redirect_stderr(err):
            code = app.main(argv)
        return code, err.getvalue()

    def device_args(self):
        return ["--device", "127.0.0.1", "--port", str(self.fake.port),
                "--token-file", str(self.token_file),
                "--node1", support.NODE1, "--node2", support.NODE2]


class MainTest(MainCase):
    def test_window_from_command_line(self):
        code, err = self.run_main(self.device_args() + ["--interval", "2", "--ssh-user", "op",
                                                        "--cluster-interval", "7"])
        self.assertEqual((code, err, self.critical), (0, "", []))
        self.assertEqual(self.seen, {
            "url": "http://127.0.0.1:%d" % self.fake.port, "token": TOKEN,
            "addresses": [support.NODE1, support.NODE2], "interval": 2.0,
            "ssh_key": str(self.home / ".ssh" / "stonith_panel"), "ssh_user": "op",
            "cluster_interval": 7.0, "size": (900, 820), "title": "STONITH — panel węzłów",
            "desktop_file": "stonith-panel", "name": "stonith-panel",
            "version": stonith_panel.__version__})

    def test_window_from_settings_file(self):
        self.write_config("[panel]\ndevice = 127.0.0.1\nport = %d\ntoken_file = %s\n"
                          "node1 = %s\nnode2 = %s\ninterval = 3\nssh_key = ~/klucz\n" % (
                              self.fake.port, self.token_file, support.NODE1, support.NODE2))
        code, err = self.run_main([])
        self.assertEqual((code, err, self.critical), (0, "", []))
        self.assertEqual(self.seen["url"], "http://127.0.0.1:%d" % self.fake.port)
        self.assertEqual(self.seen["addresses"], [support.NODE1, support.NODE2])
        self.assertEqual((self.seen["interval"], self.seen["cluster_interval"]), (3.0, 10.0))
        self.assertEqual(self.seen["ssh_key"], str(self.home / "klucz"))

    def test_command_line_wins_over_settings_file(self):
        self.write_config("[panel]\ndevice = 127.0.0.1\nport = 1\ntoken_file = /nie/ma\n"
                          "node1 = %s\nnode2 = %s\ninterval = 3\n" % (support.NODE1, support.NODE2))
        code, _ = self.run_main(["--port", str(self.fake.port), "--token-file",
                                 str(self.token_file), "--interval", "4"])
        self.assertEqual(code, 0)
        self.assertEqual(self.seen["url"], "http://127.0.0.1:%d" % self.fake.port)
        self.assertEqual(self.seen["interval"], 4.0)

    def test_explicit_settings_file(self):
        other = self.home / "inny.ini"
        other.write_text("[panel]\ndevice = 127.0.0.1\nport = %d\ntoken_file = %s\nnode1 = %s\n"
                         "node2 = %s\n" % (self.fake.port, self.token_file, support.NODE1,
                                           support.NODE2))
        self.write_config("[panel]\nto jest zepsute\n")  # domyślny plik nie jest wtedy czytany
        code, _ = self.run_main(["--config", str(other)])
        self.assertEqual(code, 0)
        self.assertEqual(self.seen["url"], "http://127.0.0.1:%d" % self.fake.port)

    def test_token_reaches_device(self):
        self.run_main(self.device_args())
        self.assertTrue(support.pump(lambda: any(r["code"] == 200 for r in self.fake.requests)))
        self.assertNotIn(401, [r["code"] for r in self.fake.requests])

    def test_missing_token_file(self):
        code, err = self.run_main(["--device", "127.0.0.1", "--port", str(self.fake.port)])
        self.assertEqual(code, 1)
        self.assertIsNone(self.seen)  # okno nie powstało
        self.assertEqual(len(self.critical), 1)
        title, text = self.critical[0]
        self.assertEqual(title, "Brak tokenu")
        self.assertIn("Nie można odczytać tokenu API", text)
        self.assertIn("token_file", text)
        self.assertIn(str(self.home / ".config" / "stonith-panel" / "config.ini"), text)
        self.assertIn("stonith-panel: Nie można odczytać tokenu API", err)
        self.assertEqual(self.fake.requests, [])

    def test_invalid_token_file(self):
        self.token_file.write_text("dwa slowa\n")
        code, _ = self.run_main(self.device_args())
        self.assertEqual(code, 1)
        self.assertEqual(self.critical[0][0], "Brak tokenu")
        self.assertNotIn("dwa slowa", self.critical[0][1])  # treść pliku nie trafia do okienka

    def test_broken_settings_file(self):
        path = self.write_config("[panel]\ninterval = 0.1\n")
        code, err = self.run_main(self.device_args())
        self.assertEqual(code, 1)
        self.assertIsNone(self.seen)
        self.assertEqual(self.critical, [("Błąd ustawień", "Nie można wczytać ustawień: %s: "
                                          "interval — co najmniej 1 s" % path)])
        self.assertIn("interval — co najmniej 1 s", err)

    def test_missing_explicit_settings_file(self):
        code, _ = self.run_main(self.device_args() + ["--config", str(self.home / "brak.ini")])
        self.assertEqual(code, 1)
        self.assertIn("nie ma pliku ustawień", self.critical[0][1])

    def test_help_works_despite_broken_settings_file(self):
        self.write_config("[panel]\nzepsute\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as caught:
            app.main(["--help"])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn("usage: stonith-panel", out.getvalue())


class ProcessTest(MainCase):
    """Cały program jako osobny proces — tak, jak uruchamia go system."""

    def run_process(self, argv, platform="offscreen", wait=None):
        environment = dict(os.environ, QT_QPA_PLATFORM=platform, HOME=str(self.home),
                           PYTHONPATH=str(support.PACKAGE_PATH), PYTHONDONTWRITEBYTECODE="1")
        environment.pop("XDG_CONFIG_HOME", None)
        process = subprocess.Popen([sys.executable, "-m", "stonith_panel"] + argv,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, env=environment,
                                   cwd=str(self.home))
        if wait is not None:
            deadline = time.monotonic() + 15
            while not wait() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            alive = process.poll() is None
            process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=30)
        return (process.returncode, out, err) if wait is None else (alive, process.returncode,
                                                                    out, err)

    def test_version_and_help_need_no_screen(self):
        # nieistniejąca platforma Qt: utworzenie QApplication przerwałoby proces
        code, out, err = self.run_process(["--version"], platform="nie-ma-takiej-platformy")
        self.assertEqual((code, out), (0, "stonith-panel %s\n" % stonith_panel.__version__))
        code, out, err = self.run_process(["--help"], platform="nie-ma-takiej-platformy")
        self.assertEqual(code, 0)
        self.assertIn("usage: stonith-panel", out)

    def test_usage_error(self):
        code, out, err = self.run_process(["--interval", "0"], platform="nie-ma-takiej-platformy")
        self.assertEqual(code, 2)
        self.assertIn("--interval: co najmniej 1 s", err)

    def test_runs_and_polls_device(self):
        alive, code, out, err = self.run_process(
            self.device_args() + ["--interval", "1"],
            wait=lambda: sum(r["code"] == 200 for r in self.fake.requests) >= 2)
        self.assertTrue(alive, "program zakończył się sam: %s" % err)
        self.assertEqual(code, -signal.SIGTERM)
        statuses = [r for r in self.fake.requests if r["path"] == "/status"]
        self.assertGreaterEqual(len(statuses), 2)
        self.assertEqual({r["code"] for r in self.fake.requests}, {200})
        # sam start programu niczego nie wysyła do przekaźników
        self.assertEqual([r for r in self.fake.requests if r["method"] != "GET"], [])
        self.assertNotIn("Traceback", err)

    def test_missing_token_is_reported(self):
        # okienko błędu czeka na kliknięcie, więc proces żyje — komunikat jest już na stderr
        environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", HOME=str(self.home),
                           PYTHONPATH=str(support.PACKAGE_PATH), PYTHONDONTWRITEBYTECODE="1")
        environment.pop("XDG_CONFIG_HOME", None)
        process = subprocess.Popen([sys.executable, "-m", "stonith_panel", "--device", "127.0.0.1"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, text=True, env=environment,
                                   cwd=str(self.home))
        watchdog = threading.Timer(15, process.kill)
        watchdog.start()
        try:
            line = process.stderr.readline()
        finally:
            watchdog.cancel()
            process.kill()
            process.communicate()
        self.assertIn("stonith-panel: Nie można odczytać tokenu API", line)
        self.assertEqual(self.fake.requests, [])


if __name__ == "__main__":
    unittest.main()
