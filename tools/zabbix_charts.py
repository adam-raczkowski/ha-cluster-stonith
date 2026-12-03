#!/usr/bin/env python3
"""Wykresy PNG z historii Zabbixa dla zadanego zakresu czasu (chart.php serwera, bez przeglądarki).

Loguje się do interfejsu WWW kontem tylko do odczytu „podglad” (cluster/zabbix/viewer.py),
znajduje pozycje po hoście i kluczu przez API i zapisuje wykresy Zabbixa (chart.php,
wykres ad hoc z wielu pozycji) jako PNG. Do ilustracji przebiegów testów w pracy.

    python3 tools/zabbix_charts.py --password-file plik --from "2026-10-19 21:27" \\
        --to "2026-10-19 23:30" --out docs/zrzuty-zabbix/kampania-ot [--prefix ""] [--width 1100]

Czas jak w interfejsie Zabbixa (strefa użytkownika, tu Europe/Warsaw).
"""
import argparse
import http.cookiejar
import pathlib
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from zabbix_export import Api  # noqa: E402

# nazwa pliku -> pozycje (host, klucz) na jednym wykresie
CHARTS = {
    "cpu-iowait-node1": [("node1", "system.cpu.util"), ("node1", "system.cpu.util[,iowait]")],
    "cpu-iowait-node2": [("node2", "system.cpu.util"), ("node2", "system.cpu.util[,iowait]")],
    "cpu-oba-wezly": [("node1", "system.cpu.util"), ("node2", "system.cpu.util"),
                      ("node1", "system.cpu.util[,iowait]"), ("node2", "system.cpu.util[,iowait]")],
    "replikacja-drbd": [("node1", "cluster.metric[drbd.ns]"), ("node2", "cluster.metric[drbd.ns]")],
    "kabel-2-5gbe": [("node1", 'net.if.out["enp1s0"]'), ("node2", 'net.if.out["enp1s0"]')],
    "opoznienie-zapisu-ot": [("vip", "ot.tempo.max_opoznienie"), ("vip", "ot.tempo.srednie_opoznienie")],
}


def itemids(api, items):
    hosts = {h["host"]: h["hostid"] for h in api.call("host.get", {"output": ["hostid", "host"]})}
    ids = []
    for host, key in items:
        found = api.call("item.get", {"hostids": hosts[host], "filter": {"key_": key}, "output": ["itemid"]})
        if not found:
            raise SystemExit(f"brak pozycji {host}: {key}")
        ids.append(found[0]["itemid"])
    return ids


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://192.168.0.30:8080")
    ap.add_argument("--user", default="podglad")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--from", dest="time_from", required=True)
    ap.add_argument("--to", dest="time_to", required=True)
    ap.add_argument("--out", default="wykresy")
    ap.add_argument("--prefix", default="", help="przedrostek nazw plików")
    ap.add_argument("--width", type=int, default=1100)
    ap.add_argument("--height", type=int, default=260)
    ap.add_argument("--only", nargs="*", help="tylko wybrane wykresy z CHARTS")
    args = ap.parse_args()
    password = pathlib.Path(args.password_file).read_text().strip()
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    api = Api(args.url)
    api.auth = api.call("user.login", {"username": args.user, "password": password})
    try:
        charts = {name: itemids(api, items) for name, items in CHARTS.items()
                  if not args.only or name in args.only}
    finally:
        api.call("user.logout", [])

    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    login = urllib.parse.urlencode({"name": args.user, "password": password, "enter": "Sign in"}).encode()
    page = web.open(f"{args.url}/index.php", login, timeout=30).read().decode(errors="replace")
    if 'id="password"' in page:
        raise SystemExit("logowanie do interfejsu WWW nieudane")
    try:
        for name, ids in charts.items():
            query = [("from", args.time_from), ("to", args.time_to), ("type", 0), ("batch", 1),
                     ("profileIdx", "web.item.graph.filter"), ("width", args.width), ("height", args.height)]
            query += [("itemids[]", i) for i in ids]
            reply = web.open(f"{args.url}/chart.php?{urllib.parse.urlencode(query)}", timeout=60)
            data = reply.read()
            if not data.startswith(b"\x89PNG"):
                raise SystemExit(f"{name}: odpowiedź nie jest obrazem PNG ({reply.headers.get_content_type()})")
            path = out / f"{args.prefix}{name}.png"
            path.write_bytes(data)
            print(path)
    finally:
        web.open(f"{args.url}/index.php?reconnect=1", timeout=30).read()


if __name__ == "__main__":
    main()
