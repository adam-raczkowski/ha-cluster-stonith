# -*- coding: utf-8 -*-
"""Stan klastra przez SSH (cluster/cluster-panel na węzłach) i jego ocena.

Parsery wyjścia crm_mon, corosync-quorumtool, corosync-qdevice-tool i /proc/drbd
oraz ocena klastra nie zależą od Qt.
"""

import os
import re
import subprocess
import xml.etree.ElementTree as ET

from .fmt import COLOR_OFF, COLOR_ON, COLOR_UNKNOWN, first_line

SECTION_START_RE = re.compile(r"^=== (\S+)$")
SECTION_END_RE = re.compile(r"^=== rc (\S+) (\d+)$")
DRBD_DEVICE_RE = re.compile(r"^\s*(\d+): cs:(\S+)(?: ro:([^/\s]+)/(\S+))?(?: ds:([^/\s]+)/(\S+))?")
DRBD_SYNCING = ("SyncSource", "SyncTarget", "PausedSyncS", "PausedSyncT", "WFBitMapS",
                "WFBitMapT", "WFSyncUUID", "StartingSyncS", "StartingSyncT")
SSH_TIMEOUT_S = 30  # status: do 10 s na każde polecenie, zwykle < 0,1 s
ACTION_TIMEOUT_S = 300  # akcje pcs (zatrzymanie klastra przenosi zasoby, fence czeka na impuls)

# Ocena klastra: poziom → (kolor, werdykt)
LEVELS = {0: (COLOR_ON, "SPRAWNY"), 1: (COLOR_UNKNOWN, "UWAGA"), 2: (COLOR_OFF, "PROBLEM")}


class ClusterError(Exception):
    pass


def ssh_command(address, user, key, remote):
    """ssh do polecenia panelu na węźle (cluster/cluster-panel jako wymuszone polecenie)."""
    control = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "stonith-panel-%C")
    return ["ssh", "-i", key, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "ConnectTimeout=3", "-o", "ServerAliveInterval=5",
            "-o", "ServerAliveCountMax=2", "-o", "StrictHostKeyChecking=accept-new",
            # jedno trwałe połączenie na węzeł — bez logowania do sshd przy każdym odczycie
            "-o", "ControlMaster=auto", "-o", "ControlPath=" + control,
            "-o", "ControlPersist=60",
            "%s@%s" % (user, address), remote]


