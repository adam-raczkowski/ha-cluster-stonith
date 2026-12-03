#!/usr/bin/env python3
"""Eksport konfiguracji Zabbixa labu do plików YAML w repozytorium (cluster/zabbix/export/).

Loguje się przez API kontem tylko do odczytu „podglad” (cluster/zabbix/viewer.py), więc nie
potrzebuje tokenu administratora. Eksportuje szablon „STONITH cluster node”, hosty grupy
„Lab STONITH” (z widokiem zbiorczym „klaster”) i mapę sieci. Wartości ukrytych makr
(np. token ESP32) Zabbix pomija w eksporcie.

    python3 tools/zabbix_export.py --password-file plik [--out cluster/zabbix/export]
"""
import argparse
import json
import pathlib
import urllib.request

GROUP = "Lab STONITH"
TEMPLATE = "STONITH cluster node"
MAP = "Lab STONITH — sieć"


class Api:
    def __init__(self, url):
        self.url = url.rstrip("/") + "/api_jsonrpc.php"
        self.auth = None

    def call(self, method, params):
        body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
        headers = {"Content-Type": "application/json-rpc"}
        if self.auth:
            headers["Authorization"] = f"Bearer {self.auth}"
        with urllib.request.urlopen(urllib.request.Request(self.url, body, headers), timeout=30) as reply:
            data = json.load(reply)
        if "error" in data:
            raise SystemExit(f"{method}: {data['error'].get('data') or data['error']['message']}")
        return data["result"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://192.168.0.30:8080")
    ap.add_argument("--user", default="podglad")
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--out", default=str(pathlib.Path(__file__).resolve().parents[1] / "cluster/zabbix/export"))
    args = ap.parse_args()
    api = Api(args.url)
    api.auth = api.call("user.login", {"username": args.user,
                                       "password": pathlib.Path(args.password_file).read_text().strip()})
    try:
        group = api.call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
        exports = {
            "szablon-stonith-cluster-node.yaml": {"templates": [t["templateid"] for t in api.call(
                "template.get", {"filter": {"host": TEMPLATE}, "output": ["templateid"]})]},
            "hosty-lab-stonith.yaml": {"hosts": [h["hostid"] for h in api.call(
                "host.get", {"groupids": group, "output": ["hostid"]})]},
            "mapa-sieci.yaml": {"maps": [m["sysmapid"] for m in api.call(
                "map.get", {"filter": {"name": MAP}, "output": ["sysmapid"]})]},
        }
        out = pathlib.Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for name, options in exports.items():
            text = api.call("configuration.export", {"format": "yaml", "prettyprint": True, "options": options})
            (out / name).write_text(text)
            print(f"{out / name}: {len(text.splitlines())} wierszy")
    finally:
        api.call("user.logout", [])


if __name__ == "__main__":
    main()
