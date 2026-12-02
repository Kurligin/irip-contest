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
# Columns of ipcs -c: id, perms, cuid (creator), cgid, uid (owner), gid. By the creator
# too: a program may hand its object to another uid (IPC_SET), the creator may still
# remove it. All objects of a kind go to one ipcrm (xargs): one call per object took a
# minute for tens of thousands (the counts are capped too, compose.yaml sysctls).
exec setpriv --reuid "$1" --regid jobe --clear-groups -- sh -c '
    for kind in m s q; do
        ipcs -"$kind" -c \
            | awk -v u="$1" -v k="-$kind" "\$3 == u || \$5 == u { print k, \$1 }" \
            | xargs -r ipcrm || true
    done
' sh "$1"
