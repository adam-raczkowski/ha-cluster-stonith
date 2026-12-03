#!/usr/bin/env python3
"""Mapa sieci „Lab STONITH — sieć” i dashboard „Klaster STONITH” w Zabbix 7.4.

Uruchamiać na serwerze Zabbix jako root, po provision.py i services.py (obok zbxapi.py).
Przy każdym uruchomieniu mapa jest tworzona od nowa, a dashboard aktualizowany w miejscu
(strony i widżety z tego opisu, adres bez zmian); oba są publiczne (widzi je też konto tylko
do odczytu „podglad” z viewer.py).

Strony: Przegląd, Klaster, Usługa OT, Sieć, Węzły, STONITH, Dostępność. Kafelki stanu klastra czytają
host „klaster” (widok zbiorczy z provision.py), więc są prawdziwe także wtedy, gdy jeden
węzeł jest wyłączony. Siatka dashboardu ma 72 kolumny.
"""
import itertools
import string
import sys

sys.path.insert(0, "/root")
from zbxapi import call  # noqa: E402

GROUP = "Lab STONITH"
MAP_NAME = "Lab STONITH — sieć"
DASHBOARD = "Klaster STONITH"
SLA = "Klaster STONITH"
INT, STR, GROUPF, HOSTF, ITEMF, MAPF, SERVICEF, SLAF = 0, 1, 2, 3, 4, 8, 9, 10
TILE = "lab_status_tile"  # widżet z modułu modules/statustile (musi być włączony)

# paleta: stany (tło kafelków) i serie wykresów
OK, WARN, BAD, INFO, MUTED = "2E7D32", "EF6C00", "C62828", "1565C0", "546E7A"
N1, N2, VIPC, PURPLE, TEAL, PINK = "1E88E5", "FB8C00", "43A047", "8E24AA", "00897B", "D81B60"
NODES = {"node1": N1, "node2": N2}
GOOD_IS_1 = [(0, BAD), (1, OK)]
GOOD_IS_0 = [(0, OK), (1, WARN)]
NODE_TH = [(0, BAD), (1, OK), (3, BAD)]          # 0 brak, 1/2 węzeł, 3 rozbieżność
OF_TWO = [(0, BAD), (1, WARN), (2, OK)]
LINE, POINTS, STAIRS, BARS = 0, 1, 2, 3
NO_GAPS = "nie zarejestrowano przerw"
SERVICE_TAGS = {"usluga", "ot"}  # wartości tagu „service” (reszta to „component”) — filtr widżetu problemów
KERNEL_KEY = "vfs.file.contents[/proc/sys/kernel/osrelease]"
DRBD_VERSION_KEY = 'vfs.file.regexp[/proc/drbd,"^version: ([^ ]+)",,,,\\1]'

_refs = ("".join(p) for p in itertools.product(string.ascii_uppercase, repeat=5))
_missing = []


def m(key):
    return f"cluster.metric[{key}]"


def item(host, key):
    found = call("item.get", {"host": host, "filter": {"key_": key}, "output": ["itemid"]})
    if not found:
        _missing.append(f"{host} {key}")
        return None
    return found[0]["itemid"]


def hostid(host):
    return call("host.get", {"filter": {"host": host}, "output": ["hostid"]})[0]["hostid"]


def triggers(host, *phrases):
    found = []
    for phrase in phrases:
        found += call("trigger.get", {"host": host, "search": {"description": phrase}, "output": ["triggerid"]})
    return [t["triggerid"] for t in found]


# --- widżety ----------------------------------------------------------------------------

def widget(kind, x, y, w, h, name, fields, ref=False, header=True):
    fields = [f for f in fields if f[2] is not None]
    if ref:
        fields.append((STR, "reference", next(_refs)))
    return {"type": kind, "name": name, "x": x, "y": y, "width": w, "height": h,
            "view_mode": 0 if header else 1,
            "fields": [{"type": t, "name": n, "value": v} for t, n, v in fields]}


def thresholds(pairs, prefix="thresholds"):
    out = []
    for i, (value, color) in enumerate(pairs):
        out += [(STR, f"{prefix}.{i}.threshold", str(value)), (STR, f"{prefix}.{i}.color", color)]
    return out


def tile(x, y, w, h, title, itemid, th=(), decimals=0, hl=(), subtitle=None, color=None, empty=None):
    """Kafelek stanu (moduł modules/statustile): wartość po mapowaniu bez liczby w nawiasie,
    tło według progów (liczby) albo wzorców (tekst), czcionka dopasowana do rozmiaru."""
    if itemid is None:
        return None
    f = [(ITEMF, "itemid.0", itemid), (STR, "title", title), (STR, "subtitle", subtitle),
         (STR, "empty_text", empty), (INT, "decimal_places", decimals), (STR, "bg_color", color)]
    f += thresholds(th)
    if hl:
        f.append((STR, "highlights", "\n".join(f"{pattern} {c}" for pattern, c in hl)))
    return widget(TILE, x, y, w, h, title, f, header=False)


