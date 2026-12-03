#!/usr/bin/env python3
"""Raport z okna czasowego na podstawie danych Zabbixa (Markdown) — do testów stabilności
i przełączania.

Loguje się kontem tylko do odczytu „podglad”. Zestawia: problemy, które wystąpiły w oknie
(z czasem trwania), statystyki wybranych pozycji (opóźnienia i straty ICMP, łącza, replikacja),
zmiany położenia usługi i DC widziane przez widok zbiorczy oraz przerwy zmierzone przez
tools/failover_probe.py.

    python3 tools/zabbix_report.py --password-file plik --from "2026-10-04 00:03" [--to "2026-10-04 08:00"]
"""
import argparse
import datetime
import pathlib
import statistics

from zabbix_export import Api

GROUP = "Lab STONITH"
SEVERITY = ["nieklasyfikowany", "informacja", "ostrzeżenie", "średni", "wysoki", "katastrofa"]
STATS = [  # host, klucz, opis, jednostka
    ("vip", "icmppingsec", "VIP: czas odpowiedzi", "ms"),
    ("vip", "icmppingloss", "VIP: utrata pakietów", "%"),
    ("node1", "icmppingsec", "node1: czas odpowiedzi", "ms"),
    ("node2", "icmppingsec", "node2: czas odpowiedzi", "ms"),
    ("esp32", "icmppingsec", "ESP32: czas odpowiedzi", "ms"),
    ("qdevice", "icmppingsec", "QDevice: czas odpowiedzi", "ms"),
    ("klaster", "klaster.links", "łącza Corosync (z 2)", ""),
    ("klaster", "klaster.quorum", "kworum (1 = jest)", ""),
    ("klaster", "klaster.drbd_ok", "replikacja spójna (1 = tak)", ""),
    ("klaster", "klaster.reporting", "węzły raportujące (z 2)", ""),
    ("node1", "system.cpu.util", "node1: CPU", "%"),
    ("node2", "system.cpu.util", "node2: CPU", "%"),
]
CHANGES = [("klaster", "klaster.vip", "VIP"), ("klaster", "klaster.promoted", "DRBD Promoted"),
           ("klaster", "klaster.dc", "DC")]
WHERE = {"0": "brak", "1": "node1", "2": "node2", "3": "rozbieżność"}


def ts(text):
    if text == "now":
        return int(datetime.datetime.now().timestamp())
    return int(datetime.datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp())


def fmt(t):
    return datetime.datetime.fromtimestamp(int(t)).strftime("%Y-%m-%d %H:%M:%S")


def duration(seconds):
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h} h {m:02d} min" if h else (f"{m} min {s:02d} s" if m else f"{s} s")


def item(api, host, key):
    found = api.call("item.get", {"host": host, "filter": {"key_": key}, "output": ["itemid", "value_type"]})
    return found[0] if found else None


def history(api, it, t0, t1):
    return api.call("history.get", {"itemids": it["itemid"], "history": int(it["value_type"]), "time_from": t0,
                                    "time_till": t1, "sortfield": "clock", "sortorder": "ASC",
                                    "output": ["clock", "value"]})


def report(api, t0, t1):
    out = [f"# Raport z okna {fmt(t0)} – {fmt(t1)} ({duration(t1 - t0)})", ""]
    group = api.call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]

    events = api.call("event.get", {"groupids": group, "source": 0, "object": 0, "value": 1, "time_from": t0,
                                    "time_till": t1, "output": ["eventid", "clock", "name", "severity", "r_eventid"],
                                    "selectHosts": ["host"], "sortfield": ["clock"], "sortorder": "ASC"})
    recovery = {}
    if any(e["r_eventid"] != "0" for e in events):
        for r in api.call("event.get", {"eventids": [e["r_eventid"] for e in events if e["r_eventid"] != "0"],
                                        "output": ["eventid", "clock"]}):
            recovery[r["eventid"]] = int(r["clock"])
    out += ["## Problemy", ""]
    if events:
        out += ["| Początek | Czas trwania | Ważność | Host | Problem |", "|---|---|---|---|---|"]
        for e in events:
            end = recovery.get(e["r_eventid"])
            lasted = duration(end - int(e["clock"])) if end else "trwa"
            hosts = ", ".join(h["host"] for h in e["hosts"])
            out.append(f"| {fmt(e['clock'])} | {lasted} | {SEVERITY[int(e['severity'])]} | {hosts} | {e['name']} |")
    else:
        out.append("Brak problemów w oknie.")
    out.append("")

    out += ["## Statystyki", "", "| Pozycja | Próbek | Min | Średnia | Maks |", "|---|---|---|---|---|"]
    for host, key, label, unit in STATS:
        it = item(api, host, key)
        values = [float(v["value"]) for v in history(api, it, t0, t1)] if it else []
        if not values:
            out.append(f"| {label} | 0 | – | – | – |")
            continue
        scale = 1000 if unit == "ms" else 1
        lo, avg, hi = (scale * x for x in (min(values), statistics.fmean(values), max(values)))
        out.append(f"| {label} | {len(values)} | {lo:.2f} {unit} | {avg:.2f} {unit} | {hi:.2f} {unit} |")
    out.append("")

    out += ["## Zmiany położenia usługi i DC", ""]
    changes = []
    for host, key, label in CHANGES:
        it = item(api, host, key)
        previous = None
        for v in history(api, it, t0, t1) if it else []:
            if previous is not None and v["value"] != previous:
                before, after = WHERE.get(previous, previous), WHERE.get(v["value"], v["value"])
                changes.append((int(v["clock"]), f"{label}: {before} → {after}"))
            previous = v["value"]
        if previous is not None and not any(c[1].startswith(label + ":") for c in changes):
            out.append(f"- {label}: cały czas {WHERE.get(previous, previous)}")
    out += [f"- {fmt(t)} {text}" for t, text in sorted(changes)] or []
    out.append("")

    out += ["## Przerwy zmierzone przez failover_probe.py", ""]
    it = item(api, "failover-probe", "failover.event")
    gaps = history(api, it, t0, t1) if it else []
    out += [f"- {fmt(g['clock'])} {g['value']}" for g in gaps] or ["Brak przerw dłuższych niż próg sondy."]
    out.append("")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://192.168.0.30:8080")
    ap.add_argument("--user", default="podglad")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--from", dest="start", required=True, help="RRRR-MM-DD GG:MM")
    ap.add_argument("--to", dest="end", default="now", help="RRRR-MM-DD GG:MM albo now")
    args = ap.parse_args()
    api = Api(args.url)
    api.auth = api.call("user.login", {"username": args.user,
                                       "password": pathlib.Path(args.password_file).read_text().strip()})
    try:
        print(report(api, ts(args.start), ts(args.end)))
    finally:
        api.call("user.logout", [])


if __name__ == "__main__":
    main()
