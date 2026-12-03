#!/usr/bin/env bash
# Priorytet RSTP mostka br0 poza zarządzaniem netplana (root, na każdym węźle).
#
# netplan przy starcie (netplan-ovs-cleanup.service) i przy każdym `netplan apply` usuwa
# wszystkie ustawienia OVS oznaczone w external-ids jako netplan/..., a potem odtwarza je
# po kolei: najpierw rstp_enable=true, dopiero później other-config:rstp-priority. Przez tę
# chwilę węzeł ma domyślny priorytet 32768 — lepszy niż 32769 przełącznika Cisco — więc
# ogłasza się korzeniem i przełącznik przebudowuje drzewo. Porty bez RSTP (router, QDevice,
# ESP32) czekają wtedy 2 × forward-delay = 30 s: 4.10.2026 przy starcie node2 cała sieć
# labu zniknęła na 30 s, node1 stracił QDevice i kworum, VIP nie działał 42 s.
#
# Wartość wpisana bezpośrednio do bazy OVS (bez znacznika netplan/) przetrwa restart
# i nie jest czyszczona. Plik 01-br0.yaml nie może zawierać rstp-priority.
# Skrypt nie zmienia ruchu: priorytet ma już tę wartość, zmienia się tylko znacznik.
set -euo pipefail
prio="${1:-61440}"
yaml=/etc/netplan/01-br0.yaml

if grep -q "^ *rstp-priority:" "$yaml"; then
    echo "BŁĄD: $yaml nadal ustawia rstp-priority — usuń ten wiersz (nowa wersja w cluster/network/)" >&2
    exit 1
fi
# jedna transakcja: wartość zostaje, znika tylko znacznik netplana
ovs-vsctl set Bridge br0 other-config:rstp-priority="$prio" \
    -- remove Bridge br0 external-ids netplan/other-config/rstp-priority
echo "br0: rstp-priority=$(ovs-vsctl get Bridge br0 other-config:rstp-priority)," \
     "znacznik netplana: $(ovs-vsctl get Bridge br0 external-ids | grep -o 'netplan/other-config/rstp-priority' || echo brak)"
