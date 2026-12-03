#!/usr/bin/env python3
"""Powiadomienia e-mail z Zabbixa przez Gmail (uruchamiać na serwerze, root).

Wbudowany typ medium „Gmail” wysyła przez smtp.gmail.com:587 (STARTTLS), logując się
hasłem aplikacji Google. Hasło leży w /root/gmail-app-password (0600) i w bazie Zabbixa;
skrypt nigdy go nie wypisuje. Bez pliku z hasłem medium zostaje wyłączone.

    notifications.py              konfiguracja: medium, adres użytkownika Admin, akcja
    notifications.py --password   najpierw pyta o hasło aplikacji (niewidoczne), potem konfiguruje
    notifications.py --test       wywołuje problem testowy, czeka na wysłanie i rozwiązuje go

Druga akcja przypomina co godzinę o niepotwierdzonych problemach wysokich i katastrofach.
Na czas prac i testów powiadomienia wstrzymuje okno serwisowe (maintenance.py).
"""
import getpass
import json
import os
import socket
import struct
import sys
import time

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

ADDRESS = "admin@example.com"
PASSWORD_FILE = "/root/gmail-app-password"
GROUP = "Lab STONITH"
ACTION = "Lab STONITH: powiadomienia e-mail"
REMINDER = "Lab STONITH: przypomnienia (wysoki i katastrofa)"
HIGH = 4
FRONTEND = "http://192.168.0.30:8080"
# ostrzeżenie, średni, wysoki, katastrofa; informacje (np. każdy impuls z panelu) pomijane
SEVERITIES = 4 | 8 | 16 | 32
TEST_HOST, TEST_KEY = "failover-probe", "notify.test"
TEST_TRIGGER = "Test powiadomień e-mail"

LINK = "\n\n" + FRONTEND + "/tr_events.php?triggerid={TRIGGER.ID}&eventid={EVENT.ID}\n"
TEMPLATES = [
    {"eventsource": 0, "recovery": 0, "subject": "[Lab STONITH] {EVENT.SEVERITY}: {EVENT.NAME}",
     "message": "Problem: {EVENT.NAME}\nHost: {HOST.NAME}\nWażność: {EVENT.SEVERITY}\n"
                "Początek: {EVENT.DATE} {EVENT.TIME}\nDane operacyjne: {EVENT.OPDATA}\n\n"
                "Co zrobić:\n{TRIGGER.DESCRIPTION}" + LINK},
    {"eventsource": 0, "recovery": 1, "subject": "[Lab STONITH] Rozwiązano: {EVENT.NAME}",
     "message": "Rozwiązano: {EVENT.NAME}\nHost: {HOST.NAME}\nWażność: {EVENT.SEVERITY}\n"
                "Początek: {EVENT.DATE} {EVENT.TIME}\n"
                "Koniec: {EVENT.RECOVERY.DATE} {EVENT.RECOVERY.TIME}\nCzas trwania: {EVENT.DURATION}" + LINK},
    {"eventsource": 0, "recovery": 2, "subject": "[Lab STONITH] Aktualizacja: {EVENT.NAME}",
     "message": "{USER.FULLNAME} {EVENT.UPDATE.ACTION} problem: {EVENT.NAME}\n{EVENT.UPDATE.MESSAGE}\n\n"
                "Stan: {EVENT.STATUS}, trwa {EVENT.AGE}" + LINK},
]