def graph(x, y, w, h, name, series, draw=LINE, period=None, ymin=None, ymax=None, fill=3, stacked=False,
          legend=True, problems=True, units=None, legend_columns=None):
    """Wykres SVG; series = [(itemid, kolor, etykieta)] — każda seria to osobny zbiór danych.
    legend_columns=1: jedna seria na wiersz legendy (długie nazwy pozycji na wąskim wykresie)."""
    series = [s for s in series if s[0] is not None]
    if not series:
        return None
    f = []
    for n, (itemid, color, label) in enumerate(series):
        p = f"ds.{n}."
        f += [(INT, p + "dataset_type", 0), (ITEMF, p + "itemids.0", itemid), (STR, p + "color.0", color),
              (INT, p + "type", draw), (INT, p + "width", 2), (INT, p + "fill", fill if draw == LINE else 0),
              (INT, p + "transparency", 6), (INT, p + "stacked", 1 if stacked else 0),
              (STR, p + "data_set_label", label)]
        if draw == POINTS:
            f.append((INT, p + "pointsize", 5))
    if period:
        f += [(STR, "time_period.from", period), (STR, "time_period.to", "now")]
    lines = len(series) if legend_columns == 1 else (1 if len(series) < 5 else 2)
    f += [(STR, "lefty_min", None if ymin is None else str(ymin)),
          (STR, "lefty_max", None if ymax is None else str(ymax)),
          (INT, "legend", 1 if legend else 0), (INT, "legend_lines", lines), (INT, "legend_columns", legend_columns),
          (INT, "show_problems", 1 if problems else 0)]
    if units is not None:
        f += [(INT, "lefty_units", 1), (STR, "lefty_static_units", units)]
    return widget("svggraph", x, y, w, h, name, f, ref=True)


def problems(x, y, w, h, name, groupid, lines=10, components=None, header=True):
    f = [(GROUPF, "groupids.0", groupid), (INT, "show_tags", 1), (INT, "show_timeline", 1),
         (INT, "show_lines", lines), (INT, "tag_name_format", 1), (STR, "tag_priority", "component,service"),
         (INT, "show_opdata", 2)]
    for i, value in enumerate(components or []):
        tag, value = value if isinstance(value, tuple) else ("service" if value in SERVICE_TAGS else "component", value)
        f += [(STR, f"tags.{i}.tag", tag), (INT, f"tags.{i}.operator", 1), (STR, f"tags.{i}.value", value)]
    if components:
        f.append((INT, "evaltype", 2))  # dowolny z tagów
    return widget("problems", x, y, w, h, name, f, ref=True, header=header)


def history(x, y, w, h, name, columns, lines=20, period="now-7d"):
    columns = [(n, i) for n, i in columns if i is not None]
    f = [(INT, "show_lines", lines), (INT, "show_timestamp", 1), (INT, "sortorder", 0),
         (INT, "show_column_header", 1), (INT, "layout", 0),
         (STR, "time_period.from", period), (STR, "time_period.to", "now")]
    for n, (title, itemid) in enumerate(columns):
        f += [(STR, f"columns.{n}.name", title), (ITEMF, f"columns.{n}.itemid", itemid)]
    return widget("itemhistory", x, y, w, h, name, f, ref=True)


def matrix(x, y, w, h, name, hosts, columns):
    """Tabela „Top hosts”: wiersz = węzeł, kolumna = pozycja (po nazwie) z progami/wyróżnieniami."""
    f = [(HOSTF, f"hostids.{i}", hostid(hn)) for i, hn in enumerate(hosts)]
    f += [(INT, "column", 0), (INT, "order", 2), (INT, "show_lines", len(hosts))]
    f += [(STR, "columns.0.name", "Węzeł"), (INT, "columns.0.data", 2)]
    for n, col in enumerate(columns, start=1):
        p = f"columns.{n}."
        f += [(STR, p + "name", col["name"]), (INT, p + "data", 1), (STR, p + "item", col["item"]),
              (INT, p + "decimal_places", col.get("decimals", 0))]
        if col.get("text"):
            f.append((INT, p + "display_value_as", 1))
        if col.get("display"):
            f.append((INT, p + "display", col["display"]))
        for bound in ("min", "max"):
            if col.get(bound) is not None:
                f.append((STR, p + bound, col[bound]))
        if col.get("spark"):
            f += [(STR, p + "sparkline.color", col["spark"]), (INT, p + "sparkline.width", 1),
                  (INT, p + "sparkline.fill", 3), (STR, p + "sparkline.time_period.from", "now-6h"),
                  (STR, p + "sparkline.time_period.to", "now")]
        for i, (value, color) in enumerate(col.get("th", [])):
            f += [(STR, f"columnsthresholds.{n}.threshold.{i}", str(value)),
                  (STR, f"columnsthresholds.{n}.color.{i}", color)]
        for i, (pattern, color) in enumerate(col.get("hl", [])):
            f += [(STR, p + f"highlights.{i}.pattern", pattern), (STR, p + f"highlights.{i}.color", color)]
    return widget("tophosts", x, y, w, h, name, f, ref=True)


