#!/usr/bin/env bash
# Kontrolowany restart węzła klastra (root, na restartowanym węźle).
#
#   cluster/rolling-restart.sh            faza 1: kontrole → standby → czekaj na przeniesienie → reboot
#   cluster/rolling-restart.sh --upgrade  jak faza 1, ale przed restartem apt full-upgrade (węzeł bez usług)
#   cluster/rolling-restart.sh --finish   faza 2 (po starcie): unstandby → czekaj na DRBD UpToDate → kontrole
#   ... [--upgrade] --auto                standby tylko do restartu: węzeł po starcie wraca sam
#                                         (gdy po restarcie nikt nie zaloguje się na węzeł; --finish
#                                         wtedy tylko sprawdza)
#   cluster/rolling-restart.sh --check    tylko kontrole, bez zmian
#
# Do wyrównania jądra po aktualizacji (/var/run/reboot-required) i do testu przełączenia
# z węzła aktywnego: w trakcie fazy 1 warto uruchomić na stacji tools/failover_probe.py.
# Skrypt przerywa, gdy klaster nie jest w pełni sprawny — restart drugiego węzła przy
# niespójnym DRBD albo bez kworum mógłby zatrzymać usługę.
set -euo pipefail

me="$(crm_node -n)"
mode="${1:-}"
auto="${2:-}"
[[ $mode == --auto ]] && { mode=""; auto=--auto; }
die() { echo "BŁĄD: $*" >&2; exit 1; }
log() { echo "[$(date +%H:%M:%S)] $*"; }
[[ $EUID -eq 0 ]] || die "uruchom jako root"

peer="$(crm_node -l | awk -v me="$me" '$2 != me {print $2}')"
[[ -n $peer ]] || die "nie znaleziono drugiego węzła"

# Wyjście poleceń najpierw do zmiennej, potem grep: przy `pipefail` `polecenie | grep -q` bywa
# fałszywe — grep kończy się po pierwszym trafieniu, polecenie dostaje SIGPIPE (4.10.2026: przy
# dłuższym wydruku crm_mon kontrola zgłaszała „node2 nie jest online” przy obu węzłach online).
check() {
    local ok=1 mon
    mon="$(crm_mon -1 2>&1 || true)"
    grep -q "^Quorate: *Yes" <<<"$(corosync-quorumtool -s 2>&1 || true)" || { echo "  ✗ brak kworum"; ok=0; }
    grep -qE "Online: \[ .*$peer" <<<"$mon" || { echo "  ✗ $peer nie jest online"; ok=0; }
    grep -q "cs:Connected .*ds:UpToDate/UpToDate" /proc/drbd || { echo "  ✗ DRBD nie jest Connected UpToDate/UpToDate"; ok=0; }
    [[ "$(crm_attribute -t crm_config -n stonith-enabled -G -q 2>/dev/null)" == true ]] \
        || { echo "  ✗ STONITH wyłączony"; ok=0; }
    [[ "$(crm_attribute -t crm_config -n maintenance-mode -G -q 2>/dev/null || echo false)" != true ]] \
        || { echo "  ✗ klaster w trybie konserwacji"; ok=0; }
    grep -q "Failed Resource Actions" <<<"$mon" && { echo "  ✗ nieudane akcje zasobów (pcs resource cleanup)"; ok=0; }
    grep -q "State:.*Connected" <<<"$(corosync-qdevice-tool -s 2>/dev/null || true)" || echo "  ! QDevice rozłączony (ostrzeżenie)"
    (( ok ))
}

holds_service() { grep -q " $me\$" <<<"$(crm_resource --resource ClusterVIP --locate 2>/dev/null || true)"; }

case "$mode" in
    --check)
        log "kontrole przed restartem $me (partner: $peer)"
        check && log "OK — można restartować" || die "klaster niegotowy"
        ;;
    ""|--upgrade)
        [[ -z $auto || $auto == --auto ]] || die "nieznana opcja: $auto"
        log "faza 1: kontrolowany restart $me (partner: $peer)${mode:+ z aktualizacją pakietów}"
        check || die "klaster niegotowy — przerwano przed zmianami"
        [[ -f /var/run/reboot-required ]] && log "wymagany restart: $(paste -sd' ' /var/run/reboot-required.pkgs 2>/dev/null)"
        holds_service && log "$me obsługuje usługę — nastąpi przełączenie na $peer" || log "$me jest zapasowy"
        read -rp "Przełączyć zasoby na $peer i zrestartować $me? [tak/N] " answer
        [[ $answer == tak ]] || die "przerwano"
        if [[ $auto == --auto ]]; then
            # atrybut przejściowy: Pacemaker kasuje go, gdy węzeł opuszcza klaster (restart)
            log "standby $me do restartu (crm_attribute --lifetime reboot)"
            crm_attribute --node "$me" --name standby --update on --lifetime reboot
        else
            log "pcs node standby $me"
            pcs node standby "$me"
        fi
        for _ in $(seq 1 60); do
            if ! holds_service && grep -q "Promoted: \[ $peer \]" <<<"$(crm_mon -1 2>&1 || true)"; then break; fi
            sleep 2
        done
        holds_service && die "usługa nie przeniosła się w 120 s — sprawdź pcs status (węzeł zostaje w standby)"
        if [[ $mode == --upgrade ]]; then
            # węzeł nie obsługuje usług; needrestart tylko wypisuje usługi do restartu — i tak będzie reboot
            log "apt full-upgrade na $me"
            DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get update -q
            DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get -y -q full-upgrade
        fi
        if [[ $auto == --auto ]]; then
            log "usługa działa na $peer; restart $me za 5 s (po starcie wróci sam; sprawdzenie: $0 --finish)"
        else
            log "usługa działa na $peer; restart $me za 5 s (po starcie: $0 --finish)"
        fi
        sleep 5
        systemctl reboot
        ;;
    --finish)
        log "faza 2: powrót $me do klastra"
        # w standby Pacemaker nie uruchamia na tym węźle DRBD — najpierw unstandby, potem
        # czekanie na synchronizację; usługa zostaje na $peer (resource-stickiness)
        log "pcs node unstandby $me"
        pcs node unstandby "$me"
        for _ in $(seq 1 90); do
            grep -q "cs:Connected .*ds:UpToDate/UpToDate" /proc/drbd 2>/dev/null && break
            sync="$(grep -o "sync'ed:[^(]*" /proc/drbd 2>/dev/null || true)"
            log "czekam na DRBD: $(grep -o "cs:[^ ]*" /proc/drbd 2>/dev/null || echo "brak zasobu") ${sync}"
            sleep 10
        done
        grep -q "cs:Connected .*ds:UpToDate/UpToDate" /proc/drbd || die "DRBD nie osiągnął UpToDate w 15 min — sprawdź pcs status"
        sleep 5
        check && log "OK — klaster w pełni sprawny, jądro: $(uname -r)" || die "po powrocie są problemy — pcs status"
        ;;
    *) die "nieznana opcja: $mode (dozwolone: --check, --upgrade, --finish)" ;;
esac
