#!/usr/bin/env bash
# Etap 1 usług: jednorazowe przygotowanie katalogów na DRBD (root, na węźle z DRBD Primary,
# gdy /mnt/drbd jest zamontowany). Dane na DRBD są wspólne, więc wystarczy raz.
#
#   init-data.sh <użytkownik>   hasła tego konta (utworzonego przez install-node.sh) dla Samby
#                               i restic REST; zadawane interaktywnie, nie trafiają do repozytorium
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }
user="${1:?podaj nazwę użytkownika, np. adam}"
mountpoint -q /mnt/drbd || { echo "/mnt/drbd nie jest zamontowany — to nie jest węzeł Primary" >&2; exit 1; }

install -d -m 2775 -g nas /mnt/drbd/dane
install -d -m 700 /mnt/drbd/.nfs /mnt/drbd/.samba
install -d -m 700 -o restic -g restic /mnt/drbd/restic

id "$user" >/dev/null 2>&1 || { echo "brak konta $user — najpierw install-node.sh $user na obu węzłach" >&2; exit 1; }
echo "--- hasło Samby dla $user (baza na DRBD: /mnt/drbd/.samba/passdb.tdb)"
smbpasswd -c /etc/samba/smb.conf -a "$user"
echo "--- hasło restic REST dla $user (repozytorium: rest:http://$user:HASŁO@192.168.0.50:8000/$user/)"
read -rsp "hasło: " pass; echo
printf '%s:%s\n' "$user" "$(openssl passwd -apr1 -stdin <<<"$pass")" >> /mnt/drbd/restic/.htpasswd
unset pass
chown restic:restic /mnt/drbd/restic/.htpasswd
chmod 600 /mnt/drbd/restic/.htpasswd
echo "OK: katalogi /mnt/drbd/{dane,restic} gotowe, hasła $user zapisane na DRBD"
