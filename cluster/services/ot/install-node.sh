#!/usr/bin/env bash
# Usługa OT — Mosquitto, PostgreSQL 18 i kolektor historiana: instalacja na KAŻDYM węźle (root).
#
# Konta usług mają stałe numery (pliki na DRBD należą do UID/GID) i powstają PRZED instalacją
# pakietów, inaczej pakiety nadałyby numery systemowe, różne na węzłach. PostgreSQL jest
# skonfigurowany tak samo jak w etapie 2 (../app/postgresql-klaster.conf). Usługi są wyłączone
# w systemd — uruchamia je Pacemaker (pcs-ot.sh) na węźle z DRBD Primary.
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }

PG_ID=2300 MOSQUITTO_ID=2320 HISTORIAN_ID=2330
account() {  # nazwa uid katalog_domowy powłoka
    getent group "$1" >/dev/null || groupadd --gid "$2" "$1"
    getent passwd "$1" >/dev/null || useradd --uid "$2" --gid "$1" --home-dir "$3" --no-create-home \
        --shell "$4" --system "$1"
    [[ $(id -u "$1") == "$2" ]] || { echo "$1 ma UID $(id -u "$1") zamiast $2 — popraw przed instalacją" >&2; exit 1; }
}
account postgres  $PG_ID        /var/lib/postgresql /bin/bash
account mosquitto $MOSQUITTO_ID /var/lib/mosquitto  /usr/sbin/nologin
account historian $HISTORIAN_ID /nonexistent        /usr/sbin/nologin
install -d -m 755 -o postgres -g postgres /var/lib/postgresql

apt-get install -y postgresql-18 mosquitto mosquitto-clients python3-paho-mqtt python3-psycopg2
systemctl disable --now postgresql postgresql@18-main mosquitto 2>/dev/null || true
# Generator postgresql-common włącza instancję przy każdym starcie (unit „enabled-runtime”),
# dopóki start.conf mówi „auto”; „manual” zostawia start tylko Pacemakerowi.
sed -i 's/^auto$/manual/' /etc/postgresql/18/main/start.conf

install -D -m 644 ../app/postgresql-klaster.conf /etc/postgresql/18/main/conf.d/klaster.conf
grep -q "^host all all 192.168.0.0/24" /etc/postgresql/18/main/pg_hba.conf \
    || echo "host all all 192.168.0.0/24 scram-sha-256" >> /etc/postgresql/18/main/pg_hba.conf
# Mosquitto 2.0 odrzuca drugi wpis persistence_location, a plik pakietu ustawia go przed
# dołączeniem conf.d — wpis pakietu zostaje zakomentowany (trwałość na DRBD w klaster.conf).
sed -i 's|^persistence_location /var/lib/mosquitto/|# &  (usługa OT: trwałość na DRBD, patrz conf.d/klaster.conf)|' \
    /etc/mosquitto/mosquitto.conf
install -D -m 644 mosquitto-klaster.conf /etc/mosquitto/conf.d/klaster.conf
# limit plików brokera: 1000+ połączeń urządzeń (domyślne 1024 to za mało)
install -D -m 644 mosquitto-limity.conf /etc/systemd/system/mosquitto.service.d/limity.conf
# VIP startuje po grupie OT: broker i PostgreSQL nasłuchują na VIP, zanim on istnieje
install -D -m 644 sysctl-vip.conf /etc/sysctl.d/60-klaster-vip.conf
sysctl -q -p /etc/sysctl.d/60-klaster-vip.conf
# profil AppArmor z pakietu apparmor ogranicza brokera do /var/lib/mosquitto — rozszerzenie na DRBD
install -D -m 644 apparmor-mosquitto-local /etc/apparmor.d/local/mosquitto
[[ -e /etc/apparmor.d/mosquitto ]] && apparmor_parser -r /etc/apparmor.d/mosquitto
install -m 755 ot_collector.py /usr/local/bin/ot-collector
install -m 644 ot-collector.service /etc/systemd/system/ot-collector.service
[[ -e /etc/default/ot-collector ]] || install -m 644 ot-collector.default /etc/default/ot-collector
systemctl daemon-reload
python3 -c "import paho.mqtt.client, psycopg2" || { echo "brak modułów Pythona dla kolektora" >&2; exit 1; }
echo "OK: Mosquitto, PostgreSQL 18 i kolektor na $(hostname); usługi wyłączone, czekają na Pacemakera"
