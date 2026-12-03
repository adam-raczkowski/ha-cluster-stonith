# -*- coding: utf-8 -*-
"""Uruchomienie panelu: opcje wiersza poleceń, plik ustawień, okno.

    stonith-panel
    # z symulatorem (python3 tools/fake_esp32.py --port 8080 --token sekret):
    stonith-panel --device 127.0.0.1 --port 8080 \
        --token-file plik_z_tokenem --node1 127.0.0.1 --node2 192.0.2.1
"""

import argparse
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__, config
from .device import Device, read_token
from .gui import MainWindow


def parse_args(argv, defaults):
    """Opcje wiersza poleceń; defaults — ustawienia z pliku (config.load)."""
    parser = argparse.ArgumentParser(prog=config.APP_NAME, allow_abbrev=False,
                                     description="Panel GUI urządzenia STONITH (ESP32)")
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    parser.add_argument("--config", metavar="PLIK",
                        help="plik ustawień (%s)" % config.default_path())
    parser.add_argument("--device", default=defaults["device"], help="adres ESP32 (%(default)s)")
    parser.add_argument("--port", type=int, default=defaults["port"],
                        help="port API (%(default)s)")
    parser.add_argument("--token-file", default=defaults["token_file"],
                        help="include/secrets.h albo plik z samym tokenem (%(default)s)")
    parser.add_argument("--node1", default=defaults["node1"], help="adres node1 (%(default)s)")
    parser.add_argument("--node2", default=defaults["node2"], help="adres node2 (%(default)s)")
    parser.add_argument("--interval", type=float, default=defaults["interval"],
                        help="okres pinga i odpytywania ESP32 w s (%(default)s)")
    parser.add_argument("--ssh-key", default=defaults["ssh_key"],
                        help="klucz SSH do odczytu stanu klastra (%(default)s)")
    parser.add_argument("--ssh-user", default=defaults["ssh_user"],
                        help="użytkownik z kluczem panelu na węzłach (%(default)s)")
    parser.add_argument("--cluster-interval", type=float, default=defaults["cluster_interval"],
                        help="okres odczytu stanu klastra w s (%(default)s)")
    args = parser.parse_args(argv)
    for key in config.MINIMUM_S:
        problem = config.too_short(key, getattr(args, key))
        if problem:
            parser.error("--%s: %s" % (key.replace("_", "-"), problem))
    return args


def config_path(argv):
    """Wartość --config, zanim zadziała właściwy parser: plik daje domyślne wartości opcji."""
    parser = argparse.ArgumentParser(prog=config.APP_NAME, add_help=False, allow_abbrev=False)
    parser.add_argument("--config")
    return parser.parse_known_args(argv)[0].config


def fail(title, message):
    """Błąd przed otwarciem okna: okienko (start z ikony nie ma terminala) i stderr."""
    print("%s: %s" % (config.APP_NAME, message), file=sys.stderr)
    QMessageBox.critical(None, title, message)
    return 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        defaults, config_error = config.load(config_path(argv)), None
    except config.ConfigError as error:
        defaults, config_error = config.defaults(), error
    args = parse_args(argv, defaults)  # przed QApplication: --help działa bez ekranu
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(config.APP_NAME)
    app.setApplicationVersion(__version__)
    # Wayland: ikonę okna i wpis na pasku zadań system bierze z stonith-panel.desktop
    app.setDesktopFileName(config.APP_NAME)
    if config_error is not None:
        return fail("Błąd ustawień", "Nie można wczytać ustawień: %s" % config_error)
    try:
        token = read_token(args.token_file)
    except (OSError, ValueError) as error:
        return fail("Brak tokenu", "Nie można odczytać tokenu API: %s\n\nWskaż plik "
                    "include/secrets.h albo plik z samym tokenem: ustawienie token_file w %s "
                    "lub opcja --token-file." % (error, args.config or config.default_path()))
    window = MainWindow(Device(args.device, args.port, token), [args.node1, args.node2],
                        args.interval, args.ssh_key, args.ssh_user, args.cluster_interval)
    window.resize(900, 820)
    window.show()
    return app.exec()
