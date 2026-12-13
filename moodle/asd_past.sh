#!/bin/sh
# The past of the ASD-3 demo students: works of «Контрольная работа №1» and a few new ones
# in «Обходы графа», then the batch runs of both. asd_full.sh does it on a new stand; here
# it is for a stand already filled, from the root of the repository; safe to run again.
#   sh moodle/asd_past.sh
set -eu
# Git Bash on Windows would turn /tmp/asd into a Windows path
export MSYS_NO_PATHCONV=1
[ -s moodle/asd_moodle.json ] || { echo "run moodle/asd_seed.sh first" >&2; exit 1; }
docker compose exec -T app mkdir -p /tmp/asd
for f in asd_tasks.py asd_app.py asd_full.py asd_full_works.py asd_past.py asd_past_works.py asd_moodle.json; do
    docker compose cp "moodle/$f" "app:/tmp/asd/$f"
done
docker compose exec -T -e PYTHONPATH=/app/backend:/tmp/asd app \
    python /tmp/asd/asd_past.py /tmp/asd/asd_moodle.json "$@"
