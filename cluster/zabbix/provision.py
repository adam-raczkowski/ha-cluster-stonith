#!/usr/bin/env python3
"""Konfiguracja Zabbix 7.4 dla labu STONITH przez API (idempotentna: tworzy albo aktualizuje).

Uruchamiać na serwerze Zabbix jako root, obok zbxapi.py (token API w /root/zabbix-api-token).
Token ESP32: /root/esp32-token (trafia do ukrytego makra {$ESP32.TOKEN}).

Tworzy/aktualizuje:
  - grupę „Lab STONITH” i szablon „STONITH cluster node” (pozycje cluster.metric[...]
    z agenta, wyzwalacze, tagi component),
  - hosty node1/node2 (szablony: STONITH cluster node, Linux by Zabbix agent, ICMP Ping),
  - hosty z pingiem ICMP (VIP, ESP32, przełącznik, router) oraz QDevice (ICMP + agent Linux), odczyt /status ESP32,
    sprawdzanie portu QNetd 5403,
  - usługa OT na VIP (cluster/services/ot/): porty 1883 i 5432 (sprawdzenia proste, tag service=ot —
    wchodzą do SLA) oraz pozycje z widoków ot_tempo/ot_ostatnie historiana — zapytania ODBC z serwera
    na adres VIP rolą historian (hasło: /root/ot-historian-password → ukryte makro {$OT.PGSQL.PASSWORD});
    sterownik: install-odbc.sh,
  - wyzwalacze porównujące widok obu węzłów (DC, położenie VIP),
  - host „Pomiary przełączeń” (pozycje trapper zasilane przez tools/failover_probe.py).
"""
import sys

sys.path.insert(0, "/root")
from runbook import RUNBOOK  # noqa: E402
from zbxapi import call  # noqa: E402

GROUP = "Lab STONITH"
TEMPLATE_GROUP = "Templates/Lab STONITH"
TEMPLATE = "STONITH cluster node"
NODES = {"node1": "192.168.0.10", "node2": "192.168.0.11"}
# nazwa techniczna (tylko ASCII — wymóg Zabbixa) -> (nazwa widoczna, adres)
ICMP_HOSTS = {"vip": ("VIP usługi", "192.168.0.50"), "esp32": ("ESP32 STONITH", "192.168.0.20"),
              "qdevice": ("QDevice (Raspberry Pi)", "192.168.0.12"),
              "switch": ("Przełącznik Cisco", "192.168.0.3"), "router": ("Router ER605", "192.168.0.1")}
PROBE_HOST = ("failover-probe", "Pomiary przełączeń")
PROBE_SOURCES = "127.0.0.1,192.168.0.4"  # PC w LAN labu (mostek br0)

UINT, FLOAT, TEXT = 3, 0, 4
TIMEZONE = "Europe/Warsaw"
# mapy wartości: liczby 0/1 z zbieracza pokazywane w dashboardach jako czytelny stan
VALUEMAPS = {
    "Lab: replikacja": {"1": "Spójna", "0": "NIESPÓJNA"},
    "Lab: kworum": {"1": "Jest", "0": "BRAK"},
    "Lab: połączenie": {"1": "Połączone", "0": "ZERWANE"},
    "Lab: działa": {"1": "Działa", "0": "NIE DZIAŁA"},
    "Lab: włączony": {"1": "Włączony", "0": "WYŁĄCZONY"},
    "Lab: konserwacja": {"0": "Nie", "1": "KONSERWACJA"},
    "Lab: uplink": {"0": "Własny (eno1)", "1": "PRZEZ SĄSIADA"},
    "Lab: węzeł": {"0": "BRAK", "1": "node1", "2": "node2", "3": "OBA — rozbieżność"},
    "Lab: z dwóch": {"0": "0 z 2", "1": "1 z 2", "2": "2 z 2"},
    "Lab: ping": {"0": "BRAK ODPOWIEDZI", "1": "Odpowiada"},
    "Lab: montowanie": {"0": "Nie", "1": "Zamontowany"},
    "Lab: zapora": {"0": "WYŁĄCZONA", "1": "Wczytana"},
}
TEMPLATE_VALUEMAPS = {
    "drbd.ok": "Lab: replikacja", "quorum.quorate": "Lab: kworum", "pcmk.with_quorum": "Lab: kworum",
    "corosync.link0": "Lab: połączenie", "corosync.link1": "Lab: połączenie",
    "qdevice.connected": "Lab: połączenie", "pcmk.running": "Lab: działa",
    "pcmk.stonith_enabled": "Lab: włączony", "pcmk.maintenance": "Lab: konserwacja",
    "rstp.backup_active": "Lab: uplink", "fs.mounted": "Lab: montowanie", "fw.active": "Lab: zapora",
}
# tagi hostów przechodzą na ich problemy; usługi i SLA (services.py) wybierają problemy po tagach
HOST_TAGS = {"vip": [{"tag": "service", "value": "usluga"}],
             "router": [{"tag": "component", "value": "network"}],
             "switch": [{"tag": "component", "value": "network"}],
             "qdevice": [{"tag": "component", "value": "qdevice"}],
             "esp32": [{"tag": "component", "value": "stonith-device"}]}
OBSOLETE_TRIGGERS = ["{HOST.NAME}: łącze Corosync niedostępne"]


def pre(kind, params="", discard_on_error=False):
    return {"type": kind, "params": params, "error_handler": 1 if discard_on_error else 0,
            "error_handler_params": ""}


