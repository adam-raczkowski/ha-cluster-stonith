# -*- coding: utf-8 -*-
"""Testy modułu config: katalog ustawień, wartości wbudowane, plik config.ini."""

import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401 — ustawia ścieżki do testowanego pakietu
from stonith_panel import config
from stonith_panel.config import ConfigError


class HomeCase(unittest.TestCase):
    """Każdy test dostaje pusty katalog domowy i czyste XDG_CONFIG_HOME."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)

    def write(self, text, path=None):
        path = Path(path) if path else self.home / ".config" / "stonith-panel" / "config.ini"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class ConfigDirTest(HomeCase):
    def test_default_is_dot_config(self):
        self.assertEqual(config.config_dir(), self.home / ".config" / "stonith-panel")
        self.assertEqual(config.default_path(),
                         self.home / ".config" / "stonith-panel" / "config.ini")

    def test_xdg_config_home(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/srv/ustawienia"}):
            self.assertEqual(config.config_dir(), Path("/srv/ustawienia/stonith-panel"))

    def test_relative_or_empty_xdg_config_home_is_ignored(self):
        for value in ("", "wzgledna/sciezka"):
            with self.subTest(value=value):
                with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": value}):
                    self.assertEqual(config.config_dir(), self.home / ".config" / "stonith-panel")


class DefaultsTest(HomeCase):
    def test_values(self):
        # adresy i okresy jak dotychczasowe opcje tools/stonith_gui.py
        self.assertEqual(config.defaults(), {
            "device": "192.168.0.20", "port": 80,
            "token_file": str(self.home / ".config" / "stonith-panel" / "token"),
            "node1": "192.168.0.10", "node2": "192.168.0.11", "interval": 5.0,
            "ssh_key": str(self.home / ".ssh" / "stonith_panel"), "ssh_user": "root",
            "cluster_interval": 10.0})

    def test_fresh_dictionary_each_time(self):
        config.defaults()["device"] = "zmienione"
        self.assertEqual(config.defaults()["device"], "192.168.0.20")

    def test_defaults_satisfy_minimum_periods(self):
        for key in config.MINIMUM_S:
            self.assertIsNone(config.too_short(key, config.defaults()[key]))


class TooShortTest(unittest.TestCase):
    def test_interval(self):
        self.assertIsNone(config.too_short("interval", 1))
        self.assertIsNone(config.too_short("interval", 1.0))
        self.assertEqual(config.too_short("interval", 0.999), "co najmniej 1 s")
        self.assertEqual(config.too_short("interval", -5), "co najmniej 1 s")

    def test_cluster_interval(self):
        self.assertIsNone(config.too_short("cluster_interval", 2))
        self.assertEqual(config.too_short("cluster_interval", 1.99), "co najmniej 2 s")

    def test_nan_is_rejected(self):
        self.assertEqual(config.too_short("interval", math.nan), "co najmniej 1 s")

    def test_infinity_is_accepted_as_number(self):
        self.assertIsNone(config.too_short("interval", math.inf))

    def test_other_settings_have_no_minimum(self):
        self.assertIsNone(config.too_short("port", 0))


class LoadTest(HomeCase):
    def test_no_file_gives_defaults(self):
        self.assertEqual(config.load(), config.defaults())

    def test_explicit_missing_file_is_an_error(self):
        with self.assertRaisesRegex(ConfigError, "nie ma pliku ustawień .*brak.ini"):
            config.load(self.home / "brak.ini")

    def test_full_file(self):
        self.write("""# ustawienia panelu
