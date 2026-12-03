#!/bin/bash
# Jeden przebieg kampanii testów usługi OT (docs/plan-serii-ot.md), uruchamiany na stacji.
#
#   tools/ot_przebieg.sh <id> <urządzeń> <qos> [bufor]        np. tools/ot_przebieg.sh A3-1 100 1 600
#
# 1. symulator (tools/ot_sim.py) i sonda portów (tools/failover_probe.py --tcp) w tle,
# 2. rozgrzewka: 70 s, potem pełne tempo w widoku ot_tempo (wszystkie urządzenia przez minutę) + 60 s,
# 3. komunikat „ZDARZENIE” — operator wykonuje zdarzenie na klastrze i tworzy plik
#    ~/ot-kampania/<id>.zdarzenie (touch); skrypt zapisuje czas jego pojawienia się,
# 4. czeka, aż usługa wróci i zaległości znikną: wszystkie urządzenia w ot_tempo i największe
#    opóźnienie z ostatniej minuty < 1 s, nie wcześniej niż 70 s po zdarzeniu (limit 15 min),
# 5. zatrzymuje symulator (SIGINT — urządzenia opróżniają bufory) i sondę portów, uruchamia
#    tools/ot_probe.py. Wyniki: ~/ot-kampania/<id>.{log,sim.txt,porty.txt,sonda.txt,czasy.txt}.
# Ciągły symulator musi być zatrzymany (te same identyfikatory klientów MQTT plc0001…).
set -u
# kontrola zadań: bez niej bash każe procesom w tle ignorować SIGINT, a symulator kończy się
# łagodnie (opróżnia bufory) tylko na SIGINT
set -m
ID=$1; N=$2; QOS=$3; BUF=${4:-600}
K=~/ot-kampania; R="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$K"
for f in "$K/$ID".{log,sim.txt,porty.txt,sonda.txt,czasy.txt,zdarzenie}; do
    [[ -e $f ]] && { echo "istnieje $f — inny identyfikator przebiegu" >&2; exit 1; }
done
tempo() { PGPASSWORD="$(cat ~/.pg-historian)" psql -h 192.168.0.50 -U historian -d historian -XAtq \
              -F' ' -c 'SELECT pomiarow_na_minute, urzadzen, max_opoznienie_s FROM ot_tempo' 2>/dev/null; }
czas() { date '+%F %T'; }
log() { echo "$(czas) $*" | tee -a "$K/$ID.czasy.txt"; }

log "start $ID: urządzeń $N, QoS $QOS, bufor $BUF"
python3 -u "$R/tools/ot_sim.py" --devices "$N" --qos "$QOS" --buffer "$BUF" \
    --password-file ~/.mqtt-lab "$K/$ID.log" > "$K/$ID.sim.txt" 2>&1 &
SIM=$!
python3 -u "$R/tools/failover_probe.py" --tcp mqtt=192.168.0.50:1883,pgsql=192.168.0.50:5432 \
    > "$K/$ID.porty.txt" 2>&1 &
FP=$!
trap 'kill -INT $SIM $FP 2>/dev/null' EXIT

start=$SECONDS
# ot_tempo to okno ostatniej minuty dla WSZYSTKICH serii: najpierw 70 s, żeby wypadły z niego dane
# poprzedniego przebiegu (A5, 18.10.2026: 100 urządzeń z A4 dało fałszywe „pełne tempo” dla 10)
sleep 70
until read -r p u _ <<< "$(tempo)" && [[ ${u:-0} -ge $N && ${p:-0} -ge $((N * 57)) ]]; do
    (( SECONDS - start > 600 )) && { log "BŁĄD: brak pełnego tempa po 10 min"; exit 1; }
    sleep 5
done
log "pełne tempo: $(tempo)"
sleep 60
log "ZDARZENIE — wykonaj i utwórz $K/$ID.zdarzenie"
until [[ -e $K/$ID.zdarzenie ]]; do sleep 0.5; done
ev=$SECONDS
log "zdarzenie zgłoszone"

until (( SECONDS - ev >= 70 )) && read -r p u d <<< "$(tempo)" && [[ ${u:-0} -ge $N ]] \
        && awk -v d="${d:-99}" 'BEGIN { exit !(d < 1.0) }'; do
    (( SECONDS - ev > 900 )) && { log "BŁĄD: usługa lub zaległości nie wróciły w 15 min"; break; }
    sleep 5
done
log "usługa i zaległości w normie: $(tempo)"

kill -INT $SIM; wait $SIM
kill -INT $FP; wait $FP
trap - EXIT
log "symulator zatrzymany: $(grep 'koniec serii' "$K/$ID.sim.txt")"
python3 "$R/tools/ot_probe.py" --password-file ~/.pg-historian "$K/$ID.log" > "$K/$ID.sonda.txt" 2>&1
cat "$K/$ID.sonda.txt"
grep -E "przerwa|przerw|najdłuższa" "$K/$ID.porty.txt" | tail -8
log "koniec $ID"