MULT_KIB = pre(1, "1024")      # KiB -> B
PER_SECOND = pre(10)           # zmiana na sekundę
UNCHANGED_1H = pre(20, "60m")  # zapisuj tylko zmiany (i raz na godzinę): historia = dziennik zmian


def tag(component, **extra):
    return [{"tag": "component", "value": component}] + [{"tag": k, "value": v} for k, v in extra.items()]


def one(method, flt, output):
    found = call(method, {"filter": flt, "output": [output]})
    return found[0][output] if found else None


def ensure_group(method, name):
    return one(method + ".get", {"name": name}, "groupid") or call(method + ".create", {"name": name})["groupids"][0]


def ensure_item(hostid, key, name, value_type, **extra):
    found = call("item.get", {"hostids": hostid, "filter": {"key_": key}, "output": ["itemid"]})
    if found:
        update = {k: v for k, v in extra.items() if k not in ("type",)}
        call("item.update", {"itemid": found[0]["itemid"], "name": name, "value_type": value_type, **update})
        return found[0]["itemid"]
    params = {"hostid": hostid, "key_": key, "name": name, "value_type": value_type, "type": 0,
              "delay": "30s", "history": "31d"}
    params.update(extra)
    return call("item.create", params)["itemids"][0]


def ensure_trigger(description, expression, priority, tags, scope, opdata=""):
    found = call("trigger.get", {**scope, "filter": {"description": description}, "output": ["triggerid"]})
    # opis wyzwalacza = instrukcja postępowania (runbook.py); trafia też do e-maila
    params = {"expression": expression, "priority": priority, "tags": tags, "opdata": opdata,
              "comments": RUNBOOK.get(description, "")}
    if found:
        call("trigger.update", {"triggerid": found[0]["triggerid"], **params})
    else:
        call("trigger.create", {"description": description, **params})


def ensure_host(name, groupid, ip=None, templateids=(), macros=(), visible=None):
    hostid = one("host.get", {"host": name}, "hostid")
    if hostid:
        return hostid
    params = {"host": name, "name": visible or name, "groups": [{"groupid": groupid}],
              "templates": [{"templateid": t} for t in templateids], "macros": list(macros)}
    if ip:
        params["interfaces"] = [{"type": 1, "main": 1, "useip": 1, "ip": ip, "dns": "", "port": "10050"}]
    return call("host.create", params)["hostids"][0]


def ensure_valuemap(hostid, name, mapping):
    params = {"name": name, "mappings": [{"type": 0, "value": k, "newvalue": v} for k, v in mapping.items()]}
    found = call("valuemap.get", {"hostids": hostid, "filter": {"name": name}, "output": ["valuemapid"]})
    if found:
        call("valuemap.update", {"valuemapid": found[0]["valuemapid"], **params})
        return found[0]["valuemapid"]
    return call("valuemap.create", {"hostid": hostid, **params})["valuemapids"][0]


def main_interface(hostid):
    return call("hostinterface.get", {"hostids": hostid, "filter": {"main": 1},
                                      "output": ["interfaceid"]})[0]["interfaceid"]


def ensure_host_macro(hostid, macro, value, **extra):
    found = call("usermacro.get", {"hostids": hostid, "filter": {"macro": macro}, "output": ["hostmacroid"]})
    if found:
        call("usermacro.update", {"hostmacroid": found[0]["hostmacroid"], "value": value, **extra})
    else:
        call("usermacro.create", {"hostid": hostid, "macro": macro, "value": value, **extra})


def exclude_virtual_interfaces(hostid, linux):
    """Pomija w wykrywaniu interfejsów ovs-system i virbrN (brak prędkości, zero ruchu)."""
    macro = "{$NET.IF.IFNAME.NOT_MATCHES}"
    default = call("usermacro.get", {"hostids": linux, "filter": {"macro": macro},
                                     "output": ["value"]})[0]["value"]
    ensure_host_macro(hostid, macro, default + "|^ovs-system$|^virbr[0-9]+$")
    for rule in call("discoveryrule.get", {"hostids": hostid, "filter": {"key_": "net.if.discovery"},
                                           "output": ["itemid"]}):
        call("task.create", [{"type": 6, "request": {"itemid": rule["itemid"]}}])  # wykryj od razu


# --- szablon węzła klastra ---------------------------------------------------------------

def m(key):
    return f"cluster.metric[{key}]"