[panel]
device = 10.0.0.5
port = 8080
token_file = /etc/stonith/token
node1 = 10.0.0.1
node2 = 10.0.0.2
interval = 2.5
ssh_key = /root/.ssh/klucz
ssh_user = operator
cluster_interval = 30
""")
        self.assertEqual(config.load(), {
            "device": "10.0.0.5", "port": 8080, "token_file": "/etc/stonith/token",
            "node1": "10.0.0.1", "node2": "10.0.0.2", "interval": 2.5,
            "ssh_key": "/root/.ssh/klucz", "ssh_user": "operator", "cluster_interval": 30.0})

    def test_types(self):
        self.write("[panel]\nport = 8080\ninterval = 3\n")
        values = config.load()
        self.assertIs(type(values["port"]), int)
        self.assertIs(type(values["interval"]), float)

    def test_partial_file_keeps_other_defaults(self):
        self.write("[panel]\ndevice = 127.0.0.1\n")
        expected = config.defaults()
        expected["device"] = "127.0.0.1"
        self.assertEqual(config.load(), expected)

    def test_explicit_path(self):
        path = self.write("[panel]\nnode1 = 10.1.1.1\n", self.home / "inne" / "panel.ini")
        self.assertEqual(config.load(path)["node1"], "10.1.1.1")
        self.assertEqual(config.load(str(path))["node1"], "10.1.1.1")

    def test_explicit_path_wins_over_default_file(self):
        self.write("[panel]\nnode1 = 10.9.9.9\n")
        path = self.write("[panel]\nnode2 = 10.1.1.2\n", self.home / "panel.ini")
        values = config.load(path)
        self.assertEqual((values["node1"], values["node2"]), ("192.168.0.10", "10.1.1.2"))

    def test_tilde_in_explicit_path(self):
        self.write("[panel]\nnode1 = 10.1.1.1\n", self.home / "panel.ini")
        self.assertEqual(config.load("~/panel.ini")["node1"], "10.1.1.1")

    def test_xdg_config_home_file(self):
        self.write("[panel]\ndevice = 10.7.7.7\n", self.home / "xdg" / "stonith-panel" / "config.ini")
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / "xdg")}):
            self.assertEqual(config.load()["device"], "10.7.7.7")

    def test_paths_expand_home(self):
        self.write("[panel]\ntoken_file = ~/repo/include/secrets.h\nssh_key = ~/.ssh/inny\n")
        values = config.load()
        self.assertEqual(values["token_file"], str(self.home / "repo/include/secrets.h"))
        self.assertEqual(values["ssh_key"], str(self.home / ".ssh/inny"))

    def test_relative_path_counts_from_config_directory(self):
        path = self.write("[panel]\ntoken_file = token\nssh_key = klucze/panel\n")
        values = config.load()
        self.assertEqual(values["token_file"], str(path.parent / "token"))
        self.assertEqual(values["ssh_key"], str(path.parent / "klucze/panel"))

    def test_comments_spacing_and_case(self):
        self.write("; komentarz\n[panel]\n   Device   =   10.0.0.9   \n# drugi\nPORT=81\n")
        values = config.load()
        self.assertEqual((values["device"], values["port"]), ("10.0.0.9", 81))

    def test_percent_and_spaces_in_values(self):
        self.write("[panel]\nssh_key = /tmp/50% klucz\nssh_user = %u\n")
        values = config.load()
        self.assertEqual((values["ssh_key"], values["ssh_user"]), ("/tmp/50% klucz", "%u"))

    def test_empty_file_and_empty_section(self):
        for text in ("", "# tylko komentarz\n", "[panel]\n"):
            with self.subTest(text=text):
                self.write(text)
                self.assertEqual(config.load(), config.defaults())

    def assert_error(self, text, pattern):
        path = self.write(text)
        with self.assertRaisesRegex(ConfigError, pattern) as caught:
            config.load()
        # komunikat ma wskazać plik — użytkownik widzi go w okienku, bez terminala
        self.assertIn(str(path), str(caught.exception))

    def test_unknown_setting(self):
        self.assert_error("[panel]\ndevcie = 10.0.0.5\n",
                          "nieznane ustawienie „devcie” \\(dozwolone: device, port, token_file")

    def test_option_name_with_dash_is_not_accepted_silently(self):
        self.assert_error("[panel]\ntoken-file = /x\n", "nieznane ustawienie „token-file”")

    def test_unknown_section(self):
        self.assert_error("[panel]\nport = 80\n[klaster]\nx = 1\n", r"nieznana sekcja \[klaster\]")

    def test_setting_outside_section(self):
        self.assert_error("device = 10.0.0.5\n", r"ustawienia muszą stać pod nagłówkiem \[panel\]")

    def test_duplicate_setting(self):
        self.assert_error("[panel]\nport = 80\nport = 81\n", "ustawienie „port” podane dwa razy")

    def test_other_syntax_error(self):
        self.assert_error("[panel]\nport = 80\n[panel]\nport = 81\n", "already exists")
        self.assert_error("[panel\nport = 80\n", "config.ini")

    def test_bad_port(self):
        self.assert_error("[panel]\nport = osiemdziesiąt\n",
                          "port — „osiemdziesiąt” nie jest liczbą całkowitą")
        self.assert_error("[panel]\nport = 80.5\n", "port — „80.5” nie jest liczbą całkowitą")

    def test_bad_interval(self):
        self.assert_error("[panel]\ninterval = 5s\n", "interval — „5s” nie jest liczbą")

    def test_too_short_periods(self):
        self.assert_error("[panel]\ninterval = 0.5\n", "interval — co najmniej 1 s")
        self.assert_error("[panel]\ncluster_interval = 1\n", "cluster_interval — co najmniej 2 s")
        self.assert_error("[panel]\ninterval = nan\n", "interval — co najmniej 1 s")

    def test_empty_value(self):
        for key in ("device", "port", "token_file", "interval"):
            with self.subTest(key=key):
                self.assert_error("[panel]\n%s =\n" % key, "%s — pusta wartość" % key)

    def test_directory_instead_of_file(self):
        path = self.home / ".config" / "stonith-panel" / "config.ini"
        path.mkdir(parents=True)
        with self.assertRaisesRegex(ConfigError, "config.ini"):
            config.load()

    def test_not_utf8(self):
        path = self.write("")
        path.write_bytes(b"[panel]\ndevice = \xff\xfe\n")
        with self.assertRaisesRegex(ConfigError, "config.ini"):
            config.load()

    def test_error_message_is_one_line(self):
        self.write("[panel]\nport = 80\nport = 81\n")
        with self.assertRaises(ConfigError) as caught:
            config.load()
        self.assertNotIn("\n", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
