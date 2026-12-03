#!/usr/bin/env bash
# Konfiguracja STONITH w klastrze Pacemaker dla urządzenia fence_esp32.
#
# Uruchamiać jako root na JEDNYM węźle klastra, po cluster/install-agent.sh.
# Wszystkie zmiany powstają w kopii CIB (shadow) i trafiają do klastra jednym
# atomowym `pcs cluster cib-push … diff-against=…`. Przed wypchnięciem skrypt
# pokazuje różnice i prosi o potwierdzenie.
#
# Składnia zweryfikowana z pcs 0.12.1 (Ubuntu 26.04) i Pacemaker 3.0.1:
#   * fence_esp32 ma w metadanych parametr „plug”, więc Pacemaker przekazuje
#     cel przez plug; jawne plug=N nie jest nadpisywane, a pcmk_host_map
#     („node1:1”) określa, który węzeł to urządzenie potrafi ogrodzić,
#   * pcmk_reboot_action=off — żądanie reboot wykonywane jest jako off,
#   * --agent-validation — pcs uruchamia validate-all agenta i przerywa przy błędzie.
#
# Użycie:  cluster/stonith-setup.sh [--dry-run] [--yes]
#   --dry-run  przygotuj i pokaż zmiany, nie wypychaj
#   --yes      nie pytaj o potwierdzenie
# Zmienne: NODE1_NAME, NODE2_NAME (nazwy węzłów w Pacemakerze; domyślnie node1/node2),
#          NODE1_IP, NODE2_IP, DEVICE_IP; NODE1_DIRECT_IP, NODE2_DIRECT_IP — adresy węzłów na kablu
#          2,5G, sprawdzane pingiem razem z adresem w LAN (węzeł uznany za wyłączony, gdy milczą oba).
set -euo pipefail

NODE1_NAME="${NODE1_NAME:-node1}"
NODE2_NAME="${NODE2_NAME:-node2}"
NODE1_IP="${NODE1_IP:-192.168.0.10}"
NODE2_IP="${NODE2_IP:-192.168.0.11}"
NODE1_DIRECT_IP="${NODE1_DIRECT_IP:-10.10.10.1}"
NODE2_DIRECT_IP="${NODE2_DIRECT_IP:-10.10.10.2}"
DEVICE_IP="${DEVICE_IP:-192.168.0.20}"
TOKEN_FILE=/etc/fence_esp32/token
PASSWORD_SCRIPT="cat $TOKEN_FILE"  # token czytany na węźle w chwili ogradzania — NIE trafia do CIB

DRY_RUN=0
ASSUME_YES=0
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        --yes) ASSUME_YES=1 ;;
        *) echo "nieznana opcja: $arg" >&2; exit 2 ;;
    esac
done

die() { echo "BŁĄD: $*" >&2; exit 1; }

# --- warunki wstępne (tylko odczyt) ---
[[ $EUID -eq 0 ]] || die "uruchom jako root"
command -v pcs >/dev/null || die "brak pcs"
echo "pcs $(pcs --version)"

members="$(crm_node -l | awk '{print $2}')"
for name in "$NODE1_NAME" "$NODE2_NAME"; do
    grep -qx "$name" <<<"$members" \
        || die "węzła '$name' nie ma w klastrze (crm_node -l: $(echo $members)); ustaw NODE1_NAME/NODE2_NAME"
done

[[ -x /usr/sbin/fence_esp32 ]] || die "brak /usr/sbin/fence_esp32 — uruchom cluster/install-agent.sh"
[[ -s "$TOKEN_FILE" ]] || die "brak $TOKEN_FILE"
pcs stonith describe fence_esp32 >/dev/null || die "pcs nie widzi agenta fence_esp32"

for id in fence_node1 fence_node2; do
    if pcs stonith config "$id" >/dev/null 2>&1; then
        die "zasób $id już istnieje — usuń go (pcs stonith delete $id) albo zmień konfigurację ręcznie"
    fi
done

echo "--- test urządzenia: monitor (tylko GET /status, bez impulsu)"
/usr/sbin/fence_esp32 -o monitor -a "$DEVICE_IP" -S "$PASSWORD_SCRIPT" \
    || die "urządzenie $DEVICE_IP nie odpowiada albo token jest niezgodny"

# --- kopia CIB (shadow) ---
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
pcs cluster cib "$WORK/original.xml"
cp "$WORK/original.xml" "$WORK/new.xml"
PCS=(pcs -f "$WORK/new.xml")

# failure-timeout: gdy ESP32 jest chwilowo nieosiągalny (np. awaria przełącznika), monitor
# i ponowny start zasobu zawodzą, a Pacemaker blokuje go na stałe — bez tego po powrocie
# ESP32 klaster nie mógłby ogradzać do ręcznego `pcs resource cleanup` (test T7, 4.10.2026)
create_device() {  # id plug adres_węzła nazwa_węzła
    "${PCS[@]}" stonith create "$1" fence_esp32 \
        ip="$DEVICE_IP" \
        plug="$2" \
        ping_target="$3" \
        password_script="$PASSWORD_SCRIPT" \
        pcmk_host_map="$4:$2" \
        pcmk_off_timeout=45s \
        pcmk_reboot_action=off \
        op monitor interval=60s \
        meta failure-timeout=2min \
        --agent-validation
}

create_device fence_node1 1 "$NODE1_IP,$NODE1_DIRECT_IP" "$NODE1_NAME"
create_device fence_node2 2 "$NODE2_IP,$NODE2_DIRECT_IP" "$NODE2_NAME"

# urządzenie ogradzające węzeł nie może działać na tym węźle (brak samobójczego fencingu)
"${PCS[@]}" constraint location fence_node1 avoids "$NODE1_NAME=INFINITY"
"${PCS[@]}" constraint location fence_node2 avoids "$NODE2_NAME=INFINITY"

"${PCS[@]}" property set stonith-action=off
# na końcu: włączenie STONITH
"${PCS[@]}" property set stonith-enabled=true

echo
echo "=== Przygotowana konfiguracja (kopia CIB) ==="
"${PCS[@]}" stonith config
"${PCS[@]}" constraint location config
"${PCS[@]}" property config stonith-enabled stonith-action
echo
echo "=== Różnice względem bieżącego CIB ==="
crm_diff --original "$WORK/original.xml" --new "$WORK/new.xml" || true

if grep -qF "$(head -c 16 "$TOKEN_FILE")" "$WORK/new.xml"; then
    die "token znaleziony w CIB — przerywam"
fi

if [[ $DRY_RUN -eq 1 ]]; then
    echo "--dry-run: nic nie wypchnięto."
    exit 0
fi
if [[ $ASSUME_YES -ne 1 ]]; then
    read -r -p "Wypchnąć zmiany do klastra? [tak/N] " answer
    [[ "$answer" == "tak" ]] || { echo "Przerwano — nic nie zmieniono."; exit 1; }
fi

pcs cluster cib-push "$WORK/new.xml" diff-against="$WORK/original.xml"

echo
pcs stonith status
echo "Gotowe. Test ogradzania wykonuj świadomie, wg README (np. pcs stonith fence $NODE2_NAME)."