TEMPLATE_ITEMS = [
    # klucz, nazwa, typ wartości, jednostki, komponent, przetwarzanie wstępne
    ("drbd.ok", "DRBD: replikacja spójna (Connected, UpToDate/UpToDate)", UINT, "", "drbd", []),
    ("drbd.oos", "DRBD: dane niezsynchronizowane", UINT, "B", "drbd", [MULT_KIB]),
    ("drbd.ns", "DRBD: replikacja wysyłana", FLOAT, "Bps", "drbd", [MULT_KIB, PER_SECOND]),
    ("drbd.nr", "DRBD: replikacja odbierana", FLOAT, "Bps", "drbd", [MULT_KIB, PER_SECOND]),
    ("drbd.dw", "DRBD: zapis na dysk lokalny", FLOAT, "Bps", "drbd", [MULT_KIB, PER_SECOND]),
    ("drbd.sync_pct", "DRBD: postęp synchronizacji", FLOAT, "%", "drbd", []),
    ("drbd.sync_eta", "DRBD: czas do końca synchronizacji", UINT, "s", "drbd", []),
    ("fs.mounted", "DRBD: system plików zamontowany na tym węźle", UINT, "", "drbd", []),
    ("fs.used_pct", "DRBD: zajętość systemu plików", FLOAT, "%", "drbd", []),
    ("fs.free", "DRBD: wolne miejsce w systemie plików", FLOAT, "B", "drbd", []),  # -1 = niezamontowany
    ("pcmk.stonith_started", "STONITH: zasoby ogradzające uruchomione", UINT, "", "stonith", []),
    ("pcmk.stonith_total", "STONITH: zasoby ogradzające (wszystkie)", UINT, "", "stonith", []),
    ("pcmk.blocked", "Pacemaker: zasoby zablokowane", UINT, "", "pacemaker", []),
    ("pcmk.failed_resources", "Pacemaker: zasoby w stanie awarii", UINT, "", "pacemaker", []),
    ("pcmk.unmanaged", "Pacemaker: zasoby niezarządzane", UINT, "", "pacemaker", []),
    ("corosync.link0_latency", "Corosync: opóźnienie łącza 0 (LAN)", FLOAT, "s", "corosync", []),
    ("corosync.link1_latency", "Corosync: opóźnienie łącza 1 (kabel 2,5G)", FLOAT, "s", "corosync", []),
    ("corosync.link0_downs", "Corosync: zerwania łącza 0 od startu", UINT, "", "corosync", []),
    ("corosync.link1_downs", "Corosync: zerwania łącza 1 od startu", UINT, "", "corosync", []),
    ("fw.active", "Zapora węzła (nftables inet klaster) wczytana", UINT, "", "security", []),
    ("quorum.quorate", "Corosync: kworum", UINT, "", "corosync", []),
    ("quorum.total", "Corosync: głosy", UINT, "", "corosync", []),
    ("corosync.links_connected", "Corosync: połączone łącza", UINT, "", "corosync", []),
    ("corosync.link0", "Corosync: łącze 0 (LAN) połączone", UINT, "", "corosync", []),
    ("corosync.link1", "Corosync: łącze 1 (kabel 2,5G) połączone", UINT, "", "corosync", []),
    ("qdevice.connected", "QDevice: połączony z QNetd", UINT, "", "qdevice", []),
    ("pcmk.running", "Pacemaker: działa", UINT, "", "pacemaker", []),
    ("pcmk.with_quorum", "Pacemaker: partycja z kworum", UINT, "", "pacemaker", []),
    ("pcmk.maintenance", "Pacemaker: tryb konserwacji", UINT, "", "pacemaker", []),
    ("pcmk.failures", "Pacemaker: nieudane akcje", UINT, "", "pacemaker", []),
    ("pcmk.nodes_online", "Pacemaker: węzły online", UINT, "", "pacemaker", []),
    ("pcmk.pingd", "Pacemaker: pingd (łączność LAN)", UINT, "", "pacemaker", []),
    ("pcmk.stonith_enabled", "STONITH: włączony w klastrze", UINT, "", "stonith", []),
    ("stonith.events", "STONITH: zdarzenia w historii ogradzania", UINT, "", "stonith", []),
    ("rstp.backup_active", "RSTP: ruch przez sąsiada (zapasowy uplink VLAN 100)", UINT, "", "rstp", []),
    ("ts", "Zbieracz: znacznik czasu migawki", UINT, "unixtime", "collector", []),
    ("drbd.cs", "DRBD: stan połączenia", TEXT, "", "drbd", [UNCHANGED_1H]),
    ("drbd.role", "DRBD: rola", TEXT, "", "drbd", [UNCHANGED_1H]),
    ("drbd.disk", "DRBD: dysk lokalny", TEXT, "", "drbd", [UNCHANGED_1H]),
    ("drbd.peer_disk", "DRBD: dysk partnera", TEXT, "", "drbd", [UNCHANGED_1H]),
    ("qdevice.state", "QDevice: stan", TEXT, "", "qdevice", [UNCHANGED_1H]),
    ("pcmk.dc", "Pacemaker: DC", TEXT, "", "pacemaker", [UNCHANGED_1H]),
    ("pcmk.vip_node", "Pacemaker: węzeł z VIP", TEXT, "", "pacemaker", [UNCHANGED_1H]),
    ("pcmk.promoted_node", "Pacemaker: węzeł DRBD Promoted", TEXT, "", "pacemaker", [UNCHANGED_1H]),
    ("stonith.last", "STONITH: ostatnie zdarzenie", TEXT, "", "stonith", [UNCHANGED_1H]),
    ("rstp.root_port", "RSTP: port korzenia", TEXT, "", "rstp", [UNCHANGED_1H]),
    ("rstp.backup_role", "RSTP: rola enp1s0.100", TEXT, "", "rstp", [UNCHANGED_1H]),
    ("rstp.backup_state", "RSTP: stan enp1s0.100", TEXT, "", "rstp", [UNCHANGED_1H]),
]