def sla_report(x, y, w, h, name, slaid, periods=7):
    return widget("slareport", x, y, w, h, name, [(SLAF, "slaid.0", slaid), (INT, "show_periods", periods)])


def top_triggers(x, y, w, h, name, groupid, period="now-7d"):
    return widget("toptriggers", x, y, w, h, name, [(GROUPF, "groupids.0", groupid), (INT, "show_lines", 8),
                                                     (STR, "time_period.from", period), (STR, "time_period.to", "now")])


def severity_bar(x, y, w, h, groupid):
    f = [(GROUPF, "groupids.0", groupid), (INT, "show_type", 1), (INT, "layout", 0), (INT, "show_timeline", 0)]
    return widget("problemsbysv", x, y, w, h, "Problemy według ważności", f, header=False)


def map_widget(x, y, w, h, name, mapid):
    return widget("map", x, y, w, h, name, [(MAPF, "sysmapid.0", mapid)], ref=True)


# --- mapa sieci -------------------------------------------------------------------------

def icons():
    wanted = ["Router_(96)", "Switch_(96)", "Server_(96)", "Cloud_(96)", "Notebook_(96)",
              "Network_adapter_(96)", "Rackmountable_1U_server_2D_(96)"]
    return {i["name"]: i["imageid"] for i in call("image.get", {"filter": {"name": wanted}, "output": ["name"]})}


def build_map():
    ic = icons()
    hosts = {h["host"]: h["hostid"] for h in call("host.get", {"output": ["host"], "filter": {"host": [
        "router", "switch", "node1", "node2", "vip", "esp32", "qdevice"]}})}
    # układ warstwowy: góra — dostęp i VIP, środek — przełącznik i QDevice, dół — węzły, ESP32 pod nimi;
    # łącza nie przechodzą przez inne elementy, więc etykiety się nie nakładają
    layout = {  # id: (host, ikona, x, y, etykieta, położenie etykiety: 0 dół, 1 lewo, 2 prawo)
        "pc": (None, "Notebook_(96)", 60, 20, "Stacja administratora\nZabbix (VM) 192.168.0.30", 0),
        "router": ("router", "Router_(96)", 470, 20, "{HOST.NAME}\n{HOST.CONN}", 0),
        "vip": ("vip", "Cloud_(96)", 870, 20, "{HOST.NAME}\n{HOST.CONN}", 0),
        "switch": ("switch", "Switch_(96)", 470, 290, "{HOST.NAME}\n{HOST.CONN}\nkorzeń RSTP", 1),
        "qdevice": ("qdevice", "Rackmountable_1U_server_2D_(96)", 870, 290, "{HOST.NAME}\nQNetd {HOST.CONN}:5403", 0),
        "esp32": ("esp32", "Network_adapter_(96)", 470, 455, "{HOST.NAME}\n{HOST.CONN}", 0),
        "node1": ("node1", "Server_(96)", 140, 620, "{HOST.NAME} · {HOST.CONN}", 0),
        "node2": ("node2", "Server_(96)", 800, 620, "{HOST.NAME} · {HOST.CONN}", 0),
    }
    selements = []
    for n, (host, icon, x, y, label, where) in enumerate(layout.values(), start=1):
        el = {"selementid": str(n), "iconid_off": ic.get(icon) or ic["Server_(96)"], "x": x, "y": y,
              "label": label, "label_location": where}
        if host:
            el.update(elementtype=0, elements=[{"hostid": hosts[host]}])
        else:
            el.update(elementtype=4)
        selements.append(el)
    sid = {key: str(n) for n, key in enumerate(layout, start=1)}

    def link(a, b, label, trig=(), color="2E7D32", draw=2):
        lt = [{"triggerid": t, "color": "C62828", "drawtype": 2} for t in trig]
        return {"selementid1": sid[a], "selementid2": sid[b], "label": label, "color": color,
                "drawtype": draw, "linktriggers": lt, "indicator_type": 1 if lt else 0}

    icmp = "Unavailable by ICMP"
    links = [
        link("pc", "switch", "enp6s0 · 1 GbE, Gi1/0/8"),
        link("router", "switch", "LAN 192.168.0.0/24", triggers("router", icmp)),
        link("router", "vip", "usługa", triggers("vip", icmp) + triggers("klaster", "brak VIP"),
             color="43A047", draw=0),
        link("switch", "qdevice", "QNetd TCP 5403", triggers("qdevice", icmp, "QNetd")),
        link("switch", "node1", "eno1 · 1 GbE", triggers("node1", "awaria uplinku", icmp)),
        link("switch", "node2", "eno1 · 1 GbE", triggers("node2", "awaria uplinku", icmp)),
        link("node1", "node2", "kabel 2,5 GbE: DRBD, Corosync link1, VLAN 100",
             triggers("node1", "kabel 2,5G", "replikacja niespójna") + triggers("node2", "kabel 2,5G"),
             color="1565C0"),
        link("switch", "esp32", "API HTTP", triggers("esp32", icmp, "brak odpowiedzi API", "brak linku"), draw=0),
        link("esp32", "node1", "K1 → przycisk zasilania", triggers("esp32", "(K1)"), color="BF360C", draw=4),
        link("esp32", "node2", "K2 → przycisk zasilania", triggers("esp32", "(K2)"), color="BF360C", draw=4),
    ]
    return call("map.create", {"name": MAP_NAME, "width": 1040, "height": 800, "label_type": 0,
                               "label_location": 0, "highlight": 1, "expandproblem": 1,
                               "markelements": 1, "private": 0, "selements": selements,
                               "links": links})["sysmapids"][0]


