# -*- coding: utf-8 -*-
"""Ustawienia panelu: wartości wbudowane i plik ustawień użytkownika.

Zainstalowana aplikacja nie wie, gdzie leży repozytorium, więc adresy, okresy
i ścieżki (token API, klucz SSH) bierze z ~/.config/stonith-panel/config.ini:

    [panel]
    device = 192.168.0.20
    token_file = ~/Documents/Projekty/Studia/dyplomowa/include/secrets.h

Nazwy ustawień są takie jak opcje wiersza poleceń (--token-file → token_file).
Pierwszeństwo: opcja wiersza poleceń, plik, wartość wbudowana.
"""

import configparser
import os
from pathlib import Path

APP_NAME = "stonith-panel"
SECTION = "panel"

PATH_KEYS = ("token_file", "ssh_key")
MINIMUM_S = {"interval": 1, "cluster_interval": 2}  # najkrótsze dopuszczalne okresy


class ConfigError(Exception):
    pass


def config_dir():
    """Katalog ustawień wg XDG: $XDG_CONFIG_HOME/stonith-panel albo ~/.config/stonith-panel."""
    base = os.environ.get("XDG_CONFIG_HOME")
    # XDG: ścieżka względna w tej zmiennej jest niepoprawna i ma być pominięta
    base = Path(base) if base and os.path.isabs(base) else Path.home() / ".config"
    return base / APP_NAME


def default_path():
    return config_dir() / "config.ini"


def defaults():
    """Wartości wbudowane. Token domyślnie w katalogu ustawień, nie w repozytorium."""
    return {"device": "192.168.0.20", "port": 80,
            "token_file": str(config_dir() / "token"),
            "node1": "192.168.0.10", "node2": "192.168.0.11", "interval": 5.0,
            "ssh_key": str(Path.home() / ".ssh" / "stonith_panel"), "ssh_user": "root",
            "cluster_interval": 10.0}


def too_short(key, value):
    """Opis błędu, gdy okres jest za krótki (albo nie jest liczbą); inaczej None."""
    minimum = MINIMUM_S.get(key)
    if minimum is not None and not value >= minimum:
        return "co najmniej %d s" % minimum
    return None


def convert(key, raw, base_dir, kind):
    """Tekst z pliku → wartość ustawienia typu kind. Zła wartość → ValueError z opisem."""
    if not raw:
        raise ValueError("pusta wartość")
    if key in PATH_KEYS:
        path = Path(raw).expanduser()
        # ścieżka względna liczy się od katalogu pliku ustawień
        return str(path if path.is_absolute() else base_dir / path)
    if kind is int:
        try:
            return int(raw)
        except ValueError:
            raise ValueError("„%s” nie jest liczbą całkowitą" % raw)
    if kind is float:
        try:
            value = float(raw)
        except ValueError:
            raise ValueError("„%s” nie jest liczbą" % raw)
        problem = too_short(key, value)
        if problem:
            raise ValueError(problem)
        return value
    return raw


def load(path=None):
    """Ustawienia: wartości wbudowane nadpisane plikiem. Błąd w pliku → ConfigError.

    Brak pliku w domyślnym miejscu nie jest błędem (same wartości wbudowane);
    plik wskazany jawnie (--config) musi istnieć.
    """
    values = defaults()
    explicit = path is not None
    path = Path(path).expanduser() if explicit else default_path()
    parser = configparser.ConfigParser(interpolation=None)
    try:
        with open(path, encoding="utf-8") as stream:
            parser.read_file(stream)
    except FileNotFoundError:
        if explicit:
            raise ConfigError("nie ma pliku ustawień %s" % path)
        return values
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError("%s: %s" % (path, error))
    except configparser.MissingSectionHeaderError:
        raise ConfigError("%s: ustawienia muszą stać pod nagłówkiem [%s]" % (path, SECTION))
    except configparser.DuplicateOptionError as error:
        raise ConfigError("%s: ustawienie „%s” podane dwa razy" % (path, error.option))
    except configparser.Error as error:
        raise ConfigError("%s: %s" % (path, " ".join(str(error).split())))
    unknown = [name for name in parser.sections() if name != SECTION]
    if unknown:
        raise ConfigError("%s: nieznana sekcja [%s] — ustawienia są w sekcji [%s]" % (
            path, unknown[0], SECTION))
    if not parser.has_section(SECTION):
        return values
    for key, raw in parser.items(SECTION):
        if key not in values:
            raise ConfigError("%s: nieznane ustawienie „%s” (dozwolone: %s)" % (
                path, key, ", ".join(values)))
        try:
            values[key] = convert(key, raw.strip(), path.resolve().parent, type(values[key]))
        except ValueError as error:
            raise ConfigError("%s: %s — %s" % (path, key, error))
    return values
