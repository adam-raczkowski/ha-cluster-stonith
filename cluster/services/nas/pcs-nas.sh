#!/usr/bin/env bash
# Etap 1 usług — zasoby NAS w Pacemakerze: NFSv4, Samba, restic REST (root, JEDEN węzeł).
#
# Wymaga install-node.sh na obu węzłach i init-data.sh na węźle Primary. Jak stonith-setup.sh:
# zmiany powstają w kopii CIB (shadow), skrypt pokazuje różnice i symulację przejścia
# (crm_simulate), a do klastra trafiają jednym atomowym cib-push po potwierdzeniu.
#
# Zasoby (grupa g_nas, kolejno): nas_nfs → nas_export_dane → nas_samba → nas_restic.
# Grupa działa razem z adresem VIP (a więc z DRBD Primary i systemem plików) i startuje po nim:
#   promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_nas
#
# Użycie:  pcs-nas.sh [--dry-run] [--simulate] [--yes]
#   --dry-run   przygotuj kopię CIB, pokaż różnice i symulację, nie wypychaj
#   --simulate  jak --dry-run, ale bez sprawdzania pakietów (podgląd na węźle bez instalacji;
#               pcs tworzy zasoby z --force, bo agenty systemd jeszcze nie istnieją)
#   --yes       nie pytaj o potwierdzenie
set -euo pipefail

VIP=192.168.0.50
LAN=192.168.0.0/24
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

# --- warunki wstępne (tylko odczyt) ---
[[ $EUID -eq 0 ]] || die "uruchom jako root"
pcs resource config ClusterVIP >/dev/null 2>&1 || die "brak zasobu ClusterVIP"
pcs resource config g_nas >/dev/null 2>&1 && die "grupa g_nas już istnieje"
FORCE=()
if (( SIMULATE )); then
    FORCE=(--force)
    echo "(symulacja: bez sprawdzania pakietów)"
else
    for unit in nfs-server smbd restic-rest; do
        systemctl cat "$unit" >/dev/null 2>&1 || die "brak unitu $unit — uruchom install-node.sh"
        [[ "$(systemctl is-enabled "$unit" 2>/dev/null)" != enabled ]] \
            || die "$unit włączony w systemd — ma go uruchamiać tylko Pacemaker"
    done
fi

# --- kopia CIB (shadow) ---
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
pcs cluster cib "$WORK/original.xml"
cp "$WORK/original.xml" "$WORK/new.xml"
PCS=(pcs -f "$WORK/new.xml")

"${PCS[@]}" resource create nas_nfs ocf:heartbeat:nfsserver \
    nfs_shared_infodir=/mnt/drbd/.nfs nfs_ip="$VIP" \
    op monitor interval=10s timeout=20s --group g_nas "${FORCE[@]}"
"${PCS[@]}" resource create nas_export_dane ocf:heartbeat:exportfs \
    directory=/mnt/drbd/dane clientspec="$LAN" fsid=1 \
    options=rw,sync,no_subtree_check,root_squash unlock_on_stop=1 \
    op monitor interval=10s timeout=20s --group g_nas "${FORCE[@]}"
"${PCS[@]}" resource create nas_samba systemd:smbd \
    op monitor interval=15s timeout=30s --group g_nas "${FORCE[@]}"
"${PCS[@]}" resource create nas_restic systemd:restic-rest \
    op monitor interval=15s timeout=30s --group g_nas "${FORCE[@]}"
"${PCS[@]}" constraint colocation add g_nas with ClusterVIP INFINITY
# shellcheck disable=SC1010  # „then” to argument pcs, nie słowo kluczowe powłoki
"${PCS[@]}" constraint order start ClusterVIP then start g_nas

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
echo "OK. Stan: pcs status; test: showmount -e $VIP, smbclient -L $VIP, curl http://$VIP:8000/"