# --- strony dashboardu ------------------------------------------------------------------

def per_node(key):
    return [(item(n, key), c, n) for n, c in NODES.items()]


def k(key):
    return item("klaster", key)


ROLE_HL = [("^Primary$", OK), ("^Secondary$", INFO), (".", BAD)]
NODE_TILES = [  # siatka stanu węzła: tytuł, klucz zbieracza, progi, wzorce tekstu
    (None, "pcmk.running", GOOD_IS_1, ()),
    ("Rola DRBD", "drbd.role", (), ROLE_HL),
    ("Replikacja", "drbd.ok", GOOD_IS_1, ()),
    ("Kworum", "quorum.quorate", GOOD_IS_1, ()),
    ("Łącze LAN", "corosync.link0", GOOD_IS_1, ()),
    ("Kabel 2,5G", "corosync.link1", GOOD_IS_1, ()),
    ("QDevice", "qdevice.connected", GOOD_IS_1, ()),
    ("Uplink", "rstp.backup_active", GOOD_IS_0, ()),
]


def node_grid(x, y, w, h):
    """Wiersz kafelków na każdy węzeł; pierwszy kafelek ma tytuł = nazwa węzła (stan Pacemakera)."""
    out = []
    for row, n in enumerate(NODES):
        for col, (title, key, th, hl) in enumerate(NODE_TILES):
            out.append(tile(x + col * w, y + row * h, w, h, title or n, item(n, m(key)), th, hl=hl,
                            subtitle=None if title else "Pacemaker"))
    return out


NODE_COLUMNS = [
    {"name": "Rola DRBD", "item": "DRBD: rola", "text": True,
     "hl": [("^Primary$", OK), ("^Secondary$", INFO), (".", BAD)]},
    {"name": "Replikacja", "item": "DRBD: replikacja spójna (Connected, UpToDate/UpToDate)", "th": GOOD_IS_1},
    {"name": "Kworum", "item": "Corosync: kworum", "th": GOOD_IS_1},
    {"name": "Łącze LAN", "item": "Corosync: łącze 0 (LAN) połączone", "th": GOOD_IS_1},
    {"name": "Kabel 2,5G", "item": "Corosync: łącze 1 (kabel 2,5G) połączone", "th": GOOD_IS_1},
    {"name": "QDevice", "item": "QDevice: połączony z QNetd", "th": GOOD_IS_1},
    {"name": "Uplink", "item": "RSTP: ruch przez sąsiada (zapasowy uplink VLAN 100)", "th": GOOD_IS_0},
    {"name": "CPU", "item": "CPU utilization", "display": 6, "spark": N1, "decimals": 1},
]


def page_overview(groupid, mapid, slaid):
    row = [  # kafelki stanu klastra (widok zbiorczy)
        ("Usługa działa na", k("klaster.vip"), NODE_TH),
        ("Ping adresu VIP", k("klaster.vip_ping"), GOOD_IS_1),
        ("Replikacja DRBD", k("klaster.drbd_ok"), GOOD_IS_1),
        ("Kworum", k("klaster.quorum"), GOOD_IS_1),
        ("QDevice", k("klaster.qdevice"), GOOD_IS_1),
        ("Łącza Corosync", k("klaster.links"), OF_TWO),
        ("Węzły online", k("klaster.nodes_online"), OF_TWO),
        ("STONITH", k("klaster.stonith"), GOOD_IS_1),
    ]
    widgets = [tile(9 * i, 0, 9, 2, title, itemid, th) for i, (title, itemid, th) in enumerate(row)]
    widgets += [
        severity_bar(0, 2, 40, 1, groupid),
        map_widget(40, 2, 32, 12, "Sieć labu", mapid),
        problems(0, 3, 40, 7, "Aktywne problemy", groupid, lines=7),
        *node_grid(0, 10, 5, 2),
        graph(0, 14, 24, 6, "Czas odpowiedzi: VIP i węzły", [
            (item("vip", "icmppingsec"), VIPC, "VIP"), (item("node1", "icmppingsec"), N1, "node1"),
            (item("node2", "icmppingsec"), N2, "node2")], fill=1),
        graph(24, 14, 24, 6, "Położenie usługi (1 = node1, 2 = node2)", [
            (k("klaster.vip"), VIPC, "VIP"), (k("klaster.promoted"), PURPLE, "DRBD Promoted")],
            draw=STAIRS, ymin=0, ymax=3, fill=0, period="now-24h"),
        sla_report(48, 14, 24, 6, "Dostępność (SLA, ostatnie dni)", slaid, periods=5),
    ]
    return widgets


