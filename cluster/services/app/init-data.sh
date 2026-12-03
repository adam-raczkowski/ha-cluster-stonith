#!/usr/bin/env bash
# Etap 2 usług: jednorazowe przygotowanie danych na DRBD (root, węzeł z DRBD Primary).
#
#   init-data.sh <użytkownik>   tworzy klaster PostgreSQL na /mnt/drbd i konto Radicale
#                               (hasło zadawane interaktywnie, nie trafia do repozytorium)
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }
user="${1:?podaj nazwę użytkownika, np. adam}"
mountpoint -q /mnt/drbd || { echo "/mnt/drbd nie jest zamontowany — to nie jest węzeł Primary" >&2; exit 1; }

DATA=/mnt/drbd/postgresql/18/main
if [[ ! -s $DATA/PG_VERSION ]]; then
    install -d -m 700 -o postgres -g postgres "$DATA"
    runuser -u postgres -- /usr/lib/postgresql/18/bin/initdb -D "$DATA" --data-checksums --auth-local=peer
fi
install -d -m 750 -o radicale -g radicale /mnt/drbd/radicale /mnt/drbd/radicale/collections
echo "--- hasło Radicale dla $user"
htpasswd -B -c /mnt/drbd/radicale/users "$user"
chown radicale:radicale /mnt/drbd/radicale/users
chmod 640 /mnt/drbd/radicale/users
echo "OK: dane PostgreSQL w $DATA, Radicale w /mnt/drbd/radicale"
