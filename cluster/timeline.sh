#!/usr/bin/env bash
# Oś czasu zdarzeń klastra z dziennika tego węzła (root, tylko odczyt).
#
#   cluster/timeline.sh "2026-10-04 00:00" "2026-10-04 08:00"
#
# Wypisuje wiersze „czas  węzeł  składnik  zdarzenie” z dziennika systemd: ogradzanie,
# operacje na zasobach (start/stop/promote/demote i ich wynik), łącza i członkostwo Corosync,
# kworum, QDevice, stany DRBD, link kart sieciowych, zatrzymania i starty usług klastra
# (np. przez needrestart) oraz restarty systemu. Wynik z obu węzłów można połączyć:
#   sort -m <(ssh node1 timeline.sh A B) <(ssh node2 timeline.sh A B)
set -euo pipefail
since="${1:?podaj początek, np. \"2026-10-04 00:00\"}"
until="${2:-now}"
node="$(hostname -s)"

# cały dziennik okna (filtry -u/-t różnych pól journalctl łączy przez „i”), wybór w awk
journalctl --since "$since" --until "$until" --no-pager -o short-iso-precise 2>/dev/null \
| awk -v node="$node" '
    function emit(component, text) {
        sub(/^[^ ]+ /, "", text)                      # usuń nazwę hosta z wiersza dziennika
        printf "%s  %-6s %-10s %s\n", substr($1, 1, 23), node, component, text
    }
    { line = $0; sub(/^[^ ]+ [^ ]+ /, "", line) }     # bez czasu i hosta
    /pacemaker-fenced.*(Operation .* targeting|[Ff]enc(e|ing) .*(succeeded|failed|OK|Error)|Requesting peer fencing)/ { emit("fencing", line); next }
    /pacemaker-controld.*Result of (start|stop|promote|demote) operation for/                  { emit("zasób", line); next }
    # przejścia co 15 min (cluster-recheck-interval) bez żadnej akcji to szum
    /State transition (S_IDLE -> S_POLICY_ENGINE|S_TRANSITION_ENGINE -> S_IDLE|S_POLICY_ENGINE -> S_TRANSITION_ENGINE)/ { next }
    /pacemaker-controld.*(State transition S_|Node .* state is now (lost|member))/            { emit("pacemaker", line); next }
    /corosync.*(link: host: [0-9]+ link: [0-9]+ is (up|down)|Members (joined|left)|quorum|Quorum)/ { emit("corosync", line); next }
    /corosync-qdevice.*(Connect|connect|Disconnect|vote)/                                       { emit("qdevice", line); next }
    /kernel:.*(NIC Link is|drbd r0.*(conn\(|role\(|disk\(|pdsk\()|Booting Linux)/             { emit("jądro", line); next }
    /systemd\[1\]: (Stopping|Started|Stopped) (corosync|pacemaker|pcsd|corosync-qdevice|openvswitch|ovs-vswitchd)/ { emit("usługa", line); next }
    /cluster-panel/                                                                              { emit("panel", line); next }
    /fence_esp32.*(START akcji (off|on|reboot)|WYNIK|wynik)/                                   { emit("esp32", line); next }
  '