def page_cluster(groupid):
    full = [  # tylko pozycje tekstowe i liczby bez mapowania — tabela nie dopisuje „(1)”
        {"name": "Rola DRBD", "item": "DRBD: rola", "text": True, "hl": ROLE_HL},
        {"name": "Połączenie DRBD", "item": "DRBD: stan połączenia", "text": True,
         "hl": [("^Connected$", OK), ("^Sync", WARN), (".", BAD)]},
        {"name": "Dysk lokalny", "item": "DRBD: dysk lokalny", "text": True, "hl": [("^UpToDate$", OK), (".", WARN)]},
        {"name": "Dysk partnera", "item": "DRBD: dysk partnera", "text": True,
         "hl": [("^UpToDate$", OK), (".", WARN)]},
        {"name": "Niezsynchronizowane", "item": "DRBD: dane niezsynchronizowane", "th": [(0, OK), (1, WARN)]},
        {"name": "QDevice", "item": "QDevice: stan", "text": True, "hl": [("^Connected$", OK), (".", BAD)]},
        {"name": "Węzły online", "item": "Pacemaker: węzły online", "th": OF_TWO},
        {"name": "Nieudane akcje", "item": "Pacemaker: nieudane akcje", "th": [(0, OK), (1, WARN)]},
        {"name": "pingd", "item": "Pacemaker: pingd (łączność LAN)", "th": [(0, BAD), (1000, WARN), (2000, OK)]},
        {"name": "Port korzenia", "item": "RSTP: port korzenia", "text": True, "hl": [("^eno1$", OK), (".", WARN)]},
        {"name": "CPU", "item": "CPU utilization", "display": 6, "spark": N1, "decimals": 1},
    ]
    return [
        tile(0, 0, 9, 2, "Koordynator (DC)", k("klaster.dc"), NODE_TH),
        tile(9, 0, 9, 2, "DRBD Promoted", k("klaster.promoted"), NODE_TH),
        tile(18, 0, 9, 2, "Nieudane akcje", k("klaster.failures"), [(0, OK), (1, WARN)]),
        tile(27, 0, 9, 2, "Węzły raportujące", k("klaster.reporting"), OF_TWO),
        tile(36, 0, 9, 2, "Ruch przez sąsiada", k("klaster.uplink"), GOOD_IS_0),
        tile(45, 0, 9, 2, "Ogrodzenia (historia)", item("node1", m("stonith.events")), [(0, OK), (1, INFO)]),
        tile(54, 0, 9, 2, "Zajętość /mnt/drbd", k("klaster.fs_used"), [(0, OK), (80, WARN), (90, BAD)],
             decimals=1),
        tile(63, 0, 9, 2, "Synchronizacja DRBD", k("klaster.sync"), [(0, WARN), (100, OK)], decimals=0),
        matrix(0, 2, 72, 3, "Stan węzłów — szczegóły", ["node1", "node2"], full),
        graph(0, 5, 36, 6, "DRBD: replikacja przez kabel 2,5G", [
            (item("node1", m("drbd.ns")), N1, "node1 wysyła"), (item("node1", m("drbd.nr")), TEAL, "node1 odbiera"),
            (item("node2", m("drbd.ns")), N2, "node2 wysyła"), (item("node2", m("drbd.nr")), PINK, "node2 odbiera")]),
        graph(36, 5, 36, 6, "DRBD: dane niezsynchronizowane", per_node(m("drbd.oos")), ymin=0),
        graph(0, 11, 24, 5, "Corosync: opóźnienie łączy (LAN i kabel 2,5G)", [
            (item("node1", m("corosync.link0_latency")), N1, "node1 LAN"),
            (item("node1", m("corosync.link1_latency")), TEAL, "node1 kabel"),
            (item("node2", m("corosync.link0_latency")), N2, "node2 LAN"),
            (item("node2", m("corosync.link1_latency")), PINK, "node2 kabel")], ymin=0, fill=0),
        graph(24, 11, 24, 5, "Kworum: głosy", per_node(m("quorum.total")), draw=STAIRS, ymin=0, ymax=3, fill=0),
        graph(48, 11, 24, 5, "pingd (łączność z LAN)", per_node(m("pcmk.pingd")), draw=STAIRS, ymin=0,
              ymax=2000, fill=0),
        history(0, 16, 36, 7, "Zmiany położenia usługi (widok każdego węzła)", [
            ("VIP wg node1", item("node1", m("pcmk.vip_node"))), ("VIP wg node2", item("node2", m("pcmk.vip_node"))),
            ("DC wg node1", item("node1", m("pcmk.dc"))), ("DC wg node2", item("node2", m("pcmk.dc")))],
            lines=15, period="now-30d"),
        problems(36, 16, 36, 7, "Problemy klastra", groupid, lines=8,
                 components=["drbd", "pacemaker", "corosync", "qdevice", "usluga"]),
    ]


OT_DEVICES = [("plc0001", N1), ("plc0002", TEAL), ("plc0003", PURPLE)]  # jak OT_DEVICES w provision.py


