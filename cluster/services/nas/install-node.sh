#!/usr/bin/env bash
# Etap 1 usług — NAS i kopie zapasowe: instalacja na KAŻDYM węźle (root).
#
#   install-node.sh <użytkownik>
#
# Instaluje pakiety, wyłącza ich autostart (usługi uruchamia Pacemaker tylko na węźle
# z DRBD Primary), kopiuje jednakową konfigurację. Niczego nie uruchamia i nie zmienia
# zasobów klastra — to robi pcs-nas.sh.
#
# Konta i grupy mają stałe numery: pliki na DRBD należą do UID/GID, więc po przełączeniu
# na drugi węzeł te same numery muszą oznaczać te same konta.
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID -eq 0 ]] || { echo "uruchom jako root" >&2; exit 1; }

apt-get install -y nfs-kernel-server samba restic-rest-server
# Pacemaker zarządza: nfs-server (agent nfsserver), smbd (systemd:smbd), restic-rest
systemctl disable --now nfs-server smbd nmbd 2>/dev/null || true
systemctl mask nmbd                                   # NetBIOS wyłączony (disable netbios)
: > /etc/exports                                      # eksporty tworzy agent exportfs

user="${1:?podaj nazwę użytkownika NAS, np. adam}"
NAS_GID=2000 USER_UID=2001 RESTIC_ID=2100
getent group nas >/dev/null || groupadd --gid $NAS_GID nas
getent group restic >/dev/null || groupadd --gid $RESTIC_ID restic
getent passwd restic >/dev/null || useradd --uid $RESTIC_ID --gid restic --home-dir /mnt/drbd/restic \
    --no-create-home --shell /usr/sbin/nologin restic
getent passwd "$user" >/dev/null || useradd --uid $USER_UID --gid nas --no-create-home \
    --shell /usr/sbin/nologin "$user"
for name in nas restic "$user"; do
    printf '%s: %s\n' "$name" "$(getent passwd "$name" || getent group "$name")"
done
install -m 644 smb.conf /etc/samba/smb.conf
install -D -m 644 nfs-klaster.conf /etc/nfs.conf.d/klaster.conf
install -m 644 restic-rest.service /etc/systemd/system/restic-rest.service
systemctl daemon-reload
testparm -s /etc/samba/smb.conf >/dev/null
echo "OK: pakiety i konfiguracja na $(hostname); usługi wyłączone, czekają na Pacemakera"
