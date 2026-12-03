#!/usr/bin/env python3
"""Symulator sterowników przemysłowych (PLC) dla usługi OT klastra.

N urządzeń, każde z własnym połączeniem MQTT do brokera na adresie VIP, co --interval s
publikuje pomiar (temperatura, ciśnienie, przepływ) z numerem sekwencyjnym. Urządzenie ma
opcjonalny bufor store-and-forward (--buffer N: tyle pomiarów trzyma, gdy broker jest
niedostępny; 0 = brak bufora, pomiary z przerwy giną) i publikuje z QoS 0 lub 1. Klient
MQTT 3.1.1 jest własny (tylko biblioteka standardowa), bo liczy się dokładne odwzorowanie
zachowania urządzenia: co leży w buforze, co broker potwierdził (PUBACK), co po wznowieniu
połączenia wysłano ponownie (flaga DUP — źródło powtórzeń w historianie).

Dziennik (plik na dysku stacji): nagłówek z parametrami serii i po jednym wierszu na pomiar
„urządzenie seq czas_pomiaru czas_potwierdzenia”; czas potwierdzenia „-” oznacza pomiar
odrzucony (pełny bufor, brak bufora w czasie przerwy, nieopróżniony bufor przy końcu).
Dla QoS 0 potwierdzeniem jest wysłanie do gniazda (urządzenie nie wie nic więcej), dla
QoS 1 — PUBACK od brokera. Sonda tools/ot_probe.py porównuje dziennik z tabelą historiana.

    python3 tools/ot_sim.py --devices 10 --qos 1 --buffer 600 --password-file ~/.mqtt-lab ~/ot-journal.log
    python3 tools/ot_sim.py --devices 1000 --qos 0 --duration 600 --password-file ~/.mqtt-lab ~/ot-journal.log

Co --progress s wypisuje stan: połączone urządzenia, potwierdzone i odrzucone pomiary,
zawartość buforów. Ctrl+C (albo --duration) kończy: urządzenia opróżniają bufory przez
--drain s, potem reszta trafia do dziennika jako odrzucona.
"""
import argparse
import json
import math
import pathlib
import random
import signal
import socket
import struct
import sys
import threading
import time
from collections import deque
from datetime import datetime

# --- MQTT 3.1.1: pakiety ---------------------------------------------------------------
CONNECT, CONNACK, PUBLISH, PUBACK, PINGREQ, PINGRESP, DISCONNECT = 1, 2, 3, 4, 12, 13, 14


def mqtt_string(text):
    data = text.encode() if isinstance(text, str) else text
    return struct.pack("!H", len(data)) + data


def encode_length(length):
    out = bytearray()
    while True:
        byte, length = length % 128, length // 128
        if length:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def packet(ptype, flags=0, body=b""):
    return bytes([(ptype << 4) | flags]) + encode_length(len(body)) + body


def connect_packet(client_id, user=None, password=None, keepalive=10, clean_session=True):
    flags = 0x02 if clean_session else 0x00
    payload = mqtt_string(client_id)
    if user is not None:
        flags |= 0x80
        payload += mqtt_string(user)
        if password is not None:
            flags |= 0x40
            payload += mqtt_string(password)
    return packet(CONNECT, 0, mqtt_string("MQTT") + b"\x04" + bytes([flags]) + struct.pack("!H", int(keepalive)) + payload)


def publish_packet(topic, payload, qos=0, pid=0, dup=False):
    flags = (qos << 1) | (0x08 if dup else 0)
    return packet(PUBLISH, flags, mqtt_string(topic) + (struct.pack("!H", pid) if qos else b"") + payload)


def parse_publish(flags, body):
    """Rozkłada treść pakietu PUBLISH: (temat, dane, qos, id pakietu, dup)."""
    qos, dup = (flags >> 1) & 3, bool(flags & 0x08)
    length = struct.unpack("!H", body[:2])[0]
    topic, pos, pid = body[2:2 + length].decode(), 2 + length, 0
    if qos:
        pid = struct.unpack("!H", body[pos:pos + 2])[0]
        pos += 2
    return topic, body[pos:], qos, pid, dup


def parse_packets(buffer):
    """Zwraca listę (typ, flagi, treść) kompletnych pakietów i niezużytą resztę bufora."""
    packets, pos = [], 0
    while len(buffer) - pos >= 2:
        length, shift, i = 0, 0, pos + 1
        while True:
            if i >= len(buffer):
                return packets, buffer[pos:]
            byte = buffer[i]
            i += 1
            length |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                break
            if shift > 21:
                raise ValueError("błędna długość pakietu MQTT")
        if len(buffer) - i < length:
            break
        packets.append((buffer[pos] >> 4, buffer[pos] & 0x0F, bytes(buffer[i:i + length])))
        pos = i + length
    return packets, buffer[pos:]