def cluster_template(tgroup):
    tid = one("template.get", {"host": TEMPLATE}, "templateid")
    if not tid:
        tid = call("template.create", {
            "host": TEMPLATE, "groups": [{"groupid": tgroup}],
            "macros": [{"macro": "{$CLUSTER.NODES}", "value": "2"},
                       {"macro": "{$PINGD.FULL}", "value": "2000"}]})["templateids"][0]
    for key, name in ((KERNEL_KEY, "System: wersja jądra"), (DRBD_VERSION_KEY, "DRBD: wersja modułu")):
        ensure_item(tid, key, name, TEXT, delay="1h", tags=tag("system"), preprocessing=[])
    vm = {name: ensure_valuemap(tid, name, mapping) for name, mapping in VALUEMAPS.items()}
    for key, name, value_type, units, component, preprocessing in TEMPLATE_ITEMS:
        ensure_item(tid, m(key), name, value_type, units=units, tags=tag(component),
                    preprocessing=preprocessing, valuemapid=vm.get(TEMPLATE_VALUEMAPS.get(key), "0"))
    t = f"/{TEMPLATE}/"
    scope = {"templateids": tid}
    for description in OBSOLETE_TRIGGERS:
        old = call("trigger.get", {**scope, "filter": {"description": description}, "output": ["triggerid"]})
        if old:
            call("trigger.delete", [x["triggerid"] for x in old])
    triggers = [
        ("DRBD na {HOST.NAME}: replikacja niespójna lub zerwana", f"last({t}{m('drbd.ok')})=0", 4, "drbd"),
        ("DRBD na {HOST.NAME}: StandAlone — możliwy split-brain",
         f'find({t}{m("drbd.cs")},,"like","StandAlone")=1', 5, "drbd"),
        # przez pełną minutę: przy starcie węzła zbieracz działa chwilę przed Corosync (fałszywy alarm, T4)
        ("{HOST.NAME}: brak kworum Corosync", f"max({t}{m('quorum.quorate')},1m)=0", 5, "corosync"),
        ("{HOST.NAME}: łącze Corosync 0 (LAN) rozłączone", f"last({t}{m('corosync.link0')})=0", 2, "corosync"),
        ("{HOST.NAME}: łącze Corosync 1 (kabel 2,5G) rozłączone", f"last({t}{m('corosync.link1')})=0", 3, "corosync"),
        ("{HOST.NAME}: QDevice rozłączony od ponad minuty", f"max({t}{m('qdevice.connected')},1m)=0", 3, "qdevice"),
        ("{HOST.NAME}: Pacemaker nie działa", f"last({t}{m('pcmk.running')})=0", 4, "pacemaker"),
        ("{HOST.NAME}: klaster w trybie konserwacji", f"last({t}{m('pcmk.maintenance')})=1", 2, "pacemaker"),
        ("{HOST.NAME}: nieudane akcje zasobów w Pacemakerze", f"last({t}{m('pcmk.failures')})>0", 2, "pacemaker"),
        ("{HOST.NAME}: nie wszystkie węzły online w Pacemakerze",
         f"last({t}{m('pcmk.nodes_online')})<{{$CLUSTER.NODES}}", 3, "pacemaker"),
        ("{HOST.NAME}: niepełna łączność LAN (pingd)", f"last({t}{m('pcmk.pingd')})<{{$PINGD.FULL}}", 2, "pacemaker"),
        ("{HOST.NAME}: STONITH wyłączony", f"last({t}{m('pcmk.stonith_enabled')})=0", 4, "stonith"),
        ("{HOST.NAME}: awaria uplinku eno1 — ruch przez sąsiada (VLAN 100)",
         f"last({t}{m('rstp.backup_active')})=1", 3, "rstp"),
        ("{HOST.NAME}: zbieracz stanu klastra nie aktualizuje danych", f"fuzzytime({t}{m('ts')},90)=0", 2, "collector"),
        ("DRBD na {HOST.NAME}: system plików zajęty w ponad 80%", f"last({t}{m('fs.used_pct')})>80", 2, "drbd"),
        ("DRBD na {HOST.NAME}: system plików zajęty w ponad 90%", f"last({t}{m('fs.used_pct')})>90", 4, "drbd"),
        ("{HOST.NAME}: nie wszystkie zasoby ogradzające działają",
         f"last({t}{m('pcmk.stonith_started')})<last({t}{m('pcmk.stonith_total')})"
         f" and last({t}{m('pcmk.nodes_online')})={{$CLUSTER.NODES}}", 4, "stonith"),
        ("{HOST.NAME}: zasoby zablokowane lub w stanie awarii",
         f"last({t}{m('pcmk.blocked')})>0 or last({t}{m('pcmk.failed_resources')})>0", 4, "pacemaker"),
        ("{HOST.NAME}: zasoby niezarządzane poza trybem konserwacji",
         f"last({t}{m('pcmk.unmanaged')})>0 and last({t}{m('pcmk.maintenance')})=0", 2, "pacemaker"),
        ("{HOST.NAME}: łącze Corosync 0 (LAN) chwilowo się zerwało",
         f"change({t}{m('corosync.link0_downs')})>0", 1, "corosync"),
        ("{HOST.NAME}: łącze Corosync 1 (kabel 2,5G) chwilowo się zerwało",
         f"change({t}{m('corosync.link1_downs')})>0", 1, "corosync"),
        ("{HOST.NAME}: zapora węzła nie jest wczytana", f"max({t}{m('fw.active')},5m)=0", 2, "security"),
    ]
    for description, expression, priority, component in triggers:
        ensure_trigger(description, expression, priority, tag(component), scope)
    # nowe ogrodzenie: liczba udanych ogrodzeń wzrosła w ostatnich 10 min (tylko wzrost — spadek po
    # `stonith_admin --history … --cleanup` nie jest ogrodzeniem); opis ostatniego jako dane operacyjne
    ensure_trigger("STONITH: ogrodzono węzeł (historia na {HOST.NAME})",
                   f"last({t}{m('stonith.events')})>min({t}{m('stonith.events')},10m)"
                   f' and length(last({t}{m("stonith.last")}))>0', 4, tag("stonith"), scope,
                   opdata="{ITEM.LASTVALUE2}")
    return tid


