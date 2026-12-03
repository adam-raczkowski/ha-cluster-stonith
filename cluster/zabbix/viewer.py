#!/usr/bin/env python3
"""Konto „podglad” w Zabbixie: tylko odczyt grupy Lab STONITH (uruchamiać na serwerze, root).

Służy do zrzutów ekranu dashboardów (tools/zabbix_screenshots.py), eksportu konfiguracji
(tools/zabbix_export.py) i do wyświetlania dashboardu na osobnym ekranie bez uprawnień
administratora. Hasło leży w /root/zabbix-viewer-password (0600); skrypt go nie wypisuje.
"""
import sys

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

GROUP = "Lab STONITH"
TEMPLATE_GROUP = "Templates/Lab STONITH"
USER_GROUP = "Lab STONITH — podgląd"
USERNAME = "podglad"
PASSWORD_FILE = "/root/zabbix-viewer-password"


def main():
    password = open(PASSWORD_FILE).read().strip()
    groupid = call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
    tgroupid = call("templategroup.get", {"filter": {"name": TEMPLATE_GROUP}, "output": ["groupid"]})[0]["groupid"]
    rights = {"hostgroup_rights": [{"id": groupid, "permission": 2}],  # 2 = odczyt
              "templategroup_rights": [{"id": tgroupid, "permission": 2}]}  # eksport szablonu
    found = call("usergroup.get", {"filter": {"name": USER_GROUP}, "output": ["usrgrpid"]})
    if found:
        usrgrpid = found[0]["usrgrpid"]
        call("usergroup.update", {"usrgrpid": usrgrpid, **rights})
    else:
        usrgrpid = call("usergroup.create", {"name": USER_GROUP, **rights})["usrgrpids"][0]
    roleid = call("role.get", {"filter": {"name": "User role"}, "output": ["roleid"]})[0]["roleid"]
    params = {"roleid": roleid, "usrgrps": [{"usrgrpid": usrgrpid}], "passwd": password,
              "name": "Podgląd", "surname": "dashboardów", "lang": "pl_PL", "refresh": "30s"}
    found = call("user.get", {"filter": {"username": USERNAME}, "output": ["userid"]})
    if found:
        call("user.update", {"userid": found[0]["userid"], **params})
    else:
        call("user.create", {"username": USERNAME, **params})
    print(f"  konto {USERNAME}: odczyt grupy {GROUP}")


if __name__ == "__main__":
    main()
