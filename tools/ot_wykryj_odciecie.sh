#!/bin/bash
# wykrywacz odcięcia: ping do $1 nie wraca przez >= 3 s -> znacznik $2, czas do $3
ip=$1; mark=$2; out=$3
while :; do
  if ! ping -c1 -W0.3 $ip >/dev/null 2>&1; then
    t0=$(date '+%T.%N' | cut -c1-12); ok=0
    for i in $(seq 1 12); do sleep 0.25; ping -c1 -W0.3 $ip >/dev/null 2>&1 && { ok=1; break; }; done
    [ $ok = 0 ] && { touch "$mark"; echo "odciety od $t0" > "$out"; exit 0; }
    echo "chwilowy zanik $t0" >> "$out.log"
  fi
  sleep 0.2
done
