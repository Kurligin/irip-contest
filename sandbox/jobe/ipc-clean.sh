#!/bin/sh
# jobe-ipc-clean jobeNN: after a run, before Jobe deletes its files and frees the user,
# kills every process the Jobe user has left and removes the System V shared memory,
# semaphores and message queues it made. Both outlive the run: a program that keeps
# forking from a new session slips past Jobe's one pkill, and would live on into the
# next run of that user (to read its tests); IPC objects would pass data to it. Jobe
# calls it through sudo (Dockerfile).
# Root of the container may not remove the IPC objects (no CAP_IPC_OWNER): their owner
# does. Killing goes as the user too: kill(-1) then signals that user's processes only,
# all of them in one pass of the kernel, so no fork slips between finding and killing.
set -eu
case "${1:-}" in
    jobe[0-9][0-9]) ;;
    *) echo "usage: jobe-ipc-clean jobeNN" >&2; exit 2 ;;
esac
for _ in 1 2 3 4 5; do
    setpriv --reuid "$1" --regid jobe --clear-groups -- kill -KILL -- -1 2>/dev/null || true
    pgrep -u "$1" >/dev/null || break
    sleep 0.1
done
if pgrep -u "$1" >/dev/null; then
    echo "jobe-ipc-clean: processes of $1 are still alive" >&2
fi
# columns of ipcs: key, id, owner, ...
exec setpriv --reuid "$1" --regid jobe --clear-groups -- sh -c '
    for kind in m s q; do
        ipcs -"$kind" | awk -v user="$1" "\$3 == user { print \$2 }" \
            | while read -r id; do ipcrm -"$kind" "$id" || true; done
    done
' sh "$1"