def page_ot(groupid):
    """Usługa OT (cluster/services/ot/): porty na VIP, napływ pomiarów i zaległości z widoku ot_tempo,
    wielkości procesowe trzech urządzeń z ot_ostatnie, przerwy portów z failover_probe.py --tcp."""
    def quantity(x, column, title, units):
        return graph(x, 8, 24, 6, title, [(item("vip", f"ot.pomiar[{d},{column}]"), c, d) for d, c in OT_DEVICES],
                     fill=0, units=units, legend_columns=1)

    gaps = [(item("failover-probe", f"failover.gap[{t}]"), c, t) for t, c in (("mqtt", TEAL), ("pgsql", PURPLE))]
    widgets = [
        tile(0, 0, 9, 2, "Broker MQTT (1883)", item("vip", "net.tcp.service[tcp,,1883]"), GOOD_IS_1),
        tile(9, 0, 9, 2, "PostgreSQL (5432)", item("vip", "net.tcp.service[tcp,,5432]"), GOOD_IS_1),
        tile(18, 0, 9, 2, "Pomiarów na minutę", item("vip", "ot.tempo.pomiarow"), [(0, MUTED), (1, OK)],
             subtitle="ostatnia minuta"),
        tile(27, 0, 9, 2, "Urządzeń", item("vip", "ot.tempo.urzadzen"), [(0, MUTED), (1, OK)],
             subtitle="raportujących"),
        tile(36, 0, 9, 2, "Maks. opóźnienie zapisu", item("vip", "ot.tempo.max_opoznienie"),
             [(0, OK), (5, WARN), (30, BAD)], decimals=2),
        tile(45, 0, 9, 2, "Średnie opóźnienie", item("vip", "ot.tempo.srednie_opoznienie"),
             [(0, OK), (5, WARN), (30, BAD)], decimals=2),
        tile(54, 0, 9, 2, "Wierszy w historianie", item("vip", "ot.baza.wierszy"), color=MUTED, subtitle="szacunek"),
        tile(63, 0, 9, 2, "Rozmiar tabeli", item("vip", "ot.baza.rozmiar"), color=MUTED, decimals=1),
        graph(0, 2, 36, 6, "Napływ pomiarów (na minutę) i urządzenia raportujące", [
            (item("vip", "ot.tempo.pomiarow"), VIPC, "pomiarów/min"),
            (item("vip", "ot.tempo.urzadzen"), INFO, "urządzeń")], ymin=0, fill=1),
        graph(36, 2, 36, 6, "Opóźnienie zapisu: zaległości po przełączeniu i czas ich opróżniania", [
            (item("vip", "ot.tempo.max_opoznienie"), BAD, "największe"),
            (item("vip", "ot.tempo.srednie_opoznienie"), WARN, "średnie")], ymin=0, fill=1, units="s"),
    ]
    for x, (column, title, units) in zip((0, 24, 48), (("temperatura", "Temperatura", "°C"),
                                                        ("cisnienie", "Ciśnienie", "bar"),
                                                        ("przeplyw", "Przepływ", "m³/h"))):
        widgets.append(quantity(x, column, f"{title} — ostatni pomiar urządzeń", units))
    widgets += [
        graph(0, 14, 36, 5, "Porty usługi na VIP (1 = odpowiada)", [
            (item("vip", "net.tcp.service[tcp,,1883]"), TEAL, "MQTT 1883"),
            (item("vip", "net.tcp.service[tcp,,5432]"), PURPLE, "PostgreSQL 5432")],
            draw=STAIRS, ymin=0, ymax=1, fill=0),
        graph(36, 14, 36, 5, "Rozmiar tabeli pomiary z indeksami", [(item("vip", "ot.baza.rozmiar"), MUTED, "bajtów")],
              ymin=0, fill=1, legend=False),
        problems(0, 19, 36, 7, "Problemy usługi OT", groupid, 8, [("service", "ot"), ("component", "ot")]),
        tile(36, 19, 18, 2, "Ostatnia przerwa: MQTT", gaps[0][0], decimals=2, color=MUTED, empty=NO_GAPS),
        tile(54, 19, 18, 2, "Ostatnia przerwa: PostgreSQL", gaps[1][0], decimals=2, color=MUTED, empty=NO_GAPS),
        graph(36, 21, 36, 5, "Przerwy portów usługi zmierzone co 0,2 s (30 dni)", gaps, draw=POINTS,
              period="now-30d", ymin=0, problems=False, units="s"),
    ]
    return widgets


