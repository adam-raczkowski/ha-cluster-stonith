#!/usr/bin/env bash
# Etap 2 usług — PostgreSQL 18 i Radicale: instalacja na KAŻDYM węźle (root).
#
# Konta usług mają stałe numery (pliki na DRBD należą do UID/GID). Konta trzeba utworzyć
# PRZED instalacją pakietów, inaczej pakiety nadadzą numery systemowe, różne na węzłach.
# Usługi są wyłączone w systemd — uruchamia je Pacemaker (pcs-app.sh).
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }

PG_ID=2300 RADICALE_ID=2310
getent group postgres >/dev/null || groupadd --gid $PG_ID postgres
getent passwd postgres >/dev/null || useradd --uid $PG_ID --gid postgres --home-dir /var/lib/postgresql \
    --shell /bin/bash --system postgres
getent group radicale >/dev/null || groupadd --gid $RADICALE_ID radicale
getent passwd radicale >/dev/null || useradd --uid $RADICALE_ID --gid radicale --home-dir /var/lib/radicale \
    --shell /usr/sbin/nologin --system radicale
[[ $(id -u postgres) == "$PG_ID" && $(id -u radicale) == "$RADICALE_ID" ]] \
    || { echo "postgres/radicale mają inne UID niż $PG_ID/$RADICALE_ID — popraw przed instalacją" >&2; exit 1; }

apt-get install -y postgresql-18 radicale python3-bcrypt apache2-utils
systemctl disable --now postgresql postgresql@18-main radicale 2>/dev/null || true
# Generator postgresql-common włącza instancję przy każdym starcie (unit „enabled-runtime”),
# dopóki start.conf mówi „auto”; „manual” zostawia start tylko Pacemakerowi.
sed -i 's/^auto$/manual/' /etc/postgresql/18/main/start.conf

install -D -m 644 postgresql-klaster.conf /etc/postgresql/18/main/conf.d/klaster.conf
grep -q "^host all all 192.168.0.0/24" /etc/postgresql/18/main/pg_hba.conf \
    || echo "host all all 192.168.0.0/24 scram-sha-256" >> /etc/postgresql/18/main/pg_hba.conf
install -m 644 radicale-config /etc/radicale/config
echo "OK: PostgreSQL 18 i Radicale na $(hostname); usługi wyłączone, czekają na Pacemakera"