def save_password():
    password = getpass.getpass("Hasło aplikacji Gmail (niewidoczne, Enter na końcu): ").replace(" ", "")
    if len(password) != 16:
        sys.exit("hasło aplikacji Google ma 16 znaków — nic nie zapisano")
    fd = os.open(PASSWORD_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(password)
    print("hasło zapisane")


def mediatype():
    mid = call("mediatype.get", {"filter": {"name": "Gmail"}, "output": ["mediatypeid"]})[0]["mediatypeid"]
    params = {"mediatypeid": mid, "smtp_email": ADDRESS, "smtp_helo": "zabbix-lab", "username": ADDRESS,
              "smtp_verify_peer": 1, "smtp_verify_host": 1, "message_format": 0,
              "message_templates": TEMPLATES, "status": 1}
    if os.path.exists(PASSWORD_FILE):
        params["passwd"] = open(PASSWORD_FILE).read().strip()
        params["status"] = 0
    call("mediatype.update", params)
    return mid, params["status"] == 0


def user_media(mid):
    user = call("user.get", {"filter": {"username": "Admin"}, "output": ["userid"], "selectMedias": "extend"})[0]
    medias = [{k: m[k] for k in ("mediatypeid", "sendto", "active", "severity", "period")}
              for m in user["medias"] if m["mediatypeid"] != mid]
    medias.append({"mediatypeid": mid, "sendto": [ADDRESS], "active": 0, "severity": SEVERITIES,
                   "period": "1-7,00:00-24:00"})
    call("user.update", {"userid": user["userid"], "medias": medias})
    return user["userid"]


def action(mid, userid):
    groupid = call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
    params = {
        "name": ACTION, "status": 0, "esc_period": "1h",
        "filter": {"evaltype": 0, "conditions": [{"conditiontype": 0, "operator": 0, "value": groupid}]},
        "operations": [{"operationtype": 0, "esc_step_from": 1, "esc_step_to": 1,
                        "opmessage": {"default_msg": 1, "mediatypeid": mid},
                        "opmessage_usr": [{"userid": userid}]}],
        # rozwiązanie i potwierdzenie problemu: do wszystkich, którzy dostali powiadomienie
        "recovery_operations": [{"operationtype": 11, "opmessage": {"default_msg": 1}}],
        "update_operations": [{"operationtype": 12, "opmessage": {"default_msg": 1}}],
    }
    found = call("action.get", {"filter": {"name": ACTION}, "output": ["actionid"]})
    if found:
        call("action.update", {"actionid": found[0]["actionid"], **params})
        return found[0]["actionid"]
    return call("action.create", {"eventsource": 0, **params})["actionids"][0]


def reminders(mid, userid):
    """Co godzinę przypomnienie o niepotwierdzonym problemie wysokim lub katastrofie.

    Pierwszą wiadomość wysyła akcja główna; ta zaczyna od drugiego kroku eskalacji i kończy,
    gdy problem zostanie potwierdzony w interfejsie albo rozwiązany.
    """
    groupid = call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
    params = {
        "name": REMINDER, "status": 0, "esc_period": "1h",
        "filter": {"evaltype": 1, "conditions": [
            {"conditiontype": 0, "operator": 0, "value": groupid},
            {"conditiontype": 4, "operator": 5, "value": str(HIGH)}]},  # ważność >= wysoki
        "operations": [{"operationtype": 0, "esc_step_from": 2, "esc_step_to": 0,
                        "opconditions": [{"conditiontype": 14, "operator": 0, "value": "0"}],  # niepotwierdzony
                        "opmessage": {"default_msg": 0, "mediatypeid": mid,
                                      "subject": "[Lab STONITH] Przypomnienie, trwa {EVENT.AGE}: {EVENT.NAME}",
                                      "message": "Problem trwa od {EVENT.DATE} {EVENT.TIME} ({EVENT.AGE}) i nie "
                                                 "został potwierdzony.\nHost: {HOST.NAME}\n\nCo zrobić:\n"
                                                 "{TRIGGER.DESCRIPTION}" + LINK},
                        "opmessage_usr": [{"userid": userid}]}],
    }
    found = call("action.get", {"filter": {"name": REMINDER}, "output": ["actionid"]})
    if found:
        call("action.update", {"actionid": found[0]["actionid"], **params})
        return found[0]["actionid"]
    return call("action.create", {"eventsource": 0, **params})["actionids"][0]


def test_objects():
    """Pozycja trapper i wyzwalacz tylko do testu powiadomień (1 = problem, 0 = koniec)."""
    hostid = call("host.get", {"filter": {"host": TEST_HOST}, "output": ["hostid"]})[0]["hostid"]
    if not call("item.get", {"hostids": hostid, "filter": {"key_": TEST_KEY}, "output": ["itemid"]}):
        call("item.create", {"hostid": hostid, "key_": TEST_KEY, "name": "Test powiadomień: stan",
                             "type": 2, "value_type": 3, "trapper_hosts": "127.0.0.1",
                             "tags": [{"tag": "component", "value": "monitoring"}]})
    params = {"priority": 2, "expression": f"last(/{TEST_HOST}/{TEST_KEY})=1",
              "tags": [{"tag": "component", "value": "monitoring"}],
              "comments": "Problem testowy z notifications.py --test; skrypt sam go rozwiązuje. Nie wymaga działań."}
    found = call("trigger.get", {"hostids": hostid, "filter": {"description": TEST_TRIGGER}, "output": ["triggerid"]})
    if found:
        call("trigger.update", {"triggerid": found[0]["triggerid"], **params})
    else:
        call("trigger.create", {"description": TEST_TRIGGER, **params})


def send(value):
    payload = json.dumps({"request": "sender data", "data": [
        {"host": TEST_HOST, "key": TEST_KEY, "value": str(value)}]}).encode()
    with socket.create_connection(("127.0.0.1", 10051), timeout=5) as sock:
        sock.sendall(b"ZBXD\x01" + struct.pack("<Q", len(payload)) + payload)
        return json.loads(sock.recv(4096)[13:].decode(errors="replace")).get("info", "")


def wait_alerts(actionid, since, count, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        alerts = call("alert.get", {"actionids": actionid, "time_from": since, "sortfield": "clock",
                                    "output": ["status", "error", "subject", "retries"]})
        if len(alerts) >= count and all(a["status"] in ("1", "2") for a in alerts[:count]):
            return alerts
        time.sleep(3)
    return call("alert.get", {"actionids": actionid, "time_from": since, "sortfield": "clock",
                              "output": ["status", "error", "subject", "retries"]})


def run_test(actionid):
    since = int(time.time()) - 1
    for value, label, count in ((1, "problem", 1), (0, "rozwiązanie", 2)):
        for _ in range(12):  # nowa pozycja trafia do pamięci serwera w ciągu kilkunastu sekund
            info = send(value)
            if "processed: 1" in info:
                break
            time.sleep(5)
        print(f"  wysłano {label}: {info}")
        for alert in wait_alerts(actionid, since, count)[count - 1:count]:
            state = {"0": "niewysłany", "1": "WYSŁANY", "2": "BŁĄD", "3": "w kolejce"}[alert["status"]]
            print(f"  e-mail „{alert['subject']}”: {state} {alert['error']}")


def main():
    if "--password" in sys.argv:
        save_password()
    mid, enabled = mediatype()
    userid = user_media(mid)
    actionid = action(mid, userid)
    reminders(mid, userid)
    test_objects()
    print(f"  medium Gmail: {'włączone' if enabled else 'WYŁĄCZONE — brak ' + PASSWORD_FILE}")
    print(f"  adres: {ADDRESS}, ważność od „ostrzeżenie” wzwyż; akcja „{ACTION}”: {actionid}")
    if "--test" in sys.argv:
        if not enabled:
            sys.exit("test pominięty: medium wyłączone")
        run_test(actionid)


if __name__ == "__main__":
    main()
