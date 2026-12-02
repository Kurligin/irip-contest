#!/bin/sh
# jobe-ipc-clean jobeNN: removes the System V shared memory, semaphores and message
# queues a Jobe user left. They outlive the run's processes, so a run could pass data
# to the next one through them. Jobe calls it after a run (Dockerfile), through sudo.
# Root of the container may not remove them (no CAP_IPC_OWNER): their owner does.
set -eu
case "${1:-}" in
    jobe[0-9][0-9]) ;;
    *) echo "usage: jobe-ipc-clean jobeNN" >&2; exit 2 ;;
esac
# columns of ipcs: key, id, owner, ...
exec setpriv --reuid "$1" --regid jobe --clear-groups -- sh -c '
    for kind in m s q; do
        ipcs -"$kind" | awk -v user="$1" "\$3 == user { print \$2 }" \
            | while read -r id; do ipcrm -"$kind" "$id" || true; done
    done
' sh "$1"