def page_network(mapid):
    def iface(direction, name):
        word = "odbiór" if direction == "in" else "wysyłanie"
        return [(item(n, f'net.if.{direction}["{name}"]'), c if direction == "in" else (TEAL if n == "node1" else PINK),
                 f"{n} {word}") for n, c in NODES.items()]

    rstp = []
    for col, n in enumerate(NODES):
        x = 46 + 13 * col
        rstp += [tile(x, 0, 13, 3, f"{n}: port korzenia RSTP", item(n, m("rstp.root_port")),
                      hl=[("^eno1$", OK), ("^enp1s0", WARN), (".", BAD)]),
                 tile(x, 3, 13, 3, f"{n}: rola portu VLAN 100", item(n, m("rstp.backup_role")),
                      hl=[("^(Alternate|Designated)$", INFO), ("^Root$", WARN), (".", MUTED)]),
                 tile(x, 6, 13, 3, f"{n}: uplink", item(n, m("rstp.backup_active")), GOOD_IS_0),
                 tile(x, 9, 13, 3, f"{n}: ping", item(n, "icmpping"), GOOD_IS_1)]
    return [map_widget(0, 0, 46, 12, "Sieć labu", mapid)] + rstp + [
        graph(0, 12, 36, 6, "Uplink eno1 (1 GbE)", iface("in", "eno1") + iface("out", "eno1"), fill=1),
        graph(36, 12, 36, 6, "Kabel 2,5 GbE enp1s0: DRBD, Corosync, VLAN 100",
              iface("in", "enp1s0") + iface("out", "enp1s0"), fill=1),
        graph(0, 18, 36, 5, "Zapasowy uplink VLAN 100 (enp1s0.100)",
              iface("in", "enp1s0.100") + iface("out", "enp1s0.100"), fill=1),
        graph(36, 18, 36, 5, "Czas odpowiedzi: router, przełącznik, QDevice, ESP32", [
            (item("router", "icmppingsec"), PURPLE, "router"), (item("switch", "icmppingsec"), INFO, "przełącznik"),
            (item("qdevice", "icmppingsec"), TEAL, "QDevice"), (item("esp32", "icmppingsec"), N2, "ESP32")], fill=0),
        graph(0, 23, 36, 4, "Utrata pakietów ICMP", [
            (item(h, "icmppingloss"), c, h) for h, c in
            (("router", PURPLE), ("switch", INFO), ("qdevice", TEAL), ("esp32", N2), ("vip", VIPC))],
            ymin=0, ymax=100, fill=0),
        graph(36, 23, 36, 4, "QNetd: port 5403", [(item("qdevice", "net.tcp.service[tcp,,5403]"), TEAL, "port")],
              draw=STAIRS, ymin=0, ymax=1, fill=0),
    ]


def page_nodes():
    sysm = [
        {"name": "CPU", "item": "CPU utilization", "display": 6, "spark": N1, "decimals": 1},
        {"name": "Pamięć", "item": "Memory utilization", "display": 6, "spark": PURPLE, "decimals": 1},
        {"name": "Obciążenie", "item": "Load average (1m avg)", "decimals": 2},
        {"name": "Dysk /", "item": "FS [/]: Space: Used, in %", "display": 2, "decimals": 1, "min": "0",
         "max": "100", "th": [(0, OK), (80, WARN), (90, BAD)]},
        {"name": "Czas pracy", "item": "System uptime"},
        {"name": "Ping", "item": "ICMP response time", "display": 6, "spark": TEAL, "decimals": 2},
    ]
    facts = []
    for row, n in enumerate(NODES):
        for col, (title, key, kw) in enumerate((
                ("jądro", KERNEL_KEY, {}),
                ("moduł DRBD", DRBD_VERSION_KEY, {}),
                ("czas pracy", "system.uptime", {}),
                ("procesory", "system.cpu.num", {}),
                ("pamięć RAM", "vm.memory.size[total]", {"decimals": 1}),
                ("agent Zabbix", "agent.ping", {"th": GOOD_IS_1}))):
            facts.append(tile(12 * col, 2 * row, 12, 2, f"{n}: {title}", item(n, key), color=MUTED, **kw))
    return facts + [
        matrix(0, 4, 72, 3, "Zasoby węzłów", ["node1", "node2"], sysm),
        graph(0, 7, 36, 5, "CPU", per_node("system.cpu.util"), ymin=0),
        graph(36, 7, 36, 5, "Pamięć", per_node("vm.memory.util"), ymin=0, ymax=100),
        graph(0, 12, 36, 5, "Obciążenie (1 min)", per_node("system.cpu.load[all,avg1]"), ymin=0),
        graph(36, 12, 36, 5, "System plików / — zajętość", per_node("vfs.fs.dependent.size[/,pused]"),
              ymin=0, ymax=100),
        graph(0, 17, 36, 5, "DRBD: zapis na dysk lokalny", per_node(m("drbd.dw"))),
        graph(36, 17, 36, 5, "Sieć: ruch na eno1 (odbiór)", [
            (item(n, 'net.if.in["eno1"]'), c, n) for n, c in NODES.items()], fill=1),
    ]


