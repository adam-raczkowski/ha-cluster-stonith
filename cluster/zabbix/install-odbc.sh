#!/bin/bash
# Sterownik psqlODBC dla pozycji „Database monitor” usługi OT (provision.py: db.odbc.get[ot.*]).
# Uruchamiać na serwerze Zabbix (VM OL-10.2) jako root; idempotentny. Serwer Zabbix z repozytorium
# zabbix.com ma wbudowaną obsługę unixODBC — potrzebny jest tylko sterownik PostgreSQL i wpis
# w /etc/odbcinst.ini. SELinux (Enforcing): zabbix_can_network pozwala zabbix_server łączyć się
# z portem 5432 na VIP.
set -euo pipefail
dnf install -y -q unixODBC postgresql-odbc
driver=""
for f in /usr/lib64/psqlodbcw.so /usr/lib64/psqlodbc/psqlodbcw.so; do  # bez `ls | head` (pipefail + set -e)
    [[ -e $f ]] && { driver=$f; break; }
done
[[ -n $driver ]] || { echo "brak psqlodbcw.so po instalacji postgresql-odbc" >&2; exit 1; }
if ! odbcinst -q -d -n PostgreSQL >/dev/null 2>&1; then
    printf '[PostgreSQL]\nDescription = PostgreSQL ODBC driver\nDriver = %s\nThreading = 2\n' "$driver" \
        | odbcinst -i -d -r
fi
if [[ $(getsebool zabbix_can_network | awk '{print $3}') != on ]]; then
    setsebool -P zabbix_can_network on
fi
pw=/root/ot-historian-password
if [[ ! -s $pw ]]; then
    echo "UWAGA: brak $pw — wpisz hasło roli PostgreSQL „historian” (init-data.sh) do tego pliku, chmod 600"
else
    chmod 600 "$pw"
    # próba połączenia tą samą drogą co serwer Zabbix; hasło w tymczasowym pliku DSN (0600), nie w argumentach
    dsn=$(mktemp); trap 'rm -f "$dsn"' EXIT
    printf '[historian]\nDriver = PostgreSQL\nServername = 192.168.0.50\nPort = 5432\nDatabase = historian\nUsername = historian\nPassword = %s\n' \
        "$(cat "$pw")" > "$dsn"
    if printf 'SELECT * FROM ot_tempo;\n' | ODBCINI=$dsn isql -b historian | grep -q '^|'; then
        echo "połączenie ODBC z historianem przez VIP: OK"
    else
        echo "połączenie ODBC z historianem nie działa (zapora VIP, pg_hba, hasło?)" >&2
    fi
fi
echo "sterownik: $(odbcinst -q -d -n PostgreSQL | grep -i '^Driver' || echo brak); zabbix_can_network: $(getsebool zabbix_can_network | awk '{print $3}')"
