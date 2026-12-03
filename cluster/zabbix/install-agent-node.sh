#!/bin/bash
# Instalacja Zabbix agent2 7.4 i zbieracza stanu klastra na węźle (Ubuntu 26.04, root).
# Pliki obok skryptu: cluster-state-dump, cluster-state.service, cluster.conf.
# SERVER — adres serwera Zabbix (VM na PC, zmostkowana do LAN labu).
set -euo pipefail
SERVER="${SERVER:-192.168.0.30}"
D="$(cd "$(dirname "$0")" && pwd)"
cd /tmp
curl -fsSLO https://repo.zabbix.com/zabbix/7.4/release/ubuntu/pool/main/z/zabbix-release/zabbix-release_latest_7.4+ubuntu26.04_all.deb
dpkg -i zabbix-release_latest_7.4+ubuntu26.04_all.deb >/dev/null
apt-get update -q >/dev/null
DEBIAN_FRONTEND=noninteractive apt-get install -y -q zabbix-agent2 >/dev/null
install -o root -g root -m 0755 "$D/cluster-state-dump" /usr/local/sbin/cluster-state-dump
install -o root -g root -m 0644 "$D/cluster-state.service" /etc/systemd/system/cluster-state.service
install -o root -g root -m 0644 "$D/cluster.conf" /etc/zabbix/zabbix_agent2.d/cluster.conf
c=/etc/zabbix/zabbix_agent2.conf
sed -i -E "s/^Server=.*/Server=$SERVER/; s/^ServerActive=.*/# ServerActive= — tylko sprawdzenia pasywne/; s/^Hostname=.*/Hostname=$(hostname)/" "$c"
systemctl daemon-reload
systemctl enable -q --now cluster-state.service
systemctl enable -q zabbix-agent2
systemctl restart zabbix-agent2
sleep 3
echo "usługi: $(systemctl is-active cluster-state zabbix-agent2 | tr '\n' ' ')"
zabbix_agent2 -t 'cluster.metric[drbd.ok]' 2>/dev/null | tail -1
grep -E '^(Server|Hostname)=' "$c"
