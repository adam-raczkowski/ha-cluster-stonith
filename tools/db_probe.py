#!/usr/bin/env python3
"""Pomiar RPO i RTO bazy PostgreSQL na klastrze (etap 2 usług) podczas przełączania.

Tryb „write”: co --interval s wstawia wiersz z numerem kolejnym (osobne połączenie psql
na każdą transakcję — po przełączeniu nowe połączenie trafia na nowy węzeł). Numer trafia
do lokalnego dziennika potwierdzeń dopiero po COMMIT zakończonym sukcesem. Tryb „verify”
sprawdza, czy każda potwierdzona transakcja jest w tabeli (RPO = 0) i podaje najdłuższą
przerwę między potwierdzeniami (RTO).

Wymaga programu psql na stacji (Arch: pakiet postgresql-libs) i hasła w pliku:

    python3 tools/db_probe.py write  --password-file plik ~/db-ack.log
    python3 tools/db_probe.py verify --password-file plik ~/db-ack.log
"""
import argparse
import itertools
import os
import pathlib
import subprocess
import sys
import time

TABLE = "rpo_probe"


def psql(args, sql, timeout=5.0, run=subprocess.run):
    env = {**os.environ, "PGPASSWORD": pathlib.Path(args.password_file).read_text().strip(),
           "PGCONNECT_TIMEOUT": "2"}
    command = ["psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-h", args.host, "-U", args.user,
               "-d", args.dbname, "-c", sql]
    try:
        result = run(command, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def write(args, run=subprocess.run, clock=time.time, sleep=time.sleep, count=None):
    if psql(args, f"CREATE TABLE IF NOT EXISTS {TABLE} (seq bigint PRIMARY KEY, at timestamptz DEFAULT now())",
            run=run) is None:
        sys.exit("nie można utworzyć tabeli — sprawdź połączenie i hasło")
    seq, last_ok = 0, None
    with open(args.ack, "a", buffering=1) as ack:
        while count is None or seq < count:
            seq += 1
            started = clock()
            done = psql(args, f"INSERT INTO {TABLE} (seq) VALUES ({seq}) RETURNING seq", run=run)
            now = clock()
            if done == str(seq):
                ack.write(f"{seq} {now:.3f}\n")
                if last_ok is not None and now - last_ok > args.threshold:
                    print(f"{seq}: przerwa {now - last_ok:.2f} s", flush=True)
                last_ok = now
            else:
                seq -= 1  # ten sam numer w następnej próbie
            sleep(max(0.0, args.interval - (clock() - started)))


def verify(args, run=subprocess.run):
    acked = {}
    with open(args.ack) as f:
        for line in f:
            parts = line.split()
            if len(parts) == 2 and parts[0].isdigit():
                acked[int(parts[0])] = float(parts[1])
    rows = psql(args, f"SELECT seq FROM {TABLE}", timeout=30, run=run)
    if rows is None:
        sys.exit("nie można odczytać tabeli")
    present = {int(x) for x in rows.split()}
    lost = sorted(set(acked) - present)
    times = sorted(acked.values())
    gap = max((b - a for a, b in itertools.pairwise(times)), default=0.0)
    return {"potwierdzone": len(acked), "w_tabeli": len(present), "utracone_potwierdzone": lost,
            "najdluzsza_przerwa_s": round(gap, 3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["write", "verify"])
    ap.add_argument("ack", help="dziennik potwierdzonych transakcji na dysku lokalnym")
    ap.add_argument("--host", default="192.168.0.50")
    ap.add_argument("--user", default="adam")
    ap.add_argument("--dbname", default="postgres")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--interval", type=float, default=0.2)
    ap.add_argument("--threshold", type=float, default=1.0)
    args = ap.parse_args()
    if args.mode == "write":
        try:
            write(args)
        except KeyboardInterrupt:
            pass
    result = verify(args)
    print(f"potwierdzone transakcje: {result['potwierdzone']}, wierszy w tabeli: {result['w_tabeli']}")
    print(f"utracone potwierdzone (RPO): {len(result['utracone_potwierdzone'])}")
    print(f"najdłuższa przerwa między potwierdzeniami (RTO): {result['najdluzsza_przerwa_s']} s")
    return 1 if result["utracone_potwierdzone"] else 0


if __name__ == "__main__":
    sys.exit(main())