KERNEL_KEY = "vfs.file.contents[/proc/sys/kernel/osrelease]"
DRBD_VERSION_KEY = 'vfs.file.regexp[/proc/drbd,"^version: ([^ ]+)",,,,\\1]'

# --- widok zbiorczy klastra ----------------------------------------------------------------
# Pozycje obliczane z danych obu węzłów. Węzeł bez świeżych danych (np. ogrodzony) jest
# pomijany po 90 s, więc widok pozostaje prawdziwy, gdy jeden węzeł nie działa.
VIEW_HOST = ("klaster", "Klaster (widok zbiorczy)")
FRESH = "90s"


def fresh(node, key=None):
    """1, gdy węzeł dostarczył migawkę w ostatnich 90 s (po znaczniku ts — pozycje tekstowe
    zapisują tylko zmiany, więc ich liczba wartości nie mówi o świeżości)."""
    return f"(count(/{node}/{m('ts')},{FRESH})>0)"


def best(key):
    """Najlepsza wartość spośród węzłów ze świeżymi danymi (0, gdy żaden nie raportuje)."""
    return "max(" + ",".join(f"last(/{n}/{m(key)})*{fresh(n, key)}" for n in NODES) + ")"


def worst_sync():
    """Najmniejszy postęp synchronizacji spośród węzłów ze świeżymi danymi (węzeł bez danych = 100)."""
    key = "drbd.sync_pct"
    return "min(" + ",".join(f"last(/{n}/{m(key)})*{fresh(n)}+100*(1-{fresh(n)})" for n in NODES) + ")"


def located(key):
    """Węzeł wskazany przez węzły ze świeżymi danymi: 0 brak, 1 node1, 2 node2, 3 oba (rozbieżność)."""
    parts = []
    for weight, target in ((1, "node1"), (2, "node2")):
        seen = ",".join(f'find(/{n}/{m(key)},,"eq","{target}")*{fresh(n, key)}' for n in NODES)
        parts.append(f"{weight}*max({seen})")
    return "+".join(parts)


VIEW_ITEMS = [  # klucz, nazwa, formuła, mapa wartości
    ("klaster.vip", "Węzeł z adresem VIP", located("pcmk.vip_node"), "Lab: węzeł"),
    ("klaster.promoted", "Węzeł z DRBD Promoted", located("pcmk.promoted_node"), "Lab: węzeł"),
    ("klaster.dc", "Koordynator (DC)", located("pcmk.dc"), "Lab: węzeł"),
    ("klaster.drbd_ok", "Replikacja DRBD", best("drbd.ok"), "Lab: replikacja"),
    ("klaster.quorum", "Kworum", best("quorum.quorate"), "Lab: kworum"),
    ("klaster.qdevice", "QDevice", best("qdevice.connected"), "Lab: połączenie"),
    ("klaster.links", "Łącza Corosync", best("corosync.links_connected"), "Lab: z dwóch"),
    ("klaster.nodes_online", "Węzły online (Pacemaker)", best("pcmk.nodes_online"), "Lab: z dwóch"),
    ("klaster.stonith", "STONITH", best("pcmk.stonith_enabled"), "Lab: włączony"),
    ("klaster.fencing_ready", "Zasoby ogradzające uruchomione", best("pcmk.stonith_started"), "Lab: z dwóch"),
    ("klaster.uplink", "Ruch przez sąsiada", best("rstp.backup_active"), "Lab: uplink"),
    ("klaster.failures", "Nieudane akcje", best("pcmk.failures"), None),
    ("klaster.reporting", "Węzły raportujące stan", "+".join(fresh(n) for n in NODES), "Lab: z dwóch"),
    ("klaster.vip_ping", "VIP odpowiada na ping", "last(/vip/icmpping)", "Lab: ping"),
    ("klaster.fs_used", "Zajętość systemu plików DRBD", best("fs.used_pct"), None),
    ("klaster.fs_free", "Wolne miejsce w systemie plików DRBD", best("fs.free"), None),
    ("klaster.sync", "Postęp synchronizacji DRBD", worst_sync(), None),
]


VIEW_UNITS = {"klaster.fs_used": (FLOAT, "%"), "klaster.fs_free": (FLOAT, "B"), "klaster.sync": (FLOAT, "%")}


