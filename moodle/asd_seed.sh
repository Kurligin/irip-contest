#!/bin/sh
# Demo course «Алгоритмы и структуры данных (часть 3/3)»: Moodle side, then the app side.
# Run from the root of the repository after register_lti.sh; safe to run again.
#   sh moodle/asd_seed.sh
set -eu
json=$(docker compose exec -T moodle php < moodle/asd_course.php | sed -n 's/^ASD_JSON=//p')
[ -n "$json" ] || { echo "asd_course.php printed no ASD_JSON" >&2; exit 1; }
printf '%s\n' "$json" > moodle/asd_moodle.json
# lecture files and a page in the topic sections, for tasks from course materials
docker compose exec -T moodle php < moodle/asd_materials.php
docker compose exec -T app mkdir -p /tmp/asd
for f in asd_tasks.py asd_app.py asd_moodle.json; do
    docker compose cp "moodle/$f" "app:/tmp/asd/$f"
done
docker compose exec -T -e PYTHONPATH=/app/backend:/tmp/asd app python -m asd_app /tmp/asd/asd_moodle.json
