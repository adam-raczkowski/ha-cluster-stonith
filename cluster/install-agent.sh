#!/usr/bin/env bash
# Instalacja agenta fence_esp32 i tokenu urządzenia na węzłach klastra.
#
# Uruchamiać na stacji administratora z dostępem SSH do obu węzłów
# (użytkownik z sudo). Skrypt:
#   1. kopiuje agent/fence_esp32 → /usr/sbin/fence_esp32 (root:root, 0755),
#   2. kopiuje token → /etc/fence_esp32/token (root:root, 0600; katalog 0700),
#   3. sprawdza: fence_esp32 -o metadata, pcs stonith describe fence_esp32,
#      fence_esp32 -o monitor (tylko GET /status — bez impulsu),
#   4. tylko RAPORTUJE ustawienie HandlePowerKey w systemd-logind (nic nie zmienia).
#
# Użycie:
#   cluster/install-agent.sh [węzeł ...]          (domyślnie 192.168.0.10 192.168.0.11)
# Zmienne środowiskowe:
#   SSH_USER    użytkownik SSH (domyślnie bieżący)
#   TOKEN_FILE  plik z tokenem (domyślnie token wyciągany z include/secrets.h)
#   DEVICE_IP   adres urządzenia STONITH do testu monitor (domyślnie 192.168.0.20)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AGENT_SRC="$REPO_DIR/agent/fence_esp32"
SECRETS_H="$REPO_DIR/include/secrets.h"
DEVICE_IP="${DEVICE_IP:-192.168.0.20}"
SSH_USER="${SSH_USER:-$(id -un)}"
NODES=("$@")
[[ ${#NODES[@]} -eq 0 ]] && NODES=(192.168.0.10 192.168.0.11)

die() { echo "BŁĄD: $*" >&2; exit 1; }

[[ -f "$AGENT_SRC" ]] || die "brak $AGENT_SRC"
python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' "$AGENT_SRC" \
    || die "błąd składni w $AGENT_SRC"

# --- token: do pliku tymczasowego 0600, usuwanego przy wyjściu ---
umask 077
LOCAL_TMP="$(mktemp -d)"
trap 'rm -rf "$LOCAL_TMP"' EXIT
TOKEN_TMP="$LOCAL_TMP/token"
if [[ -n "${TOKEN_FILE:-}" ]]; then
    [[ -r "$TOKEN_FILE" ]] || die "nie można odczytać TOKEN_FILE=$TOKEN_FILE"
    head -n 1 "$TOKEN_FILE" | tr -d '\r\n' > "$TOKEN_TMP"
else
    [[ -r "$SECRETS_H" ]] || die "brak $SECRETS_H (ustaw token wg README albo podaj TOKEN_FILE)"
    sed -n 's/^#define[[:space:]]\{1,\}STONITH_AUTH_TOKEN[[:space:]]\{1,\}"\(.*\)"[[:space:]]*$/\1/p' \
        "$SECRETS_H" | head -n 1 | tr -d '\n' > "$TOKEN_TMP"
fi
[[ -s "$TOKEN_TMP" ]] || die "pusty token"
grep -q '^ZMIEN_MNIE' "$TOKEN_TMP" && die "token z szablonu secrets.example.h — ustaw własny"
echo >> "$TOKEN_TMP"  # znak nowej linii na końcu pliku

for node in "${NODES[@]}"; do
    target="$SSH_USER@$node"
    echo "=== $node ==="

    remote_tmp="$(ssh "$target" 'umask 077 && mktemp -d')"
    scp -q "$AGENT_SRC" "$TOKEN_TMP" "$target:$remote_tmp/"

    # -t: sudo może zapytać o hasło; katalog tymczasowy usuwany zawsze
    ssh -t "$target" "set -e; trap 'rm -rf $remote_tmp' EXIT
        sudo install -o root -g root -m 0755 $remote_tmp/fence_esp32 /usr/sbin/fence_esp32
        sudo install -d -o root -g root -m 0700 /etc/fence_esp32
        sudo install -o root -g root -m 0600 $remote_tmp/token /etc/fence_esp32/token"
    echo "zainstalowano /usr/sbin/fence_esp32 i /etc/fence_esp32/token"

    echo "--- sprawdzenie: metadata i pcs stonith describe"
    ssh -t "$target" "sudo /usr/sbin/fence_esp32 -o metadata >/dev/null && echo 'metadata: OK'
        sudo pcs stonith describe fence_esp32"

    echo "--- sprawdzenie: monitor urządzenia $DEVICE_IP (tylko GET /status, bez impulsu)"
    if ssh -t "$target" "sudo /usr/sbin/fence_esp32 -o monitor -a $DEVICE_IP \
            -S 'cat /etc/fence_esp32/token'"; then
        echo "monitor: OK (urządzenie odpowiada, token zgodny)"
    else
        echo "monitor: BŁĄD — sprawdź sieć, adres urządzenia i token" >&2
    fi

    echo "--- systemd-logind (tylko odczyt, bez zmian)"
    for prop in HandlePowerKey HandlePowerKeyLongPress; do
        value="$(ssh "$target" "busctl get-property org.freedesktop.login1 \
            /org/freedesktop/login1 org.freedesktop.login1.Manager $prop 2>/dev/null" || true)"
        case "$value" in
            's "ignore"') echo "$prop = ignore: OK" ;;
            '') echo "$prop: brak właściwości w tej wersji systemd" ;;
            *) echo "UWAGA: $prop = ${value#s } (oczekiwano ignore — patrz README)" >&2 ;;
        esac
    done
done

echo "Gotowe."