def cluster_view(group):
    hostid = ensure_host(VIEW_HOST[0], group, visible=VIEW_HOST[1])
    vm = {name: ensure_valuemap(hostid, name, VALUEMAPS[name])
          for name in {v for *_, v in VIEW_ITEMS if v}}
    for key, name, formula, valuemap in VIEW_ITEMS:
        value_type, units = VIEW_UNITS.get(key, (UINT, ""))
        ensure_item(hostid, key, name, value_type, type=15, params=formula, delay="15s", history="90d",
                    units=units, valuemapid=vm.get(valuemap, "0"), tags=tag("klaster"))
    h = f"/{VIEW_HOST[0]}/"
    scope = {"hostids": hostid}
    for description, expression, priority, tags in [
        ("Klaster: usługa nie działa na żadnym węźle (brak VIP)", f"max({h}klaster.vip,1m)=0", 5,
         [{"tag": "service", "value": "usluga"}]),
        ("Klaster: żaden węzeł nie ma DRBD w roli Promoted", f"max({h}klaster.promoted,1m)=0", 4, tag("drbd")),
        ("Klaster: brak świeżych danych z obu węzłów", f"max({h}klaster.reporting,2m)=0", 4, tag("pacemaker")),
        ("Klaster: węzły widzą różne DC (rozbieżny widok klastra)", f"min({h}klaster.dc,1m)=3", 4,
         tag("pacemaker")),
        ("Klaster: węzły widzą różne położenie VIP (rozbieżny widok klastra)", f"min({h}klaster.vip,1m)=3", 4,
         tag("pacemaker")),
    ]:
        ensure_trigger(description, expression, priority, tags, scope)
    return hostid


def cross_node_triggers():
    """Usuwa dawne wyzwalacze porównujące węzły wprost (#1/#2). Pozycje tekstowe zapisują teraz
    tylko zmiany, więc #2 nie jest poprzednim odczytem; rozbieżność liczy widok zbiorczy."""
    node1 = one("host.get", {"host": "node1"}, "hostid")
    old = call("trigger.get", {"hostids": node1, "search": {"description": "rozbieżny widok klastra"},
                               "output": ["triggerid"]})
    if old:
        call("trigger.delete", [t["triggerid"] for t in old])
    # wyzwalacze odwołujące się do obu węzłów są szukane (i tworzone) w zakresie node1
    for description, key, priority, component in (
            ("Klaster: węzły mają różne wersje jądra", KERNEL_KEY, 1, "system"),
            ("Klaster: węzły mają różne wersje modułu DRBD", DRBD_VERSION_KEY, 3, "drbd")):
        ensure_trigger(description, f"last(/node1/{key})<>last(/node2/{key})", priority, tag(component),
                       {"hostids": node1})


def esp32_items(hostid):
    t = tag("stonith-device")
    master = ensure_item(hostid, "esp32.status", "ESP32: GET /status", TEXT, type=19,
                         url="http://192.168.0.20/status", timeout="5s", history="1d", tags=t,
                         headers=[{"name": "X-Auth-Token", "value": "{$ESP32.TOKEN}"}])
    dep = {"type": 18, "master_itemid": master, "delay": "0", "tags": t}
    ensure_item(hostid, "esp32.uptime", "ESP32: czas pracy", FLOAT, units="uptime",
                preprocessing=[pre(12, "$.uptime_ms"), pre(1, "0.001")], **dep)
    ensure_item(hostid, "esp32.link", "ESP32: link Ethernet", TEXT, preprocessing=[pre(12, "$.link")], **dep)
    ensure_item(hostid, "esp32.firmware", "ESP32: firmware", TEXT, preprocessing=[pre(12, "$.firmware")], **dep)
    relay_map = ensure_valuemap(hostid, "ESP32: przekaźnik", {"0": "Spoczynek", "1": "WCIŚNIĘTY"})
    for n in (1, 2):
        ensure_item(hostid, f"esp32.relay[{n}]", f"ESP32: przekaźnik K{n} wciśnięty", UINT,
                    preprocessing=[pre(12, f"$.nodes[{n - 1}].relay"), pre(6)], valuemapid=relay_map, **dep)
        ensure_item(hostid, f"esp32.seq[{n}]", f"ESP32: licznik impulsów kanału {n} (node{n})", UINT,
                    preprocessing=[pre(12, f"$.nodes[{n - 1}].seq")], **dep)
    h = "/esp32/"
    scope = {"hostids": hostid}
    for description, expression, priority in [
        ("ESP32: brak odpowiedzi API /status od 2 minut", f"nodata({h}esp32.status,2m)=1", 4),
        ("ESP32: brak linku Ethernet", f'last({h}esp32.link)<>"up"', 4),
        ("ESP32: urządzenie zrestartowało się", f"last({h}esp32.uptime)<last({h}esp32.uptime,#2)", 2),
        ("ESP32: przekaźnik wciśnięty dłużej niż minutę (K1)", f"min({h}esp32.relay[1],1m)=1", 4),
        ("ESP32: przekaźnik wciśnięty dłużej niż minutę (K2)", f"min({h}esp32.relay[2],1m)=1", 4),
        ("ESP32: wykonano impuls na kanale 1 (node1)", f"change({h}esp32.seq[1])>0", 1),
        ("ESP32: wykonano impuls na kanale 2 (node2)", f"change({h}esp32.seq[2])>0", 1),
    ]:
        ensure_trigger(description, expression, priority, tag("stonith-device"), scope)


def qnetd_items(hostid):
    ensure_item(hostid, "net.tcp.service[tcp,,5403]", "QNetd: port 5403 dostępny", UINT, type=3,
                interfaceid=main_interface(hostid), tags=tag("qdevice"),
                valuemapid=ensure_valuemap(hostid, "QNetd: port", {"1": "Otwarty", "0": "ZAMKNIĘTY"}))
    ensure_trigger("QNetd: port 5403 niedostępny od minuty",
                   "max(/qdevice/net.tcp.service[tcp,,5403],1m)=0", 3, tag("qdevice"),
                   {"hostids": hostid})


