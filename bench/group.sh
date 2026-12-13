#!/bin/sh
# On the stand: cp bench/bench_group.py bench/group.sh /tmp/jt/ && sh /tmp/jt/group.sh TASK_ID STUDENTS LANG
# bench_group.py in a worker container while docker stats samples the Jobe container.
set -u
out=/tmp/jt/stats-group.txt
cd "${STAND_DIR:-/opt/irip}"
docker stats --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' irip-jobe-1 > "$out" 2>/dev/null &
sampler=$!
sleep 2
docker compose run --rm --no-deps -T -v /tmp/jt:/jt:ro -e PYTHONPATH=/app/backend \
    worker python /jt/bench_group.py "$1" "$2" "$3" 2>&1 | grep -v 'Container\|Creat'
sleep 2
kill "$sampler" 2>/dev/null
wait 2>/dev/null
sed 's/\x1b\[[0-9;]*[A-Za-z]//g' "$out" | awk '
  { v = $2; m = v + 0; if (v ~ /GiB/) m *= 1024; else if (v ~ /KiB/) m /= 1024;
    c = $NF + 0; if (m > pm) pm = m; if (c > pc) pc = c; if (c > 50) { sc += c; n++ } }
  END { printf "jobe peak %.0f MiB, peak CPU %.0f%%, mean busy CPU %.0f%% (of 400)\n", pm, pc, n ? sc / n : 0 }'
