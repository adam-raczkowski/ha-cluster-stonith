#!/usr/bin/env python3
"""Kolektor historiana usługi OT: odbiera pomiary z brokera MQTT i zapisuje je w PostgreSQL.

Działa na węźle aktywnym jako zasób Pacemakera (ot_collector) po Mosquitto i PostgreSQL.
Subskrybuje temat OT_TOPIC (domyślnie zaklad/+/pomiar) z QoS 1 i sesją trwałą, więc broker
kolejkuje wiadomości, gdy kolektor jest odłączony (np. w trakcie przełączania). Wiadomości
trafiają do bazy partiami (do OT_BATCH sztuk lub co OT_BATCH_MS ms) w jednej transakcji;
potwierdzenie do brokera (PUBACK, manual ack) idzie dopiero po COMMIT — z synchronous_commit
i DRBD w protokole C oznacza to zapis na dyskach obu węzłów. Gdy baza nie odpowiada, partia
jest ponawiana, a niepotwierdzone wiadomości broker dostarczy ponownie po restarcie kolektora.

Gotowość (systemd Type=notify): READY=1 dopiero po potwierdzeniu subskrypcji przez broker
(SUBACK), więc Pacemaker uruchamia adres VIP — a z nim dostęp urządzeń — gdy kolektor już
odbiera. Przy zatrzymaniu kolektor najpierw zapisuje i potwierdza wszystko, co odebrał
(do 5 s), dopiero potem się rozłącza: nic nie zostaje w kolejce brokera (A3-1, 18.10.2026:
kolejka brokera nie przetrwała przeniesienia).

Każda odebrana wiadomość to osobny wiersz tabeli pomiary (powtórzenia są liczone, nie
odrzucane — mierzy je tools/ot_probe.py). Konfiguracja: zmienne środowiskowe
(/etc/default/ot-collector). Zależności na węźle: python3-paho-mqtt, python3-psycopg2.
"""
import json
import logging
import os
import queue
import signal
import socket
import sys
import threading
import time

log = logging.getLogger("ot-collector")
COLUMNS = ("seria", "urzadzenie", "seq", "czas", "temperatura", "cisnienie", "przeplyw")


def config(env=os.environ):
    def number(name, default, cast):
        try:
            return cast(env.get(name, default))
        except ValueError:
            log.warning("%s: błędna wartość %r, używam %r", name, env.get(name), default)
            return cast(default)
    return {
        "broker": env.get("OT_BROKER", "127.0.0.1"),
        "port": number("OT_PORT", "1883", int),
        "topic": env.get("OT_TOPIC", "zaklad/+/pomiar"),
        "qos": min(max(number("OT_QOS", "1", int), 0), 1),
        "clean_session": env.get("OT_CLEAN_SESSION", "0") == "1",
        "batch": max(number("OT_BATCH", "500", int), 1),
        "batch_ms": max(number("OT_BATCH_MS", "100", int), 0),
        "db": env.get("OT_DB", "dbname=historian"),
        "client_id": env.get("OT_CLIENT_ID", "historian"),
    }