# usługi NAS na adresie VIP (cluster/services/nas/); pozycje wyłączone do czasu wdrożenia usług
NAS_ENABLED = False
NAS_CHECKS = [  # klucz (sprawdzenie proste z serwera), nazwa, wyzwalacz
    ("net.tcp.service[tcp,,2049]", "NAS: NFS (TCP 2049)", "NAS: NFS niedostępny od minuty"),
    ("net.tcp.service[tcp,,445]", "NAS: Samba (TCP 445)", "NAS: Samba niedostępna od minuty"),
    ("net.tcp.service[http,,8000]", "NAS: restic REST (HTTP 8000)", "NAS: serwer kopii restic niedostępny od minuty"),
]


def nas_checks(hostid):
    vm = ensure_valuemap(hostid, "Usługa: port", {"1": "Odpowiada", "0": "NIE ODPOWIADA"})
    interface = main_interface(hostid)
    for key, name, problem in NAS_CHECKS:
        ensure_item(hostid, key, name, UINT, type=3, interfaceid=interface, valuemapid=vm,
                    status=0 if NAS_ENABLED else 1, tags=[{"tag": "service", "value": "nas"}])
        ensure_trigger(problem, f"max(/vip/{key},1m)=0", 4, [{"tag": "service", "value": "usluga"}],
                       {"hostids": hostid})


# --- usługa OT na adresie VIP (cluster/services/ot/) ------------------------------------------
# Porty: sprawdzenia proste z serwera. Dane procesu: zapytania ODBC z serwera do historiana przez
# VIP (nie wtyczka PostgreSQL agenta 2 na węzłach): baza działa tylko na węźle aktywnym, więc
# pozycja na hoście „vip” jest jedna i ciągła przez przełączenia, hasło roli historian leży tylko
# na serwerze Zabbix, a pomiar idzie tą samą drogą co urządzenia (VIP, zapora, pg_hba).
# Koszt: sterownik psqlODBC na VM (install-odbc.sh) i dwa krótkie zapytania co 30 s.
OT_SERVICE = [{"tag": "service", "value": "ot"}]       # porty: wchodzą do SLA części „Usługa”
OT_DATA = tag("ot")                                     # dane procesu: alarm bez wpływu na SLA
OT_CHECKS = [
    ("net.tcp.service[tcp,,1883]", "OT: broker MQTT (TCP 1883)", "Usługa OT: broker MQTT (TCP 1883) niedostępny od minuty"),
    ("net.tcp.service[tcp,,5432]", "OT: PostgreSQL historiana (TCP 5432)",
     "Usługa OT: PostgreSQL (TCP 5432) niedostępny od minuty"),
]
OT_PASSWORD_FILE = "/root/ot-historian-password"
OT_ODBC = "Driver=PostgreSQL;Server=192.168.0.50;Port=5432;Database=historian"
OT_DEVICES = ["plc0001", "plc0002", "plc0003"]  # urządzenia na wykresach procesu (ot_sim.py numeruje od 1)
OT_QUANTITIES = [("temperatura", "temperatura", "°C"), ("cisnienie", "ciśnienie", "bar"),
                 ("przeplyw", "przepływ", "m³/h")]
OT_QUERIES = {  # klucz pozycji nadrzędnej -> SQL (wynik db.odbc.get: tablica JSON wierszy)
    "ot.tempo": "SELECT * FROM ot_tempo",
    "ot.ostatnie": "SELECT urzadzenie, temperatura, cisnienie, przeplyw FROM ot_ostatnie"
                   " WHERE urzadzenie IN (" + ",".join(f"'{d}'" for d in OT_DEVICES) + ") ORDER BY urzadzenie",
    "ot.baza": "SELECT greatest(reltuples, 0)::bigint AS wierszy, pg_total_relation_size('pomiary') AS bajtow"
               " FROM pg_class WHERE relname = 'pomiary'",
}
OT_TEMPO_ITEMS = [  # klucz, kolumna widoku ot_tempo, nazwa, typ, jednostki
    ("ot.tempo.pomiarow", "pomiarow_na_minute", "OT: pomiarów w ostatniej minucie", UINT, ""),
    ("ot.tempo.urzadzen", "urzadzen", "OT: urządzeń raportujących w ostatniej minucie", UINT, ""),
    ("ot.tempo.max_opoznienie", "max_opoznienie_s", "OT: największe opóźnienie zapisu (ostatnia minuta)", FLOAT, "s"),
    ("ot.tempo.srednie_opoznienie", "srednie_opoznienie_s", "OT: średnie opóźnienie zapisu (ostatnia minuta)",
     FLOAT, "s"),
]


