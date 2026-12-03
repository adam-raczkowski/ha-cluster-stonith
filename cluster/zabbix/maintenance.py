#!/usr/bin/env python3
"""Okno serwisowe dla hostów labu (uruchamiać na serwerze Zabbix, root).

Na czas testów i prac: Zabbix dalej zbiera dane i rejestruje problemy, ale nie wysyła
powiadomień (akcja wstrzymuje je dla problemów w oknie serwisowym). Problemy, które trwają
po końcu okna, wysyłają powiadomienie normalnie.

    maintenance.py --minutes 60 [--reason "test T4"]   okno od teraz na N minut
    maintenance.py --end                               zakończ okno teraz
    maintenance.py                                     pokaż stan
"""
import argparse
import sys
import time

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

GROUP = "Lab STONITH"
NAME = "Lab STONITH: prace i testy"


def current():
    return call("maintenance.get", {"filter": {"name": NAME}, "output": ["maintenanceid", "active_since",
                                                                      "active_till", "description"]})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=int)
    ap.add_argument("--reason", default="prace lub testy klastra")
    ap.add_argument("--end", action="store_true")
    args = ap.parse_args()
    found = current()
    now = int(time.time())
    if args.end:
        if found:
            call("maintenance.delete", [found[0]["maintenanceid"]])
        print("okno serwisowe zakończone")
        return
    if args.minutes:
        groupid = call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
        start = now - now % 60  # Zabbix liczy okna od pełnej minuty
        minutes = max(args.minutes, 5)  # najkrótsze okno w Zabbixie to 5 minut
        params = {"active_since": start, "active_till": start + 60 * (minutes + 1),
                  "description": args.reason, "maintenance_type": 0,  # 0 = ze zbieraniem danych
                  "groups": [{"groupid": groupid}],
                  "timeperiods": [{"timeperiod_type": 0, "start_date": start, "period": 60 * (minutes + 1)}]}
        if found:
            call("maintenance.update", {"maintenanceid": found[0]["maintenanceid"], **params})
        else:
            call("maintenance.create", {"name": NAME, **params})
        found = current()
    if not found or int(found[0]["active_till"]) < now:
        print("brak aktywnego okna serwisowego")
        return
    till = time.strftime("%H:%M", time.localtime(int(found[0]["active_till"])))
    print(f"okno serwisowe do {till}: {found[0]['description']} (powiadomienia wstrzymane, dane zbierane)")


if __name__ == "__main__":
    main()
