#!/bin/sh
# Every result of the service on the ASD-3 demo course: practice «Обходы графа (BFS/DFS)».
# After moodle/asd_seed.sh, from the root of the repository; safe to run again.
#   sh moodle/asd_full.sh
# Stops the sandbox for a few seconds: one work shows «примеры не удалось проверить».
set -eu
# Git Bash on Windows would turn /tmp/asd into a Windows path
export MSYS_NO_PATHCONV=1
[ -s moodle/asd_moodle.json ] || { echo "run moodle/asd_seed.sh first" >&2; exit 1; }
docker compose exec -T app mkdir -p /tmp/asd
for f in asd_full.py asd_full_works.py asd_moodle.json; do
    docker compose cp "moodle/$f" "app:/tmp/asd/$f"
done
run() {
    echo "== $1"
    docker compose exec -T -e PYTHONPATH=/app/backend:/tmp/asd app \
        python /tmp/asd/asd_full.py "$1" /tmp/asd/asd_moodle.json
}
run setup
run submit
# the sandbox comes back even if submit-down fails: without it nothing on the stand is checked
trap 'docker compose start jobe' EXIT
docker compose stop jobe
run submit-down
docker compose start jobe
i=0
until [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q jobe)")" = healthy ]; do
    i=$((i + 1))
    [ "$i" -le 60 ] || { echo "jobe is not healthy after 2 minutes" >&2; exit 1; }
    sleep 2
done
# the exam of a month ago, the last works and the batch runs
sh moodle/asd_past.sh
run teacher