def ot_checks(hostid):
    vm = ensure_valuemap(hostid, "Usługa: port", {"1": "Odpowiada", "0": "NIE ODPOWIADA"})
    interface = main_interface(hostid)
    scope = {"hostids": hostid}
    for key, name, problem in OT_CHECKS:
        ensure_item(hostid, key, name, UINT, type=3, interfaceid=interface, valuemapid=vm, tags=OT_SERVICE)
        ensure_trigger(problem, f"max(/vip/{key},1m)=0", 4, OT_SERVICE, scope)
    try:
        password = open(OT_PASSWORD_FILE).read().strip()
    except FileNotFoundError:
        raise SystemExit(f"brak {OT_PASSWORD_FILE}: hasło roli PostgreSQL „historian” (init-data.sh), plik 0600")
    ensure_host_macro(hostid, "{$OT.PGSQL.PASSWORD}", password, type=1)  # ukryte: niewidoczne w UI i eksporcie
    masters = {}
    for key, sql in OT_QUERIES.items():
        delay = "1m" if key == "ot.baza" else "30s"
        masters[key] = ensure_item(hostid, f'db.odbc.get[{key},,"{OT_ODBC}"]', f"OT: zapytanie {key}", TEXT,
                                   type=11, params=sql, username="historian", password="{$OT.PGSQL.PASSWORD}",
                                   delay=delay, history="0", timeout="10s", tags=OT_DATA)

    def dep(master):
        return {"type": 18, "master_itemid": masters[master], "delay": "0", "tags": OT_DATA, "history": "90d"}

    for key, column, name, value_type, units in OT_TEMPO_ITEMS:
        ensure_item(hostid, key, name, value_type, units=units, preprocessing=[pre(12, f"$[0].{column}")],
                    **dep("ot.tempo"))
    ensure_item(hostid, "ot.baza.wierszy", "OT: wierszy w tabeli pomiary (szacunek planisty)", UINT,
                preprocessing=[pre(12, "$[0].wierszy")], **dep("ot.baza"))
    ensure_item(hostid, "ot.baza.rozmiar", "OT: rozmiar tabeli pomiary z indeksami", UINT, units="B",
                preprocessing=[pre(12, "$[0].bajtow")], **dep("ot.baza"))
    for device in OT_DEVICES:
        for column, label, units in OT_QUANTITIES:
            # urządzenie bez pomiarów (np. mniejsza seria) = brak wartości, nie błąd pozycji
            ensure_item(hostid, f"ot.pomiar[{device},{column}]", f"OT: {label} ({device})", FLOAT, units=units,
                        preprocessing=[pre(12, f"$[?(@.urzadzenie=='{device}')].{column}.first()",
                                           discard_on_error=True)], **dep("ot.ostatnie"))
    for description, expression, priority in [
        ("Usługa OT: brak nowych pomiarów od 2 minut",
         "nodata(/vip/ot.tempo.pomiarow,2m)=1 or max(/vip/ot.tempo.pomiarow,2m)=0", 3),
        ("Usługa OT: opóźnienie zapisu pomiarów powyżej 30 s", "last(/vip/ot.tempo.max_opoznienie)>30", 2),
    ]:
        ensure_trigger(description, expression, priority, OT_DATA, scope, opdata="{ITEM.LASTVALUE1}")


def probe_items(hostid):
    t = tag("pomiary")
    # ping; sondy TCP usług NAS i OT (failover_probe.py --tcp mqtt=192.168.0.50:1883,pgsql=192.168.0.50:5432)
    for target in ("vip", "node1", "node2", "nfs", "smb", "restic", "mqtt", "pgsql"):
        ensure_item(hostid, f"failover.gap[{target}]", f"Pomiar: przerwa w łączności ({target})",
                    FLOAT, type=2, units="s", delay="0", trapper_hosts=PROBE_SOURCES, tags=t)
        ensure_item(hostid, f"failover.lost[{target}]", f"Pomiar: utracone pakiety w przerwie ({target})",
                    UINT, type=2, delay="0", trapper_hosts=PROBE_SOURCES, tags=t)
    ensure_item(hostid, "failover.event", "Pomiar: opis zdarzenia", TEXT, type=2, delay="0",
                trapper_hosts=PROBE_SOURCES, tags=t)


def main():
    call("settings.update", {"default_timezone": TIMEZONE})
    esp32_token = open("/root/esp32-token").read().strip()
    group = ensure_group("hostgroup", GROUP)
    tgroup = ensure_group("templategroup", TEMPLATE_GROUP)
    cluster = cluster_template(tgroup)
    linux = one("template.get", {"host": "Linux by Zabbix agent"}, "templateid")
    icmp = one("template.get", {"host": "ICMP Ping"}, "templateid")
    for name, ip in NODES.items():
        exclude_virtual_interfaces(ensure_host(name, group, ip, [cluster, linux, icmp]), linux)
    for name, (visible, ip) in ICMP_HOSTS.items():
        macros = [{"macro": "{$ESP32.TOKEN}", "value": esp32_token, "type": 1}] if name == "esp32" else []
        # QDevice (Raspberry Pi) ma agenta Zabbix — pełny monitoring Linuksa obok ICMP
        templates = [icmp, linux] if name == "qdevice" else [icmp]
        hostid = ensure_host(name, group, ip, templates, macros, visible)
        call("host.update", {"hostid": hostid, "tags": HOST_TAGS.get(name, [])})
        if name == "esp32":
            esp32_items(hostid)
        if name == "qdevice":
            qnetd_items(hostid)
        if name == "vip":
            nas_checks(hostid)
            ot_checks(hostid)
    cross_node_triggers()
    cluster_view(group)
    probe_items(ensure_host(PROBE_HOST[0], group, visible=PROBE_HOST[1]))
    hosts = call("host.get", {"groupids": group, "output": ["host", "name"], "selectItems": "count",
                              "selectTriggers": "count"})
    for h in sorted(hosts, key=lambda x: x["host"]):
        print(f"  {h['host']} ({h['name']}): pozycji {h['items']}, wyzwalaczy {h['triggers']}")


if __name__ == "__main__":
    main()
