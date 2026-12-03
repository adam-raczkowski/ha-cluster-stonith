#!/usr/bin/env python3
"""Usługi i SLA klastra w Zabbix 7.4 (uruchamiać na serwerze, root, po provision.py).

Drzewo usług wybiera problemy po tagach (tagi wyzwalaczy szablonu i tagi hostów):

    Klaster STONITH                — niedostępny, gdy któraś część ma problem „wysoki” lub gorszy
      ├─ Usługa: VIP i usługa OT    service=usluga | ot   (ping VIP, porty MQTT 1883 i PostgreSQL 5432)
      ├─ Dane: replikacja DRBD      component=drbd
      ├─ Zarządzanie: Pacemaker     component=pacemaker
      ├─ Kworum: Corosync i QDevice component=corosync | qdevice
      ├─ Ogradzanie: STONITH        component=stonith | stonith-device
      └─ Sieć: RSTP i LAN           component=rstp | network

Część jest „niedostępna” przy dowolnym problemie ze swoimi tagami, cały klaster dopiero przy
problemie wysokim lub katastrofie (ostrzeżenia, np. ruch przez sąsiada, nie psują dostępności).
SLA „Klaster STONITH” liczy dostępność dzienną z celem 99,9%. Skrypt aktualizuje istniejące
usługi zamiast tworzyć je od nowa, bo historia SLA jest związana z identyfikatorem usługi.
"""
import sys
import time

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

ROOT = "Klaster STONITH"
SLA = "Klaster STONITH"
SLA_TAG = {"tag": "sla", "value": "klaster"}
CHILDREN = [  # nazwa, opis, tagi problemów (ta sama nazwa tagu = „lub”)
    ("Usługa: VIP i usługa OT", "Ping adresu VIP 192.168.0.50 oraz porty usługi OT na VIP: broker MQTT (1883) "
     "i PostgreSQL historiana (5432). Brak pomiarów od urządzeń nie jest awarią klastra i nie wchodzi do SLA.",
     [("service", "usluga"), ("service", "ot")]),
    ("Dane: replikacja DRBD", "Stan zasobu r0: połączenie, dyski UpToDate, split-brain.", [("component", "drbd")]),
    ("Zarządzanie: Pacemaker", "Pacemaker działa, brak nieudanych akcji, oba węzły online, widok spójny.",
     [("component", "pacemaker")]),
    ("Kworum: Corosync i QDevice", "Kworum, łącza Corosync (LAN i kabel 2,5G), połączenie z QNetd.",
     [("component", "corosync"), ("component", "qdevice")]),
    ("Ogradzanie: STONITH", "STONITH włączony, urządzenie ESP32 odpowiada, przekaźniki w spoczynku.",
     [("component", "stonith"), ("component", "stonith-device")]),
    ("Sieć: RSTP i LAN", "Uplinki węzłów, router, przełącznik.", [("component", "rstp"), ("component", "network")]),
]
HIGH, DISASTER = 4, 5
RENAMED = {"Usługa: VIP i usługa OT": "Usługa: adres VIP"}  # nowa nazwa -> dawna (ten sam identyfikator, historia SLA)


def ensure_service(name, params):
    found = call("service.get", {"filter": {"name": [name, RENAMED.get(name, name)]}, "output": ["serviceid"]})
    if found:
        call("service.update", {"serviceid": found[0]["serviceid"], "name": name, **params})
        return found[0]["serviceid"]
    return call("service.create", {"name": name, **params})["serviceids"][0]


def main():
    children = []
    for order, (name, description, tags) in enumerate(CHILDREN):
        children.append(ensure_service(name, {
            "algorithm": 2, "sortorder": order, "description": description, "tags": [SLA_TAG],
            "problem_tags": [{"tag": t, "operator": 0, "value": v} for t, v in tags]}))
    root = ensure_service(ROOT, {
        "algorithm": 0, "sortorder": 0, "tags": [SLA_TAG],
        "description": "Klaster HA z fencingiem przez ESP32. Niedostępny przy problemie wysokim lub katastrofie.",
        "children": [{"serviceid": s} for s in children],
        "status_rules": [{"type": 0, "limit_value": 1, "limit_status": level, "new_status": level}
                         for level in (HIGH, DISASTER)]})
    params = {"period": 0, "slo": "99.9", "timezone": "Europe/Warsaw", "status": 1,
              "description": "Dostępność dzienna klastra (bez problemów wysokich i katastrof) oraz jego części.",
              "service_tags": [{"tag": SLA_TAG["tag"], "operator": 0, "value": SLA_TAG["value"]}]}
    found = call("sla.get", {"filter": {"name": SLA}, "output": ["slaid"]})
    if found:
        call("sla.update", {"slaid": found[0]["slaid"], **params})
        slaid = found[0]["slaid"]
    else:
        today = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")))
        slaid = call("sla.create", {"name": SLA, "effective_date": today, **params})["slaids"][0]
    print(f"  usługi: {ROOT} ({root}) + {len(children)} części; SLA „{SLA}”: {slaid}")


if __name__ == "__main__":
    main()
