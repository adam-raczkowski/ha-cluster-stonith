"""Wspólny klient API Zabbix dla skryptów labu STONITH (uruchamianych na serwerze jako root).

Uwierzytelnia się tokenem API z /root/zabbix-api-token; jeśli go nie ma, loguje się
hasłem konta Admin z /root/zabbix-admin-password. Sekrety nigdy nie są wypisywane.
"""
import json
import os
import urllib.request

URL = "http://localhost:8080/api_jsonrpc.php"
TOKEN_FILE = "/root/zabbix-api-token"
_token = None


def call(method, params):
    global _token
    if _token is None and method not in ("user.login", "apiinfo.version"):
        _token = login()
    headers = {"Content-Type": "application/json-rpc"}
    if _token and method not in ("user.login", "apiinfo.version"):
        headers["Authorization"] = "Bearer " + _token
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
    reply = json.load(urllib.request.urlopen(urllib.request.Request(URL, body, headers)))
    if "error" in reply:
        raise SystemExit(f"{method}: {reply['error']['data']}")
    return reply["result"]


def login():
    if os.path.exists(TOKEN_FILE):
        return open(TOKEN_FILE).read().strip()
    password = open("/root/zabbix-admin-password").read().strip()
    return call("user.login", {"username": "Admin", "password": password})


def ensure_api_token(name="lab-stonith-skrypty"):
    """Tworzy token API konta Admin (bez wygasania) i zapisuje go w TOKEN_FILE (0600)."""
    if os.path.exists(TOKEN_FILE):
        return "token już istnieje"
    userid = call("user.get", {"filter": {"username": "Admin"}, "output": ["userid"]})[0]["userid"]
    old = call("token.get", {"filter": {"name": name, "userid": userid}, "output": ["tokenid"]})
    if old:
        call("token.delete", [t["tokenid"] for t in old])
    tokenid = call("token.create", {"name": name, "userid": userid})["tokenids"][0]
    secret = call("token.generate", [tokenid])[0]["token"]
    old_umask = os.umask(0o077)
    with open(TOKEN_FILE, "w") as f:
        f.write(secret + "\n")
    os.umask(old_umask)
    return "token utworzony"


if __name__ == "__main__":
    print(ensure_api_token())
