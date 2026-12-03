#!/usr/bin/env python3
"""Pomiar przerw w łączności podczas testów przełączania (failover) klastra STONITH.

Pinguje cele co --interval s (domyślnie 0,2 s), a cele TCP (--tcp) sprawdza nawiązaniem
połączenia z portem usługi w tym samym rytmie. Gdy odpowiedź wraca po przerwie dłuższej
niż --threshold s, wypisuje długość przerwy i liczbę nieudanych prób oraz wysyła je
do Zabbixa (pozycje trapper hosta „failover-probe”: failover.gap[cel], failover.lost[cel],
failover.event) — protokołem zabbix_sender, bez dodatkowych pakietów. Po Ctrl+C wypisuje
podsumowanie: liczbę przerw i najdłuższą przerwę dla każdego celu.

    python3 tools/failover_probe.py                       # VIP, node1, node2 -> Zabbix na VM
    python3 tools/failover_probe.py --no-zabbix --targets vip=192.168.0.50
    python3 tools/failover_probe.py --tcp nfs=192.168.0.50:2049,smb=192.168.0.50:445

Ping mierzy dostępność adresu, sonda TCP — gotowość usługi (port przyjmuje połączenia),
więc dla usług na VIP pokazuje także czas startu usługi po przeniesieniu adresu.
Dokładność: ±interval (przerwa liczona między ostatnią odpowiedzią przed i pierwszą po).
"""

import argparse
import json
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime

REPLY_RE = re.compile(r"^\[(\d+\.\d+)\] (\d+ bytes from|no answer yet)")
lock = threading.Lock()
summary = {}  # cel -> [liczba przerw, najdłuższa przerwa w s]


def zabbix_send(server, port, host, items):
    """Wysyła [(klucz, wartość, czas_unix)] do pozycji trapper. Zwraca odpowiedź serwera."""
    data = {"request": "sender data",
            "data": [{"host": host, "key": k, "value": str(v), "clock": int(t),
                      "ns": int((t % 1) * 1e9)} for k, v, t in items]}
    payload = json.dumps(data).encode()
    with socket.create_connection((server, port), timeout=5) as sock:
        sock.sendall(b"ZBXD\x01" + struct.pack("<Q", len(payload)) + payload)
        reply = sock.recv(4096)
    return json.loads(reply[13:].decode(errors="replace")).get("info", "")


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%H:%M:%S.%f")[:-3]


class GapTracker:
    """Śledzi odpowiedzi jednego celu i zgłasza przerwy dłuższe niż próg."""

    def __init__(self, name, address, args, send=zabbix_send):
        self.name, self.address, self.args, self.send = name, address, args, send
        self.last_ok, self.lost = None, 0
        summary.setdefault(name, [0, 0.0])

    def failed(self):
        self.lost += 1

    def ok(self, t):
        if self.last_ok is not None and t - self.last_ok > self.args.threshold:
            self.report(t - self.last_ok, t)
        self.last_ok, self.lost = t, 0

    def report(self, gap, t):
        event = (f"{self.name} ({self.address}): przerwa {gap:.2f} s, utracone {self.lost}, "
                 f"od {stamp(self.last_ok)} do {stamp(t)}")
        with lock:
            summary[self.name][0] += 1
            summary[self.name][1] = max(summary[self.name][1], gap)
            print(event, flush=True)
        if self.args.no_zabbix:
            return
        try:
            info = self.send(self.args.server, self.args.port, self.args.host, [
                (f"failover.gap[{self.name}]", round(gap, 3), t),
                (f"failover.lost[{self.name}]", self.lost, t),
                ("failover.event", event, t)])
            with lock:
                print(f"   -> Zabbix: {info}", flush=True)
        except (OSError, ValueError) as error:
            with lock:
                print(f"   -> Zabbix: błąd wysyłki ({error})", flush=True)


def watch_ping(name, address, args):
    tracker = GapTracker(name, address, args)
    command = ["ping", "-D", "-O", "-n", "-i", str(args.interval), "-W", "1", address]
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            bufsize=1)
    for line in proc.stdout:
        match = REPLY_RE.match(line)
        if not match:
            continue
        if match.group(2) == "no answer yet":
            tracker.failed()
        else:
            tracker.ok(float(match.group(1)))


def tcp_ready(host, port, timeout):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def watch_tcp(name, address, args, probe=tcp_ready, clock=time.time, sleep=time.sleep, rounds=None):
    host, port = address.rsplit(":", 1)
    tracker = GapTracker(name, address, args)
    n = 0
    while rounds is None or n < rounds:
        started = clock()
        if probe(host, int(port), args.interval):
            tracker.ok(clock())
        else:
            tracker.failed()
        sleep(max(0.0, args.interval - (clock() - started)))
        n += 1


def parse_targets(text):
    return dict(t.split("=", 1) for t in text.split(",") if t)


def main():
    # Ctrl+C (SIGINT) kończy pracę łagodnie; proces uruchomiony w tle z nieinteraktywnej powłoki
    # dziedziczy ignorowany SIGINT (18.10.2026: A1 i A6 nie dały się zatrzymać) — przywracamy obsługę
    signal.signal(signal.SIGINT, signal.default_int_handler)
    parser = argparse.ArgumentParser(description="Pomiar przerw w łączności podczas testów failover")
    parser.add_argument("--targets", default="vip=192.168.0.50,node1=192.168.0.10,node2=192.168.0.11",
                        help="ping: nazwa=adres,... (nazwa = parametr klucza failover.gap[...])")
    parser.add_argument("--tcp", default="", help="TCP: nazwa=adres:port,... (np. nfs=192.168.0.50:2049)")
    parser.add_argument("--interval", type=float, default=0.2, help="okres sondowania w s (0,2)")
    parser.add_argument("--threshold", type=float, default=0.5, help="minimalna przerwa do zgłoszenia w s (0,5)")
    parser.add_argument("--server", default="192.168.0.30", help="serwer Zabbix (VM w LAN labu)")
    parser.add_argument("--port", type=int, default=10051)
    parser.add_argument("--host", default="failover-probe", help="host z pozycjami trapper")
    parser.add_argument("--no-zabbix", action="store_true", help="tylko wypisuj, nie wysyłaj")
    parser.add_argument("--test", action="store_true", help="wyślij zdarzenie testowe i zakończ")
    args = parser.parse_args()
    if args.test:
        print(zabbix_send(args.server, args.port, args.host,
                          [("failover.event", "test łączności skryptu pomiarowego", time.time())]))
        return
    pings, tcps = parse_targets(args.targets), parse_targets(args.tcp)
    print(f"Pomiar co {args.interval} s, próg {args.threshold} s: "
          + ", ".join([f"{n}={a}" for n, a in pings.items()] + [f"{n}=tcp:{a}" for n, a in tcps.items()]),
          flush=True)
    for name, address in pings.items():
        threading.Thread(target=watch_ping, args=(name, address, args), daemon=True).start()
    for name, address in tcps.items():
        threading.Thread(target=watch_tcp, args=(name, address, args), daemon=True).start()
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        with lock:
            print("\nPodsumowanie (przerwy dłuższe niż próg):")
            for name, (count, longest) in summary.items():
                print(f"  {name}: {count} przerw, najdłuższa {longest:.2f} s")
        sys.exit(0)


if __name__ == "__main__":
    main()
