#!/usr/bin/env python3
"""Sonda strat i duplikatów usługi OT: dziennik symulatora (ot_sim.py) a tabela historiana.

Każdy pomiar ma numer sekwencyjny w urządzeniu, więc porównanie dziennika z tabelą pomiary
daje dokładny bilans serii:
  - RPO aplikacji: pomiary potwierdzone urządzeniu (PUBACK, a dla QoS 0 wysłane), których
    nie ma w bazie — dane, które producent uważa za dostarczone, a historian ich nie ma;
  - odrzucone przez urządzenia: brak bufora albo pełny bufor w czasie przerwy (strata
    widoczna dla urządzenia, nie dla klastra);
  - powtórzenia: ten sam (urządzenie, seq) więcej niż raz (ponowne wysłanie po wznowieniu);
  - RTO: najdłuższa przerwa między potwierdzeniami i między zapisami w bazie;
  - zaległości: największe opóźnienie zapisu względem czasu pomiaru i czas, po jakim
    opóźnienie wróciło poniżej progu (opróżnianie buforów i kolejki brokera).

Wymaga psql na stacji (Arch: pakiet postgresql-libs) i hasła roli historian w pliku:

    python3 tools/ot_probe.py --password-file ~/.pg-historian ~/ot-journal.log

Zegary stacji i węzłów muszą być zsynchronizowane (NTP), inaczej opóźnienia są przesunięte.
"""
import argparse
import itertools
import os
import pathlib
import subprocess
import sys


def read_journal(path):
    """Zwraca (nagłówek jako słownik, {(urządzenie, seq): (czas_pomiaru, czas_potwierdzenia|None)})."""
    header, entries = {}, {}
    with open(path) as f:
        for line in f:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "#":
                header.update(zip(parts[1::2], parts[2::2]))
                continue
            if len(parts) == 4 and parts[1].isdigit():
                entries[(parts[0], int(parts[1]))] = (float(parts[2]), None if parts[3] == "-" else float(parts[3]))
    return header, entries


def fetch_rows(args, seria, run=subprocess.run):
    """Zwraca {(urządzenie, seq): (liczba wierszy, pierwszy czas odbioru)} dla serii."""
    env = {**os.environ, "PGPASSWORD": pathlib.Path(args.password_file).read_text().strip(),
           "PGCONNECT_TIMEOUT": "5"}
    sql = ("SELECT urzadzenie, seq, count(*), extract(epoch FROM min(odebrano)) FROM pomiary "
           f"WHERE seria = '{seria}' GROUP BY 1, 2")
    command = ["psql", "-X", "-q", "-A", "-t", "-F", " ", "-v", "ON_ERROR_STOP=1", "-h", args.host,
               "-U", args.user, "-d", args.dbname, "-c", sql]
    result = run(command, env=env, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        sys.exit(f"psql: {result.stderr.strip() or 'błąd zapytania'}")
    rows = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) == 4:
            rows[(parts[0], int(parts[1]))] = (int(parts[2]), float(parts[3]))
    return rows


def longest_gap(times):
    times = sorted(times)
    return max((b - a for a, b in itertools.pairwise(times)), default=0.0)


def analyse(entries, rows, lag_threshold):
    acked = {key: t for key, (_, t) in entries.items() if t is not None}
    lost = sorted(key for key in acked if key not in rows)
    duplicates = {key: n for key, (n, _) in rows.items() if n > 1}
    lags = {key: rows[key][1] - entries[key][0] for key in rows if key in entries}
    received = sorted(t for _, t in rows.values())
    result = {
        "wygenerowane": len(entries), "potwierdzone": len(acked), "odrzucone_przez_urzadzenia": len(entries) - len(acked),
        "w_bazie": len(rows), "utracone_potwierdzone": lost,
        "dostarczone_niepotwierdzone": sum(1 for key in rows if key in entries and key not in acked),
        "powtorzenia": sum(n - 1 for n in duplicates.values()), "pomiary_z_powtorzeniami": len(duplicates),
        "przerwa_potwierdzen_s": round(longest_gap(acked.values()), 3),
        "przerwa_zapisu_s": round(longest_gap(received), 3),
        "max_opoznienie_s": round(max(lags.values()), 3) if lags else 0.0,
        "czas_oproznienia_s": 0.0,
    }
    if len(received) > 1:  # koniec najdłuższej przerwy zapisu → ostatni zapis z opóźnieniem powyżej progu
        gaps = [(b - a, b) for a, b in itertools.pairwise(received)]
        _, back = max(gaps)
        late = [t for key, t in ((k, rows[k][1]) for k in lags) if t >= back and lags[key] > lag_threshold]
        result["czas_oproznienia_s"] = round(max(late) - back, 3) if late else 0.0
    return result


def report(result):
    print(f"wygenerowane pomiary: {result['wygenerowane']}, potwierdzone: {result['potwierdzone']}, "
          f"odrzucone przez urządzenia: {result['odrzucone_przez_urzadzenia']}")
    lost = result["utracone_potwierdzone"]
    print(f"w bazie: {result['w_bazie']}, utracone potwierdzone (RPO): {len(lost)}"
          + (f" — np. {[f'{d}:{s}' for d, s in lost[:10]]}" if lost else "")
          + f", dostarczone bez potwierdzenia: {result['dostarczone_niepotwierdzone']}")
    print(f"powtórzenia: {result['powtorzenia']} (pomiarów z powtórzeniami: {result['pomiary_z_powtorzeniami']})")
    print(f"najdłuższa przerwa potwierdzeń: {result['przerwa_potwierdzen_s']} s, "
          f"zapisu w bazie (RTO): {result['przerwa_zapisu_s']} s")
    print(f"największe opóźnienie zapisu: {result['max_opoznienie_s']} s, "
          f"opróżnianie zaległości po przerwie: {result['czas_oproznienia_s']} s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("journal", help="dziennik z ot_sim.py")
    ap.add_argument("--host", default="192.168.0.50")
    ap.add_argument("--user", default="historian")
    ap.add_argument("--dbname", default="historian")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--seria", help="identyfikator serii (domyślnie z nagłówka dziennika)")
    ap.add_argument("--lag-threshold", type=float, default=2.0,
                    help="opóźnienie zapisu uznawane za zaległość (s)")
    args = ap.parse_args()
    header, entries = read_journal(args.journal)
    seria = args.seria or header.get("seria")
    if not seria:
        sys.exit("brak identyfikatora serii: podaj --seria")
    print(f"seria {seria}: " + ", ".join(f"{k} {v}" for k, v in header.items() if k != "seria"))
    result = analyse(entries, fetch_rows(args, seria), args.lag_threshold)
    report(result)
    return 1 if result["utracone_potwierdzone"] else 0


if __name__ == "__main__":
    sys.exit(main())
