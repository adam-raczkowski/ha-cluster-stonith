#!/usr/bin/env python3
"""Pomiar RPO i RTO usługi plikowej klastra (np. NFS na VIP) podczas przełączania.

Tryb „write”: co --interval s dopisuje do pliku na udziale wiersz z numerem kolejnym
i czasem, wywołuje fsync i dopiero wtedy zapisuje numer do lokalnego dziennika
potwierdzeń (na dysku stacji). Zapis potwierdzony = fsync wrócił bez błędu, czyli przy
DRBD w protokole C dane są na dyskach obu węzłów. Gdy fsync trwa dłużej niż --threshold s
(przełączenie, okres łaski NFS), wypisuje czas zawieszenia.

Tryb „verify”: porównuje plik na udziale z dziennikiem potwierdzeń. RPO = 0, gdy każdy
potwierdzony numer jest w pliku; RTO = najdłuższa przerwa między kolejnymi zapisami.

    python3 tools/write_probe.py write  /mnt/nas/probe.log ~/probe-ack.log
    python3 tools/write_probe.py verify /mnt/nas/probe.log ~/probe-ack.log
"""
import argparse
import itertools
import os
import sys
import time


def write(path, ack_path, interval, threshold, count=None, clock=time.time, sleep=time.sleep):
    seq = 0
    with open(path, "a", buffering=1) as target, open(ack_path, "a", buffering=1) as ack:
        while count is None or seq < count:
            seq += 1
            started = clock()
            try:
                target.write(f"{seq} {started:.3f}\n")
                target.flush()
                os.fsync(target.fileno())
            except OSError as error:
                print(f"{seq}: błąd zapisu ({error}) — ponawiam", flush=True)
                sleep(interval)
                continue
            done = clock()
            ack.write(f"{seq} {done:.3f}\n")
            ack.flush()
            os.fsync(ack.fileno())
            if done - started > threshold:
                print(f"{seq}: zapis wstrzymany na {done - started:.2f} s", flush=True)
            sleep(max(0.0, interval - (clock() - started)))
    return seq


def read_log(path):
    entries = {}
    with open(path) as f:
        for line in f:
            parts = line.split()
            if len(parts) == 2 and parts[0].isdigit():
                entries[int(parts[0])] = float(parts[1])
    return entries


def verify(path, ack_path):
    data, acked = read_log(path), read_log(ack_path)
    lost = sorted(set(acked) - set(data))
    times = sorted(data.values())
    gaps = [b - a for a, b in itertools.pairwise(times)]
    result = {"potwierdzone": len(acked), "w_pliku": len(data), "utracone_potwierdzone": lost,
              "najdluzsza_przerwa_s": round(max(gaps), 3) if gaps else 0.0}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["write", "verify"])
    parser.add_argument("file", help="plik na udziale klastra")
    parser.add_argument("ack", help="dziennik potwierdzonych zapisów na dysku lokalnym")
    parser.add_argument("--interval", type=float, default=0.1)
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args()
    if args.mode == "write":
        try:
            write(args.file, args.ack, args.interval, args.threshold)
        except KeyboardInterrupt:
            return 0
    result = verify(args.file, args.ack)
    print(f"potwierdzone zapisy: {result['potwierdzone']}, w pliku: {result['w_pliku']}")
    print(f"utracone potwierdzone (RPO): {len(result['utracone_potwierdzone'])}"
          + (f" — numery {result['utracone_potwierdzone'][:20]}" if result["utracone_potwierdzone"] else ""))
    print(f"najdłuższa przerwa między zapisami (RTO): {result['najdluzsza_przerwa_s']} s")
    return 1 if result["utracone_potwierdzone"] else 0


if __name__ == "__main__":
    sys.exit(main())
