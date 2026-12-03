#!/usr/bin/env python3
"""Podsumowanie testów bazowych fio z bazowe.sh: tabela Markdown „lokalny” obok „DRBD”.

    python3 cluster/perf/podsumuj.py KATALOG      # pliki <cel>-<profil>.json z bazowe.sh

Kolumna „DRBD / lokalny”: iloraz wartości DRBD i lokalnej. Dla przepustowości i IOPS < 1 oznacza
spadek, dla opóźnień > 1 oznacza wzrost. Biblioteka standardowa, bez zależności.
"""
import json
import pathlib
import sys

TARGETS = ("lokalny", "drbd")


def pct(lat, key):
    """Percentyl opóźnienia z sekcji *_ns wyniku fio, w milisekundach."""
    return lat["percentile"][key] / 1e6


METRICS = [  # profil, miara, funkcja(job) -> liczba, miejsca po przecinku
    ("zapis-sekw", "przepustowość [MB/s]", lambda j: j["write"]["bw_bytes"] / 1e6, 0),
    ("wal-fdatasync", "zapisów 8 KiB z fdatasync na sekundę", lambda j: j["write"]["iops"], 0),
    ("wal-fdatasync", "fdatasync, mediana [ms]", lambda j: pct(j["sync"]["lat_ns"], "50.000000"), 2),
    ("wal-fdatasync", "fdatasync, 99. percentyl [ms]", lambda j: pct(j["sync"]["lat_ns"], "99.000000"), 2),
    ("zapis-los-4k", "IOPS (kolejka 32)", lambda j: j["write"]["iops"], 0),
    ("zapis-los-4k", "opóźnienie, 99. percentyl [ms]", lambda j: pct(j["write"]["clat_ns"], "99.000000"), 2),
    ("odczyt-los-4k", "IOPS (kolejka 32)", lambda j: j["read"]["iops"], 0),
    ("odczyt-los-4k", "opóźnienie, 99. percentyl [ms]", lambda j: pct(j["read"]["clat_ns"], "99.000000"), 2),
]


def load(directory, target, profile):
    path = pathlib.Path(directory) / f"{target}-{profile}.json"
    if not path.exists():
        return None
    text = path.read_text()
    return json.loads(text[text.index("{"):])["jobs"][0]  # fio bywa poprzedza JSON komunikatami


def fmt(value, digits):
    return "brak" if value is None else f"{value:.{digits}f}".replace(".", ",")


def value(directory, target, profile, fn):
    job = load(directory, target, profile)
    try:
        return fn(job) if job else None
    except (KeyError, TypeError):
        return None


def table(directory):
    rows = ["| Profil | Miara | Lokalny | DRBD | DRBD / lokalny |", "|---|---|---|---|---|"]
    for profile, label, fn, digits in METRICS:
        local, drbd = (value(directory, t, profile, fn) for t in TARGETS)
        ratio = fmt(drbd / local, 2) if local and drbd is not None else "brak"
        rows.append(f"| {profile} | {label} | {fmt(local, digits)} | {fmt(drbd, digits)} | {ratio} |")
    return "\n".join(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(table(sys.argv[1]))
