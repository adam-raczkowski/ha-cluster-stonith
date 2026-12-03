#!/usr/bin/env bash
# Usługa OT — Mosquitto, PostgreSQL 18 i kolektor historiana w Pacemakerze (root, JEDEN węzeł).
#
# Wymaga install-node.sh na obu węzłach i init-data.sh na węźle Primary. Jak pcs-nas.sh:
# zmiany w kopii CIB, podgląd różnic i symulacja (crm_simulate), wypchnięcie po potwierdzeniu.
#
# Zasoby (grupa g_ot, kolejno): ot_pgsql → ot_mosquitto → ot_collector. Grupa działa razem
# z adresem VIP (broker nasłuchuje na VIP); ten skrypt tworzy pierwotną kolejność
#   promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_ot
# a od 18.10.2026 PO NIM uruchamia się pcs-vip-po-ot.sh (VIP po grupie — poprawka po A3-1).
# PostgreSQL ma tu jeden zasób (ot_pgsql); etap 2 (app_pgsql) nie może działać równolegle —
# Radicale z etapu 2 dołącza wtedy do g_ot zamiast własnej grupy.
#
# Użycie:  pcs-ot.sh [--dry-run] [--simulate] [--yes]   (opcje jak w pcs-nas.sh)
set -euo pipefail

DRY_RUN=0 SIMULATE=0 ASSUME_YES=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --simulate) DRY_RUN=1 SIMULATE=1 ;;
        --yes) ASSUME_YES=1 ;;
        *) echo "nieznana opcja: $arg" >&2; exit 2 ;;
    esac
done
die() { echo "BŁĄD: $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "uruchom jako root"
pcs resource config ClusterVIP >/dev/null 2>&1 || die "brak zasobu ClusterVIP"
pcs resource config g_ot >/dev/null 2>&1 && die "grupa g_ot już istnieje"
pcs resource config app_pgsql >/dev/null 2>&1 \
    && die "PostgreSQL jest już zasobem app_pgsql (etap 2) — usuń go, ot_pgsql go zastępuje"
FORCE=()
if (( SIMULATE )); then
    FORCE=(--force)
    echo "(symulacja: bez sprawdzania pakietów)"
else
    for unit in postgresql@18-main mosquitto ot-collector; do
        systemctl cat "$unit" >/dev/null 2>&1 || die "brak unitu $unit — uruchom install-node.sh"
        [[ "$(systemctl is-enabled "$unit" 2>/dev/null)" != enabled ]] \
            || die "$unit włączony w systemd — ma go uruchamiać tylko Pacemaker"
    done
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
pcs cluster cib "$WORK/original.xml"
cp "$WORK/original.xml" "$WORK/new.xml"
PCS=(pcs -f "$WORK/new.xml")

# PostgreSQL: dłuższy limit stopu — przy zatrzymaniu baza kończy zapis punktu kontrolnego
"${PCS[@]}" resource create ot_pgsql systemd:postgresql@18-main \
    op start timeout=120s op stop timeout=120s op monitor interval=15s timeout=30s \
    --group g_ot "${FORCE[@]}"
# Mosquitto: przy stopie zapisuje bazę trwałości (sesje i kolejki) na DRBD
"${PCS[@]}" resource create ot_mosquitto systemd:mosquitto \
    op start timeout=60s op stop timeout=60s op monitor interval=15s timeout=30s \
    --group g_ot "${FORCE[@]}"
"${PCS[@]}" resource create ot_collector systemd:ot-collector \
    op start timeout=30s op stop timeout=45s op monitor interval=15s timeout=30s \
    --group g_ot "${FORCE[@]}"
"${PCS[@]}" constraint colocation add g_ot with ClusterVIP INFINITY
# shellcheck disable=SC1010  # „then” to argument pcs, nie słowo kluczowe powłoki
"${PCS[@]}" constraint order start ClusterVIP then start g_ot

echo "--- różnice w CIB"
crm_diff --original "$WORK/original.xml" --new "$WORK/new.xml" --no-version || true
echo "--- symulacja przejścia (crm_simulate na kopii CIB)"
crm_simulate --xml-file "$WORK/new.xml" --simulate 2>/dev/null \
    | sed -n '/Transition Summary/,/Executing Cluster Transition/p' | grep -v "Executing Cluster"
crm_verify --xml-file "$WORK/new.xml" && echo "crm_verify: konfiguracja poprawna"
active="$(crm_resource --resource ClusterVIP --locate 2>/dev/null | awk '{print $NF}')"
if [[ -n $active ]]; then
    echo "--- symulacja awarii węzła $active (ogrodzenie i przeniesienie usług)"
    crm_simulate --xml-file "$WORK/new.xml" --simulate --node-fail "$active" 2>/dev/null \
        | sed -n '/Transition Summary/,/Executing Cluster Transition/p' | grep -v "Executing Cluster"
fi

(( DRY_RUN )) && { echo "(--dry-run: nic nie wypchnięto)"; exit 0; }
if (( ! ASSUME_YES )); then
    read -rp "Wypchnąć zmiany do klastra? [tak/N] " answer
    [[ $answer == tak ]] || die "przerwano"
fi
pcs cluster cib-push "$WORK/new.xml" diff-against="$WORK/original.xml"
echo "OK. Stan: pcs status; test: mosquitto_sub -h 192.168.0.50 -u plc -P HASŁO -t 'zaklad/#' -C 1," \
     "psql -h 192.168.0.50 -U historian -c 'SELECT * FROM ot_tempo'"
