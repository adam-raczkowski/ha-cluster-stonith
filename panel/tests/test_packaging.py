# -*- coding: utf-8 -*-
"""Testy plików pakietu (panel/packaging): uruchamiacz, wpis menu, ikona, PKGBUILD.

Sprawdzają to, co da się sprawdzić przed instalacją: że uruchamiacz znajduje kod
ułożony tak jak w pakiecie, że wpis .desktop, nazwa ikony i identyfikator okna
mówią o tej samej aplikacji, i że wersje oraz przykładowe ustawienia się zgadzają.
"""

import configparser
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import support
import stonith_panel
from stonith_panel import config

PACKAGING = support.PACKAGING
NAME = config.APP_NAME


def desktop_entry():
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str  # klucze .desktop rozróżniają wielkość liter
    parser.read(PACKAGING / (NAME + ".desktop"), encoding="utf-8")
    return parser["Desktop Entry"]


def pkgbuild_value(name):
    text = (PACKAGING / "PKGBUILD").read_text(encoding="utf-8")
    return re.search(r"^%s=(.*)$" % name, text, re.MULTILINE).group(1).strip("'\"")


class LauncherTest(unittest.TestCase):
    """Uruchamiacz w układzie katalogów pakietu: <prefiks>/bin i <prefiks>/lib/stonith-panel."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefix = Path(self.tmp.name).resolve() / "usr"
        (self.prefix / "bin").mkdir(parents=True)
        self.launcher = self.prefix / "bin" / NAME
        shutil.copy(PACKAGING / NAME, self.launcher)
        self.package = self.prefix / "lib" / NAME / "stonith_panel"
        shutil.copytree(Path(stonith_panel.__file__).resolve().parent, self.package,
                        ignore=shutil.ignore_patterns("__pycache__"))
        # znacznik: wersja inna niż w repozytorium i w systemie
        init = self.package / "__init__.py"
        init.write_text(re.sub(r'__version__ = "[^"]*"', '__version__ = "0.0.0+test"',
                               init.read_text(encoding="utf-8")), encoding="utf-8")

    def run_launcher(self, path, *arguments, cwd=None):
        environment = dict(os.environ, QT_QPA_PLATFORM="nie-ma-takiej-platformy",
                           PYTHONDONTWRITEBYTECODE="1")
        environment.pop("PYTHONPATH", None)
        return subprocess.run([str(path)] + list(arguments), capture_output=True, text=True,
                              env=environment, cwd=cwd or self.tmp.name, timeout=60)

    def test_shebang_is_system_python(self):
        # nie „env python”: aplikacja ma działać także przy aktywnym venv bez PySide6
        self.assertEqual(self.launcher.read_text(encoding="utf-8").splitlines()[0],
                         "#!/usr/bin/python")
        self.assertTrue(os.access(PACKAGING / NAME, os.X_OK))

    def test_runs_the_copy_installed_next_to_it(self):
        result = self.run_launcher(self.launcher, "--version")
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (0, "stonith-panel 0.0.0+test\n", ""))

    def test_works_from_any_directory_and_through_symlink(self):
        link = Path(self.tmp.name) / "skrot"
        link.symlink_to(self.launcher)
        result = self.run_launcher(link, "--version", cwd="/")
        self.assertEqual((result.returncode, result.stdout), (0, "stonith-panel 0.0.0+test\n"))

    def test_help(self):
        result = self.run_launcher(self.launcher, "--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: stonith-panel", result.stdout)

    def test_fails_clearly_without_package(self):
        shutil.rmtree(self.package)
        result = self.run_launcher(self.launcher, "--version")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stonith_panel", result.stderr)


class DesktopEntryTest(unittest.TestCase):
    def test_launches_the_installed_command(self):
        entry = desktop_entry()
        self.assertEqual((entry["Type"], entry["Exec"], entry["Terminal"]),
                         ("Application", NAME, "false"))

    def test_names(self):
        entry = desktop_entry()
        self.assertEqual((entry["Name"], entry["Name[pl]"]), ("STONITH Panel", "Panel STONITH"))
        self.assertTrue(entry["Comment[pl]"])

    def test_same_application_everywhere(self):
        # okno zgłasza się systemowi jako config.APP_NAME (setDesktopFileName) — plik .desktop,
        # ikona i klasa okna muszą nosić tę samą nazwę, inaczej Plasma nie pokaże ikony
        entry = desktop_entry()
        self.assertEqual(entry["Icon"], NAME)
        self.assertEqual(entry["StartupWMClass"], NAME)
        for filename in (NAME, NAME + ".desktop", NAME + ".svg"):
            self.assertTrue((PACKAGING / filename).is_file(), filename)
        self.assertEqual(pkgbuild_value("pkgname"), NAME)

    def test_categories(self):
        categories = desktop_entry()["Categories"].rstrip(";").split(";")
        self.assertIn("System", categories)
        self.assertTrue(desktop_entry()["Categories"].endswith(";"))

    @unittest.skipUnless(shutil.which("desktop-file-validate"), "brak desktop-file-validate")
    def test_valid_according_to_specification(self):
        result = subprocess.run(["desktop-file-validate", str(PACKAGING / (NAME + ".desktop"))],
                                capture_output=True, text=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))


class IconTest(unittest.TestCase):
    def setUp(self):
        self.path = PACKAGING / (NAME + ".svg")

    def test_well_formed_square_svg(self):
        root = ET.parse(self.path).getroot()
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        x, y, width, height = (float(v) for v in root.get("viewBox").split())
        self.assertEqual((x, y), (0, 0))
        self.assertEqual(width, height)

    def test_uses_state_colours_of_the_panel(self):
        from stonith_panel.fmt import COLOR_OFF, COLOR_ON
        text = self.path.read_text(encoding="utf-8")
        self.assertIn(COLOR_ON, text)
        self.assertIn(COLOR_OFF, text)

    def test_qt_can_render_it(self):
        support.qt_app()
        from PySide6.QtGui import QImage, QImageReader
        if b"svg" not in [bytes(f) for f in QImageReader.supportedImageFormats()]:
            self.skipTest("Qt bez obsługi SVG")
        image = QImage(str(self.path))
        self.assertFalse(image.isNull())
        self.assertEqual((image.width(), image.height()), (64, 64))
        # środek górnej krawędzi symbolu zasilania jest jasny, narożnik — przezroczysty
        self.assertGreater(image.pixelColor(32, 14).lightness(), 200)
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)


class ExampleConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)
        self.text = (PACKAGING / "config.example.ini").read_text(encoding="utf-8")
        self.target = self.home / ".config" / NAME / "config.ini"
        self.target.parent.mkdir(parents=True)

    def test_copied_as_is_changes_nothing(self):
        self.target.write_text(self.text, encoding="utf-8")
        self.assertEqual(config.load(), config.defaults())

    def test_lists_every_setting_with_its_built_in_value(self):
        # po odkomentowaniu wszystkich wierszy plik ma dawać dokładnie wartości wbudowane
        uncommented = re.sub(r"^#(\w+ = )", r"\1", self.text, flags=re.MULTILINE)
        self.target.write_text(uncommented, encoding="utf-8")
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(uncommented)
        self.assertEqual(sorted(parser["panel"]), sorted(config.defaults()))
        self.assertEqual(config.load(), config.defaults())


class PkgbuildTest(unittest.TestCase):
    def test_version_matches_code(self):
        self.assertEqual(pkgbuild_value("pkgver"), stonith_panel.__version__)

    def test_shell_syntax(self):
        result = subprocess.run(["bash", "-n", str(PACKAGING / "PKGBUILD")], capture_output=True,
                                text=True)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def test_runtime_dependencies(self):
        depends = pkgbuild_value("depends")
        for package in ("python", "pyside6", "iputils", "openssh"):  # Qt, ping, ssh
            self.assertIn("'%s'" % package, depends)

    def test_installs_every_packaging_file(self):
        text = (PACKAGING / "PKGBUILD").read_text(encoding="utf-8")
        for target in ("/usr/bin/$pkgname", "/usr/lib/$pkgname", "/usr/share/applications/",
                       "/usr/share/icons/hicolor/scalable/apps/", "config.example.ini"):
            self.assertIn(target, text)


class PackageContentTest(unittest.TestCase):
    def test_modules(self):
        directory = Path(stonith_panel.__file__).resolve().parent
        self.assertEqual(sorted(path.name for path in directory.glob("*.py")),
                         ["__init__.py", "__main__.py", "app.py", "cluster.py", "config.py",
                          "device.py", "fmt.py", "gui.py"])

    def test_version_format(self):
        self.assertRegex(stonith_panel.__version__, r"^\d+\.\d+\.\d+$")

    def test_run_as_module(self):
        environment = dict(os.environ, PYTHONPATH=str(support.PACKAGE_PATH),
                           QT_QPA_PLATFORM="nie-ma-takiej-platformy", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-m", "stonith_panel", "--version"],
                                capture_output=True, text=True, env=environment, cwd="/")
        self.assertEqual((result.returncode, result.stdout),
                         (0, "stonith-panel %s\n" % stonith_panel.__version__))

    def test_run_from_repository(self):
        script = support.ROOT / "tools" / "stonith_gui.py"
        environment = dict(os.environ, QT_QPA_PLATFORM="nie-ma-takiej-platformy",
                           PYTHONDONTWRITEBYTECODE="1")
        environment.pop("PYTHONPATH", None)
        result = subprocess.run([sys.executable, str(script), "--version"], capture_output=True,
                                text=True, env=environment, cwd="/")
        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stdout, r"^stonith-panel \d+\.\d+\.\d+\n$")


if __name__ == "__main__":
    unittest.main()