def notify(state, env=os.environ):
    """Komunikat sd_notify dla systemd (np. READY=1); bez NOTIFY_SOCKET (uruchomienie ręczne,
    testy) nic nie robi i zwraca False. Biblioteka standardowa zamiast python3-systemd."""
    path = env.get("NOTIFY_SOCKET")
    if not path:
        return False
    if path.startswith("@"):  # gniazdo w przestrzeni abstrakcyjnej
        path = "\0" + path[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(path)
            sock.sendall(state.encode())
    except OSError as error:
        log.warning("sd_notify %r nie powiódł się: %s", state, error)
        return False
    return True


def parse_message(payload):
    """Zamienia treść wiadomości na krotkę kolumn tabeli pomiary; None dla wiadomości błędnej."""
    try:
        data = json.loads(payload)
        seria, device, seq, at = data["seria"], data["urzadzenie"], data["seq"], data["czas"]
        if not (isinstance(seria, str) and isinstance(device, str)) or isinstance(seq, bool):
            return None
        seq, at = int(seq), float(at)
    except (ValueError, TypeError, KeyError, UnicodeDecodeError):
        return None

    def optional(key):
        value = data.get(key)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    return (seria, device, seq, at, optional("temperatura"), optional("cisnienie"), optional("przeplyw"))


class Batcher:
    """Zbiera wiadomości z wątku MQTT i zapisuje je partiami; potwierdza po udanym zapisie."""

    def __init__(self, store, ack, size, max_wait, clock=time.monotonic, sleep=time.sleep):
        self.store, self.ack, self.size, self.max_wait = store, ack, size, max_wait
        self.clock, self.sleep = clock, sleep
        self.queue = queue.Queue()
        self.stored = self.rejected = self.retries = 0

    def put(self, mid, qos, row):
        if row is None:
            self.rejected += 1
        self.queue.put((mid, qos, row))

    def collect(self, timeout=1.0):
        """Zwraca partię [(mid, qos, wiersz)]: pierwszą wiadomość czeka do timeout s, resztę
        dobiera do pełnej partii albo do upływu max_wait."""
        try:
            batch = [self.queue.get(timeout=timeout)]
        except queue.Empty:
            return []
        deadline = self.clock() + self.max_wait
        while len(batch) < self.size:
            remaining = deadline - self.clock()
            if remaining <= 0:
                break
            try:
                batch.append(self.queue.get(timeout=remaining))
            except queue.Empty:
                break
        return batch

    def flush(self, batch, retry_delay=1.0, deadline=None):
        """Zapisuje partię i potwierdza ją; przy błędzie bazy ponawia. Z deadline (zatrzymanie)
        poddaje się po jego upływie BEZ potwierdzania — broker dostarczy partię ponownie."""
        rows = [row for _, _, row in batch if row is not None]
        while rows:
            try:
                self.store(rows)
                break
            except Exception as error:  # noqa: BLE001 — błąd bazy: ponawiamy, nie potwierdzamy
                self.retries += 1
                if deadline is not None and self.clock() >= deadline:
                    log.error("zapis %d wierszy przy zatrzymaniu nie powiódł się (%s), bez potwierdzenia",
                              len(rows), error)
                    return 0
                log.error("zapis %d wierszy nie powiódł się (%s), ponowienie za %.0f s", len(rows), error, retry_delay)
                self.sleep(retry_delay)
        self.stored += len(rows)
        for mid, qos, _ in batch:
            if qos > 0:
                self.ack(mid, qos)
        return len(rows)

    def run_once(self, timeout=1.0, deadline=None):
        batch = self.collect(timeout)
        return self.flush(batch, deadline=deadline) if batch else 0

    def drain(self, limit=5.0):
        """Przy zatrzymaniu: zapisuje i potwierdza wszystko, co już odebrano (najwyżej limit s)."""
        deadline = self.clock() + limit
        total = 0
        while not self.queue.empty() and self.clock() < deadline:
            total += self.run_once(timeout=0.01, deadline=deadline)
        return total


class Database:
    """Połączenie z PostgreSQL otwierane leniwie i zamykane po błędzie (kolejna partia otworzy nowe)."""

    def __init__(self, dsn):
        self.dsn, self.conn = dsn, None

    def insert(self, rows):
        import psycopg2
        import psycopg2.extras
        if self.conn is None or self.conn.closed:
            self.conn = psycopg2.connect(self.dsn)
            self.conn.autocommit = False
        try:
            with self.conn.cursor() as cur:
                psycopg2.extras.execute_values(
                    cur, f"INSERT INTO pomiary ({', '.join(COLUMNS)}) VALUES %s", rows,
                    template="(%s, %s, %s, to_timestamp(%s), %s, %s, %s)", page_size=1000)
            self.conn.commit()
        except Exception:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
            self.conn = None
            raise

    def close(self):
        if self.conn is not None and not self.conn.closed:
            self.conn.close()


def make_client(mqtt, cfg, on_connect, on_message, on_disconnect):
    kwargs = {"client_id": cfg["client_id"], "clean_session": cfg["clean_session"]}
    if hasattr(mqtt, "CallbackAPIVersion"):  # paho-mqtt 2.x: zachowujemy sygnatury wywołań z 1.x
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1, **kwargs)
    else:
        client = mqtt.Client(**kwargs)
    client.on_connect, client.on_message, client.on_disconnect = on_connect, on_message, on_disconnect
    client.reconnect_delay_set(min_delay=1, max_delay=5)
    if hasattr(client, "manual_ack_set"):
        client.manual_ack_set(True)
    else:
        log.warning("paho-mqtt bez manual_ack_set: potwierdzenia przed zapisem do bazy")
    return client


