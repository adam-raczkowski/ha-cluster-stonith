#!/usr/bin/env bash
# Usługa OT: jednorazowe przygotowanie danych na DRBD (root, węzeł z DRBD Primary).
#
#   init-data.sh <konto-mqtt>   konto, którym urządzenia (symulator ot_sim.py) logują się
#                               do brokera; hasło zadawane interaktywnie, nie trafia do repozytorium
#
# Tworzy: klaster PostgreSQL na /mnt/drbd (jak etap 2), rolę i bazę „historian” ze schematem
# (schema.sql), katalog trwałości Mosquitto z plikiem haseł. Hasło roli historian (dostęp
# ze stacji: sonda ot_probe.py, Zabbix) też jest zadawane interaktywnie. Skrypt można
# uruchamiać ponownie: istniejące elementy pomija, hasła ustawia na nowo.
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }
mqtt_user="${1:?podaj nazwę konta MQTT urządzeń, np. plc}"
mountpoint -q /mnt/drbd || { echo "/mnt/drbd nie jest zamontowany — to nie jest węzeł Primary" >&2; exit 1; }
for name in postgres mosquitto historian; do
    id "$name" >/dev/null 2>&1 || { echo "brak konta $name — najpierw install-node.sh" >&2; exit 1; }
done

DATA=/mnt/drbd/postgresql/18/main
if [[ ! -s $DATA/PG_VERSION ]]; then
    install -d -m 700 -o postgres -g postgres "$DATA"
    runuser -u postgres -- /usr/lib/postgresql/18/bin/initdb -D "$DATA" --data-checksums --auth-local=peer
fi

# baza historiana: PostgreSQL uruchomiony tymczasowo, jeśli nie prowadzi go jeszcze Pacemaker
started=0
if ! systemctl is-active -q postgresql@18-main; then
    systemctl start postgresql@18-main
    started=1
    for _ in $(seq 20); do runuser -u postgres -- pg_isready -q && break; sleep 1; done
fi
psql_pg() { runuser -u postgres -- psql -X -q -v ON_ERROR_STOP=1 "$@"; }
[[ $(psql_pg -tAc "SELECT 1 FROM pg_roles WHERE rolname = 'historian'") == 1 ]] \
    || psql_pg -c "CREATE ROLE historian LOGIN"
[[ $(psql_pg -tAc "SELECT 1 FROM pg_database WHERE datname = 'historian'") == 1 ]] \
    || psql_pg -c "CREATE DATABASE historian OWNER historian"
psql_pg -d historian -f schema.sql
echo "--- hasło roli PostgreSQL „historian” (dostęp ze stacji: ot_probe.py, Zabbix)"
psql_pg -c '\password historian'
(( started )) && systemctl stop postgresql@18-main

# broker: trwałość i hasła urządzeń na DRBD
install -d -m 700 -o mosquitto -g mosquitto /mnt/drbd/mosquitto
echo "--- hasło konta MQTT „$mqtt_user” (urządzenia: ot_sim.py --user $mqtt_user)"
if [[ -s /mnt/drbd/mosquitto/passwd ]]; then
    mosquitto_passwd /mnt/drbd/mosquitto/passwd "$mqtt_user"
else
    mosquitto_passwd -c /mnt/drbd/mosquitto/passwd "$mqtt_user"
fi
chown mosquitto:mosquitto /mnt/drbd/mosquitto/passwd
chmod 600 /mnt/drbd/mosquitto/passwd
echo "OK: PostgreSQL w $DATA (baza historian), Mosquitto w /mnt/drbd/mosquitto (konto $mqtt_user)"
