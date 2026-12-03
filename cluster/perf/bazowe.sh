#!/bin/bash
# Testy bazowe dysku: ten sam zestaw profili fio na systemie plików lokalnym (/, ten sam dysk
# fizyczny co DRBD) i na DRBD (/mnt/drbd, protokół C). Różnica = narzut replikacji synchronicznej.
#
# Uruchamiać jako root na węźle z DRBD Primary, przy DRBD Connected i UpToDate/UpToDate:
#   cluster/perf/bazowe.sh [katalog-wyników]        # domyślnie /root/perf-RRRRMMDD-GGMM
#   SIZE=4G RUNTIME=60 cluster/perf/bazowe.sh       # rozmiar pliku testowego, czas profili czasowych
# Wynik: pliki JSON fio (<cel>-<profil>.json), kontekst.txt i podsumowanie (podsumuj.py).
# Pliki testowe (2 × SIZE) są usuwane na końcu. Czas: ok. 10 min przy domyślnych ustawieniach.
set -euo pipefail
OUT=${1:-/root/perf-$(date +%Y%m%d-%H%M)}
SIZE=${SIZE:-4G}
RUNTIME=${RUNTIME:-60}
D="$(cd "$(dirname "$0")" && pwd)"

drbd=$(cat /proc/drbd)
[[ $drbd == *"cs:Connected ro:Primary/Secondary ds:UpToDate/UpToDate"* ]] \
    || { echo "DRBD musi być Connected, Primary, UpToDate/UpToDate na tym węźle" >&2; exit 1; }
mountpoint -q /mnt/drbd || { echo "/mnt/drbd nie jest zamontowany" >&2; exit 1; }
command -v fio >/dev/null || { echo "brak fio (apt-get install fio)" >&2; exit 1; }

mkdir -p "$OUT"
{
    echo "data: $(date -Is)"; echo "węzeł: $(hostname)"; echo "jądro: $(uname -r)"
    echo "fio: $(fio --version)"; echo "SIZE=$SIZE RUNTIME=$RUNTIME"
    lsblk -d -o NAME,MODEL,SIZE,ROTA,TRAN | grep -v '^loop\|^drbd\|^zram\|^sr'
    df -h / /mnt/drbd
    echo "$drbd"
} > "$OUT/kontekst.txt"

TARGETS=("lokalny:/var/tmp/fio-bazowe" "drbd:/mnt/drbd/fio-bazowe")
# nazwa|parametry — pierwszy profil zapisuje cały plik (fio nie musi go potem przygotowywać)
PROFILES=(
    "zapis-sekw|--rw=write --bs=1M --ioengine=libaio --iodepth=8 --direct=1 --end_fsync=1"
    "wal-fdatasync|--rw=write --bs=8k --ioengine=psync --iodepth=1 --fdatasync=1 --time_based --runtime=$RUNTIME"
    "zapis-los-4k|--rw=randwrite --bs=4k --ioengine=libaio --iodepth=32 --direct=1 --time_based --runtime=$RUNTIME"
    "odczyt-los-4k|--rw=randread --bs=4k --ioengine=libaio --iodepth=32 --direct=1 --time_based --runtime=$RUNTIME"
)
trap 'rm -f /var/tmp/fio-bazowe /mnt/drbd/fio-bazowe' EXIT
for target in "${TARGETS[@]}"; do
    name=${target%%:*}; file=${target#*:}
    for profile in "${PROFILES[@]}"; do
        pname=${profile%%|*}; params=${profile#*|}
        echo "$(date +%T) $name $pname"
        sync; echo 3 > /proc/sys/vm/drop_caches
        # shellcheck disable=SC2086  # parametry profilu celowo dzielone na słowa
        fio --name="$pname" --filename="$file" --size="$SIZE" $params \
            --output-format=json --output="$OUT/$name-$pname.json" >/dev/null
        sleep 5
    done
done
echo "wyniki: $OUT"
python3 "$D/podsumuj.py" "$OUT" | tee "$OUT/podsumowanie.md"