def run(cfg):
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    import paho.mqtt.client as mqtt

    db = Database(cfg["db"])
    stop = threading.Event()
    client_ref = {}

    def ack(mid, qos):
        client = client_ref.get("client")
        if client is not None and hasattr(client, "ack"):
            client.ack(mid, qos)

    batcher = Batcher(db.insert, ack, cfg["batch"], cfg["batch_ms"] / 1000.0)

    def on_connect(client, userdata, flags, rc):
        if rc != 0:
            log.error("połączenie z brokerem odrzucone (kod %s)", rc)
            return
        present = flags.get("session present", 0) if isinstance(flags, dict) else getattr(flags, "session_present", 0)
        client.subscribe(cfg["topic"], qos=cfg["qos"])
        log.info("połączono z %s:%d, temat %s, QoS %d, sesja %s", cfg["broker"], cfg["port"], cfg["topic"],
                 cfg["qos"], "wznowiona" if present else "nowa")

    def on_message(client, userdata, msg):
        batcher.put(msg.mid, msg.qos, parse_message(msg.payload))

    ready = threading.Event()

    def on_subscribe(client, userdata, mid, granted_qos):
        if any(q == 128 for q in granted_qos):
            log.error("broker odrzucił subskrypcję %s", cfg["topic"])
            return
        if not ready.is_set():
            ready.set()
            notify("READY=1\nSTATUS=subskrypcja potwierdzona, zapis do bazy")
        log.info("subskrypcja potwierdzona (QoS %s)", ",".join(str(q) for q in granted_qos))

    def on_disconnect(client, userdata, rc):
        if rc != 0 and not stop.is_set():
            log.warning("utracono połączenie z brokerem (kod %s), ponawiam", rc)

    client = make_client(mqtt, cfg, on_connect, on_message, on_disconnect)
    client.on_subscribe = on_subscribe
    client_ref["client"] = client
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    client.connect_async(cfg["broker"], cfg["port"], keepalive=30)
    client.loop_start()
    log.info("start: partie do %d wiadomości lub %d ms, baza „%s”", cfg["batch"], cfg["batch_ms"], cfg["db"])

    last_report, last_stored = time.monotonic(), 0
    try:
        while not stop.is_set():
            batcher.run_once(timeout=1.0)
            now = time.monotonic()
            if now - last_report >= 60:
                rate = (batcher.stored - last_stored) * 60 / (now - last_report)
                log.info("zapisano %d wierszy (%.0f/min), odrzucone %d, ponowienia %d, w kolejce %d",
                         batcher.stored, rate, batcher.rejected, batcher.retries, batcher.queue.qsize())
                last_report, last_stored = now, batcher.stored
    finally:
        notify("STOPPING=1")
        drained = batcher.drain(limit=5.0)  # jeszcze połączony: potwierdzenia dotrą do brokera
        log.info("stop: przed rozłączeniem zapisano %d wierszy z kolejki, zostało %d",
                 drained, batcher.queue.qsize())
        client.disconnect()
        client.loop_stop()
        db.close()
        log.info("stop: zapisano łącznie %d wierszy, odrzucone %d", batcher.stored, batcher.rejected)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stdout)
    run(config())
    return 0


if __name__ == "__main__":
    sys.exit(main())