def page_stonith(groupid):
    return [
        tile(0, 0, 6, 2, "STONITH", k("klaster.stonith"), GOOD_IS_1),
        tile(6, 0, 6, 2, "Zasoby ogradzające", k("klaster.fencing_ready"), OF_TWO),
        tile(12, 0, 10, 2, "ESP32: link Ethernet", item("esp32", "esp32.link"), hl=[("^up$", OK), (".", BAD)]),
        tile(22, 0, 14, 2, "ESP32: czas pracy", item("esp32", "esp32.uptime"), color=MUTED),
        tile(36, 0, 10, 2, "Firmware", item("esp32", "esp32.firmware"), color=MUTED),
        tile(46, 0, 13, 2, "Przekaźnik K1 (node1)", item("esp32", "esp32.relay[1]"), GOOD_IS_0),
        tile(59, 0, 13, 2, "Przekaźnik K2 (node2)", item("esp32", "esp32.relay[2]"), GOOD_IS_0),
        tile(0, 2, 12, 2, "Impulsy kanału 1", item("esp32", "esp32.seq[1]"), color=MUTED,
             subtitle="od startu ESP32"),
        tile(12, 2, 12, 2, "Impulsy kanału 2", item("esp32", "esp32.seq[2]"), color=MUTED,
             subtitle="od startu ESP32"),
        tile(24, 2, 12, 2, "Ogrodzenia (historia)", item("node1", m("stonith.events")), [(0, OK), (1, INFO)]),
        tile(36, 2, 36, 2, "Ostatnie ogrodzenie", item("node1", m("stonith.last")), color=MUTED),
        graph(0, 4, 36, 5, "Impulsy przekaźników (licznik)", [
            (item("esp32", "esp32.seq[1]"), N1, "kanał 1 → node1"),
            (item("esp32", "esp32.seq[2]"), N2, "kanał 2 → node2")],
            draw=STAIRS, ymin=0, fill=0, period="now-7d"),
        graph(36, 4, 36, 5, "ESP32: czas odpowiedzi ICMP", [(item("esp32", "icmppingsec"), PURPLE, "ESP32")]),
        problems(0, 9, 36, 7, "Problemy STONITH i ESP32", groupid, 8, ["stonith", "stonith-device"]),
        history(36, 9, 36, 7, "Historia ogradzania", [("Zdarzenie", item("node1", m("stonith.last")))],
                period="now-30d"),
    ]


def page_availability(groupid, slaid):
    gaps = [(item("failover-probe", f"failover.gap[{t}]"), c, t) for t, c in (("vip", VIPC), ("node1", N1),
                                                                                ("node2", N2), ("mqtt", TEAL),
                                                                                ("pgsql", PURPLE))]
    return [
        sla_report(0, 0, 72, 6, "SLA „Klaster STONITH” — dostępność dzienna (cel 99,9%)", slaid, periods=7),
        tile(0, 6, 18, 2, "Ostatnia przerwa: VIP", gaps[0][0], decimals=2, color=MUTED, empty=NO_GAPS),
        tile(18, 6, 18, 2, "Ostatnia przerwa: node1", gaps[1][0], decimals=2, color=MUTED, empty=NO_GAPS),
        tile(36, 6, 18, 2, "Ostatnia przerwa: node2", gaps[2][0], decimals=2, color=MUTED, empty=NO_GAPS),
        tile(54, 6, 18, 2, "Utracone pakiety (VIP)", item("failover-probe", "failover.lost[vip]"), color=MUTED,
             empty=NO_GAPS),
        graph(0, 8, 72, 6, "Przerwy w łączności zmierzone co 0,2 s (30 dni)", gaps, draw=POINTS, period="now-30d",
              ymin=0, problems=False),
        history(0, 14, 36, 8, "Dziennik pomiarów (tools/failover_probe.py)",
                [("Zdarzenie", item("failover-probe", "failover.event"))], lines=30, period="now-30d"),
        top_triggers(36, 14, 36, 8, "Najczęstsze problemy (7 dni)", groupid),
    ]


def main():
    groupid = call("hostgroup.get", {"filter": {"name": GROUP}, "output": ["groupid"]})[0]["groupid"]
    slaid = call("sla.get", {"filter": {"name": SLA}, "output": ["slaid"]})[0]["slaid"]
    old = call("map.get", {"filter": {"name": MAP_NAME}, "output": ["sysmapid"]})
    if old:
        call("map.delete", [x["sysmapid"] for x in old])
    mapid = build_map()
    print(f"  mapa „{MAP_NAME}”: {mapid}")
    pages = [("Przegląd", page_overview(groupid, mapid, slaid)), ("Klaster", page_cluster(groupid)),
             ("Usługa OT", page_ot(groupid)), ("Sieć", page_network(mapid)), ("Węzły", page_nodes()),
             ("STONITH", page_stonith(groupid)), ("Dostępność", page_availability(groupid, slaid))]
    params = {"display_period": 60, "auto_start": 0, "private": 0,
              "pages": [{"name": name, "widgets": [w for w in widgets if w]} for name, widgets in pages]}
    # aktualizacja w miejscu: strony i widżety są zastępowane, a identyfikator (adres) zostaje
    old = call("dashboard.get", {"filter": {"name": DASHBOARD}, "output": ["dashboardid"]})
    if old:
        dashboardid = old[0]["dashboardid"]
        call("dashboard.update", {"dashboardid": dashboardid, **params})
    else:
        dashboardid = call("dashboard.create", {"name": DASHBOARD, **params})["dashboardids"][0]
    print(f"  dashboard „{DASHBOARD}”: http://192.168.0.30:8080/zabbix.php?action=dashboard.view"
          f"&dashboardid={dashboardid}")
    for missing in _missing:
        print(f"  uwaga: brak pozycji {missing} — widżet pominięty")


if __name__ == "__main__":
    main()
