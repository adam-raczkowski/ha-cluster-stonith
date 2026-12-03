#!/usr/bin/env python3
"""Szybki przegląd monitoringu labu STONITH przez API Zabbix (uruchamiać na serwerze, root).

Pokazuje ostatnie wartości kluczowych pozycji, aktywne problemy i pozycje nieobsługiwane.
"""
import sys

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

KEYS = ["cluster.metric[drbd.ok]", "cluster.metric[quorum.quorate]", "cluster.metric[pcmk.vip_node]",
        "cluster.metric[rstp.backup_active]", "cluster.metric[pcmk.pingd]", "cluster.metric[corosync.link0]",
        "cluster.metric[corosync.link1]", "cluster.metric[drbd.ns]", "cluster.metric[stonith.last]",
        "agent.ping", "icmpping", "net.tcp.service[tcp,,5403]", "esp32.link", "esp32.uptime", "esp32.seq[2]"]
SEVERITY = ["nieklasyfikowany", "informacja", "ostrzeżenie", "średni", "wysoki", "katastrofa"]
group = call("hostgroup.get", {"filter": {"name": "Lab STONITH"}, "output": ["groupid"]})[0]["groupid"]
for item in call("item.get", {"groupids": group, "filter": {"key_": KEYS}, "sortfield": "key_",
                              "output": ["key_", "lastvalue", "lastclock", "state", "error"],
                              "selectHosts": ["host"]}):
    if item["state"] == "1":
        value = "NIEOBSŁUGIWANA: " + item["error"][:60]
    else:
        value = "brak danych" if item["lastclock"] == "0" else item["lastvalue"]
    print(f"  {item['hosts'][0]['host']:8} {item['key_']:36} {value}")
problems = call("problem.get", {"groupids": group, "output": ["name", "severity"]})
print(f"problemy: {len(problems)}")
for p in problems:
    print(f"   [{SEVERITY[int(p['severity'])]}] {p['name']}")
unsupported = call("item.get", {"groupids": group, "filter": {"state": 1, "status": 0},
                                "output": ["key_", "error"], "selectHosts": ["host"]})
print(f"nieobsługiwane pozycje: {len(unsupported)}")
for u in unsupported[:10]:
    print(f"   {u['hosts'][0]['host']} {u['key_']}: {u['error'][:80]}")
no_runbook = [t for t in call("trigger.get", {"groupids": group, "output": ["description", "comments"],
                                            "selectHosts": ["host"], "filter": {"status": 0}})
              if not t["comments"].strip()]
print(f"wyzwalacze bez instrukcji postępowania: {len(no_runbook)}")
for t in no_runbook[:15]:
    print(f"   {t['hosts'][0]['host']}: {t['description']}")
