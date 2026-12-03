#!/bin/sh
# Every result of the service on the ASD-3 demo course: practice «Обходы графа (BFS/DFS)».
# After moodle/asd_seed.sh, from the stand's root (/opt/irip on the VM); safe to run again.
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
case "$(docker compose exec -T app printenv SANDBOX || true)" in
    judge0*) sandbox=judge0-server ;;
    *) sandbox=jobe ;;
esac
docker compose stop "$sandbox"
run submit-down
docker compose start "$sandbox"
# back when healthy; a service without a healthcheck gets a few seconds
container=$(docker compose ps -q "$sandbox")
for _ in $(seq 1 60); do
    state=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container")
    [ "$state" = healthy ] && break
    [ "$state" = none ] && { sleep 10; break; }
    sleep 2
done
run batch
run teacher