# --- dziennik i urządzenie -------------------------------------------------------------
class Measurement:
    __slots__ = ("seq", "t", "payload", "sent", "sent_at")

    def __init__(self, seq, t, payload):
        self.seq, self.t, self.payload, self.sent, self.sent_at = seq, t, payload, False, 0.0


class Journal:
    """Dziennik pomiarów na dysku stacji (jeden plik dla wszystkich urządzeń)."""

    def __init__(self, path, header):
        self.file = open(path, "w", buffering=1)
        self.lock = threading.Lock()
        self.acked = self.dropped = 0
        self.file.write(f"# {header}\n")

    def record(self, device, m, t_ack):
        with self.lock:
            if t_ack is None:
                self.dropped += 1
                self.file.write(f"{device} {m.seq} {m.t:.3f} -\n")
            else:
                self.acked += 1
                self.file.write(f"{device} {m.seq} {m.t:.3f} {t_ack:.3f}\n")

    def close(self):
        with self.lock:
            self.file.close()


class Device:
    """Jeden sterownik: własne połączenie, bufor store-and-forward, pomiary co interval s."""

    def __init__(self, name, cfg, journal, seria, clock=time.time):
        self.name, self.cfg, self.journal, self.seria, self.clock = name, cfg, journal, seria, clock
        self.topic = f"{cfg.topic_prefix}/{name}/pomiar"
        self.phase = random.uniform(0, 2 * math.pi)
        self.seq = 0
        self.pending = deque()   # pomiary czekające na wysłanie (bufor; na czele najstarsze)
        self.inflight = {}       # id pakietu -> pomiar wysłany z QoS 1, bez PUBACK
        self.sock, self.buffer = None, b""
        self.next_pid = 1
        self.reconnect_at = 0.0
        self.ping_at = None      # czas wysłania PINGREQ bez PINGRESP
        self.last_ping = 0.0
        self.connects = self.disconnects = 0
        self.last_error = ""

    # pomiar
    def payload(self, now):
        t = now / 60.0
        values = {"seria": self.seria, "urzadzenie": self.name, "seq": self.seq, "czas": round(now, 3),
                  "temperatura": round(60 + 5 * math.sin(t / 5 + self.phase) + random.gauss(0, 0.2), 2),
                  "cisnienie": round(4 + 0.3 * math.sin(t / 2 + self.phase) + random.gauss(0, 0.02), 3),
                  "przeplyw": round(12 + 2 * math.sin(t + self.phase) + random.gauss(0, 0.1), 2)}
        return json.dumps(values, separators=(",", ":")).encode()

    def measure(self, now):
        self.seq += 1
        self.pending.append(Measurement(self.seq, now, self.payload(now)))
        if self.sock is None:
            self.trim()

    def trim(self):
        """Bez połączenia bufor mieści cfg.capacity pomiarów; nadmiar (najstarsze) przepada."""
        while len(self.pending) > self.cfg.capacity:
            self.journal.record(self.name, self.pending.popleft(), None)

    # połączenie
    def connect(self, now):
        cfg, sock = self.cfg, None
        try:
            sock = socket.create_connection((cfg.host, cfg.port), timeout=cfg.connect_timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.sendall(connect_packet(self.name, cfg.user, cfg.password, cfg.keepalive))
            buffer = b""
            while True:
                data = sock.recv(4096)
                if not data:
                    raise ConnectionError("broker zamknął połączenie przed CONNACK")
                packets, buffer = parse_packets(buffer + data)
                if packets:
                    break
            ptype, _, body = packets[0]
            if ptype != CONNACK or len(body) < 2 or body[1] != 0:
                raise ConnectionError(f"CONNACK odrzucony (kod {body[1] if len(body) > 1 else '?'})")
        except (OSError, ValueError) as error:
            self.last_error = f"połączenie: {error}"
            if sock is not None:
                sock.close()
            self.schedule_reconnect(now)
            return
        self.sock, self.buffer = sock, buffer
        self.connects += 1
        self.ping_at, self.last_ping = None, now

    def schedule_reconnect(self, now):
        self.reconnect_at = now + self.cfg.reconnect * (1 + random.random() * 0.5)

    def lost_connection(self, now, reason):
        self.disconnects += 1
        self.last_error = reason
        try:
            self.sock.close()
        except OSError:
            pass
        self.sock, self.buffer = None, b""
        # niepotwierdzone wracają na czoło bufora i pójdą ponownie (DUP) po wznowieniu
        for m in sorted(self.inflight.values(), key=lambda m: m.seq, reverse=True):
            self.pending.appendleft(m)
        self.inflight.clear()
        self.ping_at = None
        self.trim()
        self.schedule_reconnect(now)

    def send(self, now, data):
        try:
            self.sock.sendall(data)
            return True
        except OSError as error:
            self.lost_connection(now, f"wysyłanie: {error}")
            return False

    def pump(self, now):
        cfg = self.cfg
        while self.pending and (cfg.qos == 0 or len(self.inflight) < cfg.max_inflight):
            m = self.pending[0]
            if cfg.qos:
                pid = self.next_pid
                self.next_pid = pid % 65535 + 1
                data = publish_packet(self.topic, m.payload, 1, pid, dup=m.sent)
            else:
                data = publish_packet(self.topic, m.payload, 0)
            if not self.send(now, data):
                return
            self.pending.popleft()
            m.sent, m.sent_at = True, now
            if cfg.qos:
                self.inflight[pid] = m
            else:
                self.journal.record(self.name, m, now)
        if now - self.last_ping >= cfg.keepalive / 2:
            if not self.send(now, packet(PINGREQ)):
                return
            self.last_ping = now
            if self.ping_at is None:
                self.ping_at = now

    def check_timeout(self, now):
        """Najstarszy pomiar bez PUBACK (albo PINGREQ bez PINGRESP) starszy niż ack_timeout:
        urządzenie uznaje połączenie za martwe, zrywa je i po wznowieniu wysyła ponownie (DUP)."""
        waiting = [m.sent_at for m in self.inflight.values()]
        if self.ping_at is not None:
            waiting.append(self.ping_at)
        if waiting and now - min(waiting) > self.cfg.ack_timeout:
            self.lost_connection(now, "brak odpowiedzi brokera")

    def receive(self, timeout):
        self.sock.settimeout(max(0.0, timeout))
        try:
            data = self.sock.recv(65536)
        except (TimeoutError, BlockingIOError):
            return
        except OSError as error:
            self.lost_connection(self.clock(), f"odbiór: {error}")
            return
        now = self.clock()
        if not data:
            self.lost_connection(now, "broker zamknął połączenie")
            return
        try:
            packets, self.buffer = parse_packets(self.buffer + data)
        except ValueError as error:
            self.lost_connection(now, str(error))
            return
        for ptype, _, body in packets:
            if ptype == PUBACK and len(body) >= 2:
                m = self.inflight.pop(struct.unpack("!H", body[:2])[0], None)
                if m is not None:
                    self.journal.record(self.name, m, now)
            elif ptype == PINGRESP:
                self.ping_at = None

    # pętla urządzenia
    def run(self, stop):
        cfg = self.cfg
        next_meas = self.clock() + random.random() * cfg.interval  # urządzenia rozłożone w czasie
        while not stop.is_set():
            now = self.clock()
            if now >= next_meas:
                self.measure(now)
                next_meas += cfg.interval
                if next_meas < now:
                    next_meas = now + cfg.interval
            if self.sock is None:
                if now >= self.reconnect_at:
                    self.connect(now)
                if self.sock is None:
                    stop.wait(max(0.0, min(next_meas, self.reconnect_at) - self.clock()))
                    continue
            self.pump(now)
            if self.sock is not None:
                self.check_timeout(now)
            if self.sock is not None:
                self.receive(min(next_meas - self.clock(), 1.0))
        self.shutdown()

    def shutdown(self):
        deadline = self.clock() + self.cfg.drain
        while self.sock is not None and (self.pending or self.inflight) and self.clock() < deadline:
            now = self.clock()
            self.pump(now)
            if self.sock is not None:
                self.check_timeout(now)
            if self.sock is not None:
                self.receive(min(0.2, deadline - self.clock()))
        if self.sock is not None:
            try:
                self.sock.sendall(packet(DISCONNECT))
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        for m in sorted(self.inflight.values(), key=lambda m: m.seq) + list(self.pending):
            self.journal.record(self.name, m, None)
        self.inflight.clear()
        self.pending.clear()


# --- program -----------------------------------------------------------------------------
def progress(devices, journal, stop, every):
    while not stop.wait(every):
        connected = sum(d.sock is not None for d in devices)
        buffered = sum(len(d.pending) for d in devices)
        inflight = sum(len(d.inflight) for d in devices)
        errors = {d.last_error for d in devices if d.sock is None and d.last_error}
        print(f"{datetime.now():%H:%M:%S} połączone {connected}/{len(devices)}, potwierdzone {journal.acked}, "
              f"odrzucone {journal.dropped}, w buforach {buffered}, w locie {inflight}"
              + (f"; ostatni błąd: {sorted(errors)[0]}" if errors else ""), flush=True)


def main():
    # Ctrl+C (SIGINT) kończy pracę łagodnie; proces uruchomiony w tle z nieinteraktywnej powłoki
    # dziedziczy ignorowany SIGINT (18.10.2026: A1 i A6 nie dały się zatrzymać) — przywracamy obsługę
    signal.signal(signal.SIGINT, signal.default_int_handler)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("journal", help="dziennik pomiarów na dysku stacji (nadpisywany)")
    ap.add_argument("--broker", default="192.168.0.50")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user", default="plc", help="konto MQTT urządzeń (init-data.sh)")
    ap.add_argument("--password-file", help="plik z hasłem konta MQTT; bez niego łączy się anonimowo")
    ap.add_argument("--devices", type=int, default=10, help="liczba urządzeń (plc0001…)")
    ap.add_argument("--interval", type=float, default=1.0, help="okres pomiaru w s na urządzenie")
    ap.add_argument("--qos", type=int, choices=(0, 1), default=1)
    ap.add_argument("--buffer", type=int, default=0, help="pojemność bufora store-and-forward (pomiarów); 0 = brak")
    ap.add_argument("--topic-prefix", default="zaklad")
    ap.add_argument("--duration", type=float, default=0, help="czas pracy w s (0 = do Ctrl+C)")
    ap.add_argument("--keepalive", type=float, default=10.0, help="PINGREQ co keepalive/2 s")
    ap.add_argument("--ack-timeout", type=float, default=5.0, help="brak odpowiedzi brokera po tylu s = zerwane połączenie")
    ap.add_argument("--reconnect", type=float, default=1.0, help="odstęp prób ponownego połączenia w s (+ do 50 %% losowo)")
    ap.add_argument("--drain", type=float, default=10.0, help="czas na opróżnienie buforów przy końcu (s)")
    ap.add_argument("--progress", type=float, default=10.0, help="co ile s wypisywać stan (0 = nie)")
    ap.add_argument("--seria", help="identyfikator serii (domyślnie data i czas)")
    args = ap.parse_args()

    password = pathlib.Path(args.password_file).read_text().strip() if args.password_file else None
    cfg = argparse.Namespace(host=args.broker, port=args.port, user=args.user if password is not None else None,
                             password=password, topic_prefix=args.topic_prefix, interval=args.interval,
                             qos=args.qos, capacity=max(0, args.buffer), max_inflight=20, keepalive=args.keepalive,
                             ack_timeout=args.ack_timeout, reconnect=args.reconnect, connect_timeout=3.0,
                             drain=args.drain)
    seria = args.seria or datetime.now().strftime("%Y%m%d-%H%M%S")
    header = (f"seria {seria} urzadzen {args.devices} interwal {args.interval} qos {args.qos} "
              f"bufor {cfg.capacity} broker {args.broker}:{args.port} temat {args.topic_prefix}")
    journal = Journal(args.journal, header)
    devices = [Device(f"plc{i:04d}", cfg, journal, seria) for i in range(1, args.devices + 1)]
    stop = threading.Event()
    threading.stack_size(512 * 1024)
    threads = [threading.Thread(target=d.run, args=(stop,), name=d.name, daemon=True) for d in devices]
    print(f"seria {seria}: {args.devices} urządzeń → {args.broker}:{args.port}, co {args.interval} s, "
          f"QoS {args.qos}, bufor {cfg.capacity}; dziennik {args.journal}", flush=True)
    for t in threads:
        t.start()
    if args.progress > 0:
        threading.Thread(target=progress, args=(devices, journal, stop, args.progress), daemon=True).start()
    try:
        if args.duration > 0:
            stop.wait(args.duration)
        else:
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        print("\nkończę: opróżnianie buforów…", flush=True)
    stop.set()
    for t in threads:
        t.join(cfg.drain + 5)
    journal.close()
    print(f"koniec serii {seria}: potwierdzone {journal.acked}, odrzucone {journal.dropped}, "
          f"połączeń {sum(d.connects for d in devices)}, zerwań {sum(d.disconnects for d in devices)}")
    print(f"weryfikacja: python3 tools/ot_probe.py --password-file PLIK {args.journal}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