def fetch_cluster(address, user, key):
    """Sekcje stanu z węzła: {nazwa: (kod wyjścia, tekst)}. Błąd SSH → ClusterError."""
    try:
        result = subprocess.run(ssh_command(address, user, key, "status"),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=SSH_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ClusterError("SSH: %s" % error)
    sections = parse_sections(result.stdout)
    if not sections:
        lines = result.stderr.strip().splitlines()
        raise ClusterError("SSH: %s" % (lines[-1] if lines else "kod wyjścia %d" % result.returncode))
    return sections


def run_panel_command(address, user, key, command):
    """Akcja cluster-panel na węźle: (kod wyjścia, wyjście). Błąd SSH → ClusterError."""
    try:
        result = subprocess.run(ssh_command(address, user, key, command),
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=ACTION_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ClusterError("SSH: %s" % error)
    if parse_sections(result.stdout):
        # dawny skrypt cluster-status ignoruje żądane polecenie i zawsze zwraca stan
        raise ClusterError("na węźle jest skrypt tylko do odczytu — zainstaluj cluster/cluster-panel "
                           "(README: „Panel GUI”)")
    if result.returncode == 255 and not result.stdout:
        raise ClusterError("SSH: %s" % first_line(result.stderr))
    return result.returncode, (result.stdout + result.stderr).strip()


def parse_sections(text):
    """Wyjście cluster-status → {nazwa: (kod wyjścia, tekst)}."""
    sections, name, lines = {}, None, []
    for line in text.splitlines():
        if name is None:
            match = SECTION_START_RE.match(line)
            if match:
                name, lines = match.group(1), []
            continue
        match = SECTION_END_RE.match(line)
        if match and match.group(1) == name:
            sections[name] = (int(match.group(2)), "\n".join(lines))
            name = None
        else:
            lines.append(line)
    return sections


def parse_quorum(text):
    """corosync-quorumtool -s → słownik albo None (Corosync nie działa)."""
    fields = {}
    for line in text.splitlines():
        name, separator, value = line.partition(":")
        if separator and name and not name.startswith(" "):
            fields.setdefault(name.strip(), value.strip())
    if "Quorate" not in fields:
        return None

    def number(name):
        try:
            return int(fields.get(name, "").split()[0])
        except (IndexError, ValueError):
            return None

    return {"quorate": fields["Quorate"] == "Yes", "expected": number("Expected votes"),
            "total": number("Total votes"), "quorum": number("Quorum"),
            "flags": fields.get("Flags", "").split()}


def parse_qdevice(text):
    """corosync-qdevice-tool -s → (stan połączenia z QNetd albo None, nazwa klastra albo None)."""
    state = re.search(r"^State:\s+(.+?)\s*$", text, re.MULTILINE)
    name = re.search(r"^Cluster name:\s+(\S+)", text, re.MULTILINE)
    return (state.group(1) if state else None), (name.group(1) if name else None)


def parse_drbd(text):
    """/proc/drbd (8.4) → lista urządzeń: połączenie, role, dyski, oos (KiB), postęp synchronizacji."""
    devices = []
    for line in text.splitlines():
        match = DRBD_DEVICE_RE.match(line)
        if match:
            devices.append({"minor": int(match.group(1)), "cs": match.group(2),
                            "role": match.group(3), "peer_role": match.group(4),
                            "disk": match.group(5), "peer_disk": match.group(6),
                            "oos": None, "sync": None})
        elif devices:
            oos = re.search(r"\boos:(\d+)", line)
            if oos:
                devices[-1]["oos"] = int(oos.group(1))
            sync = re.search(r"sync'ed:\s*([\d.]+)%", line)
            if sync:
                devices[-1]["sync"] = float(sync.group(1))
    return devices


def parse_crm_mon(text):
    """crm_mon -1 --output-as=xml → słownik. Pacemaker nie działa → ValueError z opisem."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise ValueError(first_line(text))
    summary = root.find("summary")
    if summary is None:
        error = root.find("status/errors/error")
        status = root.find("status")
        if error is not None and error.text:
            raise ValueError(error.text.strip())
        raise ValueError(status.get("message") if status is not None else "brak podsumowania")
    dc = summary.find("current_dc")
    options = summary.find("cluster_options")
    nodes = {}
    for node in root.iterfind("nodes/node"):
        nodes[node.get("name")] = {key: node.get(key) == "true" for key in (
            "online", "standby", "maintenance", "unclean", "is_dc", "pending")}
    resources = {}
    for resource in root.iter("resource"):
        entry = resources.setdefault(resource.get("id"), {"placements": [], "failed": False,
                                                          "managed": True})
        entry["placements"].append((resource.get("role"),
                                    [n.get("name") for n in resource.findall("node")]))
        entry["failed"] |= resource.get("failed") == "true"
        entry["managed"] &= resource.get("managed") != "false"
    return {"dc": dc.get("name") if dc is not None and dc.get("present") == "true" else None,
            "with_quorum": dc is not None and dc.get("with_quorum") == "true",
            "stonith_enabled": options is not None and options.get("stonith-enabled") == "true",
            "maintenance_mode": options is not None and options.get("maintenance-mode") == "true",
            "nodes": nodes, "resources": resources,
            "failures": [dict(f.attrib) for f in root.iterfind("failures/failure")]}


def cluster_snapshot(sections):
    """Sekcje cluster-status → stan klastra widziany z jednego węzła."""
    def text(name):
        return sections.get(name, (None, ""))[1]

    snapshot = {"host": text("host").strip(), "crm": None, "crm_error": None}
    try:
        snapshot["crm"] = parse_crm_mon(text("crm_mon"))
    except ValueError as error:
        snapshot["crm_error"] = str(error)
    snapshot["quorum"] = parse_quorum(text("quorum"))
    snapshot["quorum_error"] = first_line(text("quorum"))
    snapshot["qdevice"], snapshot["cluster_name"] = parse_qdevice(text("qdevice"))
    snapshot["qdevice_error"] = first_line(text("qdevice"))
    snapshot["drbd"] = parse_drbd(text("drbd"))
    return snapshot


def cluster_view(snapshots):
    """Widok Pacemakera: z węzła będącego DC, inaczej z dowolnego z działającym crm_mon."""
    views = [s for s in snapshots.values() if isinstance(s, dict) and s["crm"] is not None]
    for snapshot in views:
        if snapshot["crm"]["dc"] == snapshot["host"]:
            return snapshot
    return views[0] if views else None


def assess(snapshots):
    """Ocena klastra z migawek {węzeł: stan | wyjątek}: (poziom, [(poziom, opis)]).

    Poziom 0 = sprawny, 1 = uwaga (np. brak STONITH, węzeł wyłączony), 2 = problem
    (brak kworum, zerwana replikacja, błędy zasobów).
    """
    issues = []

    def add(level, text):
        issues.append((level, text))

    good = {}
    for node, snapshot in sorted(snapshots.items()):
        if isinstance(snapshot, dict):
            good[node] = snapshot
        else:
            add(1, "node%d: brak danych o klastrze (%s)" % (node, snapshot))
    if not good:
        add(2, "brak danych o klastrze z żadnego węzła")

    # zatrzymany stos klastra na jednym węźle to stan zdegradowany (np. celowe „Zatrzymaj
    # klaster”), dopóki drugi węzeł ma kworum; bez kworum nigdzie — klaster nie działa
    operating = any(s["quorum"] is not None and s["quorum"]["quorate"] for s in good.values())
    stopped_level = 1 if operating else 2
    for node, s in sorted(good.items()):
        quorum = s["quorum"]
        if quorum is None:
            add(stopped_level, "node%d: Corosync nie działa (%s)" % (node, s["quorum_error"]))
        elif not quorum["quorate"]:
            add(2, "node%d: BRAK KWORUM (%s z %s głosów)" % (node, quorum["total"],
                                                          quorum["expected"]))
        if quorum is None:
            pass  # bez Corosync QDevice też nie działa — jedna uwaga wystarczy
        elif s["qdevice"] is None:
            add(1, "node%d: QDevice nie działa (%s)" % (node, s["qdevice_error"]))
        elif s["qdevice"] != "Connected":
            add(1, "node%d: QDevice — %s" % (node, s["qdevice"]))
        if s["crm"] is None:
            add(stopped_level, "node%d: Pacemaker — %s" % (node, s["crm_error"]))
        if not s["drbd"]:
            add(1, "node%d: brak urządzeń w /proc/drbd" % node)
        for device in s["drbd"]:
            name = "node%d drbd%d" % (node, device["minor"])
            if device["cs"] in DRBD_SYNCING:
                progress = "%.1f%%" % device["sync"] if device["sync"] is not None else device["cs"]
                add(1, "%s: synchronizacja (%s)" % (name, progress))
            elif device["cs"] == "StandAlone":
                add(2, "%s: StandAlone — replikacja wyłączona, możliwy split-brain" % name)
            elif device["cs"] != "Connected":
                add(1, "%s: %s — brak połączenia z partnerem" % (name, device["cs"]))
            elif device["disk"] != "UpToDate" or device["peer_disk"] != "UpToDate":
                add(1, "%s: dyski %s/%s" % (name, device["disk"], device["peer_disk"]))
    primaries = [n for n, s in good.items() if any(d["role"] == "Primary" for d in s["drbd"])]
    if len(primaries) > 1:
        add(2, "DRBD Primary na obu węzłach — split-brain")

    view = cluster_view(good)
    if view is not None:
        crm = view["crm"]
        if not crm["with_quorum"]:
            add(2, "Pacemaker: partycja bez kworum")
        for name, node in sorted(crm["nodes"].items()):
            if node["unclean"]:
                add(2, "%s: stan nieczysty (unclean) — wymaga ogrodzenia" % name)
            elif not node["online"]:
                add(1, "%s: offline w Pacemakerze" % name)
            elif node["standby"]:
                add(1, "%s: standby" % name)
            if node["maintenance"]:
                add(1, "%s: tryb konserwacji węzła" % name)
        if not crm["stonith_enabled"]:
            add(1, "STONITH wyłączony (stonith-enabled=false) — brak ochrony przed split-brainem")
        if crm["maintenance_mode"]:
            add(1, "klaster w trybie konserwacji (maintenance-mode)")
        for failure in crm["failures"]:
            add(2, "błąd operacji %s na %s: %s" % (
                failure.get("op_key"), failure.get("node"),
                failure.get("exitreason") or failure.get("exitstatus")))
        for resource_id, resource in crm["resources"].items():
            if resource["failed"]:
                add(2, "zasób %s w stanie błędu" % resource_id)
            elif all(role == "Stopped" for role, _ in resource["placements"]):
                add(1, "zasób %s zatrzymany" % resource_id)
            if not resource["managed"]:
                add(1, "zasób %s niezarządzany (unmanaged)" % resource_id)
    issues.sort(key=lambda issue: -issue[0])  # najpierw problemy, potem uwagi
    return max((level for level, _ in issues), default=0), issues


def data_consistency(snapshots):
    """Spójność danych DRBD jednym zdaniem: (kolor, opis)."""
    devices = [s["drbd"][0] for s in snapshots.values() if isinstance(s, dict) and s["drbd"]]
    if not devices:
        return COLOR_UNKNOWN, "nieznana — brak danych DRBD"
    if any(d["cs"] == "StandAlone" for d in devices):
        return COLOR_OFF, "ZAGROŻONA — replikacja wyłączona (StandAlone), możliwy split-brain"
    syncing = [d for d in devices if d["cs"] in DRBD_SYNCING]
    if syncing:
        progress = syncing[0]["sync"]
        return COLOR_UNKNOWN, "SYNCHRONIZACJA%s — kopia docelowa jeszcze niespójna" % (
            " %.1f%%" % progress if progress is not None else "")
    if all(d["cs"] == "Connected" and d["disk"] == d["peer_disk"] == "UpToDate" for d in devices):
        return COLOR_ON, "SPÓJNE — obie kopie UpToDate, replikacja Connected"
    if all(d["cs"] == "Connected" for d in devices):
        return COLOR_UNKNOWN, "NIEPEŁNA — dyski %s" % ", ".join(
            "%s/%s" % (d["disk"], d["peer_disk"]) for d in devices)
    return COLOR_UNKNOWN, "BEZ REPLIKACJI — %s; dane aktualne tylko na jednym węźle" % (
        ", ".join(sorted({d["cs"] for d in devices})))


def resources_text(crm):
    """Zasoby Pacemakera jednym wierszem: „DRBD_r0: Promoted node1, Unpromoted node2 · …”."""
    order = {"Promoted": 0, "Started": 1, "Unpromoted": 2}
    parts = []
    for resource_id, resource in crm["resources"].items():
        placements = sorted(resource["placements"], key=lambda p: (order.get(p[0], 3), p[1]))
        parts.append("%s: %s" % (resource_id, ", ".join(
            "%s %s" % (role, "/".join(nodes)) if nodes else str(role)
            for role, nodes in placements)))
    return " · ".join(parts) if parts else "brak skonfigurowanych zasobów"
