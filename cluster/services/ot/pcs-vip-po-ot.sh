#!/usr/bin/env bash
# Usługa OT: adres VIP startuje PO grupie g_ot (poprawka po przebiegu A3-1, 18.10.2026). Root, JEDEN węzeł.
#
#   było:   promote DRBD_r0-clone → DRBD_FS → ClusterVIP → g_ot
#   będzie: promote DRBD_r0-clone → DRBD_FS → g_ot (ot_pgsql → ot_mosquitto → ot_collector) → ClusterVIP
#
# Powód: przy przeniesieniu urządzenia łączyły się z brokerem, zanim kolektor wznowił sesję, a broker
# potwierdzał im pomiary, których nie dostarczał do przywróconej sesji (A3-1: 369 utraconych). Z VIP
# na końcu urządzenia docierają do brokera dopiero, gdy kolektor odbiera (gotowość = SUBACK, Type=notify),
# a przy zatrzymaniu VIP znika pierwszy — po nim kolektor zapisuje resztę i dopiero wtedy stają broker
# i baza. Awaria OT nadal przenosi cały stos (decyzja 18.10.2026: kolokacja z wpływem bez zmian).
#
# Wymaga na OBU węzłach (install-node.sh): sysctl-vip.conf (net.ipv4.ip_nonlocal_bind=1 — broker
# i PostgreSQL wiążą gniazda z VIP, zanim on istnieje) i kolektora z Type=notify.
#
# Użycie: pcs-vip-po-ot.sh [--dry-run] [--simulate] [--yes]
#   --dry-run   kopia CIB, różnice, crm_verify, symulacje; bez wypchnięcia
#   --simulate  jak --dry-run, bez sprawdzania sysctl i unitu kolektora (przed wdrożeniem plików)
#   --yes       wypchnięcie bez pytania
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

OLD=(colocation-ClusterVIP-DRBD_FS-INFINITY order-DRBD_FS-ClusterVIP-mandatory
     colocation-g_ot-ClusterVIP-INFINITY order-ClusterVIP-g_ot-mandatory)
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
pcs cluster cib "$WORK/original.xml"
for id in "${OLD[@]}"; do
    grep -q "id=\"$id\"" "$WORK/original.xml" || die "brak ograniczenia $id — konfiguracja inna niż oczekiwana"
done
if (( SIMULATE )); then
    echo "(symulacja: bez sprawdzania sysctl i unitu kolektora)"
else
    [[ $(sysctl -n net.ipv4.ip_nonlocal_bind) == 1 ]] || die "net.ipv4.ip_nonlocal_bind=0 — wdróż sysctl-vip.conf (oba węzły)"
    [[ $(systemctl show -p Type --value ot-collector) == notify ]] || die "kolektor bez Type=notify — wdróż ot-collector.service (oba węzły)"
    echo "ten węzeł: ip_nonlocal_bind=1, kolektor Type=notify — SPRAWDŹ TO SAMO NA DRUGIM WĘŹLE"
fi
active="$(crm_resource --resource ClusterVIP --locate 2>/dev/null | awk '{print $NF}')"
[[ -n $active ]] || die "VIP nigdzie nie działa — zmieniaj przy działającej usłudze"
# CIB najpierw do pliku: `cibadmin -Q | head -1` przy pipefail kończy skrypt SIGPIPE-em (kod 141),
# gdy CIB jest większy niż bufor potoku
version() { cibadmin -Q > "$WORK/live.xml"; head -1 "$WORK/live.xml" | grep -o ' epoch="[0-9]*"\| admin_epoch="[0-9]*"' | tr -d '\n'; }
before="$(version)"

cp "$WORK/original.xml" "$WORK/new.xml"
PCS=(pcs -f "$WORK/new.xml")
for id in "${OLD[@]}"; do "${PCS[@]}" constraint delete "$id"; done
# shellcheck disable=SC1010  # „then” to argument pcs, nie słowo kluczowe powłoki
"${PCS[@]}" constraint colocation add g_ot with DRBD_FS score=INFINITY
"${PCS[@]}" constraint order start DRBD_FS then start g_ot
"${PCS[@]}" constraint colocation add ClusterVIP with g_ot score=INFINITY
"${PCS[@]}" constraint order start g_ot then start ClusterVIP

summary() {  # Transition Summary: co klaster zmieni
    crm_simulate --xml-file "$@" --simulate 2>/dev/null \
        | sed -n '/Transition Summary/,/Executing Cluster Transition/p' | grep '^ *\*' | sed 's/^ *//; s/  */ /g' \
        || echo "  (brak akcji)"
}
order() {  # kolejność wykonania akcji zasobów (bez monitorów i powiadomień DRBD)
    crm_simulate --xml-file "$@" --simulate 2>/dev/null | sed -n '/Executing Cluster Transition/,$p' \
        | grep -E "Resource action|Fencing" | grep -v -E "monitor|notify" | sed 's/^ *\* //; s/  */ /g' | nl -w2 -s'. ' \
        || echo "  (brak akcji)"
}
standby_copy() {  # kopia CIB z węzłem aktywnym w trybie standby (T1)
    cp "$1" "$2"
    CIB_file="$2" crm_attribute --type nodes --node "$active" --name standby --update on
}

echo "--- różnice w CIB"
crm_diff --original "$WORK/original.xml" --new "$WORK/new.xml" --no-version || true
crm_verify --xml-file "$WORK/new.xml" && echo "crm_verify: konfiguracja poprawna"
echo "--- 1. wypchnięcie zmiany przy obecnym stanie (oczekiwane: brak akcji)"
summary "$WORK/new.xml"
echo "--- 2. T1: standby węzła $active — kolejność PRZED zmianą"
standby_copy "$WORK/original.xml" "$WORK/t1-przed.xml"; order "$WORK/t1-przed.xml"
echo "--- 2. T1: standby węzła $active — kolejność PO zmianie"
standby_copy "$WORK/new.xml" "$WORK/t1-po.xml"; order "$WORK/t1-po.xml"
echo "--- 3. T4: awaria węzła $active PO zmianie"
order "$WORK/new.xml" --node-fail "$active"
echo "--- 4. T9a: padnięcie brokera na $active PO zmianie (monitor: not running)"
order "$WORK/new.xml" --op-inject "ot_mosquitto_monitor_15000@$active=7"
echo "--- 5. T9b: nieudany start brokera na $active PO zmianie (zakaz węzła) — oczekiwane: cały stos przechodzi"
cp "$WORK/new.xml" "$WORK/t9b.xml"
pcs -f "$WORK/t9b.xml" constraint location ot_mosquitto avoids "$active" >/dev/null 2>&1
summary "$WORK/t9b.xml"
after="$(version)"
[[ $before == "$after" ]] && echo "--- żywy CIB bez zmian:$after" || die "żywy CIB zmienił się w trakcie: $before -> $after"

(( DRY_RUN )) && { echo "(--dry-run: nic nie wypchnięto)"; exit 0; }
if (( ! ASSUME_YES )); then
    read -rp "Wypchnąć zmiany do klastra? [tak/N] " answer
    [[ $answer == tak ]] || die "przerwano"
fi
pcs cluster cib-push "$WORK/new.xml" diff-against="$WORK/original.xml"
echo "OK. Sprawdzenie: pcs constraint; pcs status; przebieg testowy T1 (docs/plan-serii-ot.md, A3)."
