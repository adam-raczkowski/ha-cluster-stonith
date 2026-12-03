#!/usr/bin/env bash
# Etap 2 usług — PostgreSQL 18 i Radicale w Pacemakerze (root, JEDEN węzeł).
#
# Wymaga install-node.sh na obu węzłach i init-data.sh na węźle Primary. Jak pcs-nas.sh:
# zmiany w kopii CIB, podgląd różnic i symulacja (crm_simulate), wypchnięcie po potwierdzeniu.
#
# Zasoby (grupa g_app): app_pgsql → app_radicale. Grupa działa razem z adresem VIP
# i startuje po nim, niezależnie od grupy NAS:
#   promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_app
#
# Użycie:  pcs-app.sh [--dry-run] [--simulate] [--yes]   (opcje jak w pcs-nas.sh)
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
pcs resource config g_app >/dev/null 2>&1 && die "grupa g_app już istnieje"
FORCE=()
if (( SIMULATE )); then
    FORCE=(--force)
    echo "(symulacja: bez sprawdzania pakietów)"
else
    for unit in postgresql@18-main radicale; do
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
"${PCS[@]}" resource create app_pgsql systemd:postgresql@18-main \
    op start timeout=120s op stop timeout=120s op monitor interval=15s timeout=30s \
    --group g_app "${FORCE[@]}"
"${PCS[@]}" resource create app_radicale systemd:radicale \
    op monitor interval=15s timeout=30s --group g_app "${FORCE[@]}"
"${PCS[@]}" constraint colocation add g_app with ClusterVIP INFINITY
# shellcheck disable=SC1010  # „then” to argument pcs, nie słowo kluczowe powłoki
"${PCS[@]}" constraint order start ClusterVIP then start g_app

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
echo "OK. Stan: pcs status; test: psql -h 192.168.0.50 -U adam postgres, curl http://192.168.0.50:5232/"
