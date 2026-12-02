#!/bin/sh
# Runs as root before Apache. Sets what a student program (users jobe00.., group jobe,
# not root) cannot undo. Any failure stops the container: no sandbox without these.
set -eu

# No network for student programs: every socket of group jobe, and of the uids of the
# users jobe00.. whatever their group, is refused, loopback included, so Jobe's own API
# on :80, the app and the host stay out of reach. Needs cap NET_ADMIN (compose.yaml).
uids=$(getent passwd | awk -F: '$1 ~ /^jobe[0-9][0-9]$/ { print $3 }' | sort -n)
[ -n "$uids" ]
uid_range="$(echo "$uids" | head -1)-$(echo "$uids" | tail -1)"
for ipt in iptables ip6tables; do
    for match in "--gid-owner jobe" "--uid-owner $uid_range"; do
        # shellcheck disable=SC2086 # $match is two words on purpose
        "$ipt" -C OUTPUT -m owner $match -j REJECT 2>/dev/null \
            || "$ipt" -I OUTPUT 1 -m owner $match -j REJECT
    done
done

# The API key: made once and kept in the volume jobe-key, which app and worker
# mount read-only. Students cannot reach it: /etc/jobe is root:www-data 0750.
key=/etc/jobe/key/api_key
if [ ! -s "$key" ]; then
    head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$key.new"
    mv "$key.new" "$key"
fi
chmod 755 /etc/jobe/key
chmod 644 "$key"

# The run directories are a tmpfs (compose.yaml): Jobe's owner and mode, as its
# installer sets them, or students could read each other's work
chown jobe:www-data /home/jobe/runs
chmod 771 /home/jobe/runs
# Jobe opens a run's directory to its user by an ACL: the tmpfs must take ACLs
# (CONFIG_TMPFS_POSIX_ACL), or every run would fail
setfacl -m u:jobe00:--- /home/jobe/runs
setfacl -b /home/jobe/runs

# NET_ADMIN was for the rules above only: Apache and everything it starts go without it
exec setpriv --bounding-set -net_admin -- \
    /usr/sbin/apache2ctl -D FOREGROUND
